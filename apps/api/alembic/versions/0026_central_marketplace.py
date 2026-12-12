"""Add developer opt-in, central review and isolated Control authentication state."""

from alembic import op
import sqlalchemy as sa

revision = "0026_central_marketplace"
down_revision = "0025_app_reinstallation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("developer_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("marketplace_submissions", sa.Column("control_reviewer", sa.String(254)))
    op.create_index("uq_marketplace_global_release", "marketplace_submissions", ["version_id"], unique=True,
                    postgresql_where=sa.text("status = 'approved' AND control_reviewer IS NOT NULL"))
    op.create_table(
        "control_admin_state",
        sa.Column("account", sa.String(254), primary_key=True),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
        sa.Column("lock_until", sa.DateTime(timezone=True)),
        sa.Column("totp_counter", sa.BigInteger(), nullable=False),
        sa.Column("session_hash", sa.String(64)),
        sa.Column("session_until", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("control_admin_state")
    op.drop_index("uq_marketplace_global_release", table_name="marketplace_submissions")
    op.drop_column("marketplace_submissions", "control_reviewer")
    op.drop_column("users", "developer_enabled")
