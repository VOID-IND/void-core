from datetime import datetime
from uuid import UUID

from pydantic import field_validator

from src.schemas.app_registry import RegistryRequest, RegistryResponse
from src.schemas.extension_manifest import AppId
from src.schemas.marketplace import CommitSha, Repository


class RepositoryLinkCreate(RegistryRequest):
    app_key: AppId
    repository: Repository

    @field_validator("repository")
    @classmethod
    def normalize_repository(cls, value: str) -> str:
        return value.lower()


class RepositoryLinkResponse(RegistryResponse):
    id: UUID
    publisher_id: UUID
    app_key: str
    repository: str
    repository_id: int
    created_at: datetime


class BuildReleaseRequest(RegistryRequest):
    workspace_id: UUID
    commit_sha: CommitSha
