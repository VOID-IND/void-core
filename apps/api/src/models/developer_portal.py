"""Publisher-owned links to separate GitHub repositories."""

from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String, UniqueConstraint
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
