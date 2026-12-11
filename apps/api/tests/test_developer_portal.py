from dataclasses import dataclass
from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest
import pytest_asyncio

from fixtures.github_source_fixture import COMMIT, REPOSITORY, REPOSITORY_ID, fixture_files, github_transport
from src.api.v1.marketplace import github_source
from src.core.config import settings
from src.main import app
from src.services.github_marketplace import GitHubSourceVerifier
from test_app_registry import RegistryFixture, data, registry, session_headers

pytestmark = pytest.mark.asyncio


@dataclass
class PortalFixture:
    registry: RegistryFixture
    publisher_id: str
    package: bytes

    @property
    def repositories(self):
        return f"/api/v1/developer-portal/publishers/{self.publisher_id}/repositories"

    @property
    def history(self):
        return (
            f"/api/v1/developer-portal/publishers/{self.publisher_id}/workspaces/"
            f"{self.registry.workspace.id}/submissions"
        )

    async def link(self, actor=None, **changes):
        return await self.registry.client.post(
            self.repositories, headers=session_headers(actor or self.registry.publisher),
            json={"app_key": "orbit.canvas", "repository": REPOSITORY.upper(), **changes},
        )

    async def submit(self, link, *, content=None, actor=None, workspace=None, media_type="application/zip"):
        return await self.registry.client.post(
            f"{self.repositories}/{link['id']}/submissions",
            params={"workspace_id": str((workspace or self.registry.workspace).id), "commit_sha": COMMIT},
            headers={**session_headers(actor or self.registry.publisher), "Content-Type": media_type},
            content=self.package if content is None else content,
        )


@pytest_asyncio.fixture
async def portal(registry, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", "http://127.0.0.1:3316")
    monkeypatch.setattr(settings, "PRIVATE_MARKETPLACE_ENABLED", True)
    monkeypatch.setattr(settings, "DEVELOPER_PORTAL_ENABLED", True)
    monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_REPOSITORIES", {"orbit.canvas": REPOSITORY})
    monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_TOKEN", None)
    publisher = data(await registry.create_publisher(slug="orbit", namespace="orbit"), 201)
    sources = fixture_files()
    package = BytesIO()
    with ZipFile(package, "w") as archive:
        for path, raw in sources.items():
            archive.writestr("manifest.json" if path == "void.manifest.json" else path, raw)
    app.dependency_overrides[github_source] = lambda: GitHubSourceVerifier(github_transport(sources))
    try:
        yield PortalFixture(registry, publisher["id"], package.getvalue())
    finally:
        app.dependency_overrides.pop(github_source, None)


async def test_publisher_link_requires_verified_ownership_and_allowlisted_own_namespace(portal, monkeypatch):
    reg = portal.registry
    assert (await reg.create_publisher(actor=reg.unverified, slug="new-publisher", namespace="new")).status_code == 403
    assert (await portal.link(actor=reg.private_member)).status_code == 403
    assert (await portal.link(actor=reg.administrator)).status_code == 404
    assert (await portal.link(repository="void-ind/void-core")).status_code == 403
    assert (await portal.link(repository="https://github.com/void-ind/example")).status_code == 422
    assert (await portal.link(app_key="someone-else.canvas")).status_code == 403

    monkeypatch.setattr(settings, "DEVELOPER_PORTAL_ENABLED", False)
    assert (await portal.link()).status_code == 404
    monkeypatch.setattr(settings, "DEVELOPER_PORTAL_ENABLED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert (await portal.link()).status_code == 404
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")

    link = data(await portal.link(), 201)
    assert link["repository"] == REPOSITORY and link["repository_id"] == REPOSITORY_ID
    assert data(await portal.link(), 201) == link
    assert data(await reg.client.get(portal.repositories, headers=session_headers(reg.publisher))) == [link]
    assert (await reg.client.get(portal.repositories, headers=session_headers(reg.administrator))).status_code == 404


async def test_upload_and_history_require_link_ownership_and_workspace_membership(portal):
    reg = portal.registry
    owner = session_headers(reg.publisher)
    reviewer = session_headers(reg.administrator)
    link = data(await portal.link(), 201)
    assert (await portal.submit(link, actor=reg.administrator)).status_code == 404
    assert (await portal.submit(link, workspace=reg.second_workspace)).status_code == 403
    assert (await portal.submit(link, content=b"not a package")).status_code == 422
    assert (await portal.submit(link, media_type="application/json")).status_code == 415
    submission = data(await portal.submit(link), 201)
    assert submission["status"] == "pending" and submission["repository_id"] == REPOSITORY_ID
    assert data(await portal.submit(link), 201) == submission
    assert data(await reg.client.get(portal.history, headers=owner)) == [submission]
    assert (await reg.client.get(portal.history, headers=reviewer)).status_code == 404
    assert (await reg.client.get(
        portal.history.replace(str(reg.workspace.id), str(reg.second_workspace.id)), headers=owner,
    )).status_code == 403

    review = f"/api/v1/marketplace/workspaces/{reg.workspace.id}/submissions/{submission['id']}/review"
    approved = data(await reg.client.post(review, headers=reviewer, json={
        "decision": "approved", "artifact_digest": submission["artifact_digest"], "review_note": "Verified package.",
    }))
    assert approved["status"] == "approved"
    assert data(await reg.client.get(portal.history, headers=owner)) == [approved]
    assert approved["review_note"] == "Verified package."
    assert data(await reg.client.get(reg.workspace_path(reg.workspace, "installations"), headers=reviewer)) == []


async def test_changed_github_identity_or_source_rolls_back_release_and_keeps_link(portal):
    reg = portal.registry
    owner = session_headers(reg.publisher)
    link = data(await portal.link(), 201)
    sources = fixture_files()

    def different_repository(request):
        if request.url.path == f"/repos/{REPOSITORY}":
            return httpx.Response(200, json={"full_name": REPOSITORY, "id": REPOSITORY_ID + 1})
        return None

    app.dependency_overrides[github_source] = lambda: GitHubSourceVerifier(
        github_transport(sources, on_request=different_repository)
    )
    assert (await portal.link()).status_code == 409
    assert (await portal.submit(link)).status_code == 409
    assert data(await reg.client.get(portal.repositories, headers=owner)) == [link]

    # The upstream fixture advertises the same identity with different bytes at the commit.
    raw = sources["void.manifest.json"]
    sources["void.manifest.json"] = raw[:-1] + b" "
    app.dependency_overrides[github_source] = lambda: GitHubSourceVerifier(github_transport(sources))
    assert (await portal.submit(link)).status_code == 422
    versions = f"/api/v1/app-registry/publishers/{portal.publisher_id}/versions"
    assert data(await reg.client.get(versions, headers=owner)) == []
    assert data(await reg.client.get(portal.history, headers=owner)) == []


async def test_publisher_history_returns_rejection_and_review_note(portal):
    reg = portal.registry
    reviewer = session_headers(reg.administrator)
    link = data(await portal.link(), 201)
    submission = data(await portal.submit(link), 201)
    review = f"/api/v1/marketplace/workspaces/{reg.workspace.id}/submissions/{submission['id']}/review"
    rejected = data(await reg.client.post(review, headers=reviewer, json={
        "decision": "rejected", "artifact_digest": submission["artifact_digest"],
        "review_note": "Explain how this release uses project access.",
    }))
    assert rejected["status"] == "rejected"
    assert data(await reg.client.get(portal.history, headers=session_headers(reg.publisher))) == [rejected]
    assert data(await reg.client.get(reg.workspace_path(reg.workspace, "offers"), headers=reviewer)) == []
