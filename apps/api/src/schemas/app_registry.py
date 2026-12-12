from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, computed_field, field_validator

from src.schemas.extension_manifest import ExtensionManifest, MAX_SCOPES, RESERVED_NAMESPACES, Scope, Slug, Title


class RegistryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegistryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PublisherCreate(RegistryRequest):
    slug: Slug
    namespace: Slug
    name: Title

    @field_validator("namespace")
    @classmethod
    def check_namespace(cls, namespace: str) -> str:
        if namespace in RESERVED_NAMESPACES:
            raise ValueError("namespace is reserved for the platform")
        return namespace


class PublisherResponse(RegistryResponse):
    id: UUID
    slug: str
    namespace: str
    name: str
    owner_id: UUID | None
    created_at: datetime


class AppVersionResponse(RegistryResponse):
    id: UUID
    app_id: UUID
    version: str
    manifest_digest: str
    manifest: ExtensionManifest
    created_at: datetime


class WorkspaceOfferCreate(RegistryRequest):
    workspace_id: UUID


class WorkspaceOfferResponse(RegistryResponse):
    id: UUID
    workspace_id: UUID
    offered_by: UUID | None
    version: AppVersionResponse
    created_at: datetime
    artifact: ArtifactResponse | None = None
    is_public: bool = False


Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Revision = Annotated[int, Field(ge=0, le=2_147_483_647, strict=True)]


def _unique_scopes(scopes: list[Scope]) -> list[Scope]:
    if len(scopes) != len(set(scopes)):
        raise ValueError("approved scopes must be unique")
    return scopes


ApprovedScopes = Annotated[list[Scope], Field(max_length=MAX_SCOPES), AfterValidator(_unique_scopes)]


class ArtifactResponse(RegistryResponse):
    digest: str
    version_id: UUID
    created_at: datetime
    revoked_at: datetime | None


class ReleaseTarget(RegistryRequest):
    version_id: UUID
    manifest_digest: Digest
    artifact_digest: Digest


class WorkspaceScopeConsent(RegistryRequest):
    approved_scopes: ApprovedScopes
    consent: Literal["approve"]


class WorkspaceInstallationCreate(ReleaseTarget, WorkspaceScopeConsent):
    """First installation always requires explicit consent."""


class WorkspaceInstallationTransition(ReleaseTarget):
    expected_revision: Revision
    approval: WorkspaceScopeConsent | None = None


class WorkspaceInstallationAvailability(RegistryRequest):
    expected_revision: Revision
    enabled: Annotated[bool, Field(strict=True)]


class WorkspaceInstallationRevoke(RegistryRequest):
    expected_revision: Revision


class WorkspaceInstallationResponse(RegistryResponse):
    id: UUID
    workspace_id: UUID
    app_id: UUID
    version_id: UUID
    artifact_digest: str | None
    status: Literal["pending_verification", "active", "disabled", "revoked"]
    artifact_revoked: bool = False
    revision: int
    approved_scopes: list[Scope]
    consented_by: UUID | None
    created_at: datetime


    @computed_field
    @property
    def effective_scopes(self) -> list[Scope]:
        if self.status == "active" and not self.artifact_revoked:
            return self.approved_scopes
        return []

class WorkspaceInstallationEventResponse(RegistryResponse):
    id: UUID
    version_id: UUID
    artifact_digest: str | None
    revision: int
    action: Literal["install", "verify", "update", "rollback", "disable", "enable", "revoke"]
    approved_scopes: list[Scope]
    actor_id: UUID | None
    fresh_consent: bool
    created_at: datetime
