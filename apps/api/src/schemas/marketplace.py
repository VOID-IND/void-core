from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import StringConstraints, field_validator, model_validator

from src.schemas.app_registry import AppVersionResponse, Digest, RegistryRequest

Repository = Annotated[str, StringConstraints(
    pattern=r"^[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}$",
)]
CommitSha = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{40}$")]
ReviewStatus = Literal["pending", "approved", "rejected"]
ReviewDecision = Literal["approved", "rejected"]


class SubmissionCreate(RegistryRequest):
    publisher_id: UUID
    version_id: UUID
    artifact_digest: Digest
    repository: Repository
    commit_sha: CommitSha

    @field_validator("repository")
    @classmethod
    def normalize_repository(cls, value: str) -> str:
        return value.lower()


class SubmissionReview(RegistryRequest):
    decision: ReviewDecision
    artifact_digest: Digest
    review_note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)] | None = None

    @model_validator(mode="after")
    def require_rejection_reason(self):
        if self.decision == "rejected" and self.review_note is None:
            raise ValueError("A rejection requires a review note.")
        return self


class SubmissionBuild(RegistryRequest):
    tree_sha: CommitSha
    runner: str


class SubmissionResponse(RegistryRequest):
    id: UUID
    workspace_id: UUID | None
    version: AppVersionResponse
    repository_id: int
    artifact_digest: str
    repository: str
    commit_sha: str
    build: SubmissionBuild | None = None
    submitted_by: UUID | None
    status: ReviewStatus
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    created_at: datetime
