"""Code apps (`runtime.type: "sandbox"`) built with @void-platform/cli, and their creator-only dev sessions."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest
from sqlalchemy import update

from src.core.config import settings
from src.models.dev_session import AppDevSession
from src.schemas.extension_manifest import validate_extension_manifest
from src.services.app_artifact import (
    MAX_APP_SCRIPT_BYTES, MAX_UPLOAD_BYTES, verify_artifact, verify_package,
)
from test_app_registry import consent_for, data, install_for, registry, session_headers, transition_for

ROOT = "/api/v1/app-registry"
HOST = "/api/v1/extension-host"
SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object", "required": ["title", "done"],
    "properties": {"title": {"type": "string", "minLength": 1, "maxLength": 120}, "done": {"type": "boolean"}},
    "additionalProperties": False,
}


def app_manifest(**changes) -> dict:
    manifest = {
        "manifestVersion": 1, "id": "acme.tasks", "publisher": "acme", "namespace": "acme", "name": "Acme Tasks",
        "description": "Tasks built with the VOID SDK.", "version": "0.1.0",
        "platformApi": {"minimum": "1.1.0", "maximumExclusive": "2.0.0"},
        "modules": [
            {"id": "main", "type": "workspace.page", "title": "Tasks"},
            {"id": "tab", "type": "project.tab", "title": "Tasks"},
        ],
        "permissions": {"scopes": ["projects:read", "storage:read", "storage:write", "lattice:read"]},
        "storage": {"collections": [{"name": "tasks", "schemaPath": "schemas/task.json", "schemaVersion": 1}]},
        "elements": [
            {"version": 1, "moduleId": "main", "collection": "tasks", "type": "task", "primitive": "entity", "titleField": "title"},
            {"version": 1, "moduleId": "tab", "collection": "tasks", "type": "task", "primitive": "entity", "titleField": "title"},
        ],
        "runtime": {"type": "sandbox", "entry": "app/main.js", "styles": "app/main.css"},
    }
    manifest.update(changes)
    return manifest


def app_package(manifest: dict, *, script: bytes = b"console.log('app')", extra: dict[str, bytes] | None = None) -> bytes:
    """Mirrors `void pack`: manifest first, sorted members, fixed timestamp, deflate for code apps."""
    members = {"manifest.json": json.dumps(manifest).encode(), "app/main.js": script, "schemas/task.json": json.dumps(SCHEMA).encode()}
    if manifest["runtime"].get("styles"):
        members["app/main.css"] = b"body{margin:0}"
    members.update(extra or {})
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for path in ["manifest.json", *sorted(set(members) - {"manifest.json"})]:
            info = ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, members[path])
    return buffer.getvalue()


def enable(monkeypatch, *, dev: bool = False):
    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", "http://127.0.0.1:3316")
    monkeypatch.setattr(settings, "APP_RUNTIME_ENABLED", True)
    monkeypatch.setattr(settings, "DEV_SESSIONS_ENABLED", dev)


# Manifest and package rules --------------------------------------------------------------------------------------

def test_manifest_accepts_sandbox_runtime_and_keeps_declarative_rules():
    manifest = validate_extension_manifest(app_manifest(), platform_api_version="1.1.0")
    assert manifest.is_sandbox
    assert manifest.package_paths() == {"app/main.js", "app/main.css", "schemas/task.json"}
    assert "entry" not in manifest.canonical_document()["modules"][0]
    with pytest.raises(ValueError, match="platformApi.minimum"):
        validate_extension_manifest(app_manifest(platformApi={"minimum": "1.0.0", "maximumExclusive": "2.0.0"}),
                                    platform_api_version="1.1.0")
    with_entry = app_manifest()
    with_entry["modules"][0]["entry"] = "ui/main.json"
    with pytest.raises(ValueError, match="must not declare an entry"):
        validate_extension_manifest(with_entry, platform_api_version="1.1.0")
    with pytest.raises(ValueError):
        validate_extension_manifest(app_manifest(runtime={"type": "sandbox", "entry": "src/main.js"}), platform_api_version="1.1.0")
    declarative = app_manifest(runtime={"type": "declarative"})
    with pytest.raises(ValueError, match="require an entry"):
        validate_extension_manifest(declarative, platform_api_version="1.1.0")
    # Hosts before 1.1.0 refuse code apps through the existing compatibility range.
    with pytest.raises(ValueError, match="host API version"):
        validate_extension_manifest(app_manifest(), platform_api_version="1.0.0")


def test_package_verification_limits_and_members():
    manifest = app_manifest()
    raw = app_package(manifest)
    digest = sha256(raw).hexdigest()
    parsed, verified = verify_package(raw, digest, None, "1.1.0", allow_app=True)
    assert parsed.id == "acme.tasks" and verified.digest == digest
    with pytest.raises(ValueError, match="not enabled"):
        verify_artifact(raw, digest, None, "1.1.0")
    # A 5 MiB bundle compresses well below the 4 MiB transfer limit.
    big = app_package(manifest, script=b"/*" + b"a" * (MAX_APP_SCRIPT_BYTES - 4) + b"*/")
    assert len(big) < MAX_UPLOAD_BYTES
    verify_package(big, sha256(big).hexdigest(), None, "1.1.0", allow_app=True)
    too_big = app_package(manifest, script=b"a" * (MAX_APP_SCRIPT_BYTES + 1))
    with pytest.raises(ValueError, match="member"):
        verify_package(too_big, sha256(too_big).hexdigest(), None, "1.1.0", allow_app=True)
    stray = app_package(manifest, extra={"app/extra.js": b"x"})
    with pytest.raises(ValueError, match="exactly match"):
        verify_package(stray, sha256(stray).hexdigest(), None, "1.1.0", allow_app=True)
    binary = app_package(manifest, script=b"\xff\xfe")
    with pytest.raises(ValueError, match="UTF-8"):
        verify_package(binary, sha256(binary).hexdigest(), None, "1.1.0", allow_app=True)


# Publish, install, run, update, revoke ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def publish_app(registry, manifest: dict, raw: bytes | None = None):
    publisher = data(await registry.create_publisher(slug="acme", namespace="acme"), 201)
    release = data(await registry.publish(publisher["id"], manifest))
    artifact = data(await registry.upload(publisher["id"], release["id"], raw or app_package(manifest)))
    data(await registry.offer(publisher["id"], release["id"]))
    return publisher, release, artifact


def module_url(registry, installed, module="main", suffix="") -> str:
    return f"{HOST}/workspaces/{registry.workspace.id}/modules/{installed['id']}/{module}/app{suffix}"


@pytest.mark.asyncio
async def test_code_app_lifecycle(registry, monkeypatch):
    enable(monkeypatch)
    admin = session_headers(registry.administrator)
    manifest = app_manifest()
    raw = app_package(manifest)
    publisher, release, artifact = await publish_app(registry, manifest, raw)
    installed = await install_for(registry, release, artifact, registry.workspace, registry.administrator)

    # Discovery advertises the module with the digest the frame must verify.
    modules = data(await registry.client.get(f"{HOST}/workspaces/{registry.workspace.id}/modules", headers=admin))["items"]
    module, = modules
    assert module["type"] == "app" and module["app_id"] == "acme.tasks"
    assert module["artifact_digest"] == artifact["digest"] and module["lattice_enabled"] and module["can_write"]

    revision = {"revision": installed["revision"]}
    package = await registry.client.get(module_url(registry, installed, suffix="/package"), headers=admin, params=revision)
    assert package.status_code == 200 and package.content == raw
    assert package.headers["x-artifact-sha256"] == sha256(raw).hexdigest()
    cached = await registry.client.get(module_url(registry, installed, suffix="/package"), params=revision,
                                       headers={**admin, "If-None-Match": package.headers["etag"]})
    assert cached.status_code == 304

    records = module_url(registry, installed, suffix="/collections/tasks/records")
    created = data(await registry.client.post(records, headers=admin, params=revision, json={"title": "Ship", "done": False}), 201)
    assert (await registry.client.post(records, headers=admin, params=revision, json={"title": ""})).status_code == 422
    assert (await registry.client.get(module_url(registry, installed, suffix="/collections/other/records"),
                                      headers=admin, params=revision)).status_code == 404
    assert (await registry.client.get(records, headers=admin, params={"revision": 999})).status_code == 409
    # Workspace pages follow the hosted-module rule: members without workspace settings cannot read them.
    assert (await registry.client.get(records, headers=session_headers(registry.member), params=revision)).status_code == 403
    page = data(await registry.client.get(records, headers=admin, params=revision))
    assert [item["data"]["title"] for item in page["items"]] == ["Ship"]

    # The element mapping puts the record in Lattice without any app-specific query.
    graph = data(await registry.client.get(f"/api/v1/lattice/{registry.workspace.id}", headers=admin))
    node, = [n for n in graph["nodes"] if n["kind"] == "record"]
    assert node["id"] == created["id"] and node["type"] == "acme.tasks.task" and node["title"] == "Ship"

    # Update: a new release that adds a scope requires fresh consent, then runs under the new revision.
    changed = app_manifest(version="0.2.0", permissions={"scopes": [*manifest["permissions"]["scopes"], "workspaces:read"]})
    raw2 = app_package(changed, script=b"console.log('v2')")
    release2 = data(await registry.publish(publisher["id"], changed))
    artifact2 = data(await registry.upload(publisher["id"], release2["id"], raw2))
    data(await registry.offer(publisher["id"], release2["id"]))
    endpoint = f"{ROOT}/workspaces/{registry.workspace.id}/installations/{installed['id']}"
    assert (await registry.client.post(f"{endpoint}/update", headers=admin,
                                       json=transition_for(release2, artifact2, installed))).status_code == 409
    upgraded = data(await registry.client.post(f"{endpoint}/update", headers=admin,
                                               json=transition_for(release2, artifact2, installed, approve=True)))
    assert (await registry.client.get(records, headers=admin, params=revision)).status_code == 409
    new_revision = {"revision": upgraded["revision"]}
    fresh = await registry.client.get(module_url(registry, installed, suffix="/package"), headers=admin, params=new_revision)
    assert fresh.content == raw2
    # Records carry over between releases.
    assert data(await registry.client.get(records, headers=admin, params=new_revision))["items"][0]["id"] == created["id"]

    # Revoking the artifact stops the app immediately.
    revoke = f"{ROOT}/publishers/{publisher['id']}/versions/{release2['id']}/artifact/revoke"
    assert (await registry.client.head(module_url(registry, installed), headers=admin, params=new_revision)).status_code == 204
    data(await registry.client.post(revoke, headers=session_headers(registry.publisher)))
    assert (await registry.client.head(module_url(registry, installed), headers=admin, params=new_revision)).status_code == 404
    assert (await registry.client.get(records, headers=admin, params=new_revision)).status_code == 404


@pytest.mark.asyncio
async def test_code_app_packages_larger_than_512_kib_are_stored(registry, monkeypatch):
    # Regression: the upload validator accepted 4 MiB code packages, but storage kept the 512 KiB declarative bound.
    import base64, os
    enable(monkeypatch)
    manifest = app_manifest()
    script = b"/*" + base64.b64encode(os.urandom(900 * 1024)) + b"*/"
    raw = app_package(manifest, script=script)
    assert 512 * 1024 < len(raw) < MAX_UPLOAD_BYTES
    _, release, artifact = await publish_app(registry, manifest, raw)
    installed = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    package = await registry.client.get(module_url(registry, installed, suffix="/package"),
                                        headers=session_headers(registry.administrator), params={"revision": installed["revision"]})
    assert package.status_code == 200 and package.content == raw


@pytest.mark.asyncio
async def test_code_apps_stay_hidden_when_runtime_is_disabled(registry, monkeypatch):
    enable(monkeypatch)
    manifest = app_manifest()
    _, release, artifact = await publish_app(registry, manifest)
    installed = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    monkeypatch.setattr(settings, "APP_RUNTIME_ENABLED", False)
    admin = session_headers(registry.administrator)
    assert data(await registry.client.get(f"{HOST}/workspaces/{registry.workspace.id}/modules", headers=admin))["items"] == []
    assert (await registry.client.get(module_url(registry, installed, suffix="/package"), headers=admin,
                                      params={"revision": installed["revision"]})).status_code == 404


@pytest.mark.asyncio
async def test_code_app_uploads_are_refused_when_runtime_is_disabled(registry, monkeypatch):
    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", "http://127.0.0.1:3316")
    publisher = data(await registry.create_publisher(slug="acme", namespace="acme"), 201)
    manifest = app_manifest()
    release = data(await registry.publish(publisher["id"], manifest))
    response = await registry.upload(publisher["id"], release["id"], app_package(manifest))
    assert response.status_code == 422 and "not enabled" in response.text


# Dev sessions ----------------------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def start_session(registry, manifest=None, actor=None):
    actor = actor or registry.administrator
    body = {"workspace_id": str(registry.workspace.id), "manifest": manifest or app_manifest()}
    return await registry.client.post("/api/v1/dev-sessions", headers=session_headers(actor), json=body)


@pytest.mark.asyncio
async def push(registry, session_id, raw, actor=None):
    return await registry.client.put(f"/api/v1/dev-sessions/{session_id}/bundle", content=raw, headers={
        **session_headers(actor or registry.administrator), "Content-Type": "application/zip",
        "X-Artifact-SHA256": sha256(raw).hexdigest(),
    })


@pytest.mark.asyncio
async def test_dev_session_round_trip(registry, monkeypatch):
    enable(monkeypatch, dev=True)
    admin = session_headers(registry.administrator)
    created = data(await start_session(registry), 201)
    assert created["path"] == f"/dashboard/apps/dev/{created['id']}" and created["revision"] == 0
    # Re-running `void dev --live` reuses the same session.
    assert data(await start_session(registry), 201)["id"] == created["id"]
    base = f"/api/v1/dev-sessions/{created['id']}"

    assert data(await push(registry, created["id"], app_package(app_manifest())))["revision"] == 1
    view = data(await registry.client.get(base, headers=admin))
    assert view["needs_consent"] and view["artifact_digest"]
    records = f"{base}/modules/main/collections/tasks/records"
    assert (await registry.client.get(records, headers=admin)).status_code == 403
    assert (await registry.client.post(f"{base}/consent", headers=admin, json={"approved_scopes": ["storage:read"]})).status_code == 409
    approved = data(await registry.client.post(f"{base}/consent", headers=admin,
                                               json={"approved_scopes": app_manifest()["permissions"]["scopes"]}))
    assert not approved["needs_consent"]

    row = data(await registry.client.post(records, headers=admin, json={"title": "Draft", "done": False}), 201)
    assert (await registry.client.post(records, headers=admin, json={"title": 3})).status_code == 422
    assert (await registry.client.put(f"{records}/{row['id']}", headers=admin, json={"title": "Done", "done": True})).status_code == 200
    assert data(await registry.client.get(records, headers=admin))["items"][0]["data"] == {"title": "Done", "done": True}
    package = await registry.client.get(f"{base}/package", headers=admin)
    assert package.status_code == 200 and package.headers["x-dev-revision"] == "1"

    # Nobody else can see or reach the session, and it never becomes an installation or a Lattice node.
    other = session_headers(registry.second_owner)
    assert (await registry.client.get(base, headers=other)).status_code == 404
    assert (await registry.client.get(records, headers=other)).status_code == 404
    assert data(await registry.client.get(f"{HOST}/workspaces/{registry.workspace.id}/modules", headers=admin))["items"] == []
    graph = data(await registry.client.get(f"/api/v1/lattice/{registry.workspace.id}", headers=admin))
    assert all(n["kind"] != "record" for n in graph["nodes"])

    # A new build that asks for more scopes pauses data access until the developer approves again.
    more = app_manifest(permissions={"scopes": [*app_manifest()["permissions"]["scopes"], "workspaces:read"]})
    assert data(await push(registry, created["id"], app_package(more)))["revision"] == 2
    assert data(await registry.client.get(base, headers=admin))["needs_consent"]
    assert (await registry.client.get(records, headers=admin)).status_code == 403

    # A package for another app or a mismatched digest is refused.
    assert (await push(registry, created["id"], app_package(app_manifest(id="acme.other")))).status_code == 422
    bad = await registry.client.put(f"{base}/bundle", content=b"x", headers={
        **admin, "Content-Type": "application/zip", "X-Artifact-SHA256": "0" * 64})
    assert bad.status_code == 422

    assert (await registry.client.delete(base, headers=admin)).status_code == 204
    assert (await registry.client.get(base, headers=admin)).status_code == 404


@pytest.mark.asyncio
async def test_dev_session_rules(registry, monkeypatch, db_sessions):
    enable(monkeypatch, dev=False)
    assert (await start_session(registry)).status_code == 404
    enable(monkeypatch, dev=True)
    # Declarative manifests and members without workspace settings are refused.
    assert (await start_session(registry, app_manifest(runtime={"type": "declarative"}))).status_code == 422
    assert (await start_session(registry, actor=registry.member)).status_code == 403
    assert (await start_session(registry, actor=registry.private_member)).status_code == 403
    # At most three sessions per developer.
    for name in ("one", "two", "three"):
        assert (await start_session(registry, app_manifest(id=f"acme.{name}"))).status_code == 201
    assert (await start_session(registry, app_manifest(id="acme.four"))).status_code == 429
    # Expired sessions disappear and free their slot.
    async with db_sessions.begin() as db:
        await db.execute(update(AppDevSession).where(AppDevSession.app_key == "acme.one")
                         .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
    listed = data(await registry.client.get("/api/v1/dev-sessions", headers=session_headers(registry.administrator)))
    assert sorted(item["app_id"] for item in listed) == ["acme.three", "acme.two"]
    assert (await start_session(registry, app_manifest(id="acme.four"))).status_code == 201


# Publishing from GitHub ------------------------------------------------------------------------------------------

def source_files(manifest: dict, script: bytes) -> dict[str, bytes]:
    return {
        "void.manifest.json": json.dumps(manifest, indent=2).encode(), "app/main.js": script,
        "app/main.css": b"body{margin:0}", "schemas/task.json": json.dumps(SCHEMA).encode(),
        "src/main.tsx": b"// source is not packaged", "package.json": b"{}",
    }


@pytest.mark.asyncio
async def test_github_build_packs_code_apps_from_the_commit():
    from fixtures.github_source_fixture import COMMIT, REPOSITORY, REPOSITORY_ID, github_transport
    from src.services.github_build import build_package
    from src.services.github_marketplace import GitHubSourceVerifier

    manifest = app_manifest()
    # A bundle above the old 256 KiB member limit, well inside the new 5 MiB one.
    script = b"export const data = " + json.dumps(["x" * 64] * 30_000).encode() + b";"
    assert len(script) > 1024 * 1024
    upstream = source_files(manifest, script)
    source = await GitHubSourceVerifier(github_transport(upstream)).build_source(
        REPOSITORY, REPOSITORY_ID, COMMIT, "acme.tasks", "1.1.0",
    )
    # Only declared files are fetched; src/ and package.json stay out of the package.
    assert set(source.files) == {"void.manifest.json", "app/main.js", "app/main.css", "schemas/task.json"}
    payload, provenance = await build_package(source)
    with ZipFile(BytesIO(payload)) as archive:
        assert archive.namelist()[0] == "manifest.json"
        assert all(info.compress_type == ZIP_DEFLATED for info in archive.infolist())
        assert archive.read("app/main.js") == script
    assert len(payload) < len(script) // 4
    parsed, verified = verify_package(payload, provenance.artifact_digest, None, "1.1.0", allow_app=True)
    assert parsed.is_sandbox and verified.digest == sha256(payload).hexdigest()


@pytest.mark.asyncio
async def test_github_source_rejects_oversized_bundles():
    from fixtures.github_source_fixture import COMMIT, REPOSITORY, REPOSITORY_ID, github_transport
    from src.services.github_marketplace import GitHubSourceVerifier

    upstream = source_files(app_manifest(), b"a" * (MAX_APP_SCRIPT_BYTES + 1))
    with pytest.raises(ValueError, match="size limit"):
        await GitHubSourceVerifier(github_transport(upstream)).build_source(
            REPOSITORY, REPOSITORY_ID, COMMIT, "acme.tasks", "1.1.0",
        )


@pytest.mark.asyncio
async def test_server_build_matches_void_pack_byte_for_byte(tmp_path):
    """The digest a reviewer approves equals the one `void pack` prints locally."""
    import shutil
    import subprocess
    from pathlib import Path
    from src.services.github_build import build_package
    from src.services.github_marketplace import GitHubBuildSource

    cli = Path(__file__).resolve().parents[4] / "void-sdk" / "packages" / "cli" / "dist" / "index.js"
    node = shutil.which("node")
    if not cli.is_file() or node is None:
        pytest.skip("Requires a built void-sdk checkout next to void-core.")
    files = {k: v for k, v in source_files(app_manifest(), b"console.log('same bytes')").items() if not k.startswith(("src/", "package"))}
    for path, raw in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes(raw)
    script = (
        f"import {{ loadProject, packProject }} from {json.dumps(cli.as_uri())};"
        f"const p = await packProject(await loadProject({json.dumps(str(tmp_path))}));"
        "process.stdout.write(p.sha256);"
    )
    local = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout
    payload, _ = await build_package(GitHubBuildSource("acme/tasks", 1, "1" * 40, "2" * 40, files))
    assert sha256(payload).hexdigest() == local
