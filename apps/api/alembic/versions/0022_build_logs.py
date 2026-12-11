"""Persist publisher build attempt logs."""

from alembic import op
import sqlalchemy as sa

revision = "0022_build_logs"
down_revision = "0021_local_build_queue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "publisher_build_logs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("build_id", sa.Uuid(), sa.ForeignKey("publisher_builds.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.UniqueConstraint("build_id", "attempt", "position", name="uq_publisher_build_log_position"),
        sa.CheckConstraint("attempt > 0 AND position BETWEEN 0 AND 4", name="ck_publisher_build_log_position"),
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM publisher_build_logs) OR EXISTS (
                SELECT 1 FROM scheduled_jobs WHERE publisher_build_id IS NOT NULL AND status = 'cancelled'
            ) THEN
                RAISE EXCEPTION 'Build logs or cancellations exist; restore a pre-upgrade backup';
            END IF;
        END $$;
    """)
    op.drop_table("publisher_build_logs")
