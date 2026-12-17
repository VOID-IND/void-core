import os

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional
from urllib.parse import urlsplit

LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


class Settings(BaseSettings):
    PROJECT_NAME: str = "void"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"
    LATTICE_DISTRIBUTED_ENABLED: bool = False
    PRIVATE_APP_REGISTRY_ENABLED: bool = False
    SANDBOXED_EXTENSION_UI_ENABLED: bool = False
    # Code apps built with @void-platform/sdk (`runtime.type: "sandbox"`).
    APP_RUNTIME_ENABLED: bool = False
    ISOLATED_TOOLS_ENABLED: bool = False
    # Unreviewed, creator-only live previews driven by `void dev --live`.
    DEV_SESSIONS_ENABLED: bool = False
    PRIVATE_MARKETPLACE_ENABLED: bool = False
    DEVELOPER_PORTAL_ENABLED: bool = False
    GITHUB_BUILDS_ENABLED: bool = False
    HOSTED_EXTENSION_PLATFORM_ENABLED: bool = False
    HOSTED_EXTENSION_FRONTEND_ORIGIN: str = ""
    HOSTED_BUILD_WORKER_ENABLED: bool = False
    MARKETPLACE_GITHUB_REPOSITORIES: dict[str, str] = Field(default_factory=dict)
    MARKETPLACE_GITHUB_TOKEN: SecretStr | None = None
    MARKETPLACE_GITHUB_APP_ID: int = 0
    MARKETPLACE_GITHUB_APP_PRIVATE_KEY: SecretStr | None = None
    CENTRAL_MARKETPLACE_ENABLED: bool = False
    CONTROL_SERVICE_KEY: SecretStr | None = None
    CONTROL_ADMIN_EMAIL: str = ""
    CONTROL_ADMIN_PASSWORD_HASH: SecretStr | None = None

    @property
    def local_extension_platform(self) -> bool:
        origin = urlsplit(self.FRONTEND_ORIGIN)
        return (self.ENVIRONMENT == "development" and not os.getenv("VERCEL") and origin.scheme in {"http", "https"}
                and origin.hostname in LOOPBACK_HOSTS)

    @property
    def hosted_extension_platform(self) -> bool:
        origin = urlsplit(self.HOSTED_EXTENSION_FRONTEND_ORIGIN)
        deploy_environment = os.getenv("VERCEL_ENV", "production" if os.getenv("VERCEL") else self.ENVIRONMENT)
        return (
            self.HOSTED_EXTENSION_PLATFORM_ENABLED
            and deploy_environment == "production"
            and origin.scheme == "https"
            and bool(origin.hostname) and origin.hostname not in LOOPBACK_HOSTS
            and not (origin.username or origin.password or origin.path or origin.query or origin.fragment)
        )

    @property
    def marketplace_available(self) -> bool:
        return self.PRIVATE_MARKETPLACE_ENABLED and (self.local_extension_platform or self.hosted_extension_platform)

    @property
    def github_builds_available(self) -> bool:
        return (
            self.GITHUB_BUILDS_ENABLED and self.DEVELOPER_PORTAL_ENABLED and self.PRIVATE_APP_REGISTRY_ENABLED
            and self.marketplace_available and (
                self.local_extension_platform
                or (self.hosted_extension_platform and self.HOSTED_BUILD_WORKER_ENABLED)
            )
        )

    @property
    def app_runtime_available(self) -> bool:
        return (
            self.APP_RUNTIME_ENABLED and self.PRIVATE_APP_REGISTRY_ENABLED
            and (self.local_extension_platform or self.hosted_extension_platform)
        )
    @property
    def dev_sessions_available(self) -> bool:
        return self.DEV_SESSIONS_ENABLED and self.app_runtime_available
    @property
    def sandbox_ui_available(self) -> bool:
        return self.SANDBOXED_EXTENSION_UI_ENABLED and (self.local_extension_platform or self.hosted_extension_platform)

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
