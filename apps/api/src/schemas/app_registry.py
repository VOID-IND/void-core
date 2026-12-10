from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from src.schemas.extension_manifest import ExtensionManifest, RESERVED_NAMESPACES, Scope, Slug, Title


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


class WorkspaceInstallationCreate(RegistryRequest):
    version_id: UUID
    manifest_digest: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    approved_scopes: Annotated[list[Scope], Field(max_length=4)]
    consent: Literal["approve"]

    @field_validator("approved_scopes")
    @classmethod
    def check_unique_scopes(cls, scopes: list[Scope]) -> list[Scope]:
        if len(scopes) != len(set(scopes)):
            raise ValueError("approved scopes must be unique")
        return scopes


class WorkspaceInstallationResponse(RegistryResponse):
    id: UUID
    workspace_id: UUID
    app_id: UUID
    version_id: UUID
    approved_scopes: list[Scope]
    consented_by: UUID | None
    created_at: datetime
