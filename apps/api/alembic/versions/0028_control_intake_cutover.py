"""Remove the legacy uniqueness constraint after deploying the dual-intake API."""

from alembic import op

revision = "0028_control_intake_cutover"
down_revision = "0027_control_intake"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_marketplace_workspace_version", "marketplace_submissions", type_="unique")


def downgrade() -> None:
    op.create_unique_constraint("uq_marketplace_workspace_version", "marketplace_submissions", ["workspace_id", "version_id"])
