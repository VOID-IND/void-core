"""Read Git objects from GitHub and compare verified ZIP members against pinned source."""

import asyncio
from base64 import b64decode
from binascii import Error as BadBase64
from dataclasses import dataclass
from hashlib import sha1
from io import BytesIO
import json
import re
from zipfile import ZipFile

import httpx

from src.core.config import settings
from src.schemas.extension_manifest import MAX_MANIFEST_BYTES, parse_extension_manifest
from src.services.app_artifact import MAX_EXPANDED_BYTES, MAX_MEMBER_BYTES

GITHUB_API = "https://api.github.com"
TREE_LIMIT = 2 * 1024 * 1024
BLOB_LIMIT = 512 * 1024
SHA = re.compile(r"[a-f0-9]{40}")


class GitHubUnavailable(ValueError):
    pass


@dataclass(frozen=True)
class GitHubBuildSource:
    repository: str
    repository_id: int
    commit_sha: str
    tree_sha: str
    files: dict[str, bytes]


def _object_sha(value: object) -> str:
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise GitHubUnavailable("GitHub returned an invalid Git object.")
    return value


class GitHubSourceVerifier:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, *, use_token: bool = True):
        self.transport = transport
        self.use_token = use_token

    def _client(self) -> httpx.AsyncClient:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        token = settings.MARKETPLACE_GITHUB_TOKEN
        if token and self.use_token:
            headers["Authorization"] = f"Bearer {token.get_secret_value()}"
        return httpx.AsyncClient(
            base_url=GITHUB_API, headers=headers, follow_redirects=False,
            trust_env=False, timeout=5, transport=self.transport,
        )

    async def repository_id(self, repository: str) -> int:
        try:
            async with asyncio.timeout(8), self._client() as client:
                return await self._repository_id(client, repository)
        except (TimeoutError, httpx.HTTPError) as exc:
            raise GitHubUnavailable("Could not verify repository identity with GitHub.") from exc

    async def prove_public_repository(self, repository: str, app_key: str, publisher_id: str) -> int:
        """A public source must demonstrate write access without private GitHub credentials."""
        source = GitHubSourceVerifier(self.transport, use_token=False)
        try:
            async with asyncio.timeout(10), source._client() as client:
                identity = await source._repository_id(client, repository)
                proof = await source._read(client, f"/repos/{repository}/contents/void-publisher.json", 16_384)
                if proof.get("type") != "file" or proof.get("encoding") != "base64" or proof.get("size", 4097) > 4096:
                    raise GitHubUnavailable("The repository proof must be a small regular file.")
                raw = b64decode("".join(proof.get("content", "").split()), validate=True)
                if json.loads(raw) != {"app_id": app_key, "publisher_id": publisher_id}:
                    raise GitHubUnavailable("The repository proof does not match this publisher.")
                return identity
        except (TypeError, AttributeError, TimeoutError, httpx.HTTPError, UnicodeError, ValueError, RecursionError) as exc:
            if isinstance(exc, GitHubUnavailable):
                raise
            raise GitHubUnavailable("Could not verify the public repository proof.") from exc

    async def verify(self, repository: str, commit: str, package: bytes) -> int:
        try:
            async with asyncio.timeout(20), self._client() as client:
                return await self._verify(client, repository, commit, package)
        except (TimeoutError, httpx.HTTPError) as exc:
            raise GitHubUnavailable("Could not verify source with GitHub.") from exc

    async def _read(self, client: httpx.AsyncClient, path: str, limit: int = BLOB_LIMIT) -> dict:
        async with client.stream("GET", path, headers={"Accept-Encoding": "identity"}) as response:
            if response.status_code != 200:
                raise GitHubUnavailable("GitHub could not provide the configured repository or commit.")
            if response.headers.get("Content-Encoding", "identity") != "identity":
                raise GitHubUnavailable("GitHub returned an unexpected content encoding.")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > limit:
                    raise GitHubUnavailable("The GitHub response exceeded the verification limit.")
                body.extend(chunk)
        try:
            document = json.loads(body)
        except (ValueError, RecursionError) as exc:
            raise GitHubUnavailable("GitHub returned an invalid response.") from exc
        if not isinstance(document, dict):
            raise GitHubUnavailable("GitHub returned an invalid response.")
        return document

    async def _repository_id(self, client: httpx.AsyncClient, repository: str) -> int:
        metadata = await self._read(client, f"/repos/{repository}")
        repository_id = metadata.get("id")
        full_name = metadata.get("full_name")
        if (not isinstance(full_name, str) or full_name.lower() != repository
                or type(repository_id) is not int or not 0 < repository_id < 2**63):
            raise GitHubUnavailable("GitHub repository identity did not match.")
        return repository_id

    async def _tree(self, client: httpx.AsyncClient, repository: str, commit: str) -> tuple[str, dict]:
        root = f"/repos/{repository}"
        commit_document = await self._read(client, f"{root}/git/commits/{commit}")
        if commit_document.get("sha") != commit or not isinstance(commit_document.get("tree"), dict):
            raise GitHubUnavailable("GitHub commit identity did not match.")
        tree_sha = _object_sha(commit_document["tree"].get("sha"))
        tree = await self._read(client, f"{root}/git/trees/{tree_sha}?recursive=1", TREE_LIMIT)
        if tree.get("sha") != tree_sha or tree.get("truncated") is not False or not isinstance(tree.get("tree"), list):
            raise GitHubUnavailable("GitHub did not return the complete commit tree.")
        entries = {entry["path"]: entry for entry in tree["tree"]
                   if isinstance(entry, dict) and isinstance(entry.get("path"), str)}
        return tree_sha, entries

    @staticmethod
    def _member(entries: dict, path: str, limit: int) -> tuple[str, int]:
        entry = entries.get(path, {})
        if entry.get("type") != "blob" or entry.get("mode") not in {"100644", "100755"}:
            raise ValueError(f"Source file {path} must be a regular file at the submitted commit.")
        size = entry.get("size")
        if type(size) is not int or not 0 <= size <= limit:
            raise ValueError(f"Source file {path} exceeds its size limit.")
        return _object_sha(entry.get("sha")), size

    async def _blob(self, client: httpx.AsyncClient, repository: str, sha: str, size: int) -> bytes:
        blob = await self._read(client, f"/repos/{repository}/git/blobs/{sha}")
        content = blob.get("content")
        if blob.get("sha") != sha or blob.get("encoding") != "base64" or not isinstance(content, str):
            raise GitHubUnavailable("GitHub did not return a valid source blob.")
        try:
            data = b64decode("".join(content.split()), validate=True)
        except (BadBase64, ValueError) as exc:
            raise GitHubUnavailable("GitHub returned invalid source bytes.") from exc
        if len(data) != size:
            raise GitHubUnavailable("GitHub returned a blob with a different size than the commit tree.")
        if sha1(f"blob {size}\0".encode() + data, usedforsecurity=False).hexdigest() != sha:
            raise GitHubUnavailable("GitHub returned bytes that did not match the pinned blob.")
        return data

    async def _verify(self, client: httpx.AsyncClient, repository: str, commit: str, package: bytes) -> int:
        repository_id = await self._repository_id(client, repository)
        _, entries = await self._tree(client, repository, commit)
        checked: dict[str, bytes] = {}
        # Registry admission has already verified member count, names and expanded size.
        with ZipFile(BytesIO(package)) as artifact:
            for member in artifact.namelist():
                path = "void.manifest.json" if member == "manifest.json" else member
                sha, size = self._member(entries, path, MAX_MEMBER_BYTES)
                if size != artifact.getinfo(member).file_size:
                    raise ValueError(f"Package member {member} differs from the submitted commit.")
                if sha not in checked:
                    checked[sha] = await self._blob(client, repository, sha, size)
                if checked[sha] != artifact.read(member):
                    raise ValueError(f"Package member {member} differs from the submitted commit.")
        return repository_id

    async def build_source(
        self, repository: str, repository_id: int, commit: str, app_key: str, platform_api_version: str,
    ) -> GitHubBuildSource:
        try:
            async with asyncio.timeout(20), self._client() as client:
                actual_id = await self._repository_id(client, repository)
                if actual_id != repository_id:
                    raise ValueError("GitHub repository identity changed since linking.")
                tree_sha, entries = await self._tree(client, repository, commit)
                manifest_path = "void.manifest.json"
                sha, size = self._member(entries, manifest_path, MAX_MANIFEST_BYTES)
                files = {manifest_path: await self._blob(client, repository, sha, size)}
                manifest = parse_extension_manifest(files[manifest_path], platform_api_version=platform_api_version)
                if manifest.id != app_key:
                    raise ValueError("GitHub manifest app ID does not match the repository link.")

                paths = sorted({module.entry for module in manifest.modules}
                               | {collection.schemaPath for collection in manifest.storage.collections})
                members = {path: self._member(entries, path, MAX_MEMBER_BYTES) for path in paths}
                if size + sum(entry_size for _, entry_size in members.values()) > MAX_EXPANDED_BYTES:
                    raise ValueError("Source exceeds the expanded package size limit.")
                for path, (blob_sha, blob_size) in members.items():
                    files[path] = await self._blob(client, repository, blob_sha, blob_size)
                return GitHubBuildSource(repository, actual_id, commit, tree_sha, files)
        except (TimeoutError, httpx.HTTPError) as exc:
            raise GitHubUnavailable("Could not fetch the build source from GitHub.") from exc
