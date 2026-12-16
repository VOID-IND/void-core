"""Validate the bounded JSON Schema profile supported by extension storage."""

from functools import lru_cache
import json

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import JsonValue

MAX_RECORD_BYTES = 16 * 1024
MAX_SCHEMA_BYTES = 32 * 1024
DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
ALLOWED_KEYWORDS = frozenset({
    "$schema", "title", "description", "type", "properties", "required", "additionalProperties",
    "items", "minItems", "maxItems", "minLength", "maxLength", "minimum", "maximum",
    "uniqueItems", "multipleOf", "exclusiveMinimum", "exclusiveMaximum", "enum", "const", "minProperties", "maxProperties",
})


def canonical_json(document: object) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def json_object(raw: bytes) -> dict[str, JsonValue]:
    def unique(pairs: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("JSON contains duplicate fields.")
        return fields

    def check_values(value: JsonValue, depth: int = 0) -> None:
        if depth > 24:
            raise ValueError("JSON exceeds the maximum nesting depth.")
        if isinstance(value, str):
            value.encode("utf-8")
            if "\x00" in value:
                raise ValueError("JSON strings cannot contain NUL characters.")
        elif isinstance(value, dict):
            for key, child in value.items():
                check_values(key, depth + 1)
                check_values(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                check_values(child, depth + 1)

    try:
        result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if not isinstance(result, dict):
            raise ValueError("A JSON object is required.")
        check_values(result)
        return result
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("The document must be valid bounded UTF-8 JSON.") from exc


@lru_cache(maxsize=128)
def collection_validator(raw: bytes) -> Draft202012Validator:
    if len(raw) > MAX_SCHEMA_BYTES:
        raise ValueError("Collection schema exceeds 32 KiB.")
    schema = json_object(raw)
    if schema.get("type") != "object":
        raise ValueError("A collection schema must declare an object root.")
    remaining_nodes = 256

    def check_profile(node: JsonValue, depth: int) -> None:
        nonlocal remaining_nodes
        remaining_nodes -= 1
        if not isinstance(node, dict) or depth > 12 or remaining_nodes < 0:
            raise ValueError("Collection schema exceeds the supported structure.")
        if node.keys() - ALLOWED_KEYWORDS or node.get("$schema", DRAFT_2020_12) != DRAFT_2020_12:
            raise ValueError("Collection schema contains an unsupported keyword or dialect.")
        if node.get("uniqueItems") is True and not (type(node.get("maxItems")) is int and 0 <= node["maxItems"] <= 128):
            raise ValueError("uniqueItems requires maxItems at most 128.")
        if "multipleOf" in node and type(node["multipleOf"]) is not int:
            raise ValueError("multipleOf must be an integer.")
        properties = node.get("properties", {})
        if not isinstance(properties, dict):
            raise ValueError("Schema properties must be an object.")
        for child in properties.values():
            check_profile(child, depth + 1)
        if "items" in node:
            check_profile(node["items"], depth + 1)
        if "additionalProperties" in node and not isinstance(node["additionalProperties"], bool):
            raise ValueError("additionalProperties must be a boolean in collection schemas.")
        if "enum" in node and (
            not isinstance(node["enum"], list)
            or len(node["enum"]) > 64
            or any(isinstance(value, (dict, list)) for value in node["enum"])
        ):
            raise ValueError("Collection schema enums support up to 64 scalar values.")
        if isinstance(node.get("const"), (dict, list)):
            raise ValueError("Collection schema const must be a scalar value.")

    check_profile(schema, 0)
    canonical_json(schema)
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ValueError("Collection schema does not satisfy Draft 2020-12.") from exc
    return Draft202012Validator(schema)


def validate_record(raw: bytes, schema: bytes) -> tuple[dict[str, JsonValue], int]:
    data = json_object(raw)
    size_bytes = len(canonical_json(data))
    if size_bytes > MAX_RECORD_BYTES:
        raise ValueError("Record exceeds the 16 KiB limit.")
    error = next(collection_validator(schema).iter_errors(data), None)
    if error is not None:
        # Error messages can include submitted values. Report only the failed rule.
        raise ValueError(f"Record violates the collection schema ({error.validator}).")
    return data, size_bytes
