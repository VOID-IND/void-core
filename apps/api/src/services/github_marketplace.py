"""Read Git objects from GitHub and compare verified ZIP members against pinned source."""

import asyncio
from base64 import b64decode
from binascii import Error as BadBase64
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha1
from io import BytesIO
import json
import re
from zipfile import ZipFile

import httpx
import jwt

from src.core.config import settings
from src.schemas.extension_manifest import MAX_MANIFEST_BYTES, parse_extension_manifest
from src.services.app_artifact import expanded_limit, member_limit

GITHUB_API = "https://api.github.com"
TREE_LIMIT = 2 * 1024 * 1024
BLOB_LIMIT = 512 * 1024
SHA = re.compile(r"[a-f0-9]{40}")


class GitHubUnavailable(ValueError):
    pass


class GitHubNotFound(GitHubUnavailable):
    pass


class RepositoryProofMissing(ValueError):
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
    def __init__(
        self, transport: httpx.AsyncBaseTransport | None = None, *,
        use_token: bool = True, installation_token: str | None = None,
    ):
        self.transport = transport
        self.use_token = use_token
        self.installation_token = installation_token

    def _client(self, app_jwt: str | None = None) -> httpx.AsyncClient:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        legacy = settings.MARKETPLACE_GITHUB_TOKEN
        token = app_jwt or self.installation_token
        if token is None and self.use_token and legacy:
            token = legacy.get_secret_value()
        if token:
            headers["Authorization"] = f"Bearer {token}"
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

    async def proved_source(
        self, repository: str, app_key: str, publisher_id: str, *, expected_id: int | None = None,
    ) -> tuple["GitHubSourceVerifier", int]:
        public = GitHubSourceVerifier(self.transport, use_token=False)
        try:
            async with asyncio.timeout(15):
                try:
                    async with public._client() as client:
                        repository_id = await public._repository_id(client, repository)
                except GitHubNotFound:
                    try:
                        private = await public._installation_source(repository, expected_id)
                        async with private._client() as client:
                            repository_id = await private._repository_id(client, repository)
                            await private._verify_proof(client, repository, app_key, publisher_id)
                    except (GitHubNotFound, RepositoryProofMissing) as exc:
                        raise RepositoryProofMissing(
                            "For a private repository, install the VOID GitHub App and commit your publisher proof.",
                        ) from exc
                    return private, repository_id

                async with public._client() as client:
                    await public._verify_proof(client, repository, app_key, publisher_id)
                return public, repository_id
        except GitHubNotFound as exc:
            raise RepositoryProofMissing(
                "Connect the repository in GitHub and commit the publisher proof to its default branch.",
            ) from exc
        except (TimeoutError, httpx.HTTPError) as exc:
            raise GitHubUnavailable("Could not verify repository access with GitHub.") from exc

    async def _installation_source(self, repository: str, expected_id: int | None) -> "GitHubSourceVerifier":
        app_id = settings.MARKETPLACE_GITHUB_APP_ID
        key = settings.MARKETPLACE_GITHUB_APP_PRIVATE_KEY
        if app_id <= 0 or not key or not key.get_secret_value():
            raise RepositoryProofMissing("Use a public repository or connect through the VOID GitHub App when available.")
        now = int(datetime.now(timezone.utc).timestamp())
        try:
            assertion = jwt.encode(
                {"iat": now - 60, "exp": now + 5 * 60, "iss": str(app_id)},
                key.get_secret_value(), algorithm="RS256",
            )
        except (ValueError, jwt.PyJWTError, TypeError) as exc:
            raise GitHubUnavailable("The VOID GitHub App is unavailable.") from exc
        async with self._client(app_jwt=assertion) as client:
            installation = await self._read(client, f"/repos/{repository}/installation")
            installation_id = installation.get("id")
            if (type(installation_id) is not int or not 0 < installation_id < 2**63
                    or installation.get("app_id") != app_id or installation.get("suspended_at") is not None):
                raise RepositoryProofMissing("Connect this repository in the VOID GitHub App.")
            selection = {"repository_ids": [expected_id]} if expected_id is not None else {
                "repositories": [repository.split("/", 1)[1]],
            }
            grant = await self._read(
                client, f"/app/installations/{installation_id}/access_tokens", 16_384,
                method="POST", body={**selection, "permissions": {"contents": "read"}}, status=201,
            )
        token = grant.get("token")
        if not isinstance(token, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,4096}", token):
            raise GitHubUnavailable("GitHub did not return repository access.")
        return GitHubSourceVerifier(self.transport, use_token=False, installation_token=token)

    async def _verify_proof(
        self, client: httpx.AsyncClient, repository: str, app_key: str, publisher_id: str,
    ) -> None:
        proof = await self._read(client, f"/repos/{repository}/contents/void-publisher.json", 16_384)
        content, size = proof.get("content"), proof.get("size")
        if (proof.get("type") != "file" or proof.get("encoding") != "base64" or not isinstance(content, str)
                or type(size) is not int or not 0 < size <= 4096):
            raise RepositoryProofMissing("Commit the publisher proof as void-publisher.json on the default branch.")
        try:
            raw = b64decode("".join(content.split()), validate=True)
            matched = len(raw) == size and json.loads(raw) == {"app_id": app_key, "publisher_id": publisher_id}
        except (ValueError, RecursionError):
            matched = False
        if not matched:
            raise RepositoryProofMissing("The publisher proof does not match this app and publisher.")

    async def verify(self, repository: str, commit: str, package: bytes) -> int:
        try:
            async with asyncio.timeout(20), self._client() as client:
                return await self._verify(client, repository, commit, package)
        except (TimeoutError, httpx.HTTPError) as exc:
            raise GitHubUnavailable("Could not verify source with GitHub.") from exc

    async def _read(
        self, client: httpx.AsyncClient, path: str, limit: int = BLOB_LIMIT, *,
        method: str = "GET", body: dict | None = None, status: int = 200,
    ) -> dict:
        async with client.stream(method, path, headers={"Accept-Encoding": "identity"}, json=body) as response:
            if response.status_code == 404:
                raise GitHubNotFound("GitHub could not provide the configured repository or commit.")
            if response.status_code != status:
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
        # Base64 with line breaks grows content by about 1.36x; allow room for the JSON envelope. Code bundles can be several MiB.
        blob = await self._read(client, f"/repos/{repository}/git/blobs/{sha}", max(BLOB_LIMIT, size * 3 // 2 + 64 * 1024))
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
                sha, size = self._member(entries, path, member_limit(path))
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

                paths = sorted(manifest.package_paths())
                members = {path: self._member(entries, path, member_limit(path)) for path in paths}
                if size + sum(entry_size for _, entry_size in members.values()) > expanded_limit(manifest):
                    raise ValueError("Source exceeds the expanded package size limit.")
                for path, (blob_sha, blob_size) in members.items():
                    files[path] = await self._blob(client, repository, blob_sha, blob_size)
                return GitHubBuildSource(repository, actual_id, commit, tree_sha, files)
        except (TimeoutError, httpx.HTTPError) as exc:
            raise GitHubUnavailable("Could not fetch the build source from GitHub.") from exc
