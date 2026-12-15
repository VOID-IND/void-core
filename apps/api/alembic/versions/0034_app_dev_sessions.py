"""Creator-only dev sessions for code apps (`void dev --live`)."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0034_app_dev_sessions"
down_revision = "0033_lattice_notify"


def upgrade():
    op.create_table(
        "app_dev_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("app_key", sa.String(81), nullable=False),
        sa.Column("manifest", postgresql.JSONB(), nullable=False),
        sa.Column("approved_scopes", postgresql.ARRAY(sa.String(20)), nullable=False, server_default="{}"),
        sa.Column("artifact", sa.LargeBinary()),
        sa.Column("artifact_digest", sa.String(64)),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("upload_window_start", sa.DateTime(timezone=True)),
        sa.Column("uploads_in_window", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "workspace_id", "app_key", name="uq_app_dev_session_app"),
        sa.CheckConstraint("revision >= 0", name="ck_app_dev_session_revision"),
    )
    op.create_index("ix_app_dev_sessions_user_id", "app_dev_sessions", ["user_id"])
    op.create_index("ix_app_dev_sessions_expires_at", "app_dev_sessions", ["expires_at"])
    op.create_table(
        "app_dev_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("app_dev_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("collection", sa.String(40), nullable=False),
        sa.Column("context_key", sa.String(45), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("size_bytes BETWEEN 2 AND 16384", name="ck_app_dev_record_size"),
    )
    op.create_index("ix_app_dev_record_scope", "app_dev_records", ["session_id", "collection", "context_key", "id"])


def downgrade():
    op.drop_table("app_dev_records")
    op.drop_table("app_dev_sessions")
