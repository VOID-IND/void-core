from dataclasses import dataclass
from io import BytesIO
import json
from zipfile import ZipFile

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import update

from fixtures.github_source_fixture import COMMIT, REPOSITORY, REPOSITORY_ID, github_transport
from src.api.v1.marketplace import github_source
from src.core.config import settings
from src.models.workspace import WorkspaceMembership
from src.services.github_marketplace import GitHubSourceVerifier
from src.main import app
from test_app_registry import (
    RegistryFixture,
    consent_for,
    data,
    package_for,
    registry,
    registry_manifest,
    session_headers,
)

pytestmark = pytest.mark.asyncio


@dataclass
class MarketplaceFixture:
    registry: RegistryFixture
    release: dict
    artifact: dict
    publisher_id: str
    source_files: dict[str, bytes]
    requests: list[str]

    @property
    def path(self):
        return f"/api/v1/marketplace/workspaces/{self.registry.workspace.id}/submissions"

    @property
    def payload(self):
        return {
            "publisher_id": self.publisher_id, "version_id": self.release["id"], "artifact_digest": self.artifact["digest"],
            "repository": REPOSITORY.upper(), "commit_sha": COMMIT,
        }

    async def submit(self, actor=None, **overrides):
        return await self.registry.client.post(
            self.path, headers=session_headers(actor or self.registry.publisher), json={**self.payload, **overrides},
        )


@pytest_asyncio.fixture
async def marketplace(registry, registry_manifest, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", "http://127.0.0.1:3316")
    monkeypatch.setattr(settings, "PRIVATE_MARKETPLACE_ENABLED", True)
    monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_TOKEN", None)
    monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_REPOSITORIES", {registry_manifest["id"]: REPOSITORY})
    publisher = data(await registry.create_publisher(), 201)
    release = data(await registry.publish(publisher["id"], registry_manifest))
    package = package_for(registry_manifest)
    artifact = data(await registry.upload(publisher["id"], release["id"], package))
    with ZipFile(BytesIO(package)) as archive:
        sources = {("void.manifest.json" if name == "manifest.json" else name): archive.read(name)
                   for name in archive.namelist()}
    requests = []

    def observe(request):
        requests.append(request.url.path)

    app.dependency_overrides[github_source] = lambda: GitHubSourceVerifier(
        github_transport(sources, on_request=observe)
    )
    try:
        yield MarketplaceFixture(registry, release, artifact, publisher["id"], sources, requests)
    finally:
        app.dependency_overrides.pop(github_source, None)


async def test_verified_submission_requires_independent_review_and_workspace_consent(marketplace, db_sessions):
    reg = marketplace.registry
    headers = session_headers(reg.administrator)
    publisher = session_headers(reg.publisher)
    second = session_headers(reg.second_owner)
    async with db_sessions() as db:
        await db.execute(update(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == reg.workspace.id, WorkspaceMembership.user_id == reg.publisher.id,
        ).values(role="admin"))
        await db.commit()

    install_path = reg.workspace_path(reg.workspace, "installations")
    offers_path = reg.workspace_path(reg.workspace, "offers")
    consent = consent_for(marketplace.release, marketplace.artifact)
    assert (await reg.offer(marketplace.publisher_id, marketplace.release["id"])).status_code == 409
    assert (await reg.client.post(install_path, headers=headers, json=consent)).status_code == 404
    submission = data(await marketplace.submit(), 201)
    assert submission["repository"] == REPOSITORY and submission["repository_id"] == REPOSITORY_ID
    assert submission["artifact_digest"] == marketplace.artifact["digest"]
    assert submission["status"] == "pending"
    assert any("/git/blobs/" in path for path in marketplace.requests)
    observed = list(marketplace.requests)
    assert data(await marketplace.submit(), 201) == submission
    assert marketplace.requests == observed
    assert (await marketplace.submit(commit_sha="a" * 40)).status_code == 409
    assert data(await reg.client.get(offers_path, headers=headers)) == []
    assert (await reg.client.post(install_path, headers=headers, json=consent)).status_code == 404

    second_market = f"/api/v1/marketplace/workspaces/{reg.second_workspace.id}/submissions"
    assert data(await reg.client.get(second_market, headers=second)) == []
    assert (await reg.client.get(marketplace.path, headers=second)).status_code == 403
    assert (await reg.client.get(marketplace.path, headers=session_headers(reg.private_member))).status_code == 403
    assert data(await reg.client.get(marketplace.path, headers=session_headers(reg.member))) == []
    review = f"{marketplace.path}/{submission['id']}/review"
    approval = {"decision": "approved", "artifact_digest": submission["artifact_digest"]}
    assert (await reg.client.post(review, headers=publisher, json=approval)).status_code == 403
    assert (await reg.client.post(review, headers=session_headers(reg.member), json=approval)).status_code == 403
    assert (await reg.client.post(f"{second_market}/{submission['id']}/review", headers=second, json=approval)).status_code == 404
    assert (await reg.client.post(review, headers=headers, json={**approval, "artifact_digest": "0" * 64})).status_code == 409
    approved = data(await reg.client.post(review, headers=headers, json=approval))
    assert approved["status"] == "approved" and approved["reviewed_by"] == str(reg.administrator.id)
    assert data(await reg.client.post(review, headers=headers, json=approval)) == approved
    assert (await reg.client.post(review, headers=headers, json={
        **approval, "decision": "rejected", "review_note": "Conflicting decision",
    })).status_code == 409
    offers = data(await reg.client.get(offers_path, headers=headers))
    assert [offer["artifact"]["digest"] for offer in offers] == [submission["artifact_digest"]]
    assert data(await reg.client.get(install_path, headers=headers)) == []
    assert data(await reg.client.post(install_path, headers=headers, json=consent))["status"] == "active"
    assert data(await reg.client.get(reg.workspace_path(reg.second_workspace, "offers"), headers=second)) == []


async def test_rejection_is_terminal_and_creates_no_offer(marketplace):
    reg = marketplace.registry
    headers = session_headers(reg.administrator)
    submission = data(await marketplace.submit(), 201)
    path = f"{marketplace.path}/{submission['id']}/review"
    decision = {"decision": "rejected", "artifact_digest": submission["artifact_digest"]}
    assert (await reg.client.post(path, headers=headers, json=decision)).status_code == 422
    decision["review_note"] = "Needs a permission justification."
    assert data(await reg.client.post(path, headers=headers, json=decision))["review_note"] == decision["review_note"]
    assert data(await reg.client.get(marketplace.path, params={"status": "rejected"}, headers=headers))[0]["id"] == submission["id"]
    assert data(await reg.client.get(marketplace.path, params={"status": "pending"}, headers=headers)) == []
    assert (await reg.client.post(path, headers=headers, json={**decision, "decision": "approved"})).status_code == 409
    assert data(await reg.client.get(reg.workspace_path(reg.workspace, "offers"), headers=headers)) == []


async def test_revocation_and_repository_ownership_gates(marketplace, monkeypatch):
    reg = marketplace.registry
    headers = session_headers(reg.administrator)
    assert (await marketplace.submit(actor=reg.administrator)).status_code == 404
    assert (await marketplace.submit(repository="https://github.com/example/app")).status_code == 422
    assert (await marketplace.submit(repository="void-ind/void-core")).status_code == 403
    assert (await marketplace.submit(repository="other/another-app")).status_code == 403
    monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_REPOSITORIES", {
        marketplace.release["manifest"]["id"]: REPOSITORY, "another.app": REPOSITORY,
    })
    assert (await marketplace.submit()).status_code == 403
    assert marketplace.requests == []
    monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_REPOSITORIES", {marketplace.release["manifest"]["id"]: REPOSITORY})
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert (await marketplace.submit()).status_code == 404
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    submission = data(await marketplace.submit(), 201)
    revocation = f"/api/v1/app-registry/publishers/{marketplace.publisher_id}/versions/{marketplace.release['id']}/artifact/revoke"
    data(await reg.client.post(revocation, headers=session_headers(reg.publisher)))
    review = f"{marketplace.path}/{submission['id']}/review"
    assert (await reg.client.post(review, headers=headers, json={
        "decision": "approved", "artifact_digest": submission["artifact_digest"],
    })).status_code == 409
    assert data(await reg.client.get(reg.workspace_path(reg.workspace, "offers"), headers=headers)) == []


async def test_github_redirects_symlinks_and_modified_source_fail_closed(marketplace):
    observed = []

    def redirect(request):
        observed.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://example.invalid/another-repository"})

    app.dependency_overrides[github_source] = lambda: GitHubSourceVerifier(
        github_transport(marketplace.source_files, on_request=redirect)
    )
    assert (await marketplace.submit()).status_code == 502
    assert observed == [f"https://api.github.com/repos/{REPOSITORY}"]
    app.dependency_overrides[github_source] = lambda: GitHubSourceVerifier(
        github_transport(marketplace.source_files, modes={"void.manifest.json": "120000"})
    )
    assert (await marketplace.submit()).status_code == 422

    sources = dict(marketplace.source_files)
    name = "void.manifest.json"
    raw = sources[name]
    assert json.loads(raw)["id"] == marketplace.release["manifest"]["id"]
    sources[name] = raw[:-1] + b" "
    assert len(sources[name]) == len(raw)
    app.dependency_overrides[github_source] = lambda: GitHubSourceVerifier(github_transport(sources))
    assert (await marketplace.submit()).status_code == 422
    assert data(await marketplace.registry.client.get(
        marketplace.path, headers=session_headers(marketplace.registry.administrator),
    )) == []
