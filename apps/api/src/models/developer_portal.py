"""Publisher-owned links to separate GitHub repositories."""

from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.models.app_registry import RegistryRecord
from src.models.base import Base


class PublisherRepository(Base, RegistryRecord):
    __tablename__ = "publisher_repositories"
    __table_args__ = (
        UniqueConstraint("app_key", name="uq_publisher_repo_app_key"),
        UniqueConstraint("repository_id", name="uq_publisher_repo_identity"),
        CheckConstraint("repository_id > 0", name="ck_publisher_repo_positive_id"),
    )

    publisher_id: Mapped[UUID] = mapped_column(
        ForeignKey("app_publishers.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    app_key: Mapped[str] = mapped_column(String(81), nullable=False)
    repository: Mapped[str] = mapped_column(String(140), nullable=False)
    repository_id: Mapped[int] = mapped_column(BigInteger, nullable=False)


class PublisherBuild(Base, RegistryRecord):
    __tablename__ = "publisher_builds"
    __table_args__ = (
        UniqueConstraint("link_id", "workspace_id", "commit_sha", name="uq_publisher_build_source"),
        CheckConstraint("commit_sha ~ '^[a-f0-9]{40}$'", name="ck_publisher_build_commit"),
        Index("ix_publisher_builds_workspace_id_id", "workspace_id", "id"),
    )

    link_id: Mapped[UUID] = mapped_column(ForeignKey("publisher_repositories.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    requested_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    commit_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    submission_id: Mapped[UUID | None] = mapped_column(ForeignKey("marketplace_submissions.id", ondelete="SET NULL"))


class PublisherBuildLog(Base, RegistryRecord):
    __tablename__ = "publisher_build_logs"
    __table_args__ = (
        UniqueConstraint("build_id", "attempt", "position", name="uq_publisher_build_log_position"),
        CheckConstraint("attempt > 0 AND position BETWEEN 0 AND 4", name="ck_publisher_build_log_position"),
    )

    build_id: Mapped[UUID] = mapped_column(ForeignKey("publisher_builds.id", ondelete="CASCADE"), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
