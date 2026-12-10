"""Create the private application registry and workspace consent records.

Revision ID: 0013_app_registry
Revises: 0012_core_schema
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0013_app_registry"
down_revision = "0012_core_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_publishers",
        sa.Column("slug", sa.String(length=40), nullable=False),
        sa.Column("namespace", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("namespace"),
        sa.UniqueConstraint("slug"),
    )

    op.create_index("ix_app_publishers_owner_id", "app_publishers", ["owner_id"])

    op.create_table(
        "registry_apps",
        sa.Column("app_key", sa.String(length=81), nullable=False),
        sa.Column("publisher_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["publisher_id"], ["app_publishers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("app_key"),
    )

    op.create_index("ix_registry_apps_publisher_id", "registry_apps", ["publisher_id"])

    op.create_table(
        "registry_app_versions",
        sa.Column("app_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.String(length=29), nullable=False),
        sa.Column("manifest_digest", sa.String(length=64), nullable=False),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("manifest_digest ~ '^[0-9a-f]{64}$'", name="ck_registry_manifest_digest"),
        sa.ForeignKeyConstraint(["app_id"], ["registry_apps.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("app_id", "id", name="uq_registry_app_release_identity"),
        sa.UniqueConstraint("app_id", "version", name="uq_registry_app_release"),
    )

    op.create_table(
        "workspace_app_offers",
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("version_id", sa.UUID(), nullable=False),
        sa.Column("offered_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["offered_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["version_id"], ["registry_app_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "version_id", name="uq_workspace_app_offer_release"),
    )

    op.create_index("ix_workspace_app_offers_version_id", "workspace_app_offers", ["version_id"])

    op.create_table(
        "workspace_app_installations",
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("app_id", sa.UUID(), nullable=False),
        sa.Column("version_id", sa.UUID(), nullable=False),
        sa.Column("approved_scopes", postgresql.ARRAY(sa.String(length=40)), nullable=False),
        sa.Column("consented_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["app_id", "version_id"],
            ["registry_app_versions.app_id", "registry_app_versions.id"],
            name="fk_installation_app_release",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["consented_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "version_id"],
            ["workspace_app_offers.workspace_id", "workspace_app_offers.version_id"],
            name="fk_installation_workspace_offer",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "app_id", name="uq_workspace_installed_app"),
    )

    op.execute("""
        CREATE FUNCTION enforce_registry_release_immutability() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Registry app versions are immutable' USING ERRCODE = '23514';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER registry_release_immutable
        BEFORE UPDATE OR DELETE ON registry_app_versions
        FOR EACH ROW EXECUTE FUNCTION enforce_registry_release_immutability()
    """)


def downgrade() -> None:
    op.drop_table("workspace_app_installations")
    op.drop_table("workspace_app_offers")
    op.drop_table("registry_app_versions")
    op.execute("DROP FUNCTION enforce_registry_release_immutability()")
    op.drop_table("registry_apps")
    op.drop_table("app_publishers")
