"""Allowlisted descriptors for Core-rendered application modules."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from src.schemas.app_registry import RegistryRequest
from src.schemas.extension_manifest import Slug, Title


class BoardLane(RegistryRequest):
    id: Slug
    title: Title


class BoardModule(RegistryRequest):
    hostVersion: Literal[1]
    type: Literal["note-board"]
    collection: Slug
    lanes: Annotated[list[BoardLane], Field(min_length=1, max_length=4)]

    @model_validator(mode="after")
    def unique_lanes(self):
        if len({lane.id for lane in self.lanes}) != len(self.lanes):
            raise ValueError("Board lane IDs must be unique.")
        return self


def board_module(document: dict) -> BoardModule | None:
    if "hostVersion" not in document:
        return None
    if type(document["hostVersion"]) is not int:
        raise ValueError("hostVersion must be an integer.")
    return BoardModule.model_validate(document)


class HostedModule(RegistryRequest):
    installation_id: UUID
    version_id: UUID
    module_id: Slug
    title: Title
    lanes: list[BoardLane]
    can_write: bool


class HostedModulePage(RegistryRequest):
    items: list[HostedModule]
    next_cursor: UUID | None


class BoardNote(RegistryRequest):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    body: Annotated[str, StringConstraints(max_length=1000)] = ""
    lane: Slug
