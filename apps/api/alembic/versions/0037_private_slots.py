"""Bounded personal preferences and recovery slots."""
from alembic import op

revision = "0037_private_slots"
down_revision = "0036_graph_entities"


def upgrade():
    op.execute("""CREATE TABLE extension_private_slots (
        installation_id uuid REFERENCES workspace_app_installations(id) ON DELETE CASCADE,
        user_id uuid REFERENCES users(id) ON DELETE CASCADE,
        module_id text, partition text, slot text, value jsonb NOT NULL, expires_at timestamptz,
        PRIMARY KEY (installation_id,user_id,module_id,partition,slot))""")


def downgrade():
    op.drop_table("extension_private_slots")
