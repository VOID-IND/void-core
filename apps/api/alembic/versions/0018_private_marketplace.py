"""Store source-verified workspace marketplace submissions and review decisions."""

import sqlalchemy as sa
from alembic import op

revision = "0018_private_marketplace"
down_revision = "0017_app_availability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marketplace_submissions",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("workspace_id", sa.UUID, sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.UUID, nullable=False),
        sa.Column("artifact_digest", sa.String(64), nullable=False),
        sa.Column("repository_id", sa.BigInteger, nullable=False),
        sa.Column("repository", sa.String(140), nullable=False),
        sa.Column("commit_sha", sa.String(40), nullable=False),
        sa.Column("submitted_by", sa.UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(8), nullable=False, server_default="pending"),
        sa.Column("reviewed_by", sa.UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_note", sa.String(1000)),
        sa.ForeignKeyConstraint(
            ["version_id", "artifact_digest"], ["registry_app_artifacts.version_id", "registry_app_artifacts.digest"],
            name="fk_marketplace_verified_artifact", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("workspace_id", "version_id", name="uq_marketplace_workspace_version"),
        sa.CheckConstraint(
            "(status = 'pending' AND reviewed_at IS NULL AND reviewed_by IS NULL AND review_note IS NULL) OR "
            "(status IN ('approved', 'rejected') AND reviewed_at IS NOT NULL)",
            name="ck_marketplace_review_state",
        ),
    )
    op.create_index("ix_marketplace_workspace_status_id", "marketplace_submissions", ["workspace_id", "status", "id"])


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM marketplace_submissions) THEN
                RAISE EXCEPTION 'Marketplace review history exists; restore a pre-upgrade backup';
            END IF;
        END $$
    """)
    op.drop_table("marketplace_submissions")
