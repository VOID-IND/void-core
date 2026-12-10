"""Verify the bounded declarative VOID package without extracting its members."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import stat
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as CompressionError

from pydantic import ValidationError

from src.schemas.extension_manifest import parse_extension_manifest

MAX_ARTIFACT_BYTES = 512 * 1024
MAX_MEMBER_BYTES = 256 * 1024
MAX_EXPANDED_BYTES = 2 * 1024 * 1024


def canonical_json(document: object) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


@dataclass(frozen=True)
class VerifiedArtifact:
    digest: str
    storage_digest: str


def _json_object(raw: bytes) -> dict:
    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("Duplicate keys in artifact JSON.")
        return fields

    payload = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if not isinstance(payload, dict):
        raise ValueError("Artifact UI and schema files must be JSON objects.")
    return payload


def verify_artifact(
    raw: bytes, expected_digest: str, manifest_digest: str, platform_api_version: str
) -> VerifiedArtifact:
    if not raw or len(raw) > MAX_ARTIFACT_BYTES:
        raise ValueError("Artifact must be at most 512 KiB.")
    digest = sha256(raw).hexdigest()
    if digest != expected_digest:
        raise ValueError("Artifact SHA-256 does not match the supplied digest.")

    try:
        with ZipFile(BytesIO(raw)) as archive:
            entries = archive.infolist()
            # Manifest v1 has at most 16 module and 16 schema files, plus the manifest.
            if len(entries) > 33 or sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES:
                raise ValueError("Artifact exceeds its member or expanded size limit.")
            names = set()
            for entry in entries:
                kind = stat.S_IFMT(entry.external_attr >> 16)
                if (
                    entry.orig_filename != entry.filename or entry.is_dir()
                    or kind not in (0, stat.S_IFREG) or entry.flag_bits & 1
                    or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                    or entry.file_size > MAX_MEMBER_BYTES
                    or entry.filename in names
                ):
                    raise ValueError("Artifact contains a duplicate or unsupported member.")
                names.add(entry.filename)

            if "manifest.json" not in names:
                raise ValueError("Artifact requires manifest.json.")
            manifest = parse_extension_manifest(
                archive.read("manifest.json"), platform_api_version=platform_api_version
            )
            if sha256(canonical_json(manifest.model_dump(mode="json"))).hexdigest() != manifest_digest:
                raise ValueError("Artifact manifest does not match the published release.")

            schema_paths = {collection.schemaPath for collection in manifest.storage.collections}
            expected = {"manifest.json", *schema_paths, *(module.entry for module in manifest.modules)}
            if names != expected:
                raise ValueError("Artifact members must exactly match the manifest-declared paths.")

            collection_schemas = {}
            for filename in sorted(expected - {"manifest.json"}):
                document = canonical_json(_json_object(archive.read(filename)))
                if filename in schema_paths:
                    collection_schemas[filename] = sha256(document).hexdigest()
            storage_contract = {
                "collections": sorted(
                    (collection.model_dump(mode="json") for collection in manifest.storage.collections),
                    key=lambda collection: collection["name"],
                ),
                "files": collection_schemas,
            }
            return VerifiedArtifact(digest=digest, storage_digest=sha256(canonical_json(storage_contract)).hexdigest())
    except ValidationError as exc:
        raise ValueError("Artifact contains an invalid manifest.") from exc
    except (BadZipFile, CompressionError, UnicodeError, RecursionError, OverflowError, EOFError) as exc:
        raise ValueError("Artifact must be a valid declarative ZIP package.") from exc
