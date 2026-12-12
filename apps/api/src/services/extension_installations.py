"""Resolve the current release, consent, and verified artifact together."""

from uuid import UUID

from sqlalchemy import and_, select

from src.models.app_registry import (
    RegistryAppArtifact,
    RegistryAppVersion,
    WorkspaceAppInstallation,
    WorkspaceInstallationEvent,
)


def consented_installations(workspace_id: UUID, scopes: list[str]):
    installation = WorkspaceAppInstallation
    artifact = RegistryAppArtifact
    release = RegistryAppVersion
    event = WorkspaceInstallationEvent
    return (
        select(installation.id, installation.revision, artifact.digest, release.id, release.manifest, artifact.id)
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
            installation.workspace_id == workspace_id,
            installation.status == "active",
            installation.approved_scopes.contains(scopes),
            event.approved_scopes.contains(scopes),
            event.action.in_(("install", "verify", "update", "rollback", "enable")),
            artifact.revoked_at.is_(None),
        )
    )
