import uuid
from datetime import datetime, timezone
from typing import Annotated
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db
from src.core.security import decode_token, hash_token_sha256
from src.models.user import User
from src.models.api_token import UserApiToken
from src.services.auth_service import AuthService
from src.services.workspace_service import WorkspaceService
from src.services.authorization_service import AuthorizationService

security_scheme = HTTPBearer(auto_error=False)



async def _resolve_pat_user(raw_token: str, db: AsyncSession) -> User | None:
    if not raw_token.startswith("void_pat_"):
        return None
    token_hash = hash_token_sha256(raw_token)
    pat = (
        await db.execute(select(UserApiToken).where(UserApiToken.token_hash == token_hash))
    ).scalar_one_or_none()
    if not pat:
        return None
    user = await db.get(User, pat.user_id)
    if not user or not user.is_active:
        return None
    pat.last_used_at = datetime.now(timezone.utc)
    return user


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)]
) -> User:
    """Extracts and verifies JWT or Personal Access Token (PAT) and returns User."""
    raw_token = credentials.credentials if credentials else request.headers.get("x-api-key")
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if raw_token.startswith("void_pat_"):
        pat_user = await _resolve_pat_user(raw_token, db)
        if not pat_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or revoked MCP personal access token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return pat_user

    return await _resolve_jwt_user(raw_token, db)


async def get_current_access_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Require a human session bearer access token."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await _resolve_jwt_user(credentials.credentials, db, expected_type="access")


async def _resolve_jwt_user(raw_token: str, db: AsyncSession, *, expected_type: str | None = None) -> User:
    try:
        payload = decode_token(raw_token)
        if expected_type is not None and payload.get("type") != expected_type:
            raise ValueError("Unexpected JWT type")
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id_str = payload.get("sub")
    if not user_id_str:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token subject missing",
        )

    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user ID format in token",
        )

    user = await db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or deactivated",
        )

    return user


async def get_optional_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User | None:
    """Returns authenticated User if valid Bearer JWT or PAT is present, otherwise None."""
    raw_token = credentials.credentials if credentials else request.headers.get("x-api-key")
    if not raw_token:
        return None
    if raw_token.startswith("void_pat_"):
        return await _resolve_pat_user(raw_token, db)
    try:
        payload = decode_token(raw_token)
        user_id_str = payload.get("sub")
        if not user_id_str:
            return None
        user_id = uuid.UUID(user_id_str)
    except Exception:
        return None
    user = await db.get(User, user_id)
    if not user or not user.is_active:
        return None
    return user


def get_auth_service(db: Annotated[AsyncSession, Depends(get_db)]) -> AuthService:
    return AuthService(db)


def get_workspace_service(db: Annotated[AsyncSession, Depends(get_db)]) -> WorkspaceService:
    return WorkspaceService(db)


def get_authorization_service(db: Annotated[AsyncSession, Depends(get_db)]) -> AuthorizationService:
    return AuthorizationService(db)


def require_private_app_registry() -> None:
    if not settings.PRIVATE_APP_REGISTRY_ENABLED:
        raise HTTPException(status_code=404, detail="Not Found")


async def read_bounded_body(request: Request, media_type: str, maximum: int) -> bytes:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != media_type:
        raise HTTPException(status_code=415, detail=f"Expected {media_type}.")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > maximum:
            raise HTTPException(status_code=413, detail="Request body exceeds the size limit.")
        raw.extend(chunk)
    return bytes(raw)
