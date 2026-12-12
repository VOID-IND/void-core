import pytest
from pydantic import SecretStr
from sqlalchemy import delete

from src.core.config import settings
from src.core.security import hash_password
from src.models.workspace import Workspace
from test_app_registry import data, registry, session_headers
from test_developer_portal import portal

pytestmark = pytest.mark.asyncio
BASE = "/api/v1/control"
KEY = "test-control-server-key-used-only-with-isolated-postgres"


@pytest.fixture
def control(monkeypatch):
    monkeypatch.setattr(settings, "CENTRAL_MARKETPLACE_ENABLED", True)
    monkeypatch.setattr(settings, "CONTROL_SERVICE_KEY", SecretStr(KEY))
    monkeypatch.setattr(settings, "CONTROL_ADMIN_EMAIL", "operator@example.test")
    monkeypatch.setattr(settings, "CONTROL_ADMIN_PASSWORD_HASH", SecretStr(hash_password("separate test password")))
    return {"X-Void-Control-Key": KEY}


def login_payload():
    return {
        "email": "operator@example.test", "password": "separate test password",
    }


async def test_control_password_sign_in_replaces_session_and_revokes_logout(registry, control):
    client = registry.client
    assert (await client.get(f"{BASE}/submissions", headers=session_headers(registry.administrator))).status_code == 401
    assert (await client.post(f"{BASE}/session", headers={**control, "Origin": "https://foreign.example"},
                             json=login_payload())).status_code == 401
    auth = data(await client.post(f"{BASE}/session", headers=control, json=login_payload()))
    headers = {**control, "X-Void-Control-Session": auth["session"]}
    assert data(await client.get(f"{BASE}/submissions", headers=headers)) == []
    assert (await client.post(f"{BASE}/session", headers=control,
                             json={**login_payload(), "email": "other@example.test"})).status_code == 401
    assert (await client.get(f"{BASE}/submissions", headers=headers)).status_code == 200
    replacement = data(await client.post(f"{BASE}/session", headers=control, json=login_payload()))
    assert (await client.get(f"{BASE}/submissions", headers=headers)).status_code == 401
    headers["X-Void-Control-Session"] = replacement["session"]
    assert data(await client.delete(f"{BASE}/session", headers=headers))
    assert (await client.get(f"{BASE}/submissions", headers=headers)).status_code == 401


async def test_control_lockout_is_persistent(registry, control):
    client = registry.client
    for _ in range(5):
        response = await client.post(f"{BASE}/session", headers=control,
                                     json={**login_payload(), "password": "wrong"})
        assert response.status_code == 401
    assert (await client.post(f"{BASE}/session", headers=control, json=login_payload())).status_code == 429


async def test_only_control_can_publish_and_second_workspace_can_install(portal, control, monkeypatch, db_sessions):
    reg = portal.registry
    client = reg.client
    url = "/api/v1/auth/me/developer"
    monkeypatch.setattr(settings, "CENTRAL_MARKETPLACE_ENABLED", False)
    legacy_link = data(await portal.link(), 201)
    legacy = data(await portal.submit(legacy_link), 201)
    legacy_review = f"/api/v1/marketplace/workspaces/{reg.workspace.id}/submissions/{legacy['id']}/review"
    legacy_decision = {"decision": "approved", "artifact_digest": legacy["artifact_digest"]}
    assert data(await client.post(legacy_review, headers=session_headers(reg.administrator), json=legacy_decision))["status"] == "approved"
    monkeypatch.setattr(settings, "CENTRAL_MARKETPLACE_ENABLED", True)
    assert (await client.put(url, headers=session_headers(reg.private_member), json={"enabled": True})).status_code == 403
    assert (await portal.link()).status_code == 403
    assert data(await client.put(url, headers=session_headers(reg.publisher), json={"enabled": True}))["developer_enabled"]
    link = data(await portal.link(), 201)
    submission = data(await portal.submit(link), 201)
    assert submission["id"] != legacy["id"] and submission["artifact_digest"] == legacy["artifact_digest"]
    payload = {"decision": "approved", "artifact_digest": submission["artifact_digest"]}
    old = f"/api/v1/marketplace/workspaces/{reg.workspace.id}/submissions/{submission['id']}/review"
    assert (await client.post(old, headers=session_headers(reg.administrator), json=payload)).status_code == 403
    second = session_headers(reg.second_owner)
    market = reg.workspace_path(reg.second_workspace, "publications")
    assert data(await client.get(market, headers=second)) == []

    auth = data(await client.post(f"{BASE}/session", headers=control, json=login_payload()))
    headers = {**control, "X-Void-Control-Session": auth["session"]}
    (pending,) = data(await client.get(f"{BASE}/submissions", headers=headers))
    assert pending["id"] == submission["id"]
    assert (await client.post(f"{BASE}/submissions/{legacy['id']}/review", headers=headers, json=payload)).status_code == 404
    endpoint = f"{BASE}/submissions/{submission['id']}/review"
    assert (await client.post(endpoint, headers=headers, json={**payload, "artifact_digest": "0" * 64})).status_code == 409
    assert data(await client.post(endpoint, headers=headers, json=payload))["status"] == "approved"

    (offer,) = data(await client.get(market, headers=second))
    version = offer["version"]
    install = {"version_id": version["id"], "manifest_digest": version["manifest_digest"],
               "artifact_digest": offer["artifact"]["digest"],
               "approved_scopes": version["manifest"]["permissions"]["scopes"], "consent": "approve"}
    assert data(await client.post(reg.workspace_path(reg.second_workspace, "installations"),
                                  headers=second, json=install))["status"] == "active"
    assert (await client.get(market, headers=session_headers(reg.member))).status_code == 403
    async with db_sessions.begin() as db:
        await db.execute(delete(Workspace).where(Workspace.id == reg.workspace.id))
    assert data(await client.get(market, headers=second))[0]["version"]["id"] == version["id"]
    assert data(await client.get(f"{BASE}/submissions?status=approved", headers=headers))[0]["workspace_id"] is None
