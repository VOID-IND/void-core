from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, JsonValue, field_validator

from src.schemas.app_registry import RegistryRequest, RegistryResponse

StorageScope = Literal["storage:read", "storage:write"]


class StorageCredentialCreate(RegistryRequest):
    scopes: Annotated[list[StorageScope], Field(min_length=1, max_length=2)]

    @field_validator("scopes")
    @classmethod
    def check_unique_scopes(cls, scopes: list[StorageScope]) -> list[StorageScope]:
        if len(scopes) != len(set(scopes)):
            raise ValueError("Storage credential scopes must be unique.")
        return scopes


class StorageCredentialResponse(RegistryResponse):
    id: UUID
    token: str
    expires_at: datetime
    scopes: list[StorageScope]


class StorageCollectionResponse(RegistryResponse):
    name: str
    schema_version: int


class StorageRecordResponse(RegistryResponse):
    id: UUID
    revision: int = 1
    schema_version: int
    data: dict[str, JsonValue]
    created_at: datetime
    updated_at: datetime


class StorageRecordPage(RegistryResponse):
    items: list[StorageRecordResponse]
    next_cursor: UUID | None
