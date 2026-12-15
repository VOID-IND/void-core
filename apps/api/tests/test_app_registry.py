from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZipFile, ZipInfo

import pytest
import pytest_asyncio
from httpx import AsyncClient, Response
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from src.core.config import settings
from src.core.security import create_access_token, create_mcp_oauth_access_token, create_refresh_token, hash_token_sha256
from src.models import Project, ResourceAccessGrant, User, Workspace, WorkspaceMembership
from src.models.app_registry import RegistryAppArtifact, RegistryAppVersion, WorkspaceAppInstallation
from src.models.extension_storage import ExtensionCollection, ExtensionRecord, ExtensionStorageCredential
from src.services import extension_storage_service as storage_limits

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

    async def upload(
        self, publisher_id: str, release_id: str, raw: bytes, *,
        digest: str | None = None, actor: User | None = None,
    ) -> Response:
        return await self.client.put(
            f"{ROOT}/publishers/{publisher_id}/versions/{release_id}/artifact",
            headers={
                **session_headers(actor or self.publisher),
                "Content-Type": "application/zip",
                "X-Artifact-SHA256": digest or sha256(raw).hexdigest(),
            },
            content=raw,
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


def package_for(manifest: dict, files: dict[str, dict] | None = None) -> bytes:
    objects = {"manifest.json": manifest}
    objects.update({module["entry"]: {} for module in manifest["modules"]})
    objects.update({collection["schemaPath"]: {"type": "object"} for collection in manifest["storage"]["collections"]})
    objects.update(files or {})
    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        for path, document in objects.items():
            archive.writestr(ZipInfo(path), json.dumps(document))
    return buf.getvalue()


def consent_for(release: dict, artifact: dict) -> dict:
    return {
        "version_id": release["id"],
        "manifest_digest": release["manifest_digest"],
        "artifact_digest": artifact["digest"],
        "approved_scopes": release["manifest"]["permissions"]["scopes"],
        "consent": "approve",
    }


def transition_for(release: dict, artifact: dict, installation: dict, *, approve: bool = False) -> dict:
    target = consent_for(release, artifact)
    approval = {key: target.pop(key) for key in ("approved_scopes", "consent")}
    target["expected_revision"] = installation["revision"]
    if approve:
        target["approval"] = approval
    return target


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
    artifact = data(await registry.upload(publisher["id"], release["id"], package_for(registry_manifest)))
    consent = consent_for(release, artifact)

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
    new_artifact = data(await registry.upload(publisher["id"], new_release["id"], package_for(new_manifest)))
    data(await registry.offer(publisher["id"], new_release["id"]))
    assert (await registry.client.post(workspace_path, headers=admin, json=consent_for(new_release, new_artifact))).status_code == 409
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
    artifact = data(await registry.upload(publisher["id"], release["id"], package_for(registry_manifest)))
    consent = consent_for(release, artifact)
    implicit = {key: value for key, value in consent.items() if key != "consent"}
    assert (await registry.client.post(workspace_path, headers=admin, json=implicit)).status_code == 422
    added_scope = dict(consent, approved_scopes=["storage:write"])
    assert (await registry.client.post(workspace_path, headers=admin, json=added_scope)).status_code == 409
    assert data(await registry.client.post(workspace_path, headers=admin, json=consent))["approved_scopes"] == []


async def test_artifact_verification_binds_bytes_and_release_manifest(registry, registry_manifest, db_sessions):
    publisher = data(await registry.create_publisher(), 201)
    release = data(await registry.publish(publisher["id"], registry_manifest))
    pub_id, release_id = publisher["id"], release["id"]
    raw = package_for(registry_manifest)
    assert (await registry.upload(pub_id, release_id, raw, actor=registry.member)).status_code == 404
    assert (await registry.upload(pub_id, release_id, raw, digest="0" * 64)).status_code == 422
    assert (await registry.upload(pub_id, release_id, b"ordinary non-ZIP data")).status_code == 422
    # Bodies above the 4 MiB upload ceiling are refused before parsing.
    assert (await registry.upload(pub_id, release_id, raw + b" " * (4 * 1024 * 1024))).status_code == 413
    # Declarative packages keep their 512 KiB limit, reported with the reason.
    oversized = await registry.upload(pub_id, release_id, raw + b" " * (512 * 1024))
    assert oversized.status_code == 422
    changed_manifest = package_for(dict(registry_manifest, name="Different metadata"))
    assert (await registry.upload(pub_id, release_id, changed_manifest)).status_code == 422
    extra_member = package_for(registry_manifest, {"ui/undeclared.json": {}})
    assert (await registry.upload(pub_id, release_id, extra_member)).status_code == 422

    offer = data(await registry.offer(pub_id, release_id))
    workspace_path = registry.workspace_path(registry.workspace, "installations")
    admin = session_headers(registry.administrator)
    unverified = consent_for(release, {"digest": sha256(raw).hexdigest()})
    assert (await registry.client.post(workspace_path, headers=admin, json=unverified)).status_code == 409
    assert offer["artifact"] is None

    artifact = data(await registry.upload(pub_id, release_id, raw))
    assert artifact["digest"] == sha256(raw).hexdigest()
    assert data(await registry.upload(pub_id, release_id, raw)) == artifact
    modified = package_for(registry_manifest, {registry_manifest["modules"][0]["entry"]: {"title": "Other content"}})
    assert (await registry.upload(pub_id, release_id, modified)).status_code == 409

    async with db_sessions() as db:
        with pytest.raises(IntegrityError, match="Verified registry artifacts are immutable"):
            await db.execute(
                update(RegistryAppArtifact).where(RegistryAppArtifact.version_id == UUID(release_id)).values(payload=modified)
            )
        await db.rollback()

    installed = data(await registry.client.post(workspace_path, headers=admin, json=consent_for(release, artifact)))
    assert installed["artifact_digest"] == artifact["digest"]
    assert installed["status"] == "active"


async def test_update_and_rollback_require_fresh_consent_for_added_scopes(registry, registry_manifest):
    publisher = data(await registry.create_publisher(), 201)
    initial = deepcopy(registry_manifest)
    initial["permissions"]["scopes"].remove("storage:write")
    initial_release, initial_artifact = await offered_package(registry, publisher, initial)
    expanded = dict(registry_manifest, version="0.2.0")
    expanded_release, expanded_artifact = await offered_package(registry, publisher, expanded)
    reduced_release, reduced_artifact = await offered_package(registry, publisher, dict(initial, version="0.3.0"))

    admin = session_headers(registry.administrator)
    path = registry.workspace_path(registry.workspace, "installations")
    installed = data(await registry.client.post(path, headers=admin, json=consent_for(initial_release, initial_artifact)))
    endpoint = f"{path}/{installed['id']}"
    upgrade = transition_for(expanded_release, expanded_artifact, installed)
    no_consent = await registry.client.post(f"{endpoint}/update", headers=admin, json=upgrade)
    assert no_consent.status_code == 409
    assert no_consent.json()["detail"] == {"code": "FRESH_CONSENT_REQUIRED", "added_scopes": ["storage:write"]}
    assert data(await registry.client.get(path, headers=admin)) == [installed]

    approved = transition_for(expanded_release, expanded_artifact, installed, approve=True)
    incorrect = dict(approved, approval={"approved_scopes": ["projects:read"], "consent": "approve"})
    assert (await registry.client.post(f"{endpoint}/update", headers=admin, json=incorrect)).status_code == 409
    enlarged = data(await registry.client.post(f"{endpoint}/update", headers=admin, json=approved))
    assert enlarged["revision"] == installed["revision"] + 1
    assert enlarged["artifact_digest"] == expanded_artifact["digest"]
    assert (await registry.client.post(f"{endpoint}/update", headers=admin, json=approved)).status_code == 409

    reduced_target = transition_for(reduced_release, reduced_artifact, enlarged)
    reduced = data(await registry.client.post(f"{endpoint}/update", headers=admin, json=reduced_target))
    assert "storage:write" not in reduced["approved_scopes"]
    rollback = transition_for(expanded_release, expanded_artifact, reduced)
    assert (await registry.client.post(f"{endpoint}/rollback", headers=admin, json=rollback)).status_code == 409
    rollback["approval"] = approved["approval"]
    restored = data(await registry.client.post(f"{endpoint}/rollback", headers=admin, json=rollback))
    assert restored["id"] == installed["id"]
    assert restored["version_id"] == expanded_release["id"]
    events = data(await registry.client.get(f"{endpoint}/events", headers=admin))
    assert [event["action"] for event in events] == ["rollback", "update", "update", "install"]
    assert [event["fresh_consent"] for event in events] == [True, False, True, True]


async def offered_package(registry, publisher, manifest, files=None):
    release = data(await registry.publish(publisher["id"], manifest))
    artifact = data(await registry.upload(publisher["id"], release["id"], package_for(manifest, files)))
    data(await registry.offer(publisher["id"], release["id"]))
    return release, artifact


async def test_rollback_and_revocation_enforce_history_schemas_and_tenant_scope(registry, registry_manifest):
    publisher = data(await registry.create_publisher(), 201)
    old_release, old_artifact = await offered_package(registry, publisher, registry_manifest)
    changed = dict(registry_manifest, version="0.2.0")
    path_schema = registry_manifest["storage"]["collections"][0]["schemaPath"]
    new_release, new_artifact = await offered_package(
        registry, publisher, changed, {path_schema: {"type": "object", "required": ["title"]}},
    )
    never_release, never_artifact = await offered_package(registry, publisher, dict(changed, version="0.3.0"))
    admin = session_headers(registry.administrator)
    path = registry.workspace_path(registry.workspace, "installations")
    installed = data(await registry.client.post(path, headers=admin, json=consent_for(old_release, old_artifact)))
    endpoint = f"{path}/{installed['id']}"
    unvisited = transition_for(never_release, never_artifact, installed)
    assert (await registry.client.post(f"{endpoint}/rollback", headers=admin, json=unvisited)).status_code == 409

    upgraded = data(await registry.client.post(
        f"{endpoint}/update", headers=admin, json=transition_for(new_release, new_artifact, installed)
    ))
    rollback = transition_for(old_release, old_artifact, upgraded)
    blocked = await registry.client.post(f"{endpoint}/rollback", headers=admin, json=rollback)
    assert blocked.status_code == 409 and "storage schemas" in blocked.json()["detail"]

    artifact_revoke = f"{ROOT}/publishers/{publisher['id']}/versions/{old_release['id']}/artifact/revoke"
    assert (await registry.client.post(artifact_revoke, headers=admin)).status_code == 404
    publisher_headers = session_headers(registry.publisher)
    assert data(await registry.client.post(artifact_revoke, headers=publisher_headers))["revoked_at"]
    blocked = await registry.client.post(f"{endpoint}/rollback", headers=admin, json=rollback)
    assert blocked.status_code == 409 and "revoked" in blocked.json()["detail"]

    wrong_endpoint = f"{registry.workspace_path(registry.second_workspace, 'installations')}/{installed['id']}"
    revoke = {"expected_revision": upgraded["revision"]}
    assert (await registry.client.post(f"{wrong_endpoint}/revoke", headers=session_headers(registry.second_owner), json=revoke)).status_code == 404
    assert (await registry.client.post(f"{endpoint}/revoke", headers=session_headers(registry.member), json=revoke)).status_code == 403

    active_artifact_revoke = f"{ROOT}/publishers/{publisher['id']}/versions/{new_release['id']}/artifact/revoke"
    data(await registry.client.post(active_artifact_revoke, headers=publisher_headers))
    blocked_installation = data(await registry.client.get(path, headers=admin))[0]
    assert blocked_installation["artifact_revoked"] is True
    assert blocked_installation["effective_scopes"] == []

    revoked = data(await registry.client.post(f"{endpoint}/revoke", headers=admin, json=revoke))
    assert revoked["status"] == "revoked" and revoked["approved_scopes"] == []
    assert revoked["artifact_revoked"] is True and revoked["effective_scopes"] == []
    assert (await registry.client.post(f"{endpoint}/update", headers=admin,
                                     json=transition_for(never_release, never_artifact, revoked))).status_code == 409
    assert (await registry.client.post(path, headers=admin, json=consent_for(old_release, old_artifact))).status_code == 409
    events = data(await registry.client.get(f"{endpoint}/events", headers=admin))
    assert events[0]["action"] == "revoke" and events[0]["approved_scopes"] == []


async def test_legacy_installation_requires_verified_artifact_and_reconsent(registry, registry_manifest, db_sessions):
    publisher = data(await registry.create_publisher(), 201)
    release = data(await registry.publish(publisher["id"], registry_manifest))
    data(await registry.offer(publisher["id"], release["id"]))
    async with db_sessions() as db:
        legacy = WorkspaceAppInstallation(
            workspace_id=registry.workspace.id, app_id=UUID(release["app_id"]), version_id=UUID(release["id"]),
            approved_scopes=registry_manifest["permissions"]["scopes"], consented_by=registry.administrator.id,
        )
        db.add(legacy)
        await db.commit()
    path = registry.workspace_path(registry.workspace, "installations")
    admin = session_headers(registry.administrator)
    prior = data(await registry.client.get(path, headers=admin))[0]
    assert prior["status"] == "pending_verification" and prior["artifact_digest"] is None
    artifact = data(await registry.upload(publisher["id"], release["id"], package_for(registry_manifest)))
    bound = data(await registry.client.post(path, headers=admin, json=consent_for(release, artifact)))
    assert bound["id"] == prior["id"]
    assert bound["artifact_digest"] == artifact["digest"]
    assert data(await registry.client.get(f"{path}/{bound['id']}/events", headers=admin))[0]["action"] == "verify"


STORAGE = "/api/v1/extension-storage"
NOTES = f"{STORAGE}/collections/notes/records"
NOTE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "minLength": 1},
        "labels": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
    },
    "required": ["title"],
    "additionalProperties": False,
}


def storage_auth(credential: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {credential['token']}"}


def credential_path(registry: RegistryFixture, workspace: Workspace, installation: dict) -> str:
    return f"{registry.workspace_path(workspace, 'installations')}/{installation['id']}/storage-credentials"


async def install_for(
    registry: RegistryFixture, release: dict, artifact: dict, workspace: Workspace, manager: User
) -> dict:
    return data(await registry.client.post(
        registry.workspace_path(workspace, "installations"),
        headers=session_headers(manager),
        json=consent_for(release, artifact),
    ))


async def mint(
    registry: RegistryFixture, installation: dict, scopes: list[str],
    workspace: Workspace | None = None, manager: User | None = None,
) -> dict:
    response = await registry.client.post(
        credential_path(registry, workspace or registry.workspace, installation),
        headers=session_headers(manager or registry.administrator),
        json={"scopes": scopes},
    )
    assert response.headers["cache-control"] == "no-store"
    return data(response, 201)


def note_schema_files(manifest: dict, schema: dict = NOTE_SCHEMA) -> dict:
    return {manifest["storage"]["collections"][0]["schemaPath"]: schema}


async def test_market_browse_is_workspace_scoped_and_reinstall_uses_fresh_storage(registry, registry_manifest):
    publisher = data(await registry.create_publisher(), 201)
    release, artifact = await offered_package(registry, publisher, registry_manifest, note_schema_files(registry_manifest))
    owner = session_headers(registry.administrator)
    member = session_headers(registry.member)
    market = registry.workspace_path(registry.workspace, "market")
    assert data(await registry.client.get(market, headers=member))[0]["version"]["id"] == release["id"]
    assert (await registry.client.get(market, headers=session_headers(registry.second_owner))).status_code == 403
    other_market = registry.workspace_path(registry.second_workspace, "market")
    assert data(await registry.client.get(other_market, headers=session_headers(registry.second_owner))) == []
    install_url = registry.workspace_path(registry.workspace, "installations")
    approval = consent_for(release, artifact)
    assert (await registry.client.post(install_url, headers=member, json=approval)).status_code == 403
    first = data(await registry.client.post(install_url, headers=owner, json=approval))
    offer = data(await registry.client.get(market, headers=member))[0]
    withdraw_url = registry.workspace_path(registry.workspace, f"offers/{offer['id']}/withdraw")
    assert (await registry.client.post(withdraw_url, headers=member)).status_code == 403
    assert (await registry.client.post(withdraw_url, headers=owner)).status_code == 409
    first_token = storage_auth(await mint(registry, first, ["storage:read", "storage:write"]))
    record = data(await registry.client.post(NOTES, headers=first_token, json={"title": "private historical note"}), 201)
    data(await registry.client.post(f"{install_url}/{first['id']}/revoke", headers=owner,
                                    json={"expected_revision": first["revision"]}))
    second = data(await registry.client.post(install_url, headers=owner, json=approval))
    assert second["id"] != first["id"]
    assert data(await registry.client.post(install_url, headers=owner, json=approval))["id"] == second["id"]
    second_token = storage_auth(await mint(registry, second, ["storage:read"]))
    assert data(await registry.client.get(NOTES, headers=second_token))["items"] == []
    assert (await registry.client.get(f"{NOTES}/{record['id']}", headers=second_token)).status_code == 404
    assert (await registry.client.get(NOTES, headers=first_token)).status_code == 401
    data(await registry.client.post(f"{install_url}/{second['id']}/revoke", headers=owner,
                                    json={"expected_revision": second["revision"]}))
    assert data(await registry.client.post(withdraw_url, headers=owner))
    assert data(await registry.client.get(market, headers=member)) == []
    assert (await registry.client.post(install_url, headers=owner, json=approval)).status_code == 404


async def test_extension_collection_validates_and_pages_records(registry, registry_manifest):
    pub = data(await registry.create_publisher(), 201)
    release, artifact = await offered_package(registry, pub, registry_manifest, note_schema_files(registry_manifest))
    installation = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    auth = storage_auth(await mint(registry, installation, ["storage:read", "storage:write"]))
    assert data(await registry.client.get(f"{STORAGE}/collections", headers=auth)) == [{"name": "notes", "schema_version": 1}]
    assert data(await registry.client.get(NOTES, headers=auth)) == {"items": [], "next_cursor": None}

    for invalid in ({}, {"title": ""}, {"title": "x", "extra": True}, {"title": "x", "labels": [1]}):
        response = await registry.client.post(NOTES, headers=auth, json=invalid)
        assert response.status_code == 422
    assert (await registry.client.post(NOTES, headers=auth, json={"title": "x" * 17000})).status_code == 413
    duplicate = await registry.client.post(
        NOTES, headers={**auth, "Content-Type": "application/json"}, content=b'{"title":"one","title":"two"}'
    )
    assert duplicate.status_code == 422

    first = data(await registry.client.post(NOTES, headers=auth, json={"title": "One"}), 201)
    second = data(await registry.client.post(NOTES, headers=auth, json={"title": "Two"}), 201)
    first, second = sorted([first, second], key=lambda item: UUID(item["id"]))
    first_page = data(await registry.client.get(NOTES, headers=auth, params={"limit": 1}))
    assert first_page == {"items": [first], "next_cursor": first["id"]}
    assert (await registry.client.delete(f"{NOTES}/{first['id']}", headers=auth)).status_code == 204
    next_page = data(await registry.client.get(NOTES, headers=auth, params={"limit": 1, "after": first_page["next_cursor"]}))
    assert next_page == {"items": [second], "next_cursor": None}
    replaced = data(await registry.client.put(f"{NOTES}/{second['id']}", headers=auth, json={"title": "Replaced"}))
    assert replaced["data"] == {"title": "Replaced"}
    assert data(await registry.client.get(f"{NOTES}/{second['id']}", headers=auth)) == replaced
    assert (await registry.client.get(f"{STORAGE}/collections/unknown/records", headers=auth)).status_code == 404


async def test_storage_quota_counts_all_collections_and_recovers_after_delete(registry, registry_manifest, monkeypatch):
    monkeypatch.setattr(storage_limits, "MAX_INSTALLATION_RECORDS", 2)
    monkeypatch.setattr(storage_limits, "MAX_INSTALLATION_BYTES", 45)
    registry_manifest["storage"]["collections"].append(
        {"name": "archive", "schemaPath": "schemas/archive.json", "schemaVersion": 1}
    )
    pub = data(await registry.create_publisher(), 201)
    release, artifact = await offered_package(registry, pub, registry_manifest, note_schema_files(registry_manifest))
    installation = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    auth = storage_auth(await mint(registry, installation, ["storage:read", "storage:write"]))
    archive = f"{STORAGE}/collections/archive/records"
    record = data(await registry.client.post(NOTES, headers=auth, json={"title": "one"}), 201)
    data(await registry.client.post(archive, headers=auth, json={"title": "two"}), 201)

    overflow = await registry.client.post(archive, headers=auth, json={"title": "three"})
    assert overflow.status_code == 409
    replace = f"{NOTES}/{record['id']}"
    overflow = await registry.client.put(replace, headers=auth, json={"title": "x" * 30})
    assert overflow.status_code == 409
    assert data(await registry.client.get(replace, headers=auth))["data"] == {"title": "one"}
    assert (await registry.client.delete(replace, headers=auth)).status_code == 204
    data(await registry.client.post(archive, headers=auth, json={"title": "fits again"}), 201)


async def test_same_app_installations_isolate_records_and_credentials_between_workspaces(
    registry, registry_manifest, db_sessions,
):
    async with db_sessions() as db:
        db.add(WorkspaceMembership(workspace_id=registry.second_workspace.id, user_id=registry.publisher.id, role="member"))
        await db.commit()

    pub = data(await registry.create_publisher(), 201)
    release, artifact = await offered_package(registry, pub, registry_manifest, note_schema_files(registry_manifest))
    data(await registry.offer(pub["id"], release["id"], registry.second_workspace))
    first = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    second = await install_for(registry, release, artifact, registry.second_workspace, registry.second_owner)
    first_credential = await mint(registry, first, ["storage:read", "storage:write"])
    second_credential = await mint(registry, second, ["storage:read", "storage:write"],
                                   registry.second_workspace, registry.second_owner)
    first_auth, second_auth = storage_auth(first_credential), storage_auth(second_credential)
    first_record = data(await registry.client.post(NOTES, headers=first_auth, json={"title": "First"}), 201)
    second_record = data(await registry.client.post(NOTES, headers=second_auth, json={"title": "Second"}), 201)

    assert data(await registry.client.get(NOTES, headers=first_auth))["items"] == [first_record]
    assert data(await registry.client.get(NOTES, headers=second_auth))["items"] == [second_record]
    foreign_record = f"{NOTES}/{second_record['id']}"
    assert (await registry.client.get(foreign_record, headers=first_auth)).status_code == 404
    assert (await registry.client.put(foreign_record, headers=first_auth, json={"title": "Other"})).status_code == 404
    assert (await registry.client.delete(foreign_record, headers=first_auth)).status_code == 404
    assert (await registry.client.get(NOTES, headers=session_headers(registry.administrator))).status_code == 401
    assert (await registry.client.get("/api/v1/workspaces", headers=first_auth)).status_code == 401

    second_manager = session_headers(registry.second_owner)
    mismatched = credential_path(registry, registry.second_workspace, first)
    assert (await registry.client.post(mismatched, headers=second_manager, json={"scopes": ["storage:read"]})).status_code == 404
    wrong_revoke = f"{credential_path(registry, registry.second_workspace, second)}/{first_credential['id']}"
    assert (await registry.client.delete(wrong_revoke, headers=second_manager)).status_code == 404

    async with db_sessions() as db:
        foreign_collection = await db.scalar(select(ExtensionCollection).where(
            ExtensionCollection.installation_id == UUID(second["id"])
        ))
        db.add(ExtensionRecord(
            workspace_id=registry.workspace.id, installation_id=UUID(first["id"]),
            collection_id=foreign_collection.id, schema_version=1, data={"title": "Mismatch"},
            size_bytes=20, updated_at=datetime.now(timezone.utc),
        ))
        with pytest.raises(IntegrityError, match="fk_extension_record_collection"):
            await db.flush()
        await db.rollback()


    first_manager = session_headers(registry.administrator)
    revoked = await registry.client.post(
        f"{registry.workspace_path(registry.workspace, 'installations')}/{first['id']}/revoke",
        headers=first_manager,
        json={"expected_revision": first["revision"]},
    )
    assert data(revoked)["status"] == "revoked"
    assert (await registry.client.get(NOTES, headers=first_auth)).status_code == 401
    assert data(await registry.client.get(NOTES, headers=second_auth))["items"] == [second_record]

async def test_storage_credentials_enforce_scope_expiry_and_individual_revocation(
    registry, registry_manifest, db_sessions, monkeypatch,
):
    pub = data(await registry.create_publisher(), 201)
    release, artifact = await offered_package(registry, pub, registry_manifest, note_schema_files(registry_manifest))
    installation = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    path = credential_path(registry, registry.workspace, installation)
    manager = session_headers(registry.administrator)
    assert (await registry.client.post(path, headers=session_headers(registry.member),
                                       json={"scopes": ["storage:read"]})).status_code == 403
    monkeypatch.setattr(storage_limits, "MAX_CREDENTIALS_PER_WINDOW", 2)
    read = await mint(registry, installation, ["storage:read"])
    write = await mint(registry, installation, ["storage:write"])
    assert (await registry.client.get(NOTES, headers=storage_auth(read))).status_code == 200
    assert (await registry.client.get(NOTES, headers=storage_auth(write))).status_code == 403
    assert (await registry.client.post(NOTES, headers=storage_auth(read), json={"title": "Denied"})).status_code == 403

    async with db_sessions() as db:
        row = await db.get(ExtensionStorageCredential, UUID(read["id"]))
        assert row.token_hash == hash_token_sha256(read["token"])
        assert row.expires_at - datetime.now(timezone.utc) <= timedelta(minutes=5)
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()
    assert (await registry.client.get(NOTES, headers=storage_auth(read))).status_code == 401

    replacement = await mint(registry, installation, ["storage:read"])
    assert (await registry.client.post(path, headers=manager, json={"scopes": ["storage:read"]})).status_code == 429
    assert (await registry.client.delete(f"{path}/{write['id']}", headers=manager)).status_code == 204
    assert (await registry.client.post(NOTES, headers=storage_auth(write), json={"title": "Revoked"})).status_code == 401
    assert (await registry.client.get(NOTES, headers=storage_auth(replacement))).status_code == 200


async def test_storage_credentials_follow_lifecycle_and_preserve_compatible_records(registry, registry_manifest):
    pub = data(await registry.create_publisher(), 201)
    release, artifact = await offered_package(registry, pub, registry_manifest, note_schema_files(registry_manifest))
    installed = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    auth = storage_auth(await mint(registry, installed, ["storage:read", "storage:write"]))
    record = data(await registry.client.post(NOTES, headers=auth, json={"title": "Persist"}), 201)

    manager = session_headers(registry.administrator)
    endpoint = f"{registry.workspace_path(registry.workspace, 'installations')}/{installed['id']}"
    changed = dict(registry_manifest, version="0.2.0")
    changed_release, changed_artifact = await offered_package(
        registry, pub, changed, note_schema_files(changed, {"type": "object"})
    )
    blocked = await registry.client.post(
        f"{endpoint}/update", headers=manager, json=transition_for(changed_release, changed_artifact, installed)
    )
    assert blocked.status_code == 409 and "data migration" in blocked.json()["detail"]

    compatible = dict(registry_manifest, version="0.3.0")
    newer, newer_artifact = await offered_package(registry, pub, compatible, note_schema_files(compatible))
    upgraded = data(await registry.client.post(
        f"{endpoint}/update", headers=manager, json=transition_for(newer, newer_artifact, installed)
    ))
    assert (await registry.client.get(NOTES, headers=auth)).status_code == 401
    after_update = storage_auth(await mint(registry, upgraded, ["storage:read"]))
    assert data(await registry.client.get(f"{NOTES}/{record['id']}", headers=after_update)) == record

    restored = data(await registry.client.post(
        f"{endpoint}/rollback", headers=manager, json=transition_for(release, artifact, upgraded)
    ))
    assert (await registry.client.get(NOTES, headers=auth)).status_code == 401
    assert (await registry.client.get(NOTES, headers=after_update)).status_code == 401
    current = storage_auth(await mint(registry, restored, ["storage:read"]))
    assert data(await registry.client.get(NOTES, headers=current))["items"] == [record]

    data(await registry.client.post(f"{endpoint}/revoke", headers=manager, json={"expected_revision": restored["revision"]}))
    assert (await registry.client.get(NOTES, headers=current)).status_code == 401
    cannot_mint = await registry.client.post(
        credential_path(registry, registry.workspace, restored), headers=manager, json={"scopes": ["storage:read"]}
    )
    assert cannot_mint.status_code == 409


async def test_artifact_revocation_blocks_storage_and_unsupported_schemas_fail_admission(registry, registry_manifest):
    pub = data(await registry.create_publisher(), 201)
    release = data(await registry.publish(pub["id"], registry_manifest))
    raw = package_for(registry_manifest, note_schema_files(registry_manifest, {
        "type": "object", "properties": {"title": {"$ref": "#/local-example"}},
    }))
    assert (await registry.upload(pub["id"], release["id"], raw)).status_code == 422

    registry_manifest["permissions"]["scopes"].remove("storage:write")
    registry_manifest["version"] = "0.2.0"
    release, artifact = await offered_package(registry, pub, registry_manifest, note_schema_files(registry_manifest))
    installed = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    credential = await mint(registry, installed, ["storage:read"])
    manager = session_headers(registry.administrator)
    cannot_expand = await registry.client.post(
        credential_path(registry, registry.workspace, installed), headers=manager, json={"scopes": ["storage:write"]}
    )
    assert cannot_expand.status_code == 403
    revoke = f"{ROOT}/publishers/{pub['id']}/versions/{release['id']}/artifact/revoke"
    data(await registry.client.post(revoke, headers=session_headers(registry.publisher)))
    assert (await registry.client.get(NOTES, headers=storage_auth(credential))).status_code == 401


def canvas_example():
    root = Path(__file__).parent / "fixtures/note-board"
    manifest = json.loads((root / "void.manifest.json").read_bytes())
    namespace = f"canvas-test-{uuid4().hex[:8]}"
    manifest.update(id=f"{namespace}.canvas", publisher=namespace, namespace=namespace)
    files = {
        path: json.loads((root / path).read_bytes())
        for path in ("ui/canvas.json", "schemas/note.json")
    }
    return manifest, files


async def test_note_board_uses_isolated_host_partitions_and_project_permissions(registry, db_sessions):
    manifest, files = canvas_example()
    publisher = data(await registry.create_publisher(slug=manifest["publisher"], namespace=manifest["namespace"]), 201)
    release, artifact = await offered_package(registry, publisher, manifest, files)
    installed = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    manager = session_headers(registry.administrator)
    viewer = session_headers(registry.member)
    second_manager = session_headers(registry.second_owner)
    modules = f"/api/v1/extension-host/workspaces/{registry.workspace.id}/modules"
    workspace_notes = f"{modules}/{installed['id']}/workspace-canvas/notes"
    project_notes = f"{modules}/{installed['id']}/project-canvas/notes"

    async with db_sessions() as db:
        first = Project(workspace_id=registry.workspace.id, name="Canvas project", slug="canvas-project",
                        created_by=registry.administrator.id)
        second = Project(workspace_id=registry.workspace.id, name="Other project", slug="other-project",
                         created_by=registry.administrator.id)
        foreign = Project(workspace_id=registry.second_workspace.id, name="Foreign project", slug="foreign-project",
                          created_by=registry.second_owner.id)
        db.add_all([first, second, foreign])
        await db.flush()
        db.add(ResourceAccessGrant(
            workspace_id=registry.workspace.id, user_id=registry.member.id, resource_type="project",
            resource_id=first.id, role="viewer",
        ))
        await db.commit()

    first_params = {"project_id": str(first.id)}
    second_params = {"project_id": str(second.id)}
    workspace_module = data(await registry.client.get(modules, headers=manager))["items"][0]
    assert workspace_module["module_id"] == "workspace-canvas"
    assert workspace_module["can_write"] is True
    tabs = data(await registry.client.get(modules, headers=viewer, params=first_params))["items"]
    assert len(tabs) == 1 and tabs[0]["module_id"] == "project-canvas" and tabs[0]["can_write"] is False
    assert (await registry.client.get(modules, headers=viewer)).status_code == 403
    assert (await registry.client.get(project_notes, headers=viewer, params=second_params)).status_code == 403
    assert (await registry.client.get(project_notes, headers=manager, params={"project_id": str(foreign.id)})).status_code == 404

    note = {"title": "Workspace decision", "body": "Shared on this surface", "lane": "decisions"}
    workspace_note = data(await registry.client.post(workspace_notes, headers=manager, json=note), 201)
    assert data(await registry.client.get(project_notes, headers=viewer, params=first_params))["items"] == []
    assert (await registry.client.post(project_notes, headers=viewer, params=first_params, json=note)).status_code == 403
    assert (await registry.client.post(project_notes, headers=manager, params=first_params,
                                       json=dict(note, lane="unknown"))).status_code == 422
    project_note = data(await registry.client.post(
        project_notes, headers=manager, params=first_params, json=dict(note, title="Project decision")
    ), 201)
    assert data(await registry.client.get(project_notes, headers=viewer, params=first_params))["items"] == [project_note]
    assert data(await registry.client.get(project_notes, headers=manager, params=second_params))["items"] == []
    direct_note = f"{project_notes}/{project_note['id']}"
    assert data(await registry.client.get(direct_note, headers=viewer, params=first_params)) == project_note
    assert (await registry.client.get(direct_note, headers=manager, params=second_params)).status_code == 404
    assert (await registry.client.get(direct_note, headers=viewer, params=second_params)).status_code == 403
    assert (await registry.client.get(f"{workspace_notes}/{project_note['id']}", headers=manager)).status_code == 404
    assert (await registry.client.delete(f"{project_notes}/{project_note['id']}", headers=manager,
                                         params=second_params)).status_code == 404
    assert (await registry.client.put(f"{project_notes}/{workspace_note['id']}", headers=manager,
                                      params=first_params, json=note)).status_code == 404
    changed = data(await registry.client.put(f"{project_notes}/{project_note['id']}", headers=manager,
                                             params=first_params, json=dict(project_note["data"], lane="ideas")))
    assert changed["data"]["lane"] == "ideas"

    raw_storage = storage_auth(await mint(registry, installed, ["storage:read", "storage:write"]))
    assert data(await registry.client.get(NOTES, headers=raw_storage))["items"] == []
    assert (await registry.client.put(f"{NOTES}/{project_note['id']}", headers=raw_storage,
                                      json=project_note["data"])).status_code == 404
    direct = data(await registry.client.post(NOTES, headers=raw_storage, json=dict(note, title="SDK note")), 201)
    assert data(await registry.client.get(NOTES, headers=raw_storage))["items"] == [direct]

    assert (await registry.client.delete(f"{workspace_notes}/{workspace_note['id']}", headers=manager)).status_code == 204
    assert data(await registry.client.get(project_notes, headers=viewer, params=first_params))["items"] == [changed]
    assert data(await registry.client.get(NOTES, headers=raw_storage))["items"] == [direct]

    foreign_modules = f"/api/v1/extension-host/workspaces/{registry.second_workspace.id}/modules"
    assert data(await registry.client.get(foreign_modules, headers=second_manager))["items"] == []
    assert (await registry.client.get(
        f"{foreign_modules}/{installed['id']}/workspace-canvas/notes", headers=second_manager
    )).status_code == 404

    revoke = f"{ROOT}/publishers/{publisher['id']}/versions/{release['id']}/artifact/revoke"
    data(await registry.client.post(revoke, headers=session_headers(registry.publisher)))
    assert data(await registry.client.get(modules, headers=manager))["items"] == []
    assert (await registry.client.get(direct_note, headers=viewer, params=first_params)).status_code == 404
    assert (await registry.client.get(project_notes, headers=viewer, params=first_params)).status_code == 404


async def test_host_admission_rejects_invalid_declarative_board(registry):
    manifest, files = canvas_example()
    publisher = data(await registry.create_publisher(slug=manifest["publisher"], namespace=manifest["namespace"]), 201)
    release = data(await registry.publish(publisher["id"], manifest))
    invalid = dict(files["ui/canvas.json"], collection="not-declared")
    response = await registry.upload(
        publisher["id"], release["id"], package_for(manifest, dict(files, **{"ui/canvas.json": invalid}))
    )
    assert response.status_code == 422
    assert "declared collection" in response.json()["detail"]


async def test_whiteboard_storage_and_availability_respect_workspace_boundaries(registry, db_sessions):
    root = Path(__file__).resolve().parents[3] / "examples/orbit-canvas"
    manifest = json.loads((root / "void.manifest.json").read_bytes())
    namespace = f"workspace-boards-{uuid4().hex[:8]}"
    manifest.update(id=f"{namespace}.canvas", publisher=namespace, namespace=namespace)
    files = {path: json.loads((root / path).read_bytes()) for path in ("ui/canvas.json", "schemas/whiteboard.json")}
    async with db_sessions() as db:
        db.add(WorkspaceMembership(workspace_id=registry.second_workspace.id, user_id=registry.publisher.id, role="member"))
        await db.commit()

    publisher = data(await registry.create_publisher(slug=namespace, namespace=namespace), 201)
    release, artifact = await offered_package(registry, publisher, manifest, files)
    data(await registry.offer(publisher["id"], release["id"], registry.second_workspace))
    installed = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    second = await install_for(registry, release, artifact, registry.second_workspace, registry.second_owner)
    async with db_sessions() as db:
        rows = (await db.execute(select(ExtensionCollection.workspace_id, ExtensionCollection.name).where(
            ExtensionCollection.installation_id.in_((UUID(installed["id"]), UUID(second["id"]))),
        ))).all()
        assert set(rows) == {(registry.workspace.id, "whiteboards"), (registry.second_workspace.id, "whiteboards")}

    manager = session_headers(registry.administrator)
    second_manager = session_headers(registry.second_owner)
    modules = f"/api/v1/extension-host/workspaces/{registry.workspace.id}/modules"
    second_modules = f"/api/v1/extension-host/workspaces/{registry.second_workspace.id}/modules"
    records = f"{STORAGE}/workspaces/{registry.workspace.id}/modules/{installed['id']}/workspace-canvas/records"
    second_records = f"{STORAGE}/workspaces/{registry.second_workspace.id}/modules/{second['id']}/workspace-canvas/records"
    installation = f"{registry.workspace_path(registry.workspace, 'installations')}/{installed['id']}"
    assert data(await registry.client.get(modules, headers=manager))["items"][0]["type"] == "whiteboard"
    board = {"title": "Plan", "elements": [
        {"kind": "arrow", "x": 10, "y": 30, "x2": 160, "y2": 140, "text": ""},
    ]}
    saved = data(await registry.client.post(records, headers=manager, json=board), 201)
    record = f"{records}/{saved['id']}"
    assert data(await registry.client.get(record, headers=manager))["data"] == board
    assert (await registry.client.get(record, headers=second_manager)).status_code == 403
    assert data(await registry.client.get(second_records, headers=second_manager))["items"] == []
    assert (await registry.client.put(
        f"{second_records}/{saved['id']}", headers=second_manager, json=board,
    )).status_code == 404
    assert (await registry.client.post(records, headers=manager, json={
        **board, "elements": [{**board["elements"][0], "kind": "html"}],
    })).status_code == 422

    credential = storage_auth(await mint(registry, installed, ["storage:read"]))
    direct = f"{STORAGE}/collections/whiteboards/records/{saved['id']}"
    assert (await registry.client.get(direct, headers=credential)).status_code == 404
    availability = f"{installation}/availability"
    expected = {"expected_revision": installed["revision"], "enabled": False}
    assert (await registry.client.post(availability, headers=second_manager, json=expected)).status_code == 403
    paused = data(await registry.client.post(availability, headers=manager, json=expected))
    assert paused["status"] == "disabled" and paused["effective_scopes"] == []
    assert data(await registry.client.get(modules, headers=manager))["items"] == []
    assert (await registry.client.get(record, headers=manager)).status_code == 404
    assert (await registry.client.get(direct, headers=credential)).status_code == 401
    assert (await registry.client.post(availability, headers=manager, json=expected)).status_code == 409

    resumed = data(await registry.client.post(
        availability, headers=manager, json={"expected_revision": paused["revision"], "enabled": True},
    ))
    assert resumed["status"] == "active" and resumed["effective_scopes"] == installed["effective_scopes"]
    assert data(await registry.client.get(record, headers=manager))["data"] == board
    assert (await registry.client.get(direct, headers=credential)).status_code == 401
    removed = data(await registry.client.post(
        f"{installation}/revoke", headers=manager, json={"expected_revision": resumed["revision"]},
    ))
    assert removed["status"] == "revoked"
    assert (await registry.client.get(record, headers=manager)).status_code == 404
    assert (await registry.client.post(
        availability, headers=manager, json={"expected_revision": removed["revision"], "enabled": True},
    )).status_code == 409
    events = data(await registry.client.get(f"{installation}/events", headers=manager))
    assert [event["action"] for event in events] == ["revoke", "enable", "disable", "install"]
    assert data(await registry.client.get(second_modules, headers=second_manager))["items"]


@pytest.fixture
def sandbox_package():
    fixture = Path(__file__).parent / "fixtures/sandbox-panel"
    manifest = json.loads((fixture / "void.manifest.json").read_bytes())
    namespace = f"sandbox-{uuid4().hex[:8]}"
    manifest.update(id=f"{namespace}.notes", publisher=namespace, namespace=namespace)
    files = {
        "ui/notes.json": {
            "hostVersion": 1, "type": "sandbox-worker", "collection": "notes",
            "script": (fixture / "worker.js").read_text(),
        },
        "schemas/note.json": json.loads((fixture / "schemas/note.json").read_bytes()),
    }
    return manifest, files


async def test_sandbox_admission_is_local_opt_in_and_workspace_only(registry, sandbox_package, monkeypatch):
    manifest, files = sandbox_package
    publisher = data(await registry.create_publisher(slug=manifest["publisher"], namespace=manifest["namespace"]), 201)
    release = data(await registry.publish(publisher["id"], manifest))
    artifact = package_for(manifest, files)
    monkeypatch.setattr(settings, "SANDBOXED_EXTENSION_UI_ENABLED", False)
    assert (await registry.upload(publisher["id"], release["id"], artifact)).status_code == 422
    monkeypatch.setattr(settings, "SANDBOXED_EXTENSION_UI_ENABLED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert (await registry.upload(publisher["id"], release["id"], artifact)).status_code == 422
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", "https://void.example")
    assert (await registry.upload(publisher["id"], release["id"], artifact)).status_code == 422
    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", "http://127.0.0.1:3316")
    invalid = deepcopy(manifest)
    invalid["version"] = "0.1.1"
    invalid["modules"][0]["type"] = "project.tab"
    invalid["permissions"]["scopes"].append("projects:read")
    project_release = data(await registry.publish(publisher["id"], invalid))
    assert (await registry.upload(publisher["id"], project_release["id"], package_for(invalid, files))).status_code == 422
    data(await registry.upload(publisher["id"], release["id"], artifact))


async def test_sandbox_source_and_storage_are_bound_to_consent_workspace_and_revision(
    registry, db_sessions, sandbox_package, monkeypatch,
):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", "http://127.0.0.1:3316")
    monkeypatch.setattr(settings, "SANDBOXED_EXTENSION_UI_ENABLED", True)
    manifest, files = sandbox_package
    manifest["modules"].append(dict(manifest["modules"][0], id="other-notes", title="Other notes"))
    publisher = data(await registry.create_publisher(slug=manifest["publisher"], namespace=manifest["namespace"]), 201)
    async with db_sessions() as db:
        db.add(WorkspaceMembership(workspace_id=registry.second_workspace.id, user_id=registry.publisher.id, role="member"))
        await db.commit()
    release, artifact = await offered_package(registry, publisher, manifest, files)
    data(await registry.offer(publisher["id"], release["id"], registry.second_workspace))

    def module_path(workspace, installation_id):
        return f"/workspaces/{workspace.id}/modules/{installation_id}/sandbox-notes/sandbox"

    a = session_headers(registry.administrator)
    b = session_headers(registry.second_owner)
    modules = f"/api/v1/extension-host/workspaces/{registry.workspace.id}/modules"
    assert data(await registry.client.get(modules, headers=a))["items"] == []
    installed = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    second = await install_for(registry, release, artifact, registry.second_workspace, registry.second_owner)
    source = f"/api/v1/extension-host{module_path(registry.workspace, installed['id'])}"
    path = f"{STORAGE}{module_path(registry.workspace, installed['id'])}/records"
    source_request = await registry.client.get(source, headers=a, params={"revision": installed["revision"]})
    assert data(source_request) == {"script": files["ui/notes.json"]["script"], "can_write": True}
    assert source_request.headers["Cache-Control"] == "no-store"
    assert "script" not in data(await registry.client.get(modules, headers=a))["items"][0]
    params = {"revision": installed["revision"]}
    assert (await registry.client.get(source, headers=b, params=params)).status_code == 403
    assert (await registry.client.get(source, headers=session_headers(registry.private_member), params=params)).status_code == 403
    assert (await registry.client.post(path, headers=a, params=params, json={"other": "invalid"})).status_code == 422
    record = data(await registry.client.post(path, headers=a, params=params, json={"text": "Workspace A"}), 201)
    assert data(await registry.client.get(path, headers=a, params=params))["items"] == [record]
    other_module = path.replace("/sandbox-notes/", "/other-notes/")
    assert data(await registry.client.get(other_module, headers=a, params=params))["items"] == []
    assert (await registry.client.get(f"{other_module}/{record['id']}", headers=a, params=params)).status_code == 404
    second_path = f"{STORAGE}{module_path(registry.second_workspace, second['id'])}/records"
    second_params = {"revision": second["revision"]}
    assert data(await registry.client.get(second_path, headers=b, params=second_params))["items"] == []
    assert (await registry.client.get(f"{second_path}/{record['id']}", headers=b, params=second_params)).status_code == 404
    old_module_in_b = f"{STORAGE}{module_path(registry.second_workspace, installed['id'])}/records"
    assert (await registry.client.get(old_module_in_b, headers=b, params=params)).status_code == 404
    credential = storage_auth(await mint(registry, installed, ["storage:read"]))
    assert (await registry.client.get(f"{NOTES}/{record['id']}", headers=credential)).status_code == 404

    manage = f"{registry.workspace_path(registry.workspace, 'installations')}/{installed['id']}"
    paused = data(await registry.client.post(
        f"{manage}/availability", headers=a, json={"expected_revision": installed["revision"], "enabled": False},
    ))
    assert (await registry.client.head(source, headers=a, params=params)).status_code == 404
    assert (await registry.client.post(path, headers=a, params=params, json={"text": "Blocked"})).status_code == 404
    resumed = data(await registry.client.post(
        f"{manage}/availability", headers=a, json={"expected_revision": paused["revision"], "enabled": True},
    ))
    assert (await registry.client.head(source, headers=a, params=params)).status_code == 409
    new_params = {"revision": resumed["revision"]}
    assert (await registry.client.head(source, headers=a, params=new_params)).status_code == 204
    assert data(await registry.client.get(f"{path}/{record['id']}", headers=a, params=new_params)) == record

    monkeypatch.setattr(settings, "SANDBOXED_EXTENSION_UI_ENABLED", False)
    assert data(await registry.client.get(modules, headers=a))["items"] == []
    assert (await registry.client.get(source, headers=a, params=new_params)).status_code == 404
    monkeypatch.setattr(settings, "SANDBOXED_EXTENSION_UI_ENABLED", True)
    data(await registry.client.post(
        f"{ROOT}/publishers/{publisher['id']}/versions/{release['id']}/artifact/revoke",
        headers=session_headers(registry.publisher),
    ))
    assert (await registry.client.head(source, headers=a, params=new_params)).status_code == 404
    assert (await registry.client.get(path, headers=a, params=new_params)).status_code == 404


async def test_sandbox_read_only_consent_disallows_writes(registry, sandbox_package, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", "http://127.0.0.1:3316")
    monkeypatch.setattr(settings, "SANDBOXED_EXTENSION_UI_ENABLED", True)
    manifest, files = sandbox_package
    manifest["permissions"]["scopes"] = ["storage:read"]
    publisher = data(await registry.create_publisher(slug=manifest["publisher"], namespace=manifest["namespace"]), 201)
    release, artifact = await offered_package(registry, publisher, manifest, files)
    installed = await install_for(registry, release, artifact, registry.workspace, registry.administrator)
    manager = session_headers(registry.administrator)
    base = f"/workspaces/{registry.workspace.id}/modules/{installed['id']}/sandbox-notes/sandbox"
    params = {"revision": installed["revision"]}
    assert not data(await registry.client.get(f"/api/v1/extension-host{base}", headers=manager, params=params))["can_write"]
    # The browser bridge and server independently enforce the same write capability.
    assert (await registry.client.post(
        f"{STORAGE}{base}/records", headers=manager, params=params, json={"text": "Blocked"},
    )).status_code == 403
