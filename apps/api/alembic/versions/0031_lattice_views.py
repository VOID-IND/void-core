"""Private named Lattice views."""
from alembic import op

revision = "0031_lattice_views"
down_revision = "0030_lattice"


def upgrade():
    op.execute("""
        CREATE TABLE lattice_views (
            workspace_id uuid REFERENCES workspaces ON DELETE CASCADE,
            user_id uuid REFERENCES users ON DELETE CASCADE,
            name text NOT NULL,
            revision bigint NOT NULL,
            settings jsonb NOT NULL,
            PRIMARY KEY (workspace_id, user_id, name)
        )
    """)


def downgrade():
    op.drop_table("lattice_views")
