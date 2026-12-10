"""Separate declarative host records by workspace or project surface.

Revision ID: 0016_host_storage
Revises: 0015_extension_storage
"""

from alembic import op
import sqlalchemy as sa

revision = "0016_host_storage"
down_revision = "0015_extension_storage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("extension_records", sa.Column("context_key", sa.String(45), server_default="", nullable=False))
    op.drop_index("ix_extension_record_scope", table_name="extension_records")
    op.create_index(
        "ix_extension_record_scope", "extension_records",
        ["workspace_id", "installation_id", "collection_id", "context_key", "id"],
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM extension_records WHERE context_key <> '') THEN
                RAISE EXCEPTION 'Hosted records exist; restore a pre-upgrade backup to downgrade';
            END IF;
        END $$
    """)
    op.drop_index("ix_extension_record_scope", table_name="extension_records")
    op.create_index(
        "ix_extension_record_scope", "extension_records", ["workspace_id", "installation_id", "collection_id", "id"]
    )
    op.drop_column("extension_records", "context_key")
