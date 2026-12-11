from typing import Annotated
from uuid import UUID

from pydantic import Field

from src.schemas.app_registry import RegistryRequest, RegistryResponse
from src.schemas.extension_manifest import AppId, ReleaseVersion, ToolContribution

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
