"""Workspace retrieval over explicitly consented installation collections."""

from fastapi import HTTPException
from sqlalchemy import cast, func, select
from sqlalchemy.dialects.postgresql import JSONPATH
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.app_registry import RegistryAppArtifact, RegistryAppVersion, WorkspaceAppInstallation
from src.models.user import User
from src.schemas.extension_knowledge import (
    InstalledKnowledgeProvider, KnowledgeDiscoveryRequest, KnowledgeHit, KnowledgeProviderPage,
    KnowledgeSearchPage, KnowledgeSearchRequest,
)
from src.schemas.extension_manifest import ExtensionManifest
from src.services.authorization_service import AuthorizationService
from src.services.extension_installations import consented_installations
from src.services.extension_storage_service import ExtensionStorageService, StorageContext

KNOWLEDGE_SCOPES = ["knowledge:read", "storage:read"]


async def discover_knowledge(db: AsyncSession, actor: User, request: KnowledgeDiscoveryRequest) -> KnowledgeProviderPage:
    await AuthorizationService(db).assert_capability(actor, request.workspace_id, "ai.read")
    stmt = consented_installations(request.workspace_id, KNOWLEDGE_SCOPES).where(
        func.jsonb_path_exists(
            RegistryAppVersion.manifest, cast("$.knowledgeProviders[*] ? (!exists(@.retrieval))", JSONPATH),
        ),
    )
    if request.before is not None:
        stmt = stmt.where(WorkspaceAppInstallation.id < request.before)
    rows = (await db.execute(stmt.order_by(WorkspaceAppInstallation.id.desc()).limit(request.limit + 1))).all()
    providers = []
    for installation_id, revision, digest, version_id, raw, _ in rows[:request.limit]:
        manifest = ExtensionManifest.model_validate(raw)
        providers.extend(InstalledKnowledgeProvider(
            app_id=manifest.id, installation_id=installation_id, installation_revision=revision,
            version_id=version_id, artifact_digest=digest, provider=provider,
        ) for provider in manifest.knowledgeProviders if provider.retrieval is None)
    return KnowledgeProviderPage(
        items=providers, next_cursor=rows[request.limit - 1][0] if len(rows) > request.limit else None,
    )


async def search_knowledge(db: AsyncSession, actor: User, request: KnowledgeSearchRequest) -> KnowledgeSearchPage:
    await AuthorizationService(db).assert_capability(actor, request.workspace_id, "ai.read")
    # Lifecycle and artifact revocation serialize with retrieval in the same lock order as tool invocation.
    installation_id = await db.scalar(select(WorkspaceAppInstallation.id).where(
        WorkspaceAppInstallation.workspace_id == request.workspace_id,
        WorkspaceAppInstallation.id == request.installation_id,
        WorkspaceAppInstallation.status == "active",
    ).with_for_update(read=True))
    if installation_id is None:
        raise HTTPException(status_code=404, detail="Knowledge provider unavailable.")
    row = (await db.execute(consented_installations(request.workspace_id, KNOWLEDGE_SCOPES).where(
        WorkspaceAppInstallation.id == installation_id,
    ).with_for_update(read=True, of=RegistryAppArtifact))).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Knowledge provider unavailable.")
    _, revision, digest, version_id, raw, artifact_id = row
    if revision != request.installation_revision or digest != request.artifact_digest:
        raise HTTPException(status_code=409, detail="The installation changed. Discover its knowledge providers again.")
    manifest = ExtensionManifest.model_validate(raw)
    provider = next((item for item in manifest.knowledgeProviders if item.id == request.provider_id), None)
    if provider is None or provider.retrieval is not None:
        raise HTTPException(status_code=404, detail="Knowledge provider unavailable.")
    context = StorageContext(
        request.workspace_id, installation_id, artifact_id,
        {collection.name: collection for collection in manifest.storage.collections},
    )
    rows, cursor = await ExtensionStorageService(db).search_knowledge(
        context, provider.collection, request.query, request.after, request.limit,
    )
    return KnowledgeSearchPage(
        source=InstalledKnowledgeProvider(
            app_id=manifest.id, installation_id=installation_id, installation_revision=revision,
            version_id=version_id, artifact_digest=digest, provider=provider,
        ),
        items=[KnowledgeHit(record_id=id_, updated_at=updated_at, title=title, body=body)
               for id_, updated_at, title, body in rows],
        next_cursor=cursor,
    )
