import base64
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated, List, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_authorization_service, get_current_user, get_workspace_service
from src.core.config import settings
from src.core.database import get_db
from src.core.security import (
    create_mcp_oauth_access_token,
    generate_secure_token,
    hash_token_sha256,
    verify_pkce_s256,
)
from src.models.oauth import OAuthAuthorizationCode, OAuthClient, OAuthToken
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.services.authorization_service import AuthorizationService
from src.services.oauth_service import (
    MCP_SCOPES,
    enforce_rate_limit,
    is_valid_redirect_uri,
    normalize_scopes,
    record_mcp_audit,
    resolve_oauth_client,
)
from src.services.workspace_service import WorkspaceService

router = APIRouter(tags=["OAuth 2.1 MCP"])


def _base_url(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}".rstrip("/")


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def oauth_protected_resource_metadata(request: Request):
    """RFC 9728 OAuth Protected Resource Metadata for VOID MCP Server."""
    base = _base_url(request)
    return JSONResponse(
        {
            "resource": f"{base}/mcp",
            "authorization_servers": [base],
            "scopes_supported": list(MCP_SCOPES.keys()),
            "bearer_methods_supported": ["header"],
            "resource_documentation": settings.FRONTEND_ORIGIN,
        }
    )


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/oauth-authorization-server/mcp")
@router.get("/.well-known/openid-configuration")
async def oauth_authorization_server_metadata(request: Request):
    """RFC 8414 OAuth 2.1 Authorization Server Metadata with PKCE S256, DCR & CIMD."""
    base = _base_url(request)
    return JSONResponse(
        {
            "issuer": base,
            "authorization_endpoint": f"{base}/oauth/authorize",
            "token_endpoint": f"{base}/oauth/token",
            "registration_endpoint": f"{base}/oauth/register",
            "revocation_endpoint": f"{base}/oauth/revoke",
            "scopes_supported": list(MCP_SCOPES.keys()),
            "response_types_supported": ["code"],
            "response_modes_supported": ["query"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
            "code_challenge_methods_supported": ["S256"],
            "client_id_metadata_document_supported": True,
        }
    )


class DcrRegisterRequest(BaseModel):
    client_name: Optional[str] = Field(default="External MCP Client", max_length=200)
    redirect_uris: List[str] = Field(min_length=1, max_length=20)
    grant_types: List[str] = Field(default_factory=lambda: ["authorization_code", "refresh_token"])
    response_types: List[str] = Field(default_factory=lambda: ["code"])
    token_endpoint_auth_method: str = "none"
    scope: Optional[str] = None


@router.post("/oauth/register", status_code=status.HTTP_201_CREATED)
async def dynamic_client_registration(
    request: Request,
    payload: DcrRegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """RFC 7591 Dynamic Client Registration (DCR) for ChatGPT and MCP clients."""
    client_ip = request.client.host if request.client else "unknown"
    enforce_rate_limit(f"dcr:{client_ip}", limit=30, window_seconds=60)

    for uri in payload.redirect_uris:
        if not is_valid_redirect_uri(uri):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid redirect_uri: {uri}",
            )

    client_id = f"void_cli_{generate_secure_token(16)}"
    auth_method = payload.token_endpoint_auth_method if payload.token_endpoint_auth_method in ("none", "client_secret_post", "client_secret_basic") else "none"
    raw_secret: Optional[str] = None
    secret_hash: Optional[str] = None
    if auth_method != "none":
        raw_secret = f"void_sec_{generate_secure_token(24)}"
        secret_hash = hash_token_sha256(raw_secret)

    client = OAuthClient(
        client_id=client_id,
        client_secret_hash=secret_hash,
        client_name=(payload.client_name or "External MCP Client").strip(),
        redirect_uris=payload.redirect_uris,
        grant_types=payload.grant_types,
        response_types=payload.response_types,
        token_endpoint_auth_method=auth_method,
        scope=payload.scope,
        is_cimd=False,
    )
    db.add(client)
    await db.flush()

    resp = {
        "client_id": client.client_id,
        "client_name": client.client_name,
        "redirect_uris": client.redirect_uris,
        "grant_types": client.grant_types,
        "response_types": client.response_types,
        "token_endpoint_auth_method": client.token_endpoint_auth_method,
        "client_id_issued_at": int(datetime.now(timezone.utc).timestamp()),
    }
    if raw_secret:
        resp["client_secret"] = raw_secret
        resp["client_secret_expires_at"] = 0
    return JSONResponse(resp, status_code=status.HTTP_201_CREATED)


@router.get("/oauth/authorize")
async def oauth_authorize_redirect(request: Request):
    """Redirect OAuth authorization request to VOID's Next.js consent UI."""
    qs = urlencode(list(request.query_params.multi_items()))
    target = f"{settings.FRONTEND_ORIGIN}/oauth/consent"
    if qs:
        target = f"{target}?{qs}"
    return RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)


@router.get("/oauth/authorize/inspect", response_model=ResponseEnvelope[dict])
async def inspect_oauth_authorization(
    client_id: Annotated[str, Query(...)],
    redirect_uri: Annotated[str, Query(...)],
    code_challenge: Annotated[str, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    ws_service: Annotated[WorkspaceService, Depends(get_workspace_service)],
    authz: Annotated[AuthorizationService, Depends(get_authorization_service)],
    code_challenge_method: Annotated[str, Query()] = "S256",
    scope: Annotated[Optional[str], Query()] = None,
    state: Annotated[Optional[str], Query()] = None,
    resource: Annotated[Optional[str], Query()] = None,
):
    """Validate OAuth PKCE parameters & client metadata for the authenticated user's consent screen."""
    if code_challenge_method != "S256" or not code_challenge:
        raise HTTPException(status_code=400, detail="PKCE S256 code_challenge is required")

    client = await resolve_oauth_client(client_id, db)
    if not client:
        raise HTTPException(status_code=400, detail="Unknown OAuth client_id")
    if redirect_uri not in (client.redirect_uris or []):
        raise HTTPException(status_code=400, detail="redirect_uri does not match registered client")

    scopes = normalize_scopes(scope)
    workspaces = await ws_service.get_user_workspaces(current_user)
    ws_items = []
    for ws in workspaces:
        role = await authz.get_workspace_role(current_user.id, ws.id)
        ws_items.append({"id": str(ws.id), "name": ws.name, "my_role": role})

    return ResponseEnvelope(
        data={
            "client_id": client.client_id,
            "client_name": client.client_name,
            "is_cimd": client.is_cimd,
            "redirect_uri": redirect_uri,
            "state": state,
            "resource": resource,
            "scopes": [{"id": s, "description": MCP_SCOPES[s]} for s in scopes],
            "workspaces": ws_items,
            "user": {"id": str(current_user.id), "display_name": current_user.display_name, "email": current_user.email},
        }
    )


class OAuthApproveRequest(BaseModel):
    client_id: str
    redirect_uri: str
    code_challenge: str
    code_challenge_method: str = "S256"
    scopes: List[str] = Field(min_length=1)
    workspace_id: Optional[uuid.UUID] = None
    state: Optional[str] = None
    resource: Optional[str] = None


@router.post("/oauth/authorize/approve", response_model=ResponseEnvelope[dict])
async def approve_oauth_authorization(
    payload: OAuthApproveRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    authz: Annotated[AuthorizationService, Depends(get_authorization_service)],
):
    """User grants consent: issue a single-use 5-minute PKCE authorization code."""
    if payload.code_challenge_method != "S256" or not payload.code_challenge:
        raise HTTPException(status_code=400, detail="PKCE S256 is required")

    client = await resolve_oauth_client(payload.client_id, db)
    if not client or payload.redirect_uri not in (client.redirect_uris or []):
        raise HTTPException(status_code=400, detail="Invalid OAuth client or redirect_uri")

    if payload.workspace_id:
        await authz.assert_capability(
            user=current_user,
            workspace_id=payload.workspace_id,
            required_capability="workspace.read",
        )

    valid_scopes = [s for s in payload.scopes if s in MCP_SCOPES]
    if not valid_scopes:
        raise HTTPException(status_code=400, detail="At least one valid scope is required")

    raw_code = f"void_code_{generate_secure_token(24)}"
    code_row = OAuthAuthorizationCode(
        code_hash=hash_token_sha256(raw_code),
        client_id=client.client_id,
        user_id=current_user.id,
        workspace_id=payload.workspace_id,
        redirect_uri=payload.redirect_uri,
        scope=" ".join(valid_scopes),
        resource=payload.resource,
        code_challenge=payload.code_challenge,
        code_challenge_method="S256",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    db.add(code_row)
    await record_mcp_audit(
        db,
        user_id=current_user.id,
        client_id=client.client_id,
        auth_method="oauth",
        workspace_id=payload.workspace_id,
        action="oauth.authorize.approve",
        status_val="success",
        detail={"scopes": valid_scopes},
    )

    params = {"code": raw_code}
    if payload.state:
        params["state"] = payload.state
    sep = "&" if "?" in payload.redirect_uri else "?"
    return ResponseEnvelope(data={"redirect_to": f"{payload.redirect_uri}{sep}{urlencode(params)}"})


async def _parse_token_params(request: Request) -> dict:
    ctype = (request.headers.get("content-type") or "").lower()
    if "application/json" in ctype:
        return dict(await request.json())
    form = await request.form()
    return {k: str(v) for k, v in form.items()}


def _extract_client_credentials(request: Request, params: dict) -> tuple[Optional[str], Optional[str]]:
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("basic "):
        try:
            decoded = base64.b64decode(auth.split(" ", 1)[1]).decode("utf-8")
            cid, csec = decoded.split(":", 1)
            return cid, csec
        except Exception:
            pass
    return params.get("client_id"), params.get("client_secret")


@router.post("/oauth/token")
async def oauth_token_endpoint(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """OAuth 2.1 Token Endpoint supporting authorization_code (PKCE S256) and refresh_token rotation."""
    client_ip = request.client.host if request.client else "unknown"
    enforce_rate_limit(f"oauth_token:{client_ip}", limit=60, window_seconds=60)

    params = await _parse_token_params(request)
    grant_type = params.get("grant_type")
    req_client_id, req_client_secret = _extract_client_credentials(request, params)
    base = _base_url(request)
    default_aud = f"{base}/mcp"

    if grant_type == "authorization_code":
        raw_code = params.get("code") or ""
        redirect_uri = params.get("redirect_uri") or ""
        code_verifier = params.get("code_verifier") or ""

        if not raw_code or not code_verifier:
            return JSONResponse({"error": "invalid_request", "error_description": "code and code_verifier are required"}, status_code=400)

        code_row = (
            await db.execute(
                select(OAuthAuthorizationCode).where(OAuthAuthorizationCode.code_hash == hash_token_sha256(raw_code))
            )
        ).scalar_one_or_none()
        if not code_row or code_row.used_at is not None or code_row.expires_at < datetime.now(timezone.utc):
            return JSONResponse({"error": "invalid_grant", "error_description": "Authorization code is invalid or expired"}, status_code=400)

        if req_client_id and req_client_id != code_row.client_id:
            return JSONResponse({"error": "invalid_client", "error_description": "client_id mismatch"}, status_code=401)
        if redirect_uri and redirect_uri != code_row.redirect_uri:
            return JSONResponse({"error": "invalid_grant", "error_description": "redirect_uri mismatch"}, status_code=400)
        if not verify_pkce_s256(code_verifier, code_row.code_challenge):
            return JSONResponse({"error": "invalid_grant", "error_description": "PKCE verification failed"}, status_code=400)

        client = await resolve_oauth_client(code_row.client_id, db)
        if client and client.client_secret_hash:
            if not req_client_secret or not secrets.compare_digest(hash_token_sha256(req_client_secret), client.client_secret_hash):
                return JSONResponse({"error": "invalid_client", "error_description": "Invalid client_secret"}, status_code=401)

        code_row.used_at = datetime.now(timezone.utc)
        aud = params.get("resource") or code_row.resource or default_aud
        jti = generate_secure_token(16)
        raw_refresh = f"void_rt_{generate_secure_token(28)}"
        access_token = create_mcp_oauth_access_token(
            subject=str(code_row.user_id),
            client_id=code_row.client_id,
            scope=code_row.scope,
            audience=aud,
            jti=jti,
            workspace_id=str(code_row.workspace_id) if code_row.workspace_id else None,
        )
        db.add(
            OAuthToken(
                jti=jti,
                refresh_token_hash=hash_token_sha256(raw_refresh),
                client_id=code_row.client_id,
                user_id=code_row.user_id,
                workspace_id=code_row.workspace_id,
                scope=code_row.scope,
                resource=aud,
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
        )
        await record_mcp_audit(
            db,
            user_id=code_row.user_id,
            client_id=code_row.client_id,
            auth_method="oauth",
            workspace_id=code_row.workspace_id,
            action="oauth.token.exchange",
            status_val="success",
            detail={"scope": code_row.scope},
        )
        return JSONResponse(
            {
                "access_token": access_token,
                "token_type": "Bearer",
                "expires_in": 3600,
                "refresh_token": raw_refresh,
                "scope": code_row.scope,
            }
        )

    if grant_type == "refresh_token":
        raw_refresh = params.get("refresh_token") or ""
        if not raw_refresh:
            return JSONResponse({"error": "invalid_request", "error_description": "refresh_token required"}, status_code=400)
        tok_row = (
            await db.execute(
                select(OAuthToken).where(OAuthToken.refresh_token_hash == hash_token_sha256(raw_refresh))
            )
        ).scalar_one_or_none()
        if not tok_row or tok_row.revoked_at is not None or tok_row.expires_at < datetime.now(timezone.utc):
            return JSONResponse({"error": "invalid_grant", "error_description": "Refresh token is invalid or revoked"}, status_code=400)
        if req_client_id and req_client_id != tok_row.client_id:
            return JSONResponse({"error": "invalid_client", "error_description": "client_id mismatch"}, status_code=401)

        tok_row.revoked_at = datetime.now(timezone.utc)
        new_jti = generate_secure_token(16)
        new_refresh = f"void_rt_{generate_secure_token(28)}"
        aud = params.get("resource") or tok_row.resource or default_aud
        access_token = create_mcp_oauth_access_token(
            subject=str(tok_row.user_id),
            client_id=tok_row.client_id,
            scope=tok_row.scope,
            audience=aud,
            jti=new_jti,
            workspace_id=str(tok_row.workspace_id) if tok_row.workspace_id else None,
        )
        db.add(
            OAuthToken(
                jti=new_jti,
                refresh_token_hash=hash_token_sha256(new_refresh),
                client_id=tok_row.client_id,
                user_id=tok_row.user_id,
                workspace_id=tok_row.workspace_id,
                scope=tok_row.scope,
                resource=aud,
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
        )
        await record_mcp_audit(
            db,
            user_id=tok_row.user_id,
            client_id=tok_row.client_id,
            auth_method="oauth",
            workspace_id=tok_row.workspace_id,
            action="oauth.token.refresh",
            status_val="success",
        )
        return JSONResponse(
            {
                "access_token": access_token,
                "token_type": "Bearer",
                "expires_in": 3600,
                "refresh_token": new_refresh,
                "scope": tok_row.scope,
            }
        )

    return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)


@router.post("/oauth/revoke")
async def oauth_revoke_endpoint(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """RFC 7009 OAuth 2.1 Token Revocation."""
    params = await _parse_token_params(request)
    raw_tok = params.get("token") or ""
    if raw_tok:
        tok_hash = hash_token_sha256(raw_tok)
        row = (
            await db.execute(select(OAuthToken).where(OAuthToken.refresh_token_hash == tok_hash))
        ).scalar_one_or_none()
        if row and row.revoked_at is None:
            row.revoked_at = datetime.now(timezone.utc)
            await record_mcp_audit(
                db,
                user_id=row.user_id,
                client_id=row.client_id,
                auth_method="oauth",
                workspace_id=row.workspace_id,
                action="oauth.token.revoke",
                status_val="success",
            )
    return JSONResponse({"revoked": True}, status_code=200)
