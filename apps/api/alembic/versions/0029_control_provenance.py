"""Keep global release decisions when their original workspace is removed."""

from alembic import op
import sqlalchemy as sa

revision = "0029_control_provenance"
down_revision = "0028_control_intake_cutover"
branch_labels = None
depends_on = None

TABLE = "marketplace_submissions"
FK = "marketplace_submissions_workspace_id_fkey"


def upgrade() -> None:
    op.alter_column(TABLE, "workspace_id", existing_type=sa.UUID(), nullable=True)
    op.drop_constraint(FK, TABLE, type_="foreignkey")
    op.create_foreign_key(FK, TABLE, "workspaces", ["workspace_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.alter_column(TABLE, "workspace_id", existing_type=sa.UUID(), nullable=False)
    op.drop_constraint(FK, TABLE, type_="foreignkey")
    op.create_foreign_key(FK, TABLE, "workspaces", ["workspace_id"], ["id"], ondelete="CASCADE")
