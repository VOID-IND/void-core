"""Server-to-server API for the separate VOID Control application."""

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.api.v1.marketplace import Marketplace, submission_response
from src.core.config import settings
from src.core.database import get_db
from src.core.security import generate_secure_token, verify_password
from src.models.app_registry import RegistryAppArtifact, RegistryAppVersion
from src.models.marketplace import ControlAdminState, MarketplaceSubmission
from src.schemas.app_registry import RegistryRequest
from src.schemas.common import ResponseEnvelope
from src.schemas.marketplace import ReviewStatus, SubmissionResponse, SubmissionReview

SESSION_MINUTES = 20


def require_service(request: Request, response: Response, x_void_control_key: Annotated[str, Header(max_length=128)] = "") -> None:
    response.headers["Cache-Control"] = "no-store"
    key = settings.CONTROL_SERVICE_KEY
    expected = key.get_secret_value() if key else ""
    password = settings.CONTROL_ADMIN_PASSWORD_HASH
    if (not settings.CENTRAL_MARKETPLACE_ENABLED or len(expected) < 43 or not _account()
            or password is None or not password.get_secret_value().startswith("$argon2id$")):
        raise HTTPException(404, "VOID Control is unavailable.")
    if request.headers.get("origin") or not hmac.compare_digest(expected.encode(), x_void_control_key.encode()):
        raise HTTPException(401, "Control service authentication is required.")


def _account() -> str:
    return settings.CONTROL_ADMIN_EMAIL.strip().lower()


def _session_hash(session: str) -> str:
    password_hash = settings.CONTROL_ADMIN_PASSWORD_HASH.get_secret_value()
    context = f"control-password-session-v1:{_account()}:{password_hash}:{session}".encode()
    return hmac.new(settings.CONTROL_SERVICE_KEY.get_secret_value().encode(), context, hashlib.sha256).hexdigest()


router = APIRouter(prefix="/control", tags=["VOID Control"], dependencies=[Depends(require_service)])
DB = Annotated[AsyncSession, Depends(get_db)]
SessionHeader = Annotated[str, Header(max_length=64)]


async def _session(db: AsyncSession, token: str, *, write: bool = False) -> ControlAdminState:
    row = await db.scalar(select(ControlAdminState).where(
        ControlAdminState.account == _account(),
    ).with_for_update(read=not write))
    if (row is None or not row.session_hash or not row.session_until
            or row.session_until <= datetime.now(timezone.utc)
            or not hmac.compare_digest(row.session_hash, _session_hash(token))):
        raise HTTPException(401, "Sign in to VOID Control.")
    return row


class ControlLogin(RegistryRequest):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    # Accept older Control forms during the two-project deployment.
    code: Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")] | None = None


@router.post("/session")
async def login(payload: ControlLogin, db: DB):
    account = _account()
    await db.execute(insert(ControlAdminState).values(
        account=account, failed_attempts=0, totp_counter=-1,
    ).on_conflict_do_nothing())
    state = await db.scalar(select(ControlAdminState).where(ControlAdminState.account == account).with_for_update())
    now = datetime.now(timezone.utc)
    if state.lock_until and state.lock_until > now:
        return JSONResponse({"detail": "Try again in 15 minutes."}, status_code=429,
                            headers={"Cache-Control": "no-store"})
    password_ok = await run_in_threadpool(
        verify_password, payload.password, settings.CONTROL_ADMIN_PASSWORD_HASH.get_secret_value(),
    )
    if payload.email.strip().lower() != account or not password_ok:
        state.failed_attempts += 1
        if state.failed_attempts >= 5:
            state.lock_until = now + timedelta(minutes=15)
            state.failed_attempts = 0
        return JSONResponse({"detail": "Invalid sign-in details."}, status_code=401,
                            headers={"Cache-Control": "no-store"})
    token = generate_secure_token()
    state.failed_attempts = 0
    state.lock_until = None
    state.session_hash = _session_hash(token)
    state.session_until = now + timedelta(minutes=SESSION_MINUTES)
    return ResponseEnvelope(data={"session": token, "max_age": SESSION_MINUTES * 60})


@router.delete("/session")
async def logout(db: DB, x_void_control_session: SessionHeader):
    row = await _session(db, x_void_control_session, write=True)
    row.session_hash = None
    row.session_until = None
    return ResponseEnvelope(data=True)


@router.get("/submissions", response_model=ResponseEnvelope[list[SubmissionResponse]])
async def queue(
    db: DB, x_void_control_session: SessionHeader, status: ReviewStatus = "pending",
    before: UUID | None = None, limit: Annotated[int, Query(ge=1, le=50)] = 25,
):
    await _session(db, x_void_control_session)
    statement = select(MarketplaceSubmission, RegistryAppVersion).join(
        RegistryAppVersion, RegistryAppVersion.id == MarketplaceSubmission.version_id,
    ).where(MarketplaceSubmission.status == status, MarketplaceSubmission.central_intake.is_(True))
    if status != "pending":
        statement = statement.where(MarketplaceSubmission.control_reviewer.is_not(None))
    if before is not None:
        statement = statement.where(MarketplaceSubmission.id < before)
    rows = (await db.execute(statement.order_by(MarketplaceSubmission.id.desc()).limit(limit))).all()
    return ResponseEnvelope(data=[submission_response(submission, release) for submission, release in rows])


@router.get("/submissions/{submission_id}/artifact", response_class=Response)
async def download_artifact(submission_id: UUID, db: DB, x_void_control_session: SessionHeader):
    await _session(db, x_void_control_session)
    payload = await db.scalar(select(RegistryAppArtifact.payload).join(
        MarketplaceSubmission, MarketplaceSubmission.version_id == RegistryAppArtifact.version_id,
    ).where(
        MarketplaceSubmission.id == submission_id,
        MarketplaceSubmission.central_intake.is_(True),
        MarketplaceSubmission.artifact_digest == RegistryAppArtifact.digest,
        RegistryAppArtifact.revoked_at.is_(None),
    ))
    if payload is None:
        raise HTTPException(404, "The verified review package is unavailable.")
    return Response(payload, media_type="application/zip", headers={
        "Cache-Control": "no-store",
        "Content-Disposition": 'attachment; filename="void-review.voidapp"',
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/submissions/{submission_id}/review", response_model=ResponseEnvelope[SubmissionResponse])
async def review(submission_id: UUID, payload: SubmissionReview, db: DB, x_void_control_session: SessionHeader,
                 marketplace: Marketplace):
    admin = await _session(db, x_void_control_session)
    submission, release = await marketplace.review_globally(admin.account, submission_id, payload)
    return ResponseEnvelope(data=submission_response(submission, release))
