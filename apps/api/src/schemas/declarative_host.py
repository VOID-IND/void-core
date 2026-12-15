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


class SandboxModule(RegistryRequest):
    hostVersion: Literal[1]
    type: Literal["sandbox-worker"]
    collection: Slug
    script: Annotated[str, StringConstraints(min_length=1, max_length=32 * 1024)]

    @model_validator(mode="after")
    def bound_script(self):
        if not self.script.strip() or len(self.script.encode("utf-8")) > 32 * 1024:
            raise ValueError("Worker script must be nonempty and at most 32 KiB.")
        return self


ModuleDescriptor = Annotated[BoardModule | WhiteboardModule | SandboxModule, Field(discriminator="type")]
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
    type: Literal["note-board", "whiteboard", "sandbox-worker", "app"]
    installation_revision: int
    lattice_enabled: bool = False
    can_write: bool
    # Set for code apps (`type: "app"`): the frame verifies the package against this digest before running it.
    app_id: str | None = None
    app_version: str | None = None
    artifact_digest: str | None = None


class SandboxSource(RegistryRequest):
    script: str
    can_write: bool


class HostedModulePage(RegistryRequest):
    items: list[HostedModule]
    next_cursor: UUID | None


class BoardNote(RegistryRequest):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    body: Annotated[str, StringConstraints(max_length=1000)] = ""
    lane: Slug


Coordinate = Annotated[int | float, Field(ge=-1000000, le=1000000)]
Color = Annotated[str, StringConstraints(max_length=32)]


class StrokePoint(RegistryRequest):
    x: Coordinate
    y: Coordinate


class BoardViewport(RegistryRequest):
    scrollX: Coordinate | None = None
    scrollY: Coordinate | None = None
    zoom: float | None = Field(None, ge=0.1, le=10)
    gridEnabled: bool | None = None
    viewBackgroundColor: Color | None = None


class WhiteboardElement(RegistryRequest):
    kind: Literal["rectangle", "ellipse", "text", "line", "arrow", "diamond", "freedraw"]
    id: Annotated[str, StringConstraints(max_length=64)] | None = None
    strokeColor: Color | None = None
    backgroundColor: Color | None = None
    fillStyle: Literal["solid", "hachure", "cross-hatch"] | None = None
    strokeWidth: float | None = Field(None, ge=1, le=16)
    strokeStyle: Literal["solid", "dashed", "dotted"] | None = None
    roughness: float | None = Field(None, ge=0, le=3)
    opacity: float | None = Field(None, ge=0, le=100)
    fontSize: float | None = Field(None, ge=8, le=96)
    fontFamily: Literal["sans", "mono", "hand"] | None = None
    roundness: bool | None = None
    angle: float | None = Field(None, ge=-360, le=360)
    locked: bool | None = None
    points: list[StrokePoint] | None = Field(None, max_length=250)
    x: Coordinate
    y: Coordinate
    x2: Coordinate
    y2: Coordinate
    text: Annotated[str, StringConstraints(max_length=500)]


class Whiteboard(RegistryRequest):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    appState: BoardViewport | None = None
    elements: Annotated[list[WhiteboardElement], Field(max_length=200)]


class AppRuntimeModule(RegistryRequest):
    """Marker descriptor for a module rendered by a code app's own bundle."""
    type: Literal["app"] = "app"
