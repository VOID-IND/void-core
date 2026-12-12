"""Allow workspace managers to withdraw Market listings without deleting history."""

from alembic import op
import sqlalchemy as sa

revision = "0024_market_offers"
down_revision = "0023_tool_invocations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workspace_app_offers", sa.Column("withdrawn_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("workspace_app_offers", "withdrawn_at")
