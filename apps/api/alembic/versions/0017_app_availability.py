"""Allow a verified installation to pause without releasing its consent or storage."""

from alembic import op

revision = "0017_app_availability"
down_revision = "0016_host_storage"
branch_labels = None
depends_on = None

CONSTRAINT = "ck_registry_installation_status"
TABLE = "workspace_app_installations"


def _status_constraint(verified_status: str) -> None:
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.create_check_constraint(
        CONSTRAINT, TABLE,
        "(status = 'pending_verification' AND artifact_digest IS NULL) OR "
        f"({verified_status} AND artifact_digest IS NOT NULL) OR status = 'revoked'",
    )


def upgrade() -> None:
    _status_constraint("status IN ('active', 'disabled')")


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM workspace_app_installations WHERE status = 'disabled')
                OR EXISTS (SELECT 1 FROM workspace_installation_events WHERE action IN ('disable', 'enable')) THEN
                RAISE EXCEPTION 'Installation availability history exists; restore a pre-upgrade backup';
            END IF;
        END $$
    """)
    _status_constraint("status = 'active'")
