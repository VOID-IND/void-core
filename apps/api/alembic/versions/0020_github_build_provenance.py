"""Bind successful local GitHub builds to their marketplace submissions."""

import sqlalchemy as sa
from alembic import op

revision = "0020_github_build_provenance"
down_revision = "0019_developer_portal"
branch_labels = None
depends_on = None

TABLE = "marketplace_submissions"
CHECK = "ck_marketplace_build_provenance"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("build_tree_sha", sa.String(40)))
    op.add_column(TABLE, sa.Column("build_runner", sa.String(40)))
    op.create_check_constraint(
        CHECK, TABLE,
        "(build_tree_sha IS NULL AND build_runner IS NULL) OR "
        "(build_tree_sha IS NOT NULL AND build_tree_sha ~ '^[a-f0-9]{40}$' AND build_runner IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM marketplace_submissions WHERE build_tree_sha IS NOT NULL) THEN
                RAISE EXCEPTION 'GitHub build provenance exists; restore a pre-upgrade backup';
            END IF;
        END $$
    """)
    op.drop_constraint(CHECK, TABLE, type_="check")
    op.drop_column(TABLE, "build_runner")
    op.drop_column(TABLE, "build_tree_sha")
