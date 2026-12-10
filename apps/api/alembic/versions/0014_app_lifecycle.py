"""Verify declarative artifacts and track app installation transitions.

Revision ID: 0014_app_lifecycle
Revises: 0013_app_registry
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0014_app_lifecycle"
down_revision = "0013_app_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "registry_app_artifacts",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("version_id", sa.UUID(), sa.ForeignKey("registry_app_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("storage_digest", sa.String(64), nullable=False),
        sa.Column("payload", sa.LargeBinary(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("digest = encode(sha256(payload), 'hex')", name="ck_registry_artifact_digest"),
        sa.CheckConstraint("storage_digest ~ '^[0-9a-f]{64}$'", name="ck_registry_artifact_storage_digest"),
        sa.CheckConstraint("octet_length(payload) BETWEEN 1 AND 524288", name="ck_registry_artifact_size"),
        sa.UniqueConstraint("version_id", "digest", name="uq_registry_artifact_binding"),
        sa.UniqueConstraint("version_id", name="uq_registry_artifact_release"),
    )

    op.add_column("workspace_app_installations", sa.Column("artifact_digest", sa.String(64)))
    op.add_column(
        "workspace_app_installations",
        sa.Column("status", sa.String(24), server_default="pending_verification", nullable=False),
    )
    op.add_column("workspace_app_installations", sa.Column("revision", sa.Integer(), server_default="0", nullable=False))
    op.create_check_constraint(
        "ck_registry_installation_status",
        "workspace_app_installations",
        "(status = 'pending_verification' AND artifact_digest IS NULL) OR "
        "(status = 'active' AND artifact_digest IS NOT NULL) OR status = 'revoked'",
    )
    op.create_check_constraint("ck_registry_installation_revision", "workspace_app_installations", "revision >= 0")
    op.create_unique_constraint("uq_workspace_installation_identity", "workspace_app_installations", ["workspace_id", "id"])
    op.create_foreign_key(
        "fk_installation_verified_artifact", "workspace_app_installations", "registry_app_artifacts",
        ["version_id", "artifact_digest"], ["version_id", "digest"], ondelete="CASCADE",
    )

    op.create_table(
        "workspace_installation_events",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("installation_id", sa.UUID(), nullable=False),
        sa.Column("version_id", sa.UUID(), sa.ForeignKey("registry_app_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("artifact_digest", sa.String(64)),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("approved_scopes", postgresql.ARRAY(sa.String(40)), nullable=False),
        sa.Column("actor_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("fresh_consent", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["version_id", "artifact_digest"], ["registry_app_artifacts.version_id", "registry_app_artifacts.digest"],
            name="fk_installation_event_artifact", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "installation_id"], ["workspace_app_installations.workspace_id", "workspace_app_installations.id"],
            name="fk_installation_event_workspace", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("installation_id", "revision", name="uq_installation_event_revision"),
    )

    op.execute("""
        CREATE FUNCTION protect_registry_artifact() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
                    AND OLD.id = NEW.id AND OLD.version_id = NEW.version_id
                    AND OLD.digest = NEW.digest AND OLD.storage_digest = NEW.storage_digest
                    AND OLD.payload = NEW.payload AND OLD.created_at = NEW.created_at THEN
                    RETURN NEW;
                END IF;
            END IF;
            RAISE EXCEPTION 'Verified registry artifacts are immutable except for revocation'
                USING ERRCODE = '23514';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER registry_artifact_immutable
        BEFORE UPDATE OR DELETE ON registry_app_artifacts
        FOR EACH ROW EXECUTE FUNCTION protect_registry_artifact()
    """)


def downgrade() -> None:
    # A destructive downgrade would lose revocations and permission history.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM registry_app_artifacts)
                OR EXISTS (SELECT 1 FROM workspace_installation_events) THEN
                RAISE EXCEPTION 'Registry lifecycle data exists; restore a pre-upgrade backup to downgrade';
            END IF;
        END $$
    """)
    op.drop_table("workspace_installation_events")
    op.drop_constraint("fk_installation_verified_artifact", "workspace_app_installations", type_="foreignkey")
    op.drop_constraint("uq_workspace_installation_identity", "workspace_app_installations", type_="unique")
    op.drop_constraint("ck_registry_installation_revision", "workspace_app_installations", type_="check")
    op.drop_constraint("ck_registry_installation_status", "workspace_app_installations", type_="check")
    op.drop_column("workspace_app_installations", "revision")
    op.drop_column("workspace_app_installations", "status")
    op.drop_column("workspace_app_installations", "artifact_digest")
    op.drop_table("registry_app_artifacts")
    op.execute("DROP FUNCTION protect_registry_artifact()")
