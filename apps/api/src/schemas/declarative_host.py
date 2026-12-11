"""Allowlisted descriptors for Core-rendered application modules."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, TypeAdapter, model_validator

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


class WhiteboardModule(RegistryRequest):
    hostVersion: Literal[1]
    type: Literal["whiteboard"]
    collection: Slug


ModuleDescriptor = Annotated[BoardModule | WhiteboardModule, Field(discriminator="type")]
descriptor_adapter = TypeAdapter(ModuleDescriptor)


def board_module(document: dict) -> ModuleDescriptor | None:
    if "hostVersion" not in document:
        return None
    if type(document["hostVersion"]) is not int:
        raise ValueError("hostVersion must be an integer.")
    return descriptor_adapter.validate_python(document)


class HostedModule(RegistryRequest):
    installation_id: UUID
    version_id: UUID
    module_id: Slug
    title: Title
    lanes: list[BoardLane]
    type: Literal["note-board", "whiteboard"]
    can_write: bool


class HostedModulePage(RegistryRequest):
    items: list[HostedModule]
    next_cursor: UUID | None


class BoardNote(RegistryRequest):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    body: Annotated[str, StringConstraints(max_length=1000)] = ""
    lane: Slug


Coordinate = Annotated[int, Field(strict=True, ge=0, le=1000)]


class WhiteboardElement(RegistryRequest):
    kind: Literal["rectangle", "ellipse", "text", "line", "arrow"]
    x: Coordinate
    y: Coordinate
    x2: Coordinate
    y2: Coordinate
    text: Annotated[str, StringConstraints(max_length=80)]


class Whiteboard(RegistryRequest):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    elements: Annotated[list[WhiteboardElement], Field(max_length=40)]
