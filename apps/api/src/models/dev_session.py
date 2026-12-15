"""Creator-only live previews of unreviewed code apps, driven by `void dev --live`.

Dev sessions are deliberately separate from the registry: they never appear in Market, My Apps, Lattice,
Intelligence, tools or another member's view, and their records live in their own table.
"""
from datetime import datetime
import uuid

from pydantic import JsonValue
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.app_registry import RegistryRecord
from src.models.base import Base


class AppDevSession(Base, RegistryRecord):
    __tablename__ = "app_dev_sessions"
    __table_args__ = (
        UniqueConstraint("user_id", "workspace_id", "app_key", name="uq_app_dev_session_app"),
        CheckConstraint("revision >= 0", name="ck_app_dev_session_revision"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    app_key: Mapped[str] = mapped_column(String(81), nullable=False)
    manifest: Mapped[dict] = mapped_column(JSONB, nullable=False)
    approved_scopes: Mapped[list[str]] = mapped_column(ARRAY(String(20)), nullable=False, server_default="{}")
    artifact: Mapped[bytes | None] = mapped_column(LargeBinary)
    artifact_digest: Mapped[str | None] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    upload_window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    uploads_in_window: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class AppDevRecord(Base, RegistryRecord):
    __tablename__ = "app_dev_records"
    __table_args__ = (
        Index("ix_app_dev_record_scope", "session_id", "collection", "context_key", "id"),
        CheckConstraint("size_bytes BETWEEN 2 AND 16384", name="ck_app_dev_record_size"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_dev_sessions.id", ondelete="CASCADE"), nullable=False,
    )
    collection: Mapped[str] = mapped_column(String(40), nullable=False)
    context_key: Mapped[str] = mapped_column(String(45), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[JsonValue] = mapped_column(JSONB, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
