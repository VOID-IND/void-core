"""Index incoming references within a workspace."""
from alembic import op

revision = "0032_lattice_targets"
down_revision = "0031_lattice_views"


def upgrade():
    op.create_index("lattice_target_lookup", "lattice_references", ["workspace_id", "target_id"])


def downgrade():
    op.drop_index("lattice_target_lookup", table_name="lattice_references")
