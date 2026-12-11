"""Pin independent GitHub repository identities to developer portal publishers."""

import sqlalchemy as sa
from alembic import op

revision = "0019_developer_portal"
down_revision = "0018_private_marketplace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "publisher_repositories",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("publisher_id", sa.UUID, sa.ForeignKey("app_publishers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("app_key", sa.String(81), nullable=False),
        sa.Column("repository", sa.String(140), nullable=False),
        sa.Column("repository_id", sa.BigInteger, nullable=False),
        sa.UniqueConstraint("app_key", name="uq_publisher_repo_app_key"),
        sa.UniqueConstraint("repository_id", name="uq_publisher_repo_identity"),
        sa.CheckConstraint("repository_id > 0", name="ck_publisher_repo_positive_id"),
    )
    op.create_index("ix_publisher_repositories_publisher_id", "publisher_repositories", ["publisher_id"])


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM publisher_repositories) THEN
                RAISE EXCEPTION 'Publisher repository links exist; restore a pre-upgrade backup';
            END IF;
        END $$
    """)
    op.drop_table("publisher_repositories")
