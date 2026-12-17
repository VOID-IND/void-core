"""Verify the bounded VOID package without extracting its members."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import stat
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as CompressionError

from pydantic import ValidationError

from src.schemas.declarative_host import ModuleDescriptor, SandboxModule, board_module
from src.schemas.extension_manifest import MAX_MANIFEST_BYTES, ExtensionManifest, parse_extension_manifest
from src.services.extension_storage_schema import canonical_json, collection_validator, json_object

# Declarative packages: JSON descriptors and schemas only.
MAX_ARTIFACT_BYTES = 512 * 1024
MAX_MEMBER_BYTES = 256 * 1024
MAX_EXPANDED_BYTES = 2 * 1024 * 1024
# Sandbox (code) packages built with @void-platform/cli. The compressed ceiling keeps uploads and downloads under
# the 4.5 MB serverless body limit; the bundle ceilings apply to uncompressed bytes.
MAX_APP_ARTIFACT_BYTES = 4 * 1024 * 1024
MAX_APP_SCRIPT_BYTES = 5 * 1024 * 1024
MAX_APP_STYLE_BYTES = 1024 * 1024
MAX_APP_EXPANDED_BYTES = 8 * 1024 * 1024
# Upload endpoints accept the larger ceiling and then apply the runtime-specific limit after reading the manifest.
MAX_UPLOAD_BYTES = MAX_APP_ARTIFACT_BYTES


def member_limit(path: str) -> int:
    if path == "app/tools.js":
        return 1024 * 1024
    if path.startswith("app/") and path.endswith(".js"):
        return MAX_APP_SCRIPT_BYTES
    if path.startswith("app/") and path.endswith(".css"):
        return MAX_APP_STYLE_BYTES
    return MAX_MEMBER_BYTES


def artifact_limit(manifest: ExtensionManifest) -> int:
    return MAX_APP_ARTIFACT_BYTES if manifest.is_sandbox else MAX_ARTIFACT_BYTES


def expanded_limit(manifest: ExtensionManifest) -> int:
    return MAX_APP_EXPANDED_BYTES if manifest.is_sandbox else MAX_EXPANDED_BYTES


@dataclass(frozen=True)
class VerifiedArtifact:
    digest: str
    storage_digest: str


def load_collection_schemas(payload: bytes, paths: set[str]) -> dict[str, bytes]:
    """Read schemas from previously verified, pinned bytes."""
    try:
        with ZipFile(BytesIO(payload)) as archive:
            schemas = {path: archive.read(path) for path in paths}
    except (BadZipFile, CompressionError, EOFError, KeyError) as exc:
        raise ValueError("Pinned artifact collection schema is unavailable.") from exc
    for raw in schemas.values():
        collection_validator(raw)
    return schemas


def read_board_modules(payload: bytes, paths: set[str]) -> dict[str, ModuleDescriptor]:
    modules = {}
    try:
        with ZipFile(BytesIO(payload)) as archive:
            for path in paths:
                parsed = board_module(json_object(archive.read(path)))
                if parsed is not None:
                    modules[path] = parsed
    except (BadZipFile, CompressionError, EOFError, KeyError, ValueError) as exc:
        raise ValueError("Pinned artifact module is unavailable or unsupported.") from exc
    return modules


def _package_members(archive: ZipFile) -> set[str]:
    entries = archive.infolist()
    # Manifest v1 has at most 16 module and 16 schema files, plus the manifest.
    # 16 module and 16 schema files plus the manifest, or schemas, manifest and two bundle files for code apps.
    if len(entries) > 33 or sum(entry.file_size for entry in entries) > MAX_APP_EXPANDED_BYTES:
        raise ValueError("Artifact exceeds its member or expanded size limit.")
    names = set()
    for entry in entries:
        kind = stat.S_IFMT(entry.external_attr >> 16)
        if (
            entry.orig_filename != entry.filename or entry.is_dir()
            or kind not in (0, stat.S_IFREG) or entry.flag_bits & 1
            or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
            or entry.file_size > member_limit(entry.filename)
            or entry.filename in names
        ):
            raise ValueError("Artifact contains a duplicate or unsupported member.")
        names.add(entry.filename)

    return names


def _manifest_from_archive(archive: ZipFile, platform_api_version: str) -> ExtensionManifest:
    if "manifest.json" not in archive.namelist():
        raise ValueError("Artifact requires manifest.json.")
    if archive.getinfo("manifest.json").file_size > MAX_MANIFEST_BYTES:
        raise ValueError("Artifact manifest exceeds 64 KiB.")
    return parse_extension_manifest(archive.read("manifest.json"), platform_api_version=platform_api_version)


def _check_runtime_limits(raw: bytes, archive: ZipFile, manifest: ExtensionManifest) -> None:
    if len(raw) > artifact_limit(manifest):
        raise ValueError(f"Artifact must be at most {artifact_limit(manifest) // 1024} KiB.")
    if sum(entry.file_size for entry in archive.infolist()) > expanded_limit(manifest):
        raise ValueError("Artifact exceeds its expanded size limit.")


def read_package_manifest(raw: bytes, platform_api_version: str) -> ExtensionManifest:
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Artifact must be at most 4 MiB.")
    try:
        with ZipFile(BytesIO(raw)) as archive:
            _package_members(archive)
            manifest = _manifest_from_archive(archive, platform_api_version)
            _check_runtime_limits(raw, archive, manifest)
            return manifest
    except ValidationError as exc:
        raise ValueError("Artifact contains an invalid manifest.") from exc
    except (BadZipFile, CompressionError, UnicodeError, RecursionError, OverflowError, EOFError) as exc:
        raise ValueError("Artifact must be a valid declarative ZIP package.") from exc


def verify_artifact(
    raw: bytes, expected_digest: str, manifest_digest: str | None, platform_api_version: str, *,
    allow_sandbox: bool = False, allow_app: bool = False,
) -> VerifiedArtifact:
    """Verify a package. `manifest_digest` is None only for unreviewed dev sessions, which have no release."""
    return verify_package(
        raw, expected_digest, manifest_digest, platform_api_version, allow_sandbox=allow_sandbox, allow_app=allow_app,
    )[1]


def verify_package(
    raw: bytes, expected_digest: str, manifest_digest: str | None, platform_api_version: str, *,
    allow_sandbox: bool = False, allow_app: bool = False,
) -> tuple[ExtensionManifest, VerifiedArtifact]:
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Artifact must be at most 4 MiB.")
    digest = sha256(raw).hexdigest()
    if digest != expected_digest:
        raise ValueError("Artifact SHA-256 does not match the supplied digest.")
    try:
        with ZipFile(BytesIO(raw)) as archive:
            names = _package_members(archive)
            manifest = _manifest_from_archive(archive, platform_api_version)
            _check_runtime_limits(raw, archive, manifest)
            if manifest_digest is not None and (
                sha256(canonical_json(manifest.canonical_document())).hexdigest() != manifest_digest
            ):
                raise ValueError("Artifact manifest does not match the published release.")
            if manifest.is_sandbox and not allow_app:
                raise ValueError("Code apps (runtime sandbox) are not enabled on this VOID deployment.")
            expected = {"manifest.json", *manifest.package_paths()}
            if names != expected:
                raise ValueError("Artifact members must exactly match the manifest-declared paths.")
            schema_paths = {collection.schemaPath for collection in manifest.storage.collections}
            collection_schemas = {}
            for filename in sorted(schema_paths):
                raw_document = archive.read(filename)
                collection_validator(raw_document)
                collection_schemas[filename] = sha256(canonical_json(json_object(raw_document))).hexdigest()
            if manifest.is_sandbox:
                for filename in sorted(expected - schema_paths - {"manifest.json"}):
                    text = archive.read(filename)
                    try:
                        decoded = text.decode("utf-8")
                    except UnicodeError as exc:
                        raise ValueError(f"{filename} must be UTF-8 text.") from exc
                    if not decoded.strip() or "\x00" in decoded:
                        raise ValueError(f"{filename} must be non-empty text without NUL characters.")
            else:
                _verify_declarative(archive, manifest, allow_sandbox)
            storage_contract = {
                "collections": sorted(
                    (collection.model_dump(mode="json", exclude={"indexes"}) for collection in manifest.storage.collections),
                    key=lambda collection: collection["name"],
                ),
                "files": collection_schemas,
            }
            # Parent identity is part of the persisted contract. Keep old digests byte-identical.
            parents = sorted((e.moduleId, e.collection, e.parentCollection) for e in manifest.elements if e.parentCollection)
            if parents:
                storage_contract["parents"] = parents
            return manifest, VerifiedArtifact(
                digest=digest, storage_digest=sha256(canonical_json(storage_contract)).hexdigest(),
            )
    except ValidationError as exc:
        raise ValueError("Artifact contains an invalid manifest.") from exc
    except (BadZipFile, CompressionError, UnicodeError, RecursionError, OverflowError, EOFError) as exc:
        raise ValueError("Artifact must be a valid declarative ZIP package.") from exc


def _verify_declarative(archive: ZipFile, manifest: ExtensionManifest, allow_sandbox: bool) -> None:
    project_entries = {module.entry for module in manifest.modules if module.type == "project.tab"}
    module_collections = {}
    sandbox_entries = set()
    collections = {collection.name for collection in manifest.storage.collections}
    for filename in sorted({module.entry for module in manifest.modules if module.entry is not None}):
        board = board_module(json_object(archive.read(filename)))
        if board is not None:
            module_collections[filename] = board.collection
        if board is not None and (
            board.collection not in collections or "storage:read" not in manifest.permissions.scopes
        ):
            raise ValueError("A hosted module needs a declared collection and storage:read.")
        if isinstance(board, SandboxModule):
            sandbox_entries.add(filename)
        if isinstance(board, SandboxModule) and (not allow_sandbox or filename in project_entries):
            raise ValueError("Sandbox workers are available only for enabled local workspace pages.")
    module_entries = {module.id: module.entry for module in manifest.modules}
    for element in manifest.elements:
        if module_entries[element.moduleId] in sandbox_entries:
            raise ValueError("VEP v1 requires a declarative module.")
        if module_collections.get(module_entries[element.moduleId]) != element.collection:
            raise ValueError("An element must use the collection bound to its hosted module.")
    for provider in manifest.knowledgeProviders:
        if provider.retrieval is not None:
            entry = module_entries[provider.retrieval.moduleId]
            if module_collections.get(entry) != provider.collection:
                raise ValueError("A knowledge provider must use the collection bound to its hosted module.")
