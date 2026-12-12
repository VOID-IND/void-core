"""Workspace-scoped review and source evidence for a verified registry release."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from src.models.app_registry import RegistryRecord
from src.models.base import Base


class MarketplaceSubmission(Base, RegistryRecord):
    __tablename__ = "marketplace_submissions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["version_id", "artifact_digest"], ["registry_app_artifacts.version_id", "registry_app_artifacts.digest"],
            name="fk_marketplace_verified_artifact", ondelete="CASCADE",
        ),
        Index("uq_marketplace_legacy_workspace_version", "workspace_id", "version_id", unique=True,
              postgresql_where=text("NOT central_intake")),
        Index("uq_marketplace_control_intake", "version_id", unique=True,
              postgresql_where=text("central_intake")),
        Index("ix_marketplace_workspace_status_id", "workspace_id", "status", "id"),
        Index("uq_marketplace_global_release", "version_id", unique=True,
              postgresql_where=text("status = 'approved' AND control_reviewer IS NOT NULL")),
        CheckConstraint(
            "(build_tree_sha IS NULL AND build_runner IS NULL) OR "
            "(build_tree_sha IS NOT NULL AND build_tree_sha ~ '^[a-f0-9]{40}$' AND build_runner IS NOT NULL)",
            name="ck_marketplace_build_provenance",
        ),
        CheckConstraint(
            "(status = 'pending' AND reviewed_at IS NULL AND reviewed_by IS NULL AND review_note IS NULL) OR "
            "(status IN ('approved', 'rejected') AND reviewed_at IS NOT NULL)",
            name="ck_marketplace_review_state",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    version_id: Mapped[UUID] = mapped_column(nullable=False)
    artifact_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    repository_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    repository: Mapped[str] = mapped_column(String(140), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    build_tree_sha: Mapped[str | None] = mapped_column(String(40))
    build_runner: Mapped[str | None] = mapped_column(String(40))
    submitted_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(8), nullable=False, server_default="pending")
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(String(1000))
    control_reviewer: Mapped[str | None] = mapped_column(String(254))
    central_intake: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)


class ControlAdminState(Base):
    __tablename__ = "control_admin_state"

    account: Mapped[str] = mapped_column(String(254), primary_key=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    lock_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    totp_counter: Mapped[int] = mapped_column(BigInteger, nullable=False)
    session_hash: Mapped[str | None] = mapped_column(String(64))
    session_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
