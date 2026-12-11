"""Read tool metadata from consented, verified workspace installations."""

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.app_registry import (
    RegistryAppArtifact,
    RegistryAppVersion,
    WorkspaceAppInstallation,
    WorkspaceInstallationEvent,
)
from src.models.user import User
from src.schemas.extension_manifest import ExtensionManifest
from src.schemas.extension_tools import InstalledTool, InstalledToolPage, ToolDiscoveryRequest
from src.services.authorization_service import AuthorizationService

DISCOVERY_SCOPE = "tools:discover"


async def discover_installed_tools(
    db: AsyncSession, actor: User, request: ToolDiscoveryRequest,
) -> InstalledToolPage:
    await AuthorizationService(db).assert_capability(actor, request.workspace_id, "ai.read")

    installation = WorkspaceAppInstallation
    artifact = RegistryAppArtifact
    release = RegistryAppVersion
    event = WorkspaceInstallationEvent
    query = (
        select(installation.id, installation.revision, installation.artifact_digest, release.id, release.manifest)
        .join(release, and_(release.id == installation.version_id, release.app_id == installation.app_id))
        .join(artifact, and_(artifact.version_id == release.id, artifact.digest == installation.artifact_digest))
        .join(event, and_(
            event.workspace_id == installation.workspace_id,
            event.installation_id == installation.id,
            event.revision == installation.revision,
            event.version_id == release.id,
            event.artifact_digest == artifact.digest,
        ))
        .where(
            installation.workspace_id == request.workspace_id,
            installation.status == "active",
            installation.approved_scopes.contains([DISCOVERY_SCOPE]),
            event.approved_scopes.contains([DISCOVERY_SCOPE]),
            event.action.in_(("install", "verify", "update", "rollback", "enable")),
            artifact.revoked_at.is_(None),
            release.manifest.has_key("tools"),
        )
    )
    if request.before is not None:
        query = query.where(installation.id < request.before)
    rows = (await db.execute(query.order_by(installation.id.desc()).limit(request.limit + 1))).all()
    found = []
    for installation_id, revision, digest, version_id, document in rows[:request.limit]:
        manifest = ExtensionManifest.model_validate(document)
        found.extend(
            InstalledTool(
                app_id=manifest.id, installation_id=installation_id, installation_revision=revision,
                version_id=version_id, version=manifest.version, artifact_digest=digest, tool=tool,
            )
            for tool in manifest.tools
        )
    cursor = rows[request.limit - 1][0] if len(rows) > request.limit else None
    return InstalledToolPage(items=found, next_cursor=cursor)
