"""Read Git objects from GitHub and compare verified ZIP members against pinned source."""

import asyncio
from base64 import b64decode
from binascii import Error as BadBase64
from io import BytesIO
import json
import re
from zipfile import ZipFile

import httpx

from src.core.config import settings

GITHUB_API = "https://api.github.com"
TREE_LIMIT = 2 * 1024 * 1024
BLOB_LIMIT = 512 * 1024
SHA = re.compile(r"[a-f0-9]{40}")


class GitHubUnavailable(ValueError):
    pass


def _object_sha(value: object) -> str:
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise GitHubUnavailable("GitHub returned an invalid Git object.")
    return value


class GitHubSourceVerifier:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport

    def _client(self) -> httpx.AsyncClient:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        token = settings.MARKETPLACE_GITHUB_TOKEN
        if token:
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

    async def _verify(self, client: httpx.AsyncClient, repository: str, commit: str, package: bytes) -> int:
        root = f"/repos/{repository}"
        repository_id = await self._repository_id(client, repository)
        commit_document = await self._read(client, f"{root}/git/commits/{commit}")
        if commit_document.get("sha") != commit or not isinstance(commit_document.get("tree"), dict):
            raise GitHubUnavailable("GitHub commit identity did not match.")
        tree_sha = _object_sha(commit_document["tree"].get("sha"))
        tree = await self._read(client, f"{root}/git/trees/{tree_sha}?recursive=1", TREE_LIMIT)
        if tree.get("sha") != tree_sha or tree.get("truncated") is not False or not isinstance(tree.get("tree"), list):
            raise GitHubUnavailable("GitHub did not return the complete commit tree.")
        entries = {entry["path"]: entry for entry in tree["tree"]
                   if isinstance(entry, dict) and isinstance(entry.get("path"), str)}
        checked: dict[str, bytes] = {}
        # Registry admission has already verified member count, names and expanded size.
        with ZipFile(BytesIO(package)) as artifact:
            for member in artifact.namelist():
                path = "void.manifest.json" if member == "manifest.json" else member
                entry = entries.get(path, {})
                if entry.get("type") != "blob" or entry.get("mode") not in {"100644", "100755"}:
                    raise ValueError(f"Package member {member} must be a regular file at the submitted commit.")
                if entry.get("size") != artifact.getinfo(member).file_size:
                    raise ValueError(f"Package member {member} differs from the submitted commit.")
                sha = _object_sha(entry.get("sha"))
                if sha not in checked:
                    blob = await self._read(client, f"{root}/git/blobs/{sha}")
                    content = blob.get("content")
                    if blob.get("sha") != sha or blob.get("encoding") != "base64" or not isinstance(content, str):
                        raise GitHubUnavailable("GitHub did not return a valid source blob.")
                    try:
                        checked[sha] = b64decode("".join(content.split()), validate=True)
                    except (BadBase64, ValueError) as exc:
                        raise GitHubUnavailable("GitHub returned invalid source bytes.") from exc
                if checked[sha] != artifact.read(member):
                    raise ValueError(f"Package member {member} differs from the submitted commit.")
        return repository_id
