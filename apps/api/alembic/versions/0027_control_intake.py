"""Retain legacy decisions and give an immutable release its own Control review."""

from alembic import op
import sqlalchemy as sa

revision = "0027_control_intake"
down_revision = "0026_central_marketplace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("marketplace_submissions", sa.Column("central_intake", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index("uq_marketplace_legacy_workspace_version", "marketplace_submissions", ["workspace_id", "version_id"],
                    unique=True, postgresql_where=sa.text("NOT central_intake"))
    op.create_index("uq_marketplace_control_intake", "marketplace_submissions", ["version_id"],
                    unique=True, postgresql_where=sa.text("central_intake"))


def downgrade() -> None:
    op.drop_index("uq_marketplace_control_intake", table_name="marketplace_submissions")
    op.drop_index("uq_marketplace_legacy_workspace_version", table_name="marketplace_submissions")
    op.drop_column("marketplace_submissions", "central_intake")
