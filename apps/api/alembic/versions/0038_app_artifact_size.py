"""Let stored code-app packages reach the 4 MiB the upload validator already accepts.

Migration 0014 capped `registry_app_artifacts.payload` at 512 KiB for declarative packages. ADR 0030 raised the
validated limit for sandbox (code) packages to 4 MiB in `app_artifact.MAX_APP_ARTIFACT_BYTES` but left this check in
place, so any code app whose package was larger than 512 KiB passed validation and then failed on insert.
Declarative packages keep their 512 KiB limit in `app_artifact.MAX_ARTIFACT_BYTES`; only the storage bound widens.
"""
from alembic import op

revision = "0038_app_artifact_size"
down_revision = "0037_private_slots"

NAME = "ck_registry_artifact_size"
TABLE = "registry_app_artifacts"


def upgrade():
    op.drop_constraint(NAME, TABLE, type_="check")
    op.create_check_constraint(NAME, TABLE, "octet_length(payload) BETWEEN 1 AND 4194304")


def downgrade():
    # Fails while any stored package is larger than 512 KiB. Remove or replace those releases first.
    op.drop_constraint(NAME, TABLE, type_="check")
    op.create_check_constraint(NAME, TABLE, "octet_length(payload) BETWEEN 1 AND 524288")
