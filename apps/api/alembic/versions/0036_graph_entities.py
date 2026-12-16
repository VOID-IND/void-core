"""Typed record references and installation-owned child entities."""
from alembic import op
revision = "0036_graph_entities"
down_revision = "0035_storage_commands"
targets = dict(project="projects", research="researches", task="tasks", competition="competitions",
               calendar="calendar_events", record="extension_records")


def upgrade():
    op.execute("ALTER TABLE extension_records ADD COLUMN parent_id uuid REFERENCES extension_records(id) ON DELETE CASCADE")
    op.execute("CREATE INDEX extension_children ON extension_records(parent_id)")
    op.execute("ALTER TABLE lattice_references DROP CONSTRAINT lattice_references_target_kind_check")
    op.execute("ALTER TABLE lattice_references ADD CONSTRAINT lattice_references_target_kind_check CHECK (target_kind IN ('project','research','task','competition','calendar','record'))")
    op.execute("""CREATE FUNCTION lattice_forget_target() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog AS $$ BEGIN
        DELETE FROM public.lattice_references WHERE workspace_id=OLD.workspace_id AND target_kind=TG_ARGV[0] AND target_id=OLD.id;
        RETURN NULL; END $$""")
    for kind, table in targets.items():
        op.execute(f"CREATE TRIGGER lattice_cleanup AFTER DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION lattice_forget_target('{kind}')")


def downgrade():
    # A downgrade would lose child ownership or nonlegacy relationships.
    op.execute("""DO $$ BEGIN
        IF EXISTS(SELECT 1 FROM extension_records WHERE parent_id IS NOT NULL)
           OR EXISTS(SELECT 1 FROM lattice_references WHERE target_kind NOT IN ('project','research'))
        THEN RAISE EXCEPTION 'Migrate v2 relationships before downgrade'; END IF;
        END $$""")
    for table in targets.values():
        op.execute(f"DROP TRIGGER lattice_cleanup ON {table}")
    op.execute("DROP FUNCTION lattice_forget_target()")
    op.execute("ALTER TABLE lattice_references DROP CONSTRAINT lattice_references_target_kind_check")
    op.execute("ALTER TABLE lattice_references ADD CONSTRAINT lattice_references_target_kind_check CHECK (target_kind IN ('project','research'))")
    op.drop_column("extension_records","parent_id")
