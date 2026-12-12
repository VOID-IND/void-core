"""Store workspace tool invocation audit and usage records."""

from alembic import op
import sqlalchemy as sa

revision = "0023_tool_invocations"
down_revision = "0022_build_logs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "extension_tool_invocations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("installation_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("registry_app_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("installation_revision", sa.Integer(), nullable=False),
        sa.Column("artifact_digest", sa.String(64)),
        sa.Column("tool_id", sa.String(40), nullable=False),
        sa.Column("outcome", sa.String(10), nullable=False),
        sa.Column("reason", sa.String(24)),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id", "installation_id"],
            ["workspace_app_installations.workspace_id", "workspace_app_installations.id"],
            ondelete="CASCADE", name="fk_tool_invocation_installation",
        ),
        sa.CheckConstraint("outcome IN ('succeeded', 'denied', 'limited')", name="ck_tool_invocation_outcome"),
    )
    table = "extension_tool_invocations"
    op.create_index("ix_tool_invocations_workspace_id", table, ["workspace_id", "id"])
    op.create_index(
        "ix_tool_invocations_usage", table, ["workspace_id", "installation_id", "window_start"],
        postgresql_where=sa.text("outcome = 'succeeded'"),
    )
    op.create_index(
        "uq_tool_invocation_rejection", table, ["workspace_id", "installation_id", "actor_id", "window_start", "outcome"],
        unique=True, postgresql_where=sa.text("outcome <> 'succeeded'"),
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM extension_tool_invocations) THEN
                RAISE EXCEPTION 'Tool invocation audit exists; restore a pre-upgrade backup';
            END IF;
        END $$;
    """)
    op.drop_table("extension_tool_invocations")
