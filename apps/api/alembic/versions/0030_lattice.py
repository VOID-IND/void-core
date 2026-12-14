"""Native relationships stay in place. Only supplemental references live here."""
from alembic import op

revision = "0030_lattice"
down_revision = "0029_control_provenance"


def upgrade():
    op.execute("""
        CREATE TABLE lattice_references (
            workspace_id uuid REFERENCES workspaces ON DELETE CASCADE,
            record_id uuid REFERENCES extension_records ON DELETE CASCADE,
            target_kind text NOT NULL CHECK (target_kind IN ('project','research')),
            target_id uuid NOT NULL,
            PRIMARY KEY (workspace_id, record_id, target_kind)
        )
    """)
    op.execute("""
        CREATE TABLE lattice_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
            actor_id uuid REFERENCES users ON DELETE SET NULL,
            occurred_at timestamptz NOT NULL DEFAULT now(),
            change jsonb NOT NULL
        )
    """)
    op.execute("CREATE INDEX lattice_history ON lattice_events(workspace_id, id DESC)")


def downgrade():
    op.drop_table("lattice_events")
    op.drop_table("lattice_references")
