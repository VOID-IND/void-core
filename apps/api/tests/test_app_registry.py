from copy import deepcopy
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient, Response
from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError

from src.core.config import settings
from src.core.security import create_access_token, create_mcp_oauth_access_token, create_refresh_token
from src.models import User, Workspace, WorkspaceMembership
from src.models.app_registry import RegistryAppVersion, WorkspaceAppInstallation

ROOT = "/api/v1/app-registry"
MANIFEST_SAMPLE = Path(__file__).resolve().parents[3] / "packages/app-specification/examples/notes.manifest.json"


@dataclass(frozen=True)
class RegistryFixture:
    client: AsyncClient
    publisher: User
    administrator: User
    second_owner: User
    member: User
    private_member: User
    unverified: User
    workspace: Workspace
    second_workspace: Workspace

    async def create_publisher(self, actor: User | None = None, slug: str = "example-team", namespace: str = "example"):
        return await self.client.post(
            f"{ROOT}/publishers",
            headers=session_headers(actor or self.publisher),
            json={"name": "Example Team", "slug": slug, "namespace": namespace},
        )

    async def publish(self, publisher_id: str, manifest: dict, actor: User | None = None) -> Response:
        return await self.client.post(
            f"{ROOT}/publishers/{publisher_id}/versions",
            headers=session_headers(actor or self.publisher),
            json=manifest,
        )

    async def offer(self, publisher_id: str, release_id: str, workspace: Workspace | None = None) -> Response:
        return await self.client.post(
            f"{ROOT}/publishers/{publisher_id}/versions/{release_id}/offers",
            headers=session_headers(self.publisher),
            json={"workspace_id": str((workspace or self.workspace).id)},
        )

    def workspace_path(self, workspace: Workspace, resource: str) -> str:
        return f"{ROOT}/workspaces/{workspace.id}/{resource}"


def session_headers(user: User) -> dict[str, str]:
    token = create_access_token(
        subject=str(user.id),
        scoped_workspace_id=str(user.scoped_workspace_id) if user.scoped_workspace_id else None,
        is_private_member=user.is_private_member,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def registry(local_api_client, db_sessions, monkeypatch):
    monkeypatch.setattr(settings, "PRIVATE_APP_REGISTRY_ENABLED", True)
    async with db_sessions() as db:
        publisher = User(display_name="Publisher", is_email_verified=True)
        admin = User(display_name="First workspace owner", is_email_verified=True)
        second_owner = User(display_name="Second workspace owner", is_email_verified=True)
        member = User(display_name="Workspace member", is_email_verified=True)
        unverified = User(display_name="Unverified account")
        db.add_all([publisher, admin, second_owner, member, unverified])
        await db.flush()
        workspace = Workspace(name="First", slug=f"registry-first-{uuid4().hex}", owner_id=admin.id)
        second_workspace = Workspace(name="Second", slug=f"registry-second-{uuid4().hex}", owner_id=second_owner.id)
        db.add_all([workspace, second_workspace])
        await db.flush()
        private_member = User(
            display_name="Private member", is_private_member=True,
            is_email_verified=True, scoped_workspace_id=workspace.id,
        )
        db.add(private_member)
        await db.flush()
        db.add_all([
            WorkspaceMembership(workspace_id=workspace.id, user_id=publisher.id, role="member"),
            WorkspaceMembership(workspace_id=workspace.id, user_id=member.id, role="member"),
            WorkspaceMembership(workspace_id=workspace.id, user_id=private_member.id, role="admin"),
        ])
        await db.commit()

    return RegistryFixture(local_api_client, publisher, admin, second_owner, member, private_member, unverified,
                           workspace, second_workspace)


@pytest.fixture
def registry_manifest() -> dict:
    manifest = json.loads(MANIFEST_SAMPLE.read_bytes())
    manifest.update(id="example.notes", publisher="example-team", namespace="example")
    return manifest


def data(response: Response, status: int = 200):
    assert response.status_code == status, response.text
    return response.json()["data"]


def consent_for(release: dict) -> dict:
    return {
        "version_id": release["id"],
        "manifest_digest": release["manifest_digest"],
        "approved_scopes": release["manifest"]["permissions"]["scopes"],
        "consent": "approve",
    }


async def test_registry_is_disabled_without_explicit_configuration(registry, monkeypatch):
    monkeypatch.setattr(settings, "PRIVATE_APP_REGISTRY_ENABLED", False)
    response = await registry.client.get(f"{ROOT}/publishers", headers=session_headers(registry.publisher))
    assert response.status_code == 404


async def test_registry_accepts_only_human_access_tokens(registry):
    user_id = str(registry.publisher.id)
    refresh = create_refresh_token(user_id)
    mcp = create_mcp_oauth_access_token(
        subject=user_id, client_id="test", scope="workspaces:read",
        audience="http://test/mcp", jti=str(uuid4()),
    )
    expired = create_access_token(user_id, expires_delta=timedelta(seconds=-30))
    pats = await registry.client.post(
        "/api/v1/auth/me/tokens", headers=session_headers(registry.publisher), json={"name": "Registry test"}
    )
    pat = data(pats, 201)["token"]
    for token in (refresh, mcp, expired, pat):
        response = await registry.client.get(f"{ROOT}/publishers", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401


async def test_publisher_namespaces_are_owned_and_private(registry, registry_manifest):
    created = data(await registry.create_publisher(), 201)
    publisher_id = created["id"]
    assert UUID(publisher_id).version == 7
    assert created["owner_id"] == str(registry.publisher.id)
    assert (await registry.create_publisher(registry.member, slug="different")).status_code == 409
    assert (await registry.create_publisher(registry.member, namespace="different")).status_code == 409
    assert (await registry.create_publisher(namespace="void")).status_code == 422
    assert (await registry.create_publisher(registry.unverified, "unverified", "unverified")).status_code == 403
    assert (await registry.create_publisher(registry.private_member, "private", "private")).status_code == 403

    other_publishers = await registry.client.get(f"{ROOT}/publishers", headers=session_headers(registry.member))
    assert data(other_publishers) == []
    other_versions = await registry.client.get(
        f"{ROOT}/publishers/{publisher_id}/versions", headers=session_headers(registry.member)
    )
    assert other_versions.status_code == 404
    assert (await registry.publish(publisher_id, registry_manifest, registry.member)).status_code == 404
    assert (await registry.publish(publisher_id, dict(registry_manifest, publisher="another"))).status_code == 403
    assert (
        await registry.publish(publisher_id, dict(registry_manifest, id="another.notes", namespace="another"))
    ).status_code == 403


async def test_release_is_validated_content_addressed_and_immutable(registry, registry_manifest, db_sessions):
    publisher = data(await registry.create_publisher(), 201)
    release = data(await registry.publish(publisher["id"], registry_manifest))
    expected = sha256(json.dumps(registry_manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert release["manifest_digest"] == expected
    assert UUID(release["id"]).version == 7
    assert UUID(release["app_id"]).version == 7
    assert data(await registry.publish(publisher["id"], dict(reversed(list(registry_manifest.items()))))) == release
    assert (await registry.publish(publisher["id"], dict(registry_manifest, name="New title"))).status_code == 409

    endpoint = f"{ROOT}/publishers/{publisher['id']}/versions"
    auth = session_headers(registry.publisher)
    invalid = (
        (b'{"id":"first","id":"second"}', 422),
        (br'{"\ud800":"invalid key"}', 422),
        (b" " * (64 * 1024 + 1), 413),
        (json.dumps(dict(registry_manifest, name="Invalid\x00title")).encode(), 422),
    )
    for raw, expected_status in invalid:
        response = await registry.client.post(endpoint, headers={**auth, "Content-Type": "application/json"}, content=raw)
        assert response.status_code == expected_status, response.text
    assert (
        await registry.publish(
            publisher["id"],
            dict(registry_manifest, platformApi={"minimum": "2.0.0", "maximumExclusive": "3.0.0"}),
        )
    ).status_code == 422

    version_id = UUID(release["id"])
    for action in (
        update(RegistryAppVersion).where(RegistryAppVersion.id == version_id).values(version="9.0.0"),
        delete(RegistryAppVersion).where(RegistryAppVersion.id == version_id),
    ):
        async with db_sessions() as db:
            with pytest.raises(IntegrityError, match="Registry app versions are immutable"):
                await db.execute(action)
            await db.rollback()

    updated = data(await registry.publish(publisher["id"], dict(registry_manifest, version="0.2.0")))
    assert updated["app_id"] == release["app_id"]
    assert updated["id"] != release["id"]
    first, second = sorted((updated, release), key=lambda item: UUID(item["id"]), reverse=True)
    page = data(await registry.client.get(endpoint, params={"limit": 1}, headers=auth))
    assert page == [first]
    assert data(await registry.client.get(endpoint, params={"before": first["id"]}, headers=auth)) == [second]


async def test_workspace_offer_and_consent_do_not_cross_tenants(registry, registry_manifest, db_sessions):
    publisher = data(await registry.create_publisher(), 201)
    release = data(await registry.publish(publisher["id"], registry_manifest))
    workspace_path = registry.workspace_path(registry.workspace, "installations")
    second_path = registry.workspace_path(registry.second_workspace, "installations")
    offers_path = registry.workspace_path(registry.workspace, "offers")
    second_offers = registry.workspace_path(registry.second_workspace, "offers")
    admin = session_headers(registry.administrator)
    second_admin = session_headers(registry.second_owner)
    consent = consent_for(release)

    assert (await registry.offer(publisher["id"], release["id"], registry.second_workspace)).status_code == 403
    assert (await registry.client.post(workspace_path, headers=admin, json=consent)).status_code == 404

    offer = data(await registry.offer(publisher["id"], release["id"]))
    assert data(await registry.offer(publisher["id"], release["id"])) == offer
    assert offer["version"] == release
    assert data(await registry.client.get(offers_path, headers=admin)) == [offer]
    assert data(await registry.client.get(second_offers, headers=second_admin)) == []
    assert (await registry.client.get(offers_path, headers=second_admin)).status_code == 403
    assert (await registry.client.post(second_path, headers=second_admin, json=consent)).status_code == 404

    for user in (registry.publisher, registry.member, registry.private_member):
        denied = await registry.client.post(workspace_path, headers=session_headers(user), json=consent)
        assert denied.status_code == 403

    for bad in (
        dict(consent, manifest_digest="0" * 64),
        dict(consent, approved_scopes=["projects:read"]),
    ):
        assert (await registry.client.post(workspace_path, headers=admin, json=bad)).status_code == 409
    assert (await registry.client.post(workspace_path, headers=admin, json=dict(consent, consent="reject"))).status_code == 422
    assert data(await registry.client.get(workspace_path, headers=admin)) == []

    installed = data(await registry.client.post(workspace_path, headers=admin, json=consent))
    assert UUID(installed["id"]).version == 7
    assert installed["version_id"] == release["id"]
    assert installed["workspace_id"] == str(registry.workspace.id)
    assert installed["consented_by"] == str(registry.administrator.id)
    assert installed["approved_scopes"] == sorted(consent["approved_scopes"])
    assert data(await registry.client.post(workspace_path, headers=admin, json=consent)) == installed

    # A valid offer in the first workspace cannot satisfy the foreign key in the second workspace.
    async with db_sessions() as db:
        db.add(WorkspaceAppInstallation(
            workspace_id=registry.second_workspace.id,
            app_id=UUID(release["app_id"]),
            version_id=UUID(release["id"]),
            approved_scopes=consent["approved_scopes"],
            consented_by=registry.second_owner.id,
        ))
        with pytest.raises(IntegrityError, match="fk_installation_workspace_offer"):
            await db.flush()
        await db.rollback()

    new_manifest = deepcopy(registry_manifest)
    new_manifest["version"] = "0.2.0"
    new_manifest["permissions"]["scopes"].remove("storage:write")
    new_release = data(await registry.publish(publisher["id"], new_manifest))
    data(await registry.offer(publisher["id"], new_release["id"]))
    assert (await registry.client.post(workspace_path, headers=admin, json=consent_for(new_release))).status_code == 409
    assert data(await registry.client.get(workspace_path, headers=admin)) == [installed]
    assert data(await registry.client.get(second_path, headers=second_admin)) == []


async def test_zero_scope_installation_still_requires_explicit_consent(registry, registry_manifest):
    publisher = data(await registry.create_publisher(), 201)
    registry_manifest["modules"] = registry_manifest["modules"][:1]
    registry_manifest["permissions"]["scopes"] = []
    registry_manifest["storage"]["collections"] = []
    release = data(await registry.publish(publisher["id"], registry_manifest))
    data(await registry.offer(publisher["id"], release["id"]))
    admin = session_headers(registry.administrator)
    workspace_path = registry.workspace_path(registry.workspace, "installations")
    consent = consent_for(release)
    implicit = {key: value for key, value in consent.items() if key != "consent"}
    assert (await registry.client.post(workspace_path, headers=admin, json=implicit)).status_code == 422
    added_scope = dict(consent, approved_scopes=["storage:write"])
    assert (await registry.client.post(workspace_path, headers=admin, json=added_scope)).status_code == 409
    assert data(await registry.client.post(workspace_path, headers=admin, json=consent))["approved_scopes"] == []
