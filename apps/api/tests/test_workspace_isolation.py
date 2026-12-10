from dataclasses import dataclass
import json
from uuid import uuid4

import pytest_asyncio
from sqlalchemy import delete

from src.core.security import create_access_token, create_refresh_token
from src.models import (
    Competition,
    Project,
    Research,
    ResourceAccessGrant,
    User,
    Workspace,
    WorkspaceMembership,
)


@dataclass(frozen=True)
class WorkspaceFixture:
    alpha: Workspace
    beta: Workspace
    owner: User
    beta_owner: User
    peer: User
    uninvited_to_chat: User
    private: User
    visible_project: Project
    hidden_project: Project
    beta_project: Project
    visible_research: Research


def headers(user: User) -> dict[str, str]:
    token = create_access_token(
        subject=str(user.id),
        scoped_workspace_id=str(user.scoped_workspace_id) if user.scoped_workspace_id else None,
        is_private_member=user.is_private_member,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def tenants(db_sessions):
    suffix = uuid4().hex[:8]
    async with db_sessions() as db:
        owner = User(display_name="Alpha owner")
        beta_owner = User(display_name="Beta owner")
        peer = User(display_name="Alpha peer")
        uninvited_to_chat = User(display_name="Alpha workspace member")
        db.add_all([owner, beta_owner, peer, uninvited_to_chat])
        await db.flush()

        alpha = Workspace(name="Alpha", slug=f"alpha-{suffix}", owner_id=owner.id)
        beta = Workspace(name="Beta", slug=f"beta-{suffix}", owner_id=beta_owner.id)
        db.add_all([alpha, beta])
        await db.flush()

        private = User(display_name="Private Alpha", is_private_member=True, scoped_workspace_id=alpha.id)
        db.add(private)
        await db.flush()
        db.add_all(
            [
                WorkspaceMembership(workspace_id=alpha.id, user_id=peer.id, role="member"),
                WorkspaceMembership(workspace_id=alpha.id, user_id=uninvited_to_chat.id, role="member"),
                WorkspaceMembership(workspace_id=alpha.id, user_id=private.id, role="member"),
                WorkspaceMembership(workspace_id=beta.id, user_id=private.id, role="admin"),
                WorkspaceMembership(workspace_id=beta.id, user_id=owner.id, role="member"),
            ]
        )

        visible = Project(workspace_id=alpha.id, name="Visible project", slug="visible", created_by=owner.id)
        hidden = Project(workspace_id=alpha.id, name="Hidden project", slug="hidden", created_by=owner.id)
        foreign = Project(workspace_id=beta.id, name="Beta project", slug="foreign", created_by=beta_owner.id)
        competition = Competition(workspace_id=alpha.id, name="Hidden competition", slug="competition", created_by=owner.id)
        research = Research(workspace_id=alpha.id, title="Visible research", slug="research", created_by=owner.id)
        db.add_all([visible, hidden, foreign, competition, research])
        await db.flush()
        db.add_all(
            [
                ResourceAccessGrant(
                    workspace_id=alpha.id, user_id=peer.id, resource_type="project", resource_id=visible.id, role="viewer"
                ),
                ResourceAccessGrant(
                    workspace_id=alpha.id, user_id=peer.id, resource_type="research", resource_id=research.id, role="viewer"
                ),
                ResourceAccessGrant(
                    workspace_id=beta.id, user_id=peer.id, resource_type="project", resource_id=hidden.id, role="viewer"
                ),
            ]
        )
        await db.commit()

    return WorkspaceFixture(alpha, beta, owner, beta_owner, peer, uninvited_to_chat, private, visible, hidden, foreign, research)


async def test_project_and_chat_context_lists_require_matching_workspace_grants(local_api_client, tenants):
    client = local_api_client
    auth = headers(tenants.peer)
    alpha = {"workspace_id": str(tenants.alpha.id)}
    beta = {"workspace_id": str(tenants.beta.id)}

    projects = await client.get("/api/v1/projects", params=alpha, headers=auth)
    assert projects.status_code == 200
    assert {item["id"] for item in projects.json()["data"]} == {str(tenants.visible_project.id)}

    options = await client.get("/api/v1/chat/context-options", params=alpha, headers=auth)
    assert options.status_code == 200
    assert options.json()["data"] == {
        "projects": [{"id": str(tenants.visible_project.id), "title": tenants.visible_project.name}],
        "competitions": [],
        "researches": [{"id": str(tenants.visible_research.id), "title": tenants.visible_research.title}],
    }
    search = await client.get("/api/v1/search", params={**alpha, "types": "project"}, headers=auth)
    assert search.status_code == 200
    assert [item["id"] for item in search.json()["data"]] == [f"project:{tenants.visible_project.id}"]

    for endpoint in ("/api/v1/projects", "/api/v1/researches", "/api/v1/search", "/api/v1/chat/context-options"):
        denied = await client.get(endpoint, params=beta, headers=auth)
        assert denied.status_code == 403, (endpoint, denied.text)

    foreign = await client.get(
        f"/api/v1/projects/{tenants.beta_project.id}", params=alpha, headers=headers(tenants.owner)
    )
    assert foreign.status_code == 404
    visible = await client.get(f"/api/v1/projects/{tenants.visible_project.id}", params=alpha, headers=auth)
    hidden = await client.get(f"/api/v1/projects/{tenants.hidden_project.id}", params=alpha, headers=auth)
    assert (visible.status_code, hidden.status_code) == (200, 403)


async def test_private_identity_cannot_use_a_membership_in_another_workspace(local_api_client, tenants):
    auth = headers(tenants.private)
    alpha = {"workspace_id": str(tenants.alpha.id)}
    beta = {"workspace_id": str(tenants.beta.id)}

    allowed = await local_api_client.get("/api/v1/chat/context-options", params=alpha, headers=auth)
    assert allowed.status_code == 200
    assert allowed.json()["data"] == {"projects": [], "competitions": [], "researches": []}

    for endpoint in (
        "/api/v1/chat/members",
        "/api/v1/chat/threads",
        "/api/v1/chat/context-options",
        "/api/v1/projects",
        "/api/v1/researches",
        f"/api/v1/projects/{tenants.beta_project.id}",
    ):
        denied = await local_api_client.get(endpoint, params=beta, headers=auth)
        assert denied.status_code == 403, (endpoint, denied.text)


async def test_mcp_project_listing_enforces_workspace_and_grant_scope(local_api_client, tenants):
    async def list_projects(workspace: Workspace, user: User):
        response = await local_api_client.post(
            "/api/v1/mcp",
            headers=headers(user),
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "list_projects", "arguments": {"workspace_id": str(workspace.id)}},
            },
        )
        assert response.status_code == 200
        return response.json()["result"]

    allowed = await list_projects(tenants.alpha, tenants.peer)
    assert {project["id"] for project in json.loads(allowed["content"][0]["text"])} == {
        str(tenants.visible_project.id)
    }
    denied = await list_projects(tenants.beta, tenants.private)
    assert denied["isError"] is True
    assert tenants.beta_project.name not in denied["content"][0]["text"]


async def test_chat_attachments_and_messages_stop_at_current_workspace_participants(
    local_api_client, db_sessions, tenants, monkeypatch
):
    client = local_api_client
    notified = []

    async def record_push_jobs(jobs):
        notified.extend(job["user_id"] for job in jobs)

    monkeypatch.setattr("src.api.v1.chat.dispatch_chat_pushes_background", record_push_jobs)
    owner_auth = headers(tenants.owner)
    peer_auth = headers(tenants.peer)
    other_auth = headers(tenants.uninvited_to_chat)
    beta_auth = headers(tenants.beta_owner)
    upload = await client.post(
        "/api/v1/chat/attachments",
        headers=owner_auth,
        json={
            "workspace_id": str(tenants.alpha.id),
            "filename": "private.txt",
            "mime_type": "text/plain",
            "kind": "doc",
            "data_base64": "aGVsbG8=",
        },
    )
    assert upload.status_code == 200
    attachment = upload.json()["data"]
    url = attachment["url"]
    assert (await client.get(url, headers=owner_auth)).content == b"hello"
    assert (await client.get(url, headers=peer_auth)).status_code == 404
    assert (await client.get(url, headers=beta_auth)).status_code == 403
    refresh = create_refresh_token(subject=str(tenants.owner.id))
    assert (await client.get(url, headers={"Authorization": f"Bearer {refresh}"})).status_code == 401

    async def create_thread(workspace: Workspace, peer: User) -> str:
        response = await client.post(
            "/api/v1/chat/threads/dm",
            headers=owner_auth,
            json={"workspace_id": str(workspace.id), "peer_user_id": str(peer.id)},
        )
        assert response.status_code == 200, response.text
        return f"/api/v1/chat/threads/{response.json()['data']['id']}/messages"

    alpha_chat = await create_thread(tenants.alpha, tenants.peer)
    beta_chat = await create_thread(tenants.beta, tenants.beta_owner)
    wrong = await client.post(beta_chat, headers=owner_auth, json={"attachments": [attachment]})
    assert wrong.status_code == 403
    sent = await client.post(alpha_chat, headers=owner_auth, json={"attachments": [attachment]})
    assert sent.status_code == 200, sent.text
    assert tenants.peer.id in notified

    fetched = await client.get(url, headers=peer_auth)
    assert fetched.status_code == 200 and fetched.content == b"hello"
    assert fetched.headers["cache-control"] == "private, no-store"
    assert (await client.get(url, headers=other_auth)).status_code == 404
    assert (await client.get(alpha_chat, headers=peer_auth)).status_code == 200
    assert (await client.get(alpha_chat, headers=other_auth)).status_code == 403
    assert (await client.get(alpha_chat, headers=beta_auth)).status_code == 403

    async with db_sessions() as db:
        await db.execute(
            delete(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == tenants.alpha.id,
                WorkspaceMembership.user_id == tenants.peer.id,
            )
        )
        await db.commit()
    assert (await client.get(alpha_chat, headers=peer_auth)).status_code == 403
    assert (await client.get(url, headers=peer_auth)).status_code == 403
    notified.clear()
    assert (await client.post(alpha_chat, headers=owner_auth, json={"content": "Still in Alpha"})).status_code == 200
    assert not notified
