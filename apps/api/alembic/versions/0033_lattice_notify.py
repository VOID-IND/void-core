"""Wake graph readers only on committed writes, including non-ORM writes."""
from alembic import op

revision = "0033_lattice_notify"
down_revision = "0032_lattice_targets"

SCOPED = (
    "projects", "researches", "competitions", "calendar_events", "tasks",
    "resource_access_grants", "workspace_memberships", "workspace_app_installations",
    "workspace_installation_events", "extension_records", "source_records", "lattice_references",
)
# These tables lack workspace_id. Recheck active subscriptions without sending row data.
OTHER = {
    "task_dependencies": "INSERT OR UPDATE OR DELETE",
    "task_assignees": "INSERT OR UPDATE OR DELETE",
    "project_competition_relations": "INSERT OR UPDATE OR DELETE",
    "registry_app_artifacts": "UPDATE OF revoked_at OR DELETE",
    "workspaces": "UPDATE OF owner_id OR DELETE",
    "users": "UPDATE OF is_active, scoped_workspace_id, is_private_member OR DELETE",
}


def upgrade():
    op.execute("""
        CREATE FUNCTION lattice_invalidate() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog AS $$
        BEGIN
          IF TG_NARGS = 0 THEN
            PERFORM pg_notify('void_lattice_v1', '*');
          ELSE
            IF TG_OP <> 'INSERT' THEN
              PERFORM pg_notify('void_lattice_v1', md5(OLD.workspace_id::text));
            END IF;
            IF TG_OP <> 'DELETE' THEN
              PERFORM pg_notify('void_lattice_v1', md5(NEW.workspace_id::text));
            END IF;
          END IF;
          RETURN NULL;
        END $$
    """)
    for table in SCOPED:
        op.execute(f"""CREATE TRIGGER lattice_signal AFTER INSERT OR UPDATE OR DELETE ON {table}
                       FOR EACH ROW EXECUTE FUNCTION lattice_invalidate('scoped')""")
    for table, actions in OTHER.items():
        op.execute(f"""CREATE TRIGGER lattice_signal AFTER {actions} ON {table}
                       FOR EACH STATEMENT EXECUTE FUNCTION lattice_invalidate()""")


def downgrade():
    for table in (*SCOPED, *OTHER):
        op.execute(f"DROP TRIGGER lattice_signal ON {table}")
    op.execute("DROP FUNCTION lattice_invalidate()")
