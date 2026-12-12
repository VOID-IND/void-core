import uuid
from datetime import timedelta
from typing import Annotated, List, Optional
from urllib.parse import urlencode
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from src.core.database import get_db
from src.core.security import generate_secure_token, hash_token_sha256
from src.api.deps import get_auth_service, get_current_access_user, get_current_user
from src.models.user import User, AuthIdentity
from src.models.user_preference import UserPreference
from src.models.api_token import UserApiToken
from src.schemas.user import DeveloperPreference, UserResponse, UserProfileUpdate
from src.services.auth_service import AuthService
from src.schemas.common import ResponseEnvelope
from src.schemas.auth import (
    RegisterRequest,
    RegisterResponse,
    VerifyEmailRequest,
    ResendVerificationRequest,
    LoginRequest,
    TokenResponse,
    RefreshTokenRequest,
    PrivateMemberActivateRequest,
)
from src.core.security import decode_token, create_access_token
from src.core.config import settings

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=ResponseEnvelope[RegisterResponse], status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
):
    """Register a standard user and send an email verification link."""
    user = await auth_service.register_standard_user(
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
    )
    return ResponseEnvelope(
        data=RegisterResponse(
            user_id=user.id,
            email=payload.email,
            message="Verification email sent. Please verify your email before creating a workspace.",
            requires_verification=True,
        )
    )


@router.post("/verify-email", response_model=ResponseEnvelope[TokenResponse])
async def verify_email(
    payload: VerifyEmailRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
):
    """Verify email address via Supabase access token or internal token and return session tokens."""
    tokens = await auth_service.verify_email(
        raw_token=payload.token,
        supabase_access_token=payload.supabase_access_token,
    )
    return ResponseEnvelope(data=tokens)


@router.post("/resend-verification", response_model=ResponseEnvelope[dict])
async def resend_verification(
    payload: ResendVerificationRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
):
    """Resend verification email for unverified accounts."""
    await auth_service.resend_verification_email(payload.email)
    return ResponseEnvelope(data={"message": "If your account exists and is unverified, a verification link has been sent."})


@router.post("/login", response_model=ResponseEnvelope[TokenResponse])
async def login(
    payload: LoginRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
):
    """Authenticate email and password to receive signed JWT access and refresh tokens."""
    tokens = await auth_service.authenticate_user(
        email=payload.email,
        password=payload.password,
    )
    return ResponseEnvelope(data=tokens)


@router.get("/google/login")
async def google_login():
    """Redirect user to Google OAuth2 consent screen."""
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Google OAuth is not configured on the server (missing GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET).",
        )

    state_token = create_access_token(
        subject="google_oauth_state",
        expires_delta=timedelta(minutes=10),
    )
    params = urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "offline",
        "prompt": "select_account",
        "state": state_token,
    })
    return RedirectResponse(url=f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@router.get("/google/callback")
async def google_callback(
    code: str = Query(...),
    state: str = Query(...),
    auth_service: AuthService = Depends(get_auth_service),
):
    """Exchange Google OAuth code, sign in or register user, and redirect to frontend."""
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Google OAuth not configured")

    try:
        decoded_state = decode_token(state)
        if decoded_state.get("sub") != "google_oauth_state":
            raise ValueError("Invalid OAuth state")
    except Exception:
        return RedirectResponse(url=f"{settings.FRONTEND_ORIGIN}/login?error=invalid_oauth_state")

    async with httpx.AsyncClient(timeout=15.0) as client:
        token_resp = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        if token_resp.status_code != 200:
            return RedirectResponse(url=f"{settings.FRONTEND_ORIGIN}/login?error=google_token_exchange_failed")

        google_tokens = token_resp.json()
        userinfo_resp = await client.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {google_tokens['access_token']}"},
        )
        if userinfo_resp.status_code != 200:
            return RedirectResponse(url=f"{settings.FRONTEND_ORIGIN}/login?error=google_userinfo_failed")

        profile = userinfo_resp.json()

    tokens = await auth_service.authenticate_google_oauth(
        email=profile["email"],
        google_sub=profile["sub"],
        display_name=profile.get("name", profile["email"].split("@")[0]),
        avatar_url=profile.get("picture"),
    )

    callback_params = urlencode({
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "has_workspace": "true" if tokens.has_workspace else "false",
    })
    return RedirectResponse(url=f"{settings.FRONTEND_ORIGIN}/oauth/callback?{callback_params}")


@router.post("/refresh", response_model=ResponseEnvelope[TokenResponse])
async def refresh_token(payload: RefreshTokenRequest):
    """Issue a new access token using an unexpired refresh token."""
    decoded = decode_token(payload.refresh_token)
    if decoded.get("type") != "refresh":
        return ResponseEnvelope(success=False, error={"code": "INVALID_TOKEN", "message": "Expected refresh token"})

    user_id = decoded.get("sub")
    new_access_token = create_access_token(subject=str(user_id))
    return ResponseEnvelope(
        data=TokenResponse(
            access_token=new_access_token,
            refresh_token=payload.refresh_token,
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )
    )


@router.post("/private/activate", response_model=ResponseEnvelope[TokenResponse])
async def activate_private_member(
    user_id: str,
    payload: PrivateMemberActivateRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
):
    """Activate an owner-provisioned Workspace-Scoped Private Member identity."""
    tokens = await auth_service.activate_private_member(
        user_id=uuid.UUID(user_id),
        invitation_secret=payload.invitation_secret,
        new_password=payload.password,
        display_name=payload.display_name,
    )
    return ResponseEnvelope(data=tokens)


async def _build_user_response(user: User, db: AsyncSession) -> UserResponse:
    resp = UserResponse.model_validate(user)
    if user.is_private_member:
        resp.auth_provider = "private_member"
    else:
        providers = list(
            (await db.execute(select(AuthIdentity.provider).where(AuthIdentity.user_id == user.id))).scalars().all()
        )
        if "google" in providers:
            resp.auth_provider = "google"
        elif providers:
            resp.auth_provider = providers[0]
        else:
            resp.auth_provider = "email_password"
    return resp


@router.get("/me", response_model=ResponseEnvelope[UserResponse])
async def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Return current authenticated user profile and account metadata."""
    return ResponseEnvelope(data=await _build_user_response(current_user, db))


@router.patch("/me", response_model=ResponseEnvelope[UserResponse])
async def update_me(
    payload: UserProfileUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Update current user's personal and career profile details."""
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field == "skills_tags" and value is not None:
            # Normalize unique trimmed tags
            cleaned = []
            seen = set()
            for tag in value:
                t = tag.strip()
                if t and t.lower() not in seen:
                    seen.add(t.lower())
                    cleaned.append(t)
            setattr(current_user, field, cleaned)
        else:
            setattr(current_user, field, value)

    await db.flush()
    return ResponseEnvelope(data=await _build_user_response(current_user, db))


@router.put("/me/developer", response_model=ResponseEnvelope[UserResponse])
async def set_developer_preference(
    payload: DeveloperPreference,
    current_user: Annotated[User, Depends(get_current_access_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if current_user.is_private_member or not current_user.is_email_verified:
        raise HTTPException(403, "A verified standard VOID account is required.")
    current_user.developer_enabled = payload.enabled
    await db.flush()
    return ResponseEnvelope(data=await _build_user_response(current_user, db))


class LlmLinkItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=60)
    url: str = Field(min_length=4, max_length=500)


class LlmLinksPayload(BaseModel):
    links: List[LlmLinkItem] = Field(default_factory=list, max_length=5)
    last_used_id: Optional[str] = Field(default=None, max_length=64)




@router.get("/me/llm-links", response_model=ResponseEnvelope[LlmLinksPayload])
async def get_my_llm_links(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Return the authenticated user's private saved LLM links (max 5)."""
    pref = await db.get(UserPreference, current_user.id)
    if not pref:
        return ResponseEnvelope(data=LlmLinksPayload(links=[], last_used_id=None))
    return ResponseEnvelope(
        data=LlmLinksPayload(
            links=[LlmLinkItem(**item) for item in (pref.llm_links or [])[:5]],
            last_used_id=pref.last_llm_link_id,
        )
    )


@router.put("/me/llm-links", response_model=ResponseEnvelope[LlmLinksPayload])
async def update_my_llm_links(
    payload: LlmLinksPayload,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Save the authenticated user's private LLM links (max 5) and last-used link ID."""
    cleaned: List[dict] = []
    for item in payload.links[:5]:
        url = item.url.strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Each LLM link URL must start with http:// or https://",
            )
        cleaned.append({"id": item.id.strip(), "label": item.label.strip(), "url": url})

    pref = await db.get(UserPreference, current_user.id)
    if not pref:
        pref = UserPreference(
            user_id=current_user.id,
            llm_links=cleaned,
            last_llm_link_id=payload.last_used_id,
        )
        db.add(pref)
    else:
        pref.llm_links = cleaned
        pref.last_llm_link_id = payload.last_used_id
    await db.flush()
    return ResponseEnvelope(
        data=LlmLinksPayload(
            links=[LlmLinkItem(**item) for item in cleaned],
            last_used_id=pref.last_llm_link_id,
        )
    )


class ApiTokenCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class ApiTokenItem(BaseModel):
    id: uuid.UUID
    name: str
    token_prefix: str
    last_used_at: Optional[str] = None
    created_at: str


class ApiTokenCreateResponse(ApiTokenItem):
    token: str


@router.get("/me/tokens", response_model=ResponseEnvelope[List[ApiTokenItem]])
async def list_my_api_tokens(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """List the authenticated user's personal MCP/API tokens."""
    rows = (
        await db.execute(
            select(UserApiToken)
            .where(UserApiToken.user_id == current_user.id)
            .order_by(UserApiToken.created_at.desc())
        )
    ).scalars().all()
    return ResponseEnvelope(
        data=[
            ApiTokenItem(
                id=t.id,
                name=t.name,
                token_prefix=t.token_prefix,
                last_used_at=t.last_used_at.isoformat() if t.last_used_at else None,
                created_at=t.created_at.isoformat(),
            )
            for t in rows
        ]
    )


@router.post("/me/tokens", response_model=ResponseEnvelope[ApiTokenCreateResponse], status_code=status.HTTP_201_CREATED)
async def create_my_api_token(
    payload: ApiTokenCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Generate a new per-user Personal Access Token for connecting ChatGPT/Claude MCP."""
    raw_token = f"void_pat_{generate_secure_token(24)}"
    token_row = UserApiToken(
        user_id=current_user.id,
        name=payload.name.strip(),
        token_prefix=raw_token[:16],
        token_hash=hash_token_sha256(raw_token),
    )
    db.add(token_row)
    await db.flush()
    return ResponseEnvelope(
        data=ApiTokenCreateResponse(
            id=token_row.id,
            name=token_row.name,
            token_prefix=token_row.token_prefix,
            last_used_at=None,
            created_at=token_row.created_at.isoformat(),
            token=raw_token,
        )
    )


@router.delete("/me/tokens/{token_id}", response_model=ResponseEnvelope[dict])
async def revoke_my_api_token(
    token_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Revoke one of the authenticated user's MCP/API tokens."""
    row = await db.get(UserApiToken, token_id)
    if not row or row.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found")
    await db.delete(row)
    await db.flush()
    return ResponseEnvelope(data={"revoked": True, "id": str(token_id)})
