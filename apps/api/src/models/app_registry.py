"""Private registry persistence. Installations bind an offer and an exact release."""

from datetime import datetime, timezone
from secrets import randbits
from time import time_ns
import uuid

from pydantic import JsonValue
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base


def uuid7() -> uuid.UUID:
    """Generate an RFC 9562 UUIDv7 for the supported Python 3.12 runtime."""
    timestamp_ms = time_ns() // 1_000_000
    random_bits = randbits(74)
    rand_a = random_bits >> 62
    rand_b = random_bits & ((1 << 62) - 1)
    return uuid.UUID(int=(timestamp_ms << 80) | (7 << 76) | (rand_a << 64) | (2 << 62) | rand_b)


class RegistryRecord:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class AppPublisher(Base, RegistryRecord):
    __tablename__ = "app_publishers"

    slug: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    namespace: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )


class RegistryApp(Base, RegistryRecord):
    __tablename__ = "registry_apps"

    app_key: Mapped[str] = mapped_column(String(81), nullable=False, unique=True)
    publisher_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_publishers.id", ondelete="CASCADE"), nullable=False, index=True
    )


class RegistryAppVersion(Base, RegistryRecord):
    __tablename__ = "registry_app_versions"
    __table_args__ = (
        UniqueConstraint("app_id", "version", name="uq_registry_app_release"),
        UniqueConstraint("app_id", "id", name="uq_registry_app_release_identity"),
        CheckConstraint("manifest_digest ~ '^[0-9a-f]{64}$'", name="ck_registry_manifest_digest"),
    )

    app_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("registry_apps.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(29), nullable=False)
    manifest_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest: Mapped[dict[str, JsonValue]] = mapped_column(JSONB, nullable=False)


class WorkspaceAppOffer(Base, RegistryRecord):
    __tablename__ = "workspace_app_offers"
    __table_args__ = (
        UniqueConstraint("workspace_id", "version_id", name="uq_workspace_app_offer_release"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("registry_app_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    offered_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class WorkspaceAppInstallation(Base, RegistryRecord):
    __tablename__ = "workspace_app_installations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "version_id"],
            ["workspace_app_offers.workspace_id", "workspace_app_offers.version_id"],
            ondelete="CASCADE",
            name="fk_installation_workspace_offer",
        ),
        ForeignKeyConstraint(
            ["app_id", "version_id"],
            ["registry_app_versions.app_id", "registry_app_versions.id"],
            ondelete="CASCADE",
            name="fk_installation_app_release",
        ),
        UniqueConstraint("workspace_id", "app_id", name="uq_workspace_installed_app"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    app_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    approved_scopes: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False)
    consented_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
