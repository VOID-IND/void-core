"""Queue local publisher builds in the shared PostgreSQL job table."""

from alembic import op
import sqlalchemy as sa

revision = "0021_local_build_queue"
down_revision = "0020_github_build_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "publisher_builds",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("link_id", sa.Uuid(), sa.ForeignKey("publisher_repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("commit_sha", sa.String(40), nullable=False),
        sa.Column("submission_id", sa.Uuid(), sa.ForeignKey("marketplace_submissions.id", ondelete="SET NULL")),
        sa.UniqueConstraint("link_id", "workspace_id", "commit_sha", name="uq_publisher_build_source"),
        sa.CheckConstraint("commit_sha ~ '^[a-f0-9]{40}$'", name="ck_publisher_build_commit"),
    )
    op.create_index("ix_publisher_builds_workspace_id_id", "publisher_builds", ["workspace_id", "id"])
    op.add_column("scheduled_jobs", sa.Column("publisher_build_id", sa.Uuid()))
    op.create_unique_constraint("uq_scheduled_jobs_publisher_build", "scheduled_jobs", ["publisher_build_id"])
    op.create_foreign_key(
        "fk_scheduled_jobs_publisher_build", "scheduled_jobs", "publisher_builds",
        ["publisher_build_id"], ["id"], ondelete="CASCADE",
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM publisher_builds) THEN
                RAISE EXCEPTION 'Publisher builds exist; restore a pre-upgrade backup';
            END IF;
        END $$;
    """)
    op.drop_constraint("fk_scheduled_jobs_publisher_build", "scheduled_jobs", type_="foreignkey")
    op.drop_constraint("uq_scheduled_jobs_publisher_build", "scheduled_jobs", type_="unique")
    op.drop_column("scheduled_jobs", "publisher_build_id")
    op.drop_table("publisher_builds")
