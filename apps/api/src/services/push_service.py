import base64
import json
import logging
import os
import struct
import time
import uuid
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.models.push import PushSubscription, VapidKeyConfig
from src.models.user import User

logger = logging.getLogger(__name__)



def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(data: str) -> bytes:
    pad = "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode(data + pad)


def _private_key_from_pem_or_b64(raw_priv: str) -> ec.EllipticCurvePrivateKey:
    raw_priv = raw_priv.strip()
    if "BEGIN" in raw_priv:
        key = serialization.load_pem_private_key(raw_priv.encode("utf-8"), password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey):
            raise ValueError("VAPID private key must be EC P-256")
        return key
    scalar_bytes = _b64u_decode(raw_priv)
    priv_int = int.from_bytes(scalar_bytes, "big")
    return ec.derive_private_key(priv_int, ec.SECP256R1())


def _public_b64u_from_private(priv_key: ec.EllipticCurvePrivateKey) -> str:
    pub_bytes = priv_key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    return _b64u_encode(pub_bytes)


def _build_vapid_auth_header(endpoint: str, public_b64u: str, priv_key: ec.EllipticCurvePrivateKey) -> str:
    parsed = urlparse(endpoint)
    aud = f"{parsed.scheme}://{parsed.netloc}"
    header_b64 = _b64u_encode(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    payload_b64 = _b64u_encode(
        json.dumps(
            {
                "aud": aud,
                "exp": int(time.time()) + 12 * 3600,
                "sub": settings.VAPID_SUBJECT,
            },
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    der_sig = priv_key.sign(signing_input, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der_sig)
    raw_sig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    jwt_tok = f"{header_b64}.{payload_b64}.{_b64u_encode(raw_sig)}"
    return f"vapid t={jwt_tok}, k={public_b64u}"


def encrypt_webpush_payload(payload_bytes: bytes, p256dh_b64u: str, auth_b64u: str) -> bytes:
    """Encrypt Web Push payload per RFC 8291 (aes128gcm content encoding)."""
    ua_pub_bytes = _b64u_decode(p256dh_b64u)
    auth_secret = _b64u_decode(auth_b64u)
    ua_pub_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub_bytes)

    as_priv = ec.generate_private_key(ec.SECP256R1())
    as_pub_bytes = as_priv.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )

    shared_secret = as_priv.exchange(ec.ECDH(), ua_pub_key)
    key_info = b"WebPush: info\x00" + ua_pub_bytes + as_pub_bytes
    ikm = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=auth_secret,
        info=key_info,
    ).derive(shared_secret)

    salt = os.urandom(16)
    cek = HKDF(
        algorithm=hashes.SHA256(),
        length=16,
        salt=salt,
        info=b"Content-Encoding: aes128gcm\x00",
    ).derive(ikm)
    nonce = HKDF(
        algorithm=hashes.SHA256(),
        length=12,
        salt=salt,
        info=b"Content-Encoding: nonce\x00",
    ).derive(ikm)

    record = payload_bytes + b"\x02"
    ciphertext = AESGCM(cek).encrypt(nonce, record, b"")
    header = salt + struct.pack("!IB", 4096, len(as_pub_bytes)) + as_pub_bytes
    return header + ciphertext


class PushService:
    """Manages VAPID keys, device push subscriptions, and RFC 8291/8292 delivery."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_or_create_vapid_keys(self) -> Tuple[str, ec.EllipticCurvePrivateKey]:
        if settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY:
            priv = _private_key_from_pem_or_b64(settings.VAPID_PRIVATE_KEY)
            return settings.VAPID_PUBLIC_KEY.strip(), priv

        cfg = await self.db.get(VapidKeyConfig, "default")
        if cfg:
            priv = _private_key_from_pem_or_b64(cfg.private_pem)
            return cfg.public_key, priv

        priv = ec.generate_private_key(ec.SECP256R1())
        pub_b64u = _public_b64u_from_private(priv)
        priv_pem = priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")

        cfg = VapidKeyConfig(id="default", public_key=pub_b64u, private_pem=priv_pem)
        self.db.add(cfg)
        await self.db.flush()
        return pub_b64u, priv

    async def subscribe(
        self,
        user: User,
        endpoint: str,
        p256dh: str,
        auth: str,
        user_agent: Optional[str] = None,
    ) -> PushSubscription:
        res = await self.db.execute(
            select(PushSubscription).where(PushSubscription.endpoint == endpoint)
        )
        sub = res.scalar_one_or_none()
        if sub:
            sub.user_id = user.id
            sub.p256dh = p256dh
            sub.auth = auth
            sub.user_agent = user_agent[:250] if user_agent else None
        else:
            sub = PushSubscription(
                user_id=user.id,
                endpoint=endpoint,
                p256dh=p256dh,
                auth=auth,
                user_agent=user_agent[:250] if user_agent else None,
            )
            self.db.add(sub)
        await self.db.flush()
        await self.db.refresh(sub)
        return sub

    async def unsubscribe(self, user: User, endpoint: str) -> None:
        await self.db.execute(
            delete(PushSubscription).where(
                PushSubscription.user_id == user.id,
                PushSubscription.endpoint == endpoint,
            )
        )
        await self.db.flush()

    async def send_push_to_user(
        self,
        user_id: uuid.UUID,
        title: str,
        body: Optional[str] = None,
        url: str = "/dashboard",
        tag: Optional[str] = None,
    ) -> int:
        """Send an encrypted Web Push notification to all subscribed devices of user_id."""
        try:
            res = await self.db.execute(
                select(PushSubscription).where(PushSubscription.user_id == user_id)
            )
            subs = list(res.scalars().all())
            if not subs:
                return 0

            pub_b64u, priv_key = await self.get_or_create_vapid_keys()
            payload_bytes = json.dumps(
                {
                    "title": title[:120],
                    "body": (body or "New update in VOID")[:240],
                    "url": url,
                    "tag": tag or f"void-{uuid.uuid4().hex[:8]}",
                }
            ).encode("utf-8")

            sent_count = 0
            stale_ids = []
            async with httpx.AsyncClient(timeout=8.0) as client:
                for sub in subs:
                    try:
                        encrypted = encrypt_webpush_payload(payload_bytes, sub.p256dh, sub.auth)
                        auth_hdr = _build_vapid_auth_header(sub.endpoint, pub_b64u, priv_key)
                        resp = await client.post(
                            sub.endpoint,
                            content=encrypted,
                            headers={
                                "Authorization": auth_hdr,
                                "Content-Encoding": "aes128gcm",
                                "Content-Type": "application/octet-stream",
                                "TTL": "86400",
                                "Urgency": "high",
                            },
                        )
                        if resp.status_code in (200, 201, 202):
                            sent_count += 1
                        elif resp.status_code in (404, 410):
                            stale_ids.append(sub.id)
                        else:
                            logger.warning(
                                "Web Push delivery returned HTTP %s for %s: %s",
                                resp.status_code,
                                sub.endpoint[:60],
                                resp.text[:150],
                            )
                    except Exception as exc:
                        logger.warning("Web Push delivery error: %s", exc)

            if stale_ids:
                await self.db.execute(
                    delete(PushSubscription).where(PushSubscription.id.in_(stale_ids))
                )
                await self.db.flush()
            return sent_count
        except Exception as exc:
            logger.warning("send_push_to_user failed: %s", exc)
            return 0
