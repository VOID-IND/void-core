from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_serializer
from src.schemas.extension_storage import StorageRecordPage, StorageRecordResponse
from src.services.storage_commands import Batch, Get, Query

from src.schemas.app_registry import Digest, RegistryRequest, RegistryResponse, Revision
from src.schemas.extension_manifest import AppId, ReleaseVersion, Slug, ToolContribution

DEFAULT_TOOL_PAGE_SIZE = 20
ToolPageSize = Annotated[int, Field(strict=True, ge=1, le=DEFAULT_TOOL_PAGE_SIZE)]


class ToolDiscoveryRequest(RegistryRequest):
    workspace_id: UUID
    before: UUID | None = None
    limit: ToolPageSize = DEFAULT_TOOL_PAGE_SIZE


class InstalledTool(RegistryResponse):
    app_id: AppId
    installation_id: UUID
    installation_revision: int
    version_id: UUID
    version: ReleaseVersion
    artifact_digest: str
    tool: ToolContribution


class InstalledToolPage(RegistryResponse):
    items: list[InstalledTool]
    next_cursor: UUID | None


class Plan(RegistryRequest):
    op: Literal["plan"]
    key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,96}$")
    input: dict
    dryRun: bool = Field(False, strict=True)


class ToolInvocationTarget(RegistryRequest):
    command: Batch | Get | Query | Plan | None = None
    project_id: UUID | None = None
    installation_revision: Revision
    artifact_digest: Digest


class ToolInvocationRequest(ToolInvocationTarget):
    workspace_id: UUID
    installation_id: UUID
    tool_id: Slug


class Saved(RegistryResponse):
    id: UUID
    revision: int


class Removed(RegistryResponse):
    id: UUID
    removed: Literal[True]


class BatchResult(RegistryResponse):
    changes: list[Saved | Removed]
    dryRun: bool


class PlannerResult(BatchResult):
    output: dict


class ToolInvocationResponse(RegistryResponse):
    invocation_id: UUID
    installation_id: UUID
    installation_revision: int
    version_id: UUID
    artifact_digest: Digest
    tool_id: Slug
    count: int | None = None
    result: PlannerResult | BatchResult | StorageRecordPage | StorageRecordResponse | None = None

    @model_serializer(mode="wrap")
    def serialize_output(self, handler):
        return {k:v for k,v in handler(self).items() if v is not None}


class ToolInvocationAuditEntry(RegistryResponse):
    id: UUID
    actor_id: UUID | None
    installation_id: UUID
    installation_revision: int
    version_id: UUID
    artifact_digest: Digest | None
    tool_id: Slug
    outcome: Literal["succeeded", "denied", "limited"]
    reason: str | None
    created_at: datetime


class ToolInvocationAuditPage(RegistryResponse):
    items: list[ToolInvocationAuditEntry]
    next_cursor: UUID | None
