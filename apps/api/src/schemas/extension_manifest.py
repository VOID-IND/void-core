"""Validation contract for declarative VOID extension manifests."""

import json
import re
from typing import Annotated, Literal, NoReturn, Self

from pydantic import (
    AfterValidator, BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, StringConstraints, field_validator,
    model_serializer, model_validator,
)

MAX_MANIFEST_BYTES = 64 * 1024
IDENTIFIER = r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*"
VERSION_PART = r"(?:0|[1-9][0-9]{0,8})"
VERSION_PATTERN = rf"^{VERSION_PART}\.{VERSION_PART}\.{VERSION_PART}$"
ARTIFACT_PART = r"[a-z0-9]+(?:[-_][a-z0-9]+)*"
RESERVED_NAMESPACES = frozenset({"void", "void-core", "system", "internal"})

Slug = Annotated[str, StringConstraints(pattern=rf"^{IDENTIFIER}$", max_length=40)]
AppId = Annotated[str, StringConstraints(pattern=rf"^{IDENTIFIER}\.{IDENTIFIER}$", max_length=81)]
ReleaseVersion = Annotated[str, StringConstraints(pattern=VERSION_PATTERN)]
UiPath = Annotated[
    str, StringConstraints(pattern=rf"^ui/(?:{ARTIFACT_PART}/)*{ARTIFACT_PART}\.json$", max_length=180)
]
SchemaPath = Annotated[
    str, StringConstraints(pattern=rf"^schemas/(?:{ARTIFACT_PART}/)*{ARTIFACT_PART}\.json$", max_length=180)
]
AppScriptPath = Annotated[
    str, StringConstraints(pattern=rf"^app/(?:{ARTIFACT_PART}/)*{ARTIFACT_PART}\.js$", max_length=180)
]
AppStylePath = Annotated[
    str, StringConstraints(pattern=rf"^app/(?:{ARTIFACT_PART}/)*{ARTIFACT_PART}\.css$", max_length=180)
]
# Hosts at or above this platform API version can run `runtime.type: "sandbox"` packages.
SANDBOX_RUNTIME_MINIMUM = "1.1.0"


def _database_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("text must not contain a NUL character")
    return value


Title = Annotated[
    str, StringConstraints(min_length=1, max_length=80, pattern=r"\S"), AfterValidator(_database_text)
]
Scope = Literal[
    "workspaces:read", "projects:read", "storage:read", "storage:write", "tools:discover", "tools:invoke",
    "knowledge:read", "intelligence:read", "lattice:read",
]
MAX_SCOPES = 8
RecordField = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z_][a-zA-Z0-9_-]{0,63}$")]
Description = Annotated[
    str, StringConstraints(min_length=1, max_length=400, pattern=r"\S"), AfterValidator(_database_text)
]


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _unique(values: list[str], label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"{label} must be unique")


class ManifestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class PlatformCompatibility(ManifestModel):
    minimum: ReleaseVersion
    maximumExclusive: ReleaseVersion

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        if _version_tuple(self.minimum) >= _version_tuple(self.maximumExclusive):
            raise ValueError("minimum must be lower than maximumExclusive")
        return self


class Contribution(ManifestModel):
    id: Slug
    type: Literal["workspace.page", "project.tab"]
    title: Title
    # Declarative modules point at a Core-rendered descriptor. Sandbox modules render the app bundle instead.
    entry: UiPath | None = None


class ToolOperation(ManifestModel):
    type: Literal["storage.count"]
    collection: Slug


class ToolContribution(ManifestModel):
    id: Slug
    title: Title
    description: Description
    operation: ToolOperation | None = None

    @model_serializer(mode="wrap")
    def serialize_tool(self, handler: SerializerFunctionWrapHandler):
        document = handler(self)
        if self.operation is None:
            document.pop("operation", None)
        return document


class CollectionKnowledgeV1(ManifestModel):
    version: Literal[1]
    kind: Literal["storage.collection"]
    moduleId: Slug
    titleField: RecordField
    textField: RecordField
    listItemField: RecordField | None = None
    eligibleField: RecordField | None = None

    @field_validator("version", mode="before")
    @classmethod
    def check_version_type(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("knowledge retrieval version must be an integer")
        return value


class KnowledgeProvider(ManifestModel):
    id: Slug
    title: Title
    collection: Slug
    retrieval: CollectionKnowledgeV1 | None = None

    @model_serializer(mode="wrap")
    def serialize_provider(self, handler: SerializerFunctionWrapHandler):
        document = handler(self)
        if self.retrieval is None:
            document.pop("retrieval", None)
        return document


class Permissions(ManifestModel):
    scopes: Annotated[list[Scope], Field(max_length=MAX_SCOPES, json_schema_extra={"uniqueItems": True})]

    @field_validator("scopes")
    @classmethod
    def check_unique_scopes(cls, scopes: list[Scope]) -> list[Scope]:
        _unique(scopes, "permission scopes")
        return scopes


class Collection(ManifestModel):
    name: Slug
    schemaPath: SchemaPath
    schemaVersion: Annotated[int, Field(ge=1, le=2_147_483_647)]


class Storage(ManifestModel):
    collections: Annotated[list[Collection], Field(max_length=16)]

    @field_validator("collections")
    @classmethod
    def check_unique_names(cls, collections: list[Collection]) -> list[Collection]:
        _unique([collection.name for collection in collections], "collection names")
        return collections


class DeclarativeRuntime(ManifestModel):
    type: Literal["declarative"]


class SandboxRuntime(ManifestModel):
    """A publisher-built browser bundle that Core runs in an isolated, network-less frame."""
    type: Literal["sandbox"]
    entry: AppScriptPath
    styles: AppStylePath | None = None


Runtime = Annotated[DeclarativeRuntime | SandboxRuntime, Field(discriminator="type")]


class ElementProvider(ManifestModel):
    version: Literal[1]

    @field_validator("version", mode="before")
    @classmethod
    def validate_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("VEP version must be an integer")
        return value

    moduleId: Slug
    collection: Slug
    type: Slug
    primitive: Literal["visual", "document", "entity", "dataset"]
    titleField: RecordField


class ExtensionManifest(ManifestModel):
    manifestVersion: Literal[1]
    id: AppId
    publisher: Slug
    namespace: Slug
    name: Title
    description: Description
    version: ReleaseVersion
    platformApi: PlatformCompatibility
    modules: Annotated[list[Contribution], Field(max_length=16)]
    tools: Annotated[list[ToolContribution], Field(max_length=16)] = Field(default_factory=list)
    elements: Annotated[list[ElementProvider], Field(max_length=8)] = Field(default_factory=list)
    knowledgeProviders: Annotated[list[KnowledgeProvider], Field(max_length=16)] = Field(default_factory=list)
    permissions: Permissions
    runtime: Runtime
    storage: Storage

    @property
    def is_sandbox(self) -> bool:
        return isinstance(self.runtime, SandboxRuntime)

    def package_paths(self) -> set[str]:
        """Every member a package for this manifest must contain, besides manifest.json."""
        paths = {collection.schemaPath for collection in self.storage.collections}
        paths.update(module.entry for module in self.modules if module.entry is not None)
        if isinstance(self.runtime, SandboxRuntime):
            paths.add(self.runtime.entry)
            if self.runtime.styles is not None:
                paths.add(self.runtime.styles)
        return paths

    def canonical_document(self) -> dict:
        """Keep omitted optional declarations out of immutable v1 digests."""
        exclude = {key for key in ("tools", "knowledgeProviders", "elements") if not getattr(self, key)}
        return self.model_dump(mode="json", exclude_none=True, exclude=exclude)

    @field_validator("manifestVersion", mode="before")
    @classmethod
    def check_version_type(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("manifestVersion must be an integer")
        return value

    @field_validator("namespace")
    @classmethod
    def check_namespace(cls, namespace: str) -> str:
        if namespace in RESERVED_NAMESPACES:
            raise ValueError("namespace is reserved for the platform")
        return namespace

    @model_validator(mode="after")
    def check_declarations(self) -> Self:
        if isinstance(self.runtime, SandboxRuntime):
            if any(module.entry is not None for module in self.modules):
                raise ValueError("sandbox modules render the app bundle and must not declare an entry")
            if not self.modules:
                raise ValueError("a sandbox app requires at least one module")
            if _version_tuple(self.platformApi.minimum) < _version_tuple(SANDBOX_RUNTIME_MINIMUM):
                raise ValueError(f"sandbox apps require platformApi.minimum of at least {SANDBOX_RUNTIME_MINIMUM}")
        elif any(module.entry is None for module in self.modules):
            raise ValueError("declarative modules require an entry")
        if self.id.partition(".")[0] != self.namespace:
            raise ValueError("application ID must begin with its declared namespace")
        if len(self.id.partition(".")[2]) > 40:
            raise ValueError("application name in the ID must be at most 40 characters")
        _unique([module.id for module in self.modules], "module IDs")
        _unique([tool.id for tool in self.tools], "tool IDs")
        _unique([provider.id for provider in self.knowledgeProviders], "knowledge provider IDs")
        if not self.modules and not self.tools and not self.knowledgeProviders:
            raise ValueError("a release requires a module, tool or knowledge provider")
        scopes = self.permissions.scopes
        names = {collection.name for collection in self.storage.collections}
        _unique([item.moduleId for item in self.elements], "element modules")
        if bool(self.elements) != ("lattice:read" in scopes):
            raise ValueError("elements require explicit lattice:read consent")
        modules = {module.id: module for module in self.modules}
        bindings = {(modules[item.moduleId].type, item.collection)
                    for item in self.elements if item.moduleId in modules}
        if len(bindings) != len(self.elements):
            raise ValueError("each storage partition must have one element mapping")
        for item in self.elements:
            module = modules.get(item.moduleId)
            if not module or item.collection not in names or "storage:read" not in scopes:
                raise ValueError("elements require a module and a readable collection")
            if module.type == "project.tab" and "projects:read" not in scopes:
                raise ValueError("project elements require projects:read")
        if bool(self.knowledgeProviders) != ("knowledge:read" in scopes):
            raise ValueError("knowledge providers and knowledge:read must be used together")
        if self.knowledgeProviders and (
            "storage:read" not in scopes or any(provider.collection not in names for provider in self.knowledgeProviders)
        ):
            raise ValueError("knowledge providers require storage:read and a declared collection")
        retrievals = [provider.retrieval for provider in self.knowledgeProviders if provider.retrieval is not None]
        if bool(retrievals) != ("intelligence:read" in scopes):
            raise ValueError("versioned retrieval and intelligence:read must be used together")
        module_ids = {module.id for module in self.modules}
        if any(retrieval.moduleId not in module_ids for retrieval in retrievals):
            raise ValueError("versioned retrieval requires a declared module")
        if bool(self.tools) != ("tools:discover" in scopes):
            raise ValueError("tool declarations and tools:discover must be used together")
        operations = [tool.operation for tool in self.tools if tool.operation is not None]
        if bool(operations) != ("tools:invoke" in scopes):
            raise ValueError("tool operations and tools:invoke must be used together")
        if operations:
            if "storage:read" not in scopes or any(operation.collection not in names for operation in operations):
                raise ValueError("storage.count requires storage:read and a declared collection")
        if any(module.type == "project.tab" for module in self.modules) and "projects:read" not in scopes:
            raise ValueError("project.tab requires projects:read")
        storage_scopes = any(scope in scopes for scope in ("storage:read", "storage:write"))
        if storage_scopes != bool(self.storage.collections):
            raise ValueError("storage scopes and collection declarations must be used together")
        return self


def validate_extension_manifest(document: object, *, platform_api_version: str) -> ExtensionManifest:
    """Validate a parsed manifest against an explicit host API version."""
    if not re.fullmatch(VERSION_PATTERN, platform_api_version):
        raise ValueError("host API version must be a numeric major.minor.patch release")
    manifest = ExtensionManifest.model_validate(document)
    host = _version_tuple(platform_api_version)
    compatibility = manifest.platformApi
    if not _version_tuple(compatibility.minimum) <= host < _version_tuple(compatibility.maximumExclusive):
        raise ValueError("manifest does not support the supplied host API version")
    return manifest


def _reject_duplicate_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    for key in fields:
        key.encode("utf-8")
    if len(fields) != len(pairs):
        raise ValueError("manifest JSON contains duplicate fields")
    return fields


def _reject_non_json_number(_value: str) -> NoReturn:
    raise ValueError("manifest JSON contains a non-JSON numeric value")


def parse_extension_manifest(raw: bytes, *, platform_api_version: str) -> ExtensionManifest:
    """Decode bounded UTF-8 JSON before applying semantic validation."""
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError("manifest exceeds 64 KiB")
    try:
        document = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_fields,
            parse_constant=_reject_non_json_number,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("manifest must be a valid UTF-8 JSON document") from exc
    return validate_extension_manifest(document, platform_api_version=platform_api_version)


def extension_manifest_json_schema() -> dict[str, object]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **ExtensionManifest.model_json_schema(),
    }
