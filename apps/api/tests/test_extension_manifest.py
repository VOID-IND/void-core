import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.schemas.extension_manifest import (
    MAX_MANIFEST_BYTES,
    extension_manifest_json_schema,
    parse_extension_manifest,
    validate_extension_manifest,
)

SPEC_DIR = Path(__file__).resolve().parents[3] / "packages" / "app-specification"
EXAMPLE = SPEC_DIR / "examples" / "notes.manifest.json"


@pytest.fixture
def document():
    return json.loads(EXAMPLE.read_bytes())


def test_public_schema_matches_server_model():
    assert json.loads((SPEC_DIR / "manifest-v1.schema.json").read_bytes()) == (
        extension_manifest_json_schema()
    )


def test_manifest_discovers_allowed_contributions_and_permissions():
    manifest = parse_extension_manifest(EXAMPLE.read_bytes(), platform_api_version="1.0.0")
    assert manifest.id == "examples.notes"
    assert {module.type for module in manifest.modules} == {"workspace.page", "project.tab"}
    assert "projects:read" in manifest.permissions.scopes
    assert manifest.storage.collections[0].schemaPath == "schemas/note.json"


def test_manifest_without_tools_preserves_its_canonical_document(document):
    original = validate_extension_manifest(document, platform_api_version="1.0.0")
    assert original.canonical_document() == document
    assert validate_extension_manifest({**document, "tools": []}, platform_api_version="1.0.0").canonical_document() == document
    assert validate_extension_manifest(
        {**document, "knowledgeProviders": []}, platform_api_version="1.0.0",
    ).canonical_document() == document


def test_knowledge_provider_requires_consent_and_its_declared_collection(document):
    provider = {"id": "notes", "title": "Workspace notes", "collection": "notes"}
    document["modules"] = []
    document["knowledgeProviders"] = [provider]
    with pytest.raises(ValidationError, match="knowledge:read"):
        validate_extension_manifest(document, platform_api_version="1.0.0")
    document["permissions"]["scopes"] = ["knowledge:read", "storage:read"]
    collection = document["storage"]["collections"][0]["name"]
    provider["collection"] = "unrelated"
    with pytest.raises(ValidationError, match="a declared collection"):
        validate_extension_manifest(document, platform_api_version="1.0.0")
    provider["collection"] = collection
    parsed = validate_extension_manifest(document, platform_api_version="1.0.0")
    assert parsed.canonical_document() == document


@pytest.mark.parametrize("invalid_retrieval", [
    {"version": 2},
    {"version": True},
    {"kind": "external.http"},
    {"textField": "items[*].text"},
    {"moduleId": "undeclared-surface"},
])
def test_intelligence_rejects_unsupported_provider_descriptors(document, invalid_retrieval):
    document["permissions"]["scopes"].extend(["knowledge:read", "intelligence:read"])
    document["knowledgeProviders"] = [{
        "id": "notes", "title": "Notes", "collection": document["storage"]["collections"][0]["name"],
        "retrieval": {
            "version": 1, "kind": "storage.collection", "moduleId": document["modules"][0]["id"],
            "titleField": "title", "textField": "body", **invalid_retrieval,
        },
    }]
    with pytest.raises(ValidationError):
        validate_extension_manifest(document, platform_api_version="1.0.0")


def test_tool_metadata_requires_explicit_scope_and_unique_ids(document):
    tool = {"id": "find-notes", "title": "Find notes", "description": "Find matching notes."}
    document["tools"] = [tool]
    with pytest.raises(ValidationError, match="tools:discover"):
        validate_extension_manifest(document, platform_api_version="1.0.0")
    document["permissions"]["scopes"].append("tools:discover")
    assert validate_extension_manifest(document, platform_api_version="1.0.0").tools[0].id == tool["id"]
    document["tools"] = [tool, tool]
    with pytest.raises(ValidationError, match="tool IDs must be unique"):
        validate_extension_manifest(document, platform_api_version="1.0.0")
    document["tools"] = [{**tool, "entry": "https://example.com/handler"}]
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        validate_extension_manifest(document, platform_api_version="1.0.0")


@pytest.mark.parametrize("host", ["0.9.9", "2.0.0", "2.0.1"])
def test_rejects_incompatible_hosts(document, host):
    with pytest.raises(ValueError, match="does not support"):
        validate_extension_manifest(document, platform_api_version=host)


def test_compatibility_uses_numeric_versions(document):
    document["platformApi"] = {"minimum": "1.9.0", "maximumExclusive": "1.11.0"}
    validate_extension_manifest(document, platform_api_version="1.10.0")
    with pytest.raises(ValueError, match="host API version"):
        validate_extension_manifest(document, platform_api_version="1.10.0-dev")


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("manifestVersion", True, "integer"),
        ("manifestVersion", 2, "Input should be 1"),
        ("version", "01.0.0", "pattern"),
        ("runtime", {"type": "managed"}, "declarative"),
        ("namespace", "void", "reserved"),
        ("id", "other.notes", "declared namespace"),
        ("dependencies", ["other.app"], "Extra inputs are not permitted"),
        ("platformApi", {"minimum": "2.0.0", "maximumExclusive": "1.0.0"}, "must be lower"),
        ("permissions", {"scopes": ["files:write"]}, "Input should be"),
        ("permissions", {"scopes": ["projects:read"], "network": {}}, "Extra inputs are not permitted"),
        ("permissions", {"scopes": ["storage:read"]}, "project.tab requires projects:read"),
        ("permissions", {"scopes": ["projects:read"]}, "storage scopes and collection"),
        ("permissions", {"scopes": ["projects:read", "projects:read"]}, "must be unique"),
    ],
)
def test_invalid_declarations(document, field, value, message):
    document[field] = value
    with pytest.raises(ValidationError, match=message):
        validate_extension_manifest(document, platform_api_version="1.0.0")


@pytest.mark.parametrize(
    "path",
    [
        "../ui/home.json",
        "https://example.test/ui/home.json",
        "ui/a/../home.json",
        "ui/%2e%2e/home.json",
        "ui/home.js",
        "ui/home.json\n",
        "ui\\home.json",
        "ui//home.json",
    ],
)
def test_rejects_invalid_ui_paths(document, path):
    document["modules"][0]["entry"] = path
    with pytest.raises(ValidationError, match="pattern"):
        validate_extension_manifest(document, platform_api_version="1.0.0")


def test_rejects_invalid_storage_paths(document):
    document["storage"]["collections"][0]["schemaPath"] = "ui/note.json"
    with pytest.raises(ValidationError, match="pattern"):
        validate_extension_manifest(document, platform_api_version="1.0.0")


def test_rejects_unsupported_contribution(document):
    document["modules"][0]["type"] = "ai.tool"
    with pytest.raises(ValidationError, match="workspace.page"):
        validate_extension_manifest(document, platform_api_version="1.0.0")


def test_rejects_duplicate_module_ids(document):
    document["modules"][1]["id"] = document["modules"][0]["id"]
    with pytest.raises(ValidationError, match="module IDs must be unique"):
        validate_extension_manifest(document, platform_api_version="1.0.0")


def test_rejects_duplicate_collection_names(document):
    document["storage"]["collections"] *= 2
    with pytest.raises(ValidationError, match="collection names must be unique"):
        validate_extension_manifest(document, platform_api_version="1.0.0")


def test_accepts_workspace_page_without_permissions_or_storage(document):
    document["modules"] = document["modules"][:1]
    document["permissions"]["scopes"] = []
    document["storage"]["collections"] = []
    validate_extension_manifest(document, platform_api_version="1.0.0")


@pytest.mark.parametrize(
    "raw,message",
    [
        (b'{"nested":{"x":1,"x":2}}', "duplicate fields"),
        (b'{"input":NaN}', "non-JSON"),
        (b'{"input":"\xff"}', "UTF-8 JSON"),
        (b"[" * 2_000, "valid UTF-8 JSON"),
        (b" " * (MAX_MANIFEST_BYTES + 1), "64 KiB"),
    ],
)
def test_rejects_unsafe_json_before_validation(raw, message):
    with pytest.raises(ValueError, match=message):
        parse_extension_manifest(raw, platform_api_version="1.0.0")
