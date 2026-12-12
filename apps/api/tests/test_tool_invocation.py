from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import pytest
from sqlalchemy import update

from src.core.security import create_mcp_oauth_access_token
from src.models import WorkspaceMembership
from src.models.app_registry import WorkspaceInstallationEvent
from src.services import extension_tools
from test_app_registry import ROOT, STORAGE, mint, registry, registry_manifest, session_headers, storage_auth, data
from test_extension_tools import catalog, install, prepare, tool_manifest

pytestmark = pytest.mark.asyncio


def invocation_manifest(template):
    manifest = tool_manifest(template)
    manifest["permissions"]["scopes"] += ["tools:invoke", "storage:read", "storage:write"]
    manifest["storage"]["collections"] = [
        {"name": "notes", "schemaPath": "schemas/note.json", "schemaVersion": 1},
        {"name": "archive", "schemaPath": "schemas/archive.json", "schemaVersion": 1},
    ]
    manifest["tools"][0]["operation"] = {"type": "storage.count", "collection": "notes"}
    return manifest


def invoke_url(workspace, installed):
    return f"{catalog(workspace)}/{installed['id']}/find-notes/invoke"


def target(installed, artifact):
    return {"installation_revision": installed["revision"], "artifact_digest": artifact["digest"]}


def audit_url(workspace):
    return f"/api/v1/extension-host/workspaces/{workspace.id}/tool-invocations"


async def test_invocation_counts_only_its_fixed_collection_and_workspace(registry, registry_manifest, db_sessions):
    publisher = data(await registry.create_publisher(), 201)["id"]
    async with db_sessions.begin() as db:
        db.add(WorkspaceMembership(workspace_id=registry.second_workspace.id, user_id=registry.publisher.id, role="member"))
    release, artifact = await prepare(registry, publisher, invocation_manifest(registry_manifest))
    data(await registry.offer(publisher, release["id"], registry.second_workspace))
    first = await install(registry, release, artifact)
    second = await install(registry, release, artifact, registry.second_workspace, registry.second_owner)
    one = storage_auth(await mint(registry, first, ["storage:write"]))
    two = storage_auth(await mint(registry, second, ["storage:write"], registry.second_workspace, registry.second_owner))
    for headers, collection, label in [
        (one, "notes", "private-one"), (one, "archive", "different-collection"),
        (two, "notes", "private-two"), (two, "notes", "private-three"),
    ]:
        data(await registry.client.post(f"{STORAGE}/collections/{collection}/records", headers=headers, json={"label": label}), 201)

    member = session_headers(registry.member)
    second_owner = session_headers(registry.second_owner)
    assert (await registry.client.post(invoke_url(registry.second_workspace, second), headers=member, json=target(second, artifact))).status_code == 403
    assert (await registry.client.post(invoke_url(registry.second_workspace, first), headers=second_owner, json=target(first, artifact))).status_code == 404
    call = await registry.client.post(invoke_url(registry.workspace, first), headers=member, json=target(first, artifact))
    assert call.headers["cache-control"] == "no-store"
    assert data(call)["count"] == 1
    assert data(await registry.client.post(
        invoke_url(registry.second_workspace, second), headers=second_owner, json=target(second, artifact),
    ))["count"] == 2
    assert (await registry.client.get(audit_url(registry.workspace), headers=member)).status_code == 403
    (entry,) = data(await registry.client.get(audit_url(registry.workspace), headers=session_headers(registry.administrator)))["items"]
    assert entry["id"] == data(call)["invocation_id"] and entry["actor_id"] == str(registry.member.id)
    assert entry["artifact_digest"] == artifact["digest"] and entry["outcome"] == "succeeded"
    assert "private-one" not in json.dumps(entry) and "count" not in entry
    second_entries = data(await registry.client.get(audit_url(registry.second_workspace), headers=second_owner))["items"]
    assert [item["installation_id"] for item in second_entries] == [second["id"]]


@pytest.mark.parametrize("change", ["pause", "uninstall", "artifact", "consent"])
async def test_invocation_rechecks_installation_consent_and_artifact(registry, registry_manifest, db_sessions, change):
    publisher = data(await registry.create_publisher(), 201)["id"]
    release, artifact = await prepare(registry, publisher, invocation_manifest(registry_manifest))
    installed = await install(registry, release, artifact)
    actor = session_headers(registry.administrator)
    url = invoke_url(registry.workspace, installed)
    payload = target(installed, artifact)
    assert data(await registry.client.post(url, headers=actor, json=payload))["count"] == 0
    endpoint = f"{registry.workspace_path(registry.workspace, 'installations')}/{installed['id']}"
    if change == "pause":
        data(await registry.client.post(f"{endpoint}/availability", headers=actor, json={
            "expected_revision": installed["revision"], "enabled": False,
        }))
    elif change == "uninstall":
        data(await registry.client.post(f"{endpoint}/revoke", headers=actor, json={"expected_revision": installed["revision"]}))
    elif change == "artifact":
        data(await registry.client.post(
            f"{ROOT}/publishers/{publisher}/versions/{release['id']}/artifact/revoke", headers=session_headers(registry.publisher),
        ))
    else:
        async with db_sessions.begin() as db:
            await db.execute(update(WorkspaceInstallationEvent).where(
                WorkspaceInstallationEvent.workspace_id == registry.workspace.id,
                WorkspaceInstallationEvent.installation_id == installed["id"],
            ).values(approved_scopes=["tools:discover", "storage:read"]))
    assert (await registry.client.post(url, headers=actor, json=payload)).status_code == 404
    entries = data(await registry.client.get(audit_url(registry.workspace), headers=actor))["items"]
    assert {entry["outcome"] for entry in entries} == {"succeeded", "denied"}


async def test_invocation_checks_pins_and_both_minute_budgets(registry, registry_manifest, monkeypatch):
    monkeypatch.setattr(extension_tools, "ACTOR_CALLS_PER_MINUTE", 2)
    monkeypatch.setattr(extension_tools, "INSTALLATION_CALLS_PER_MINUTE", 3)
    now = datetime.now(timezone.utc).replace(second=20, microsecond=0)

    async def invocation_time(_db):
        return now

    monkeypatch.setattr(extension_tools, "_invocation_time", invocation_time)
    publisher = data(await registry.create_publisher(), 201)["id"]
    release, artifact = await prepare(registry, publisher, invocation_manifest(registry_manifest))
    installed = await install(registry, release, artifact)
    actor, member = session_headers(registry.administrator), session_headers(registry.member)
    url = invoke_url(registry.workspace, installed)
    payload = target(installed, artifact)

    stale = await registry.client.post(url, headers=actor, json={**payload, "artifact_digest": "0" * 64})
    assert stale.status_code == 409
    assert (await registry.client.post(url, headers=actor, json={**payload, "installation_revision": 0})).status_code == 409
    for _ in range(2):
        assert (await registry.client.post(url, headers=actor, json=payload)).status_code == 200
    for _ in range(2):
        limited = await registry.client.post(url, headers=actor, json=payload)
        assert limited.status_code == 429 and 1 <= int(limited.headers["retry-after"]) <= 60
    assert (await registry.client.post(url, headers=member, json=payload)).status_code == 200
    assert (await registry.client.post(url, headers=member, json=payload)).status_code == 429
    records = data(await registry.client.get(audit_url(registry.workspace), headers=actor))["items"]
    assert sum(item["outcome"] == "succeeded" for item in records) == 3
    assert sum(item["outcome"] == "limited" for item in records) == 2
    assert sum(item["outcome"] == "denied" for item in records) == 1
    first_page = data(await registry.client.get(audit_url(registry.workspace), headers=actor, params={"limit": 2}))
    assert first_page["items"] == records[:2] and first_page["next_cursor"] == records[1]["id"]
    now += timedelta(minutes=1)
    assert (await registry.client.post(url, headers=actor, json=payload)).status_code == 200


async def test_mcp_invocation_uses_separate_scope_and_workspace_pin(registry, registry_manifest):
    publisher = data(await registry.create_publisher(), 201)["id"]
    release, artifact = await prepare(registry, publisher, invocation_manifest(registry_manifest))
    installed = await install(registry, release, artifact)
    args = {
        **target(installed, artifact), "workspace_id": str(registry.workspace.id),
        "installation_id": installed["id"], "tool_id": "find-notes",
    }

    async def rpc(scope, pinned):
        token = create_mcp_oauth_access_token(
            subject=str(registry.administrator.id), client_id="invocation-client", scope=scope,
            audience="http://test/mcp", jti=str(uuid4()), workspace_id=str(pinned.id),
        )
        return await registry.client.post("/mcp", headers={"Authorization": f"Bearer {token}"}, json={
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "invoke_extension_tool", "arguments": args},
        })

    assert (await rpc("extensions:read", registry.workspace)).status_code == 403
    assert (await rpc("extensions:invoke", registry.second_workspace)).json()["result"]["isError"] is True
    response = (await rpc("extensions:invoke", registry.workspace)).json()["result"]
    assert response["isError"] is False
    assert json.loads(response["content"][0]["text"])["count"] == 0
