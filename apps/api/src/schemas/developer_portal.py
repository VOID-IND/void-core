from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator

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


class RetryBuildRequest(RegistryRequest):
    expected_attempt: Annotated[int, Field(strict=True, ge=1)]


class CancelBuildRequest(RegistryRequest):
    attempt: Annotated[int, Field(strict=True, ge=1)]


class BuildResponse(RegistryResponse):
    id: UUID
    link_id: UUID
    repository: str
    commit_sha: CommitSha
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    attempts: int
    error: str | None
    submission_id: UUID | None
    created_at: datetime


class BuildLogResponse(RegistryResponse):
    position: int
    message: str
    created_at: datetime
