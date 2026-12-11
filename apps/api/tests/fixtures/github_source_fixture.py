"""An in-process GitHub API fixture for the loopback marketplace demo and tests."""

from base64 import b64encode
from hashlib import sha1
from pathlib import Path

import httpx

REPOSITORY = "void-ind/marketplace-demo-source"
COMMIT = "1" * 40
TREE = "2" * 40
REPOSITORY_ID = 4567
APP_DIRECTORY = Path(__file__).parent / "note-board"


def fixture_files() -> dict[str, bytes]:
    return {
        path: (APP_DIRECTORY / path).read_bytes()
        for path in ("void.manifest.json", "ui/canvas.json", "schemas/note.json")
    }


def github_transport(
    files: dict[str, bytes], *, repository: str = REPOSITORY, on_request=None, modes: dict | None = None,
) -> httpx.MockTransport:
    root = f"/repos/{repository}"
    blobs: dict[str, bytes] = {}
    items = []
    for path, data in files.items():
        digest = sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        blobs[digest] = data
        items.append({
            "path": path, "size": len(data), "type": "blob", "sha": digest, "mode": (modes or {}).get(path, "100644"),
        })

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.github.com" and request.url.scheme == "https" and request.method == "GET"
        if on_request:
            override = on_request(request)
            if override is not None:
                return override
        path = request.url.path
        if path == root:
            return httpx.Response(200, json={"full_name": repository, "id": REPOSITORY_ID})
        if path == f"{root}/git/commits/{COMMIT}":
            return httpx.Response(200, json={"sha": COMMIT, "tree": {"sha": TREE}})
        if path == f"{root}/git/trees/{TREE}":
            assert request.url.params.get("recursive") == "1"
            return httpx.Response(200, json={"sha": TREE, "tree": items, "truncated": False})
        sha = path.rsplit("/", 1)[-1]
        if path.startswith(f"{root}/git/blobs/") and sha in blobs:
            return httpx.Response(200, json={"sha": sha, "encoding": "base64", "content": b64encode(blobs[sha]).decode()})
        return httpx.Response(404)

    return httpx.MockTransport(respond)
