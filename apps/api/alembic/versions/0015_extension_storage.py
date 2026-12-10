"""Add installation-scoped extension storage.

Revision ID: 0015_extension_storage
Revises: 0014_app_lifecycle
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0015_extension_storage"
down_revision = "0014_app_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "extension_collections",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("installation_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id", "installation_id"], ["workspace_app_installations.workspace_id", "workspace_app_installations.id"],
            name="fk_extension_collection_installation", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("workspace_id", "installation_id", "name", name="uq_extension_collection_name"),
        sa.UniqueConstraint("workspace_id", "installation_id", "id", name="uq_extension_collection_identity"),
    )

    op.create_table(
        "extension_storage_credentials",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("installation_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("scopes", postgresql.ARRAY(sa.String(20)), nullable=False),
        sa.Column("issued_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id", "installation_id"], ["workspace_app_installations.workspace_id", "workspace_app_installations.id"],
            name="fk_storage_credential_installation", ondelete="CASCADE",
        ),
        sa.CheckConstraint("revision >= 1", name="ck_storage_credential_revision"),
    )
    op.create_index("ix_extension_storage_credentials_installation_id", "extension_storage_credentials", ["installation_id"])

    op.create_table(
        "extension_records",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("installation_id", sa.UUID(), nullable=False),
        sa.Column("collection_id", sa.UUID(), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id", "installation_id", "collection_id"],
            ["extension_collections.workspace_id", "extension_collections.installation_id", "extension_collections.id"],
            name="fk_extension_record_collection", ondelete="CASCADE",
        ),
        sa.CheckConstraint("size_bytes BETWEEN 2 AND 16384", name="ck_extension_record_size"),
        sa.CheckConstraint("schema_version >= 1", name="ck_extension_record_schema_version"),
        sa.CheckConstraint("jsonb_typeof(data) = 'object'", name="ck_extension_record_object"),
    )
    op.create_index(
        "ix_extension_record_scope", "extension_records", ["workspace_id", "installation_id", "collection_id", "id"]
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM extension_records) THEN
                RAISE EXCEPTION 'Extension storage contains records; restore a pre-upgrade backup to downgrade';
            END IF;
        END $$
    """)
    op.drop_table("extension_records")
    op.drop_table("extension_storage_credentials")
    op.drop_table("extension_collections")
