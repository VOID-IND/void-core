import os

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional
from urllib.parse import urlsplit


class Settings(BaseSettings):
    PROJECT_NAME: str = "void"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"
    PRIVATE_APP_REGISTRY_ENABLED: bool = False
    SANDBOXED_EXTENSION_UI_ENABLED: bool = False
    PRIVATE_MARKETPLACE_ENABLED: bool = False
    DEVELOPER_PORTAL_ENABLED: bool = False
    GITHUB_BUILDS_ENABLED: bool = False
    MARKETPLACE_GITHUB_REPOSITORIES: dict[str, str] = Field(default_factory=dict)
    MARKETPLACE_GITHUB_TOKEN: SecretStr | None = None

    @property
    def marketplace_available(self) -> bool:
        if not self.PRIVATE_MARKETPLACE_ENABLED or self.ENVIRONMENT != "development":
            return False
        origin = urlsplit(self.FRONTEND_ORIGIN)
        return origin.scheme in {"http", "https"} and origin.hostname in {"127.0.0.1", "::1", "localhost"}

    @property
    def github_builds_available(self) -> bool:
        return (
            self.GITHUB_BUILDS_ENABLED and self.DEVELOPER_PORTAL_ENABLED and self.PRIVATE_APP_REGISTRY_ENABLED
            and self.marketplace_available and not os.getenv("VERCEL")
        )

    @property
    def sandbox_ui_available(self) -> bool:
        if self.ENVIRONMENT != "development" or not self.SANDBOXED_EXTENSION_UI_ENABLED:
            return False
        origin = urlsplit(self.FRONTEND_ORIGIN)
        return origin.scheme in {"http", "https"} and origin.hostname in {"127.0.0.1", "::1", "localhost"}

    # Database
    # Default fallback to sqlite+aiosqlite for unit tests or local fallback, or Supabase PostgreSQL
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/postgres"
    DATABASE_URL_SYNC: str = "postgresql://postgres:postgres@localhost:5432/postgres"

    # JWT Authentication
    JWT_SECRET_KEY: str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # Origins
    FRONTEND_ORIGIN: str = "http://localhost:3000"

    @field_validator("FRONTEND_ORIGIN", mode="before")
    @classmethod
    def _strip_trailing_slash(cls, v: str) -> str:
        return str(v).strip().rstrip("/")

    # Supabase credentials (optional for backend queries, used for storage signed URLs)
    SUPABASE_URL: Optional[str] = None
    SUPABASE_ANON_KEY: Optional[str] = None
    SUPABASE_SERVICE_ROLE_KEY: Optional[str] = None

    # AI
    GEMINI_API_KEY: Optional[str] = None
    VOID_AGENT_PASSWORD: Optional[str] = None

    # Google OAuth2
    GOOGLE_CLIENT_ID: Optional[str] = None
    GOOGLE_CLIENT_SECRET: Optional[str] = None
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/google/callback"

    # Email Delivery (Resend or SMTP)
    RESEND_API_KEY: Optional[str] = None
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_FROM_EMAIL: str = "noreply@void.app"

    # Web Push (VAPID) — optional; auto-generated in DB if omitted
    VAPID_PUBLIC_KEY: Optional[str] = None
    VAPID_PRIVATE_KEY: Optional[str] = None
    VAPID_SUBJECT: str = "mailto:notifications@void.app"

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
