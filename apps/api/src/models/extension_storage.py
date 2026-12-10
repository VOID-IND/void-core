"""Installation-owned logical collections, records and storage credentials."""

from datetime import datetime
import uuid

from pydantic import JsonValue
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.app_registry import RegistryRecord
from src.models.base import Base


class ExtensionStorageCredential(Base, RegistryRecord):
    __tablename__ = "extension_storage_credentials"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "installation_id"], ["workspace_app_installations.workspace_id", "workspace_app_installations.id"],
            name="fk_storage_credential_installation", ondelete="CASCADE",
        ),
        CheckConstraint("revision >= 1", name="ck_storage_credential_revision"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    installation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String(20)), nullable=False)
    issued_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExtensionCollection(Base, RegistryRecord):
    __tablename__ = "extension_collections"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "installation_id"], ["workspace_app_installations.workspace_id", "workspace_app_installations.id"],
            name="fk_extension_collection_installation", ondelete="CASCADE",
        ),
        UniqueConstraint("workspace_id", "installation_id", "name", name="uq_extension_collection_name"),
        UniqueConstraint("workspace_id", "installation_id", "id", name="uq_extension_collection_identity"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    installation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(40), nullable=False)


class ExtensionRecord(Base, RegistryRecord):
    __tablename__ = "extension_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "installation_id", "collection_id"],
            ["extension_collections.workspace_id", "extension_collections.installation_id", "extension_collections.id"],
            name="fk_extension_record_collection", ondelete="CASCADE",
        ),
        Index("ix_extension_record_scope", "workspace_id", "installation_id", "collection_id", "context_key", "id"),
        CheckConstraint("size_bytes BETWEEN 2 AND 16384", name="ck_extension_record_size"),
        CheckConstraint("schema_version >= 1", name="ck_extension_record_schema_version"),
        CheckConstraint("jsonb_typeof(data) = 'object'", name="ck_extension_record_object"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    installation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    collection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    context_key: Mapped[str] = mapped_column(String(45), nullable=False, server_default="")
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[dict[str, JsonValue]] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
