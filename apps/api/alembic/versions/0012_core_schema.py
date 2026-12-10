"""Reconcile Core tables previously provisioned by request handlers.

Revision ID: 0012_core_schema
Revises: 0011_ai_gate
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0012_core_schema"
down_revision = "0011_ai_gate"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Adopt tables created by older Core builds and create them on a fresh database.
    op.create_table(
        "oauth_clients",
        sa.Column("client_id", sa.String(length=500), nullable=False),
        sa.Column("client_secret_hash", sa.String(length=64), nullable=True),
        sa.Column("client_name", sa.String(length=200), nullable=False),
        sa.Column("redirect_uris", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("grant_types", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("response_types", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("token_endpoint_auth_method", sa.String(length=50), nullable=False),
        sa.Column("scope", sa.Text(), nullable=True),
        sa.Column("is_cimd", sa.Boolean(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "vapid_key_configs",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("public_key", sa.Text(), nullable=False),
        sa.Column("private_pem", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "chat_attachments",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("uploader_id", sa.UUID(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("data_base64", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["uploader_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "chat_presence",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("show_online_status", sa.Boolean(), nullable=False),
        sa.Column("show_last_seen", sa.Boolean(), nullable=False),
        sa.Column("show_read_receipts", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
        if_not_exists=True,
    )

    op.create_table(
        "chat_threads",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("thread_type", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "chat_user_mutes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("muted_user_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["muted_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "user_id", "muted_user_id", name="uq_chat_user_mute"),
        if_not_exists=True,
    )

    op.create_table(
        "discover_sources",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("url", sa.String(length=1000), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_status", sa.String(length=40), nullable=True),
        sa.Column("last_sync_error", sa.Text(), nullable=True),
        sa.Column("last_item_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "gemini_usage_logs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("key_fingerprint", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=False),
        sa.Column("feature", sa.String(length=40), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "mcp_audit_logs",
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("client_id", sa.String(length=500), nullable=True),
        sa.Column("auth_method", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=True),
        sa.Column("action", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "oauth_authorization_codes",
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("client_id", sa.String(length=500), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=True),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("resource", sa.Text(), nullable=True),
        sa.Column("code_challenge", sa.String(length=256), nullable=False),
        sa.Column("code_challenge_method", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "oauth_tokens",
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("refresh_token_hash", sa.String(length=64), nullable=True),
        sa.Column("client_id", sa.String(length=500), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=True),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("resource", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.Text(), nullable=False),
        sa.Column("auth", sa.Text(), nullable=False),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("endpoint"),
        if_not_exists=True,
    )

    op.create_table(
        "user_api_tokens",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("token_prefix", sa.String(length=24), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "user_preferences",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("llm_links", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("last_llm_link_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
        if_not_exists=True,
    )

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("thread_id", sa.UUID(), nullable=False),
        sa.Column("sender_id", sa.UUID(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("message_type", sa.String(length=24), nullable=False),
        sa.Column("attachments", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("context_refs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("mentions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["sender_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["thread_id"], ["chat_threads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "chat_participants",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("thread_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.String(length=24), nullable=False),
        sa.Column("is_muted", sa.Boolean(), nullable=False),
        sa.Column("last_delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["thread_id"], ["chat_threads.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("thread_id", "user_id", name="uq_chat_participant_thread_user"),
        if_not_exists=True,
    )

    op.create_table(
        "discover_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=True),
        sa.Column("source_id", sa.UUID(), nullable=True),
        sa.Column("source_name", sa.String(length=120), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
        sa.Column("external_key", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("event_url", sa.String(length=1000), nullable=False),
        sa.Column("organizer", sa.String(length=180), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("prize_pool", sa.String(length=120), nullable=True),
        sa.Column("format", sa.String(length=40), nullable=False),
        sa.Column("location", sa.String(length=180), nullable=True),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tags", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("imported_competition_id", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["source_id"], ["discover_sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    op.create_table(
        "researches",
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=True),
        sa.Column("competition_id", sa.UUID(), nullable=True),
        sa.Column("title", sa.String(length=250), nullable=False),
        sa.Column("slug", sa.String(length=250), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("pages", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("custom_field_values", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["competition_id"], ["competitions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )

    # Older runtime-managed tables may predate the latest Chat and Discover columns.
    op.execute(
        "ALTER TABLE chat_participants ADD COLUMN IF NOT EXISTS last_delivered_at TIMESTAMPTZ"
    )
    op.execute(
        "ALTER TABLE chat_presence ADD COLUMN IF NOT EXISTS show_read_receipts BOOLEAN"
        " NOT NULL DEFAULT true"
    )
    op.alter_column("chat_presence", "show_read_receipts", server_default=sa.true())
    op.execute(
        "ALTER TABLE discover_sources ADD COLUMN IF NOT EXISTS workspace_id UUID"
        " REFERENCES workspaces(id) ON DELETE CASCADE"
    )
    op.execute(
        "ALTER TABLE discover_items ADD COLUMN IF NOT EXISTS workspace_id UUID"
        " REFERENCES workspaces(id) ON DELETE CASCADE"
    )
    op.execute("ALTER TABLE discover_sources DROP CONSTRAINT IF EXISTS uq_discover_sources_user_url")
    op.execute("ALTER TABLE discover_items DROP CONSTRAINT IF EXISTS uq_discover_items_user_key")

    # Create indexes after evolving the legacy tables.
    op.create_index("ix_oauth_clients_client_id", "oauth_clients", ["client_id"], unique=True, if_not_exists=True)
    op.create_index("ix_chat_attachments_workspace_id", "chat_attachments", ["workspace_id"], if_not_exists=True)
    op.create_index("ix_chat_threads_last_message_at", "chat_threads", ["last_message_at"], if_not_exists=True)
    op.create_index("ix_chat_threads_workspace_id", "chat_threads", ["workspace_id"], if_not_exists=True)
    op.create_index("ix_chat_user_mutes_user_id", "chat_user_mutes", ["user_id"], if_not_exists=True)
    op.create_index("ix_chat_user_mutes_workspace_id", "chat_user_mutes", ["workspace_id"], if_not_exists=True)
    op.create_index("ix_discover_sources_user_id", "discover_sources", ["user_id"], if_not_exists=True)
    op.create_index("ix_discover_sources_workspace_id", "discover_sources", ["workspace_id"], if_not_exists=True)
    op.create_index("ix_gemini_usage_logs_created_at", "gemini_usage_logs", ["created_at"], if_not_exists=True)
    op.create_index("ix_gemini_usage_logs_feature", "gemini_usage_logs", ["feature"], if_not_exists=True)
    op.create_index("ix_gemini_usage_logs_key_fingerprint", "gemini_usage_logs", ["key_fingerprint"], if_not_exists=True)
    op.create_index("ix_gemini_usage_logs_model", "gemini_usage_logs", ["model"], if_not_exists=True)
    op.create_index("ix_gemini_usage_logs_user_id", "gemini_usage_logs", ["user_id"], if_not_exists=True)
    op.create_index("ix_mcp_audit_logs_user_id", "mcp_audit_logs", ["user_id"], if_not_exists=True)
    op.create_index("ix_oauth_authorization_codes_client_id", "oauth_authorization_codes", ["client_id"], if_not_exists=True)
    op.create_index("ix_oauth_authorization_codes_code_hash", "oauth_authorization_codes", ["code_hash"], unique=True, if_not_exists=True)
    op.create_index("ix_oauth_authorization_codes_user_id", "oauth_authorization_codes", ["user_id"], if_not_exists=True)
    op.create_index("ix_oauth_tokens_client_id", "oauth_tokens", ["client_id"], if_not_exists=True)
    op.create_index("ix_oauth_tokens_jti", "oauth_tokens", ["jti"], unique=True, if_not_exists=True)
    op.create_index("ix_oauth_tokens_refresh_token_hash", "oauth_tokens", ["refresh_token_hash"], unique=True, if_not_exists=True)
    op.create_index("ix_oauth_tokens_user_id", "oauth_tokens", ["user_id"], if_not_exists=True)
    op.create_index("ix_push_subscriptions_user_id", "push_subscriptions", ["user_id"], if_not_exists=True)
    op.create_index("ix_user_api_tokens_token_hash", "user_api_tokens", ["token_hash"], unique=True, if_not_exists=True)
    op.create_index("ix_user_api_tokens_user_id", "user_api_tokens", ["user_id"], if_not_exists=True)
    op.create_index("ix_chat_messages_sender_id", "chat_messages", ["sender_id"], if_not_exists=True)
    op.create_index("ix_chat_messages_thread_id", "chat_messages", ["thread_id"], if_not_exists=True)
    op.create_index("ix_chat_participants_thread_id", "chat_participants", ["thread_id"], if_not_exists=True)
    op.create_index("ix_chat_participants_user_id", "chat_participants", ["user_id"], if_not_exists=True)
    op.create_index("ix_discover_items_external_key", "discover_items", ["external_key"], if_not_exists=True)
    op.create_index("ix_discover_items_source_id", "discover_items", ["source_id"], if_not_exists=True)
    op.create_index("ix_discover_items_status", "discover_items", ["status"], if_not_exists=True)
    op.create_index("ix_discover_items_user_id", "discover_items", ["user_id"], if_not_exists=True)
    op.create_index("ix_discover_items_workspace_id", "discover_items", ["workspace_id"], if_not_exists=True)
    op.create_index("ix_researches_competition_id", "researches", ["competition_id"], if_not_exists=True)
    op.create_index("ix_researches_project_id", "researches", ["project_id"], if_not_exists=True)
    op.create_index("ix_researches_slug", "researches", ["slug"], if_not_exists=True)
    op.create_index("ix_researches_workspace_id", "researches", ["workspace_id"], if_not_exists=True)
    op.create_index("ix_users_scoped_workspace_id", "users", ["scoped_workspace_id"], if_not_exists=True)
    op.create_index("ix_workspaces_owner_id", "workspaces", ["owner_id"], if_not_exists=True)


def downgrade() -> None:
    # These tables may contain records written before Alembic began managing them.
    raise RuntimeError("Core schema adoption cannot be downgraded safely. Restore a pre-upgrade backup.")
