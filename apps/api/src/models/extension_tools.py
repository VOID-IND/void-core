"""Workspace extension tool invocation audit and usage accounting."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from src.models.app_registry import RegistryRecord
from src.models.base import Base


class ExtensionToolInvocation(Base, RegistryRecord):
    __tablename__ = "extension_tool_invocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "installation_id"],
            ["workspace_app_installations.workspace_id", "workspace_app_installations.id"],
            ondelete="CASCADE", name="fk_tool_invocation_installation",
        ),
        CheckConstraint("outcome IN ('succeeded', 'denied', 'limited')", name="ck_tool_invocation_outcome"),
        Index("ix_tool_invocations_workspace_id", "workspace_id", "id"),
        Index(
            "ix_tool_invocations_usage", "workspace_id", "installation_id", "window_start",
            postgresql_where=text("outcome = 'succeeded'"),
        ),
        Index(
            "uq_tool_invocation_rejection", "workspace_id", "installation_id", "actor_id", "window_start", "outcome",
            unique=True, postgresql_where=text("outcome <> 'succeeded'"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(nullable=False)
    installation_id: Mapped[UUID] = mapped_column(nullable=False)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    version_id: Mapped[UUID] = mapped_column(ForeignKey("registry_app_versions.id", ondelete="CASCADE"), nullable=False)
    installation_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    artifact_digest: Mapped[str | None] = mapped_column(String(64))
    tool_id: Mapped[str] = mapped_column(String(40), nullable=False)
    outcome: Mapped[str] = mapped_column(String(10), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(24))
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
