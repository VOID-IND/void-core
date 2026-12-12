"""Allow fresh installations while preserving revoked identities and storage."""

from alembic import op
import sqlalchemy as sa

revision = "0025_app_reinstallation"
down_revision = "0024_market_offers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_workspace_current_app", "workspace_app_installations", ["workspace_id", "app_id"],
        unique=True, postgresql_where=sa.text("status <> 'revoked'"),
    )
    op.drop_constraint("uq_workspace_installed_app", "workspace_app_installations", type_="unique")


def downgrade() -> None:
    op.create_unique_constraint(
        "uq_workspace_installed_app", "workspace_app_installations", ["workspace_id", "app_id"],
    )
    op.drop_index("uq_workspace_current_app", table_name="workspace_app_installations")
