"""Conditional writes, bounded replay metadata and indexed record queries."""
from alembic import op
revision = "0035_storage_commands"
down_revision = "0034_app_dev_sessions"


def upgrade():
    op.execute("ALTER TABLE extension_records ADD COLUMN revision bigint NOT NULL DEFAULT 1")
    op.execute("CREATE INDEX extension_filter ON extension_records USING gin(data jsonb_path_ops)")
    op.execute("CREATE INDEX extension_seek ON extension_records (installation_id,collection_id,context_key,updated_at,id)")
    op.execute("""CREATE TABLE extension_receipts (
        installation_id uuid REFERENCES workspace_app_installations(id) ON DELETE CASCADE,
        key_hash text NOT NULL, fingerprint text NOT NULL, result jsonb NOT NULL,
        expires_at timestamptz NOT NULL, PRIMARY KEY(installation_id,key_hash))""")


def downgrade():
    op.drop_table("extension_receipts")
    op.drop_index("extension_seek")
    op.drop_index("extension_filter")
    op.drop_column("extension_records","revision")
