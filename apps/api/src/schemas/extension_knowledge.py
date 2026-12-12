from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from src.schemas.app_registry import Digest, RegistryRequest, RegistryResponse, Revision
from src.schemas.extension_manifest import AppId, KnowledgeProvider, Slug

ProviderLimit = Annotated[int, Field(strict=True, ge=1, le=20)]
SearchLimit = Annotated[int, Field(strict=True, ge=1, le=10)]
SearchText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120, pattern=r"^[^\x00]+$"),
]


class KnowledgeDiscoveryRequest(RegistryRequest):
    workspace_id: UUID
    before: UUID | None = None
    limit: ProviderLimit = 20


class KnowledgeSearchTarget(RegistryRequest):
    installation_revision: Revision
    artifact_digest: Digest
    query: SearchText
    after: UUID | None = None
    limit: SearchLimit = 5


class KnowledgeSearchRequest(KnowledgeSearchTarget):
    workspace_id: UUID
    installation_id: UUID
    provider_id: Slug


class InstalledKnowledgeProvider(RegistryResponse):
    app_id: AppId
    installation_id: UUID
    installation_revision: int
    version_id: UUID
    artifact_digest: Digest
    provider: KnowledgeProvider


class KnowledgeProviderPage(RegistryResponse):
    items: list[InstalledKnowledgeProvider]
    next_cursor: UUID | None


class KnowledgeHit(RegistryResponse):
    record_id: UUID
    updated_at: datetime
    title: str
    body: str


class KnowledgeSearchPage(RegistryResponse):
    source: InstalledKnowledgeProvider
    items: list[KnowledgeHit]
    next_cursor: UUID | None


class IntelligenceRecordPin(RegistryRequest):
    workspace_id: UUID
    installation_id: UUID
    provider_id: Slug
    installation_revision: Revision
    artifact_digest: Digest
    project_id: UUID | None = None


class KnowledgeCitation(RegistryResponse):
    label: str
    app_id: AppId
    version_id: UUID
    pin: IntelligenceRecordPin
    record_id: UUID
    updated_at: datetime
