"""Private registry persistence. Installations bind an offer and an exact release."""

from datetime import datetime, timezone
from secrets import randbits
from time import time_ns
import uuid

from pydantic import JsonValue
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, LargeBinary, String, UniqueConstraint, text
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


class RegistryAppArtifact(Base, RegistryRecord):
    __tablename__ = "registry_app_artifacts"
    __table_args__ = (
        UniqueConstraint("version_id", name="uq_registry_artifact_release"),
        UniqueConstraint("version_id", "digest", name="uq_registry_artifact_binding"),
        CheckConstraint("digest = encode(sha256(payload), 'hex')", name="ck_registry_artifact_digest"),
        CheckConstraint("storage_digest ~ '^[0-9a-f]{64}$'", name="ck_registry_artifact_storage_digest"),
        # Code-app packages may reach app_artifact.MAX_APP_ARTIFACT_BYTES (4 MiB); declarative ones are limited in code.
        CheckConstraint("octet_length(payload) BETWEEN 1 AND 4194304", name="ck_registry_artifact_size"),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("registry_app_versions.id", ondelete="CASCADE"), nullable=False
    )
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, deferred=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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
        ForeignKeyConstraint(
            ["version_id", "artifact_digest"],
            ["registry_app_artifacts.version_id", "registry_app_artifacts.digest"],
            ondelete="CASCADE",
            name="fk_installation_verified_artifact",
        ),
        UniqueConstraint("workspace_id", "id", name="uq_workspace_installation_identity"),
        CheckConstraint(
            "(status = 'pending_verification' AND artifact_digest IS NULL) OR "
            "(status IN ('active', 'disabled') AND artifact_digest IS NOT NULL) OR status = 'revoked'",
            name="ck_registry_installation_status",
        ),
        CheckConstraint("revision >= 0", name="ck_registry_installation_revision"),
        Index("uq_workspace_current_app", "workspace_id", "app_id", unique=True,
              postgresql_where=text("status <> 'revoked'")),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    app_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    artifact_digest: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_verification")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    approved_scopes: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False)
    consented_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class WorkspaceInstallationEvent(Base, RegistryRecord):
    __tablename__ = "workspace_installation_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "installation_id"],
            ["workspace_app_installations.workspace_id", "workspace_app_installations.id"],
            ondelete="CASCADE",
            name="fk_installation_event_workspace",
        ),
        ForeignKeyConstraint(
            ["version_id", "artifact_digest"],
            ["registry_app_artifacts.version_id", "registry_app_artifacts.digest"],
            ondelete="CASCADE",
            name="fk_installation_event_artifact",
        ),
        UniqueConstraint("installation_id", "revision", name="uq_installation_event_revision"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    installation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("registry_app_versions.id", ondelete="CASCADE"), nullable=False
    )
    artifact_digest: Mapped[str | None] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    approved_scopes: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    fresh_consent: Mapped[bool] = mapped_column(nullable=False)
