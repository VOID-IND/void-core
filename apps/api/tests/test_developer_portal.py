import asyncio
from base64 import b64encode
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select, update

from fixtures.github_source_fixture import COMMIT, REPOSITORY, REPOSITORY_ID, TREE, fixture_files, github_transport
from src.api.v1.app_registry import PLATFORM_API_VERSION
from src.api.v1.marketplace import github_source
from src.core.config import settings
from src.main import app
from src.models.app_registry import RegistryAppArtifact
from src.models.scheduling import ScheduledJob
from src.models.user import User
from src.services.build_queue import HOSTED_BUILD_QUEUE, claim_build, run_claim
from src.services.github_build import BUILDER
from src.services.github_marketplace import GitHubSourceVerifier
from src.services.scheduling_service import SchedulingService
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
            json={"app_key": "examples.note-board", "repository": REPOSITORY.upper(), **changes},
        )

    async def submit(self, link, *, content=None, actor=None, workspace=None, media_type="application/zip"):
        return await self.registry.client.post(
            f"{self.repositories}/{link['id']}/submissions",
            params={"workspace_id": str((workspace or self.registry.workspace).id), "commit_sha": COMMIT},
            headers={**session_headers(actor or self.registry.publisher), "Content-Type": media_type},
            content=self.package if content is None else content,
        )

    async def build(self, link, *, actor=None, workspace=None, commit=COMMIT):
        return await self.registry.client.post(
            f"{self.repositories}/{link['id']}/builds",
            headers=session_headers(actor or self.registry.publisher),
            json={"workspace_id": str((workspace or self.registry.workspace).id), "commit_sha": commit},
        )

    @property
    def builds(self):
        return self.history.removesuffix("/submissions") + "/builds"

    async def list_builds(self, actor=None):
        return await self.registry.client.get(
            self.builds, headers=session_headers(actor or self.registry.publisher),
        )

    async def retry(self, build, actor=None, path=None, *, expected_attempt=1):
        return await self.registry.client.post(
            f"{path or self.builds}/{build['id']}/retry",
            headers=session_headers(actor or self.registry.publisher),
            json={"expected_attempt": expected_attempt},
        )

    async def cancel(self, build, *, attempt=1, actor=None, path=None):
        return await self.registry.client.post(
            f"{path or self.builds}/{build['id']}/cancel",
            headers=session_headers(actor or self.registry.publisher),
            json={"attempt": attempt},
        )

    async def logs(self, build, *, attempt=1, actor=None, path=None):
        return await self.registry.client.get(
            f"{path or self.builds}/{build['id']}/logs",
            headers=session_headers(actor or self.registry.publisher),
            params={"attempt": attempt},
        )


async def process_build(sessions, source):
    async with sessions.begin() as session:
        claim = await claim_build(session)
    assert claim is not None
    await run_claim(sessions, source, PLATFORM_API_VERSION, claim)


@pytest_asyncio.fixture
async def portal(registry, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", "http://127.0.0.1:3316")
    monkeypatch.setattr(settings, "PRIVATE_MARKETPLACE_ENABLED", True)
    monkeypatch.setattr(settings, "DEVELOPER_PORTAL_ENABLED", True)
    monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_REPOSITORIES", {"examples.note-board": REPOSITORY})
    monkeypatch.setattr(settings, "MARKETPLACE_GITHUB_TOKEN", None)
    publisher = data(await registry.create_publisher(slug="examples", namespace="examples"), 201)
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


async def test_hosted_portal_requires_opt_in_origin_and_worker(portal, monkeypatch, db_sessions):
    reg = portal.registry
    link = data(await portal.link(), 201)
    origin = "https://void.example.com"
    headers = {**session_headers(reg.publisher), "Origin": origin}
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "HOSTED_EXTENSION_FRONTEND_ORIGIN", origin)
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(settings, "GITHUB_BUILDS_ENABLED", True)
    assert (await reg.client.get(portal.repositories, headers=headers)).status_code == 404
    monkeypatch.setattr(settings, "HOSTED_EXTENSION_PLATFORM_ENABLED", True)
    assert data(await reg.client.get(portal.repositories, headers=headers)) == [link]
    bad_origin = {**headers, "Origin": "https://unrelated.vercel.app"}
    assert (await reg.client.get(portal.repositories, headers=bad_origin)).status_code == 403
    assert (await portal.build(link)).status_code == 404
    monkeypatch.setattr(settings, "HOSTED_BUILD_WORKER_ENABLED", True)
    assert data(await portal.build(link), 202)["status"] == "queued"
    async with db_sessions.begin() as session:
        assert await claim_build(session) is None
        assert await claim_build(session, HOSTED_BUILD_QUEUE) is not None
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert (await reg.client.get(portal.repositories, headers=headers)).status_code == 404
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setattr(settings, "HOSTED_EXTENSION_FRONTEND_ORIGIN", "http://void.example.com")
    assert (await reg.client.get(portal.repositories, headers=headers)).status_code == 404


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


async def test_local_build_pins_bytes_and_requires_independent_review(portal, monkeypatch, db_sessions):
    reg = portal.registry
    link = data(await portal.link(), 201)
    monkeypatch.setattr(settings, "GITHUB_BUILDS_ENABLED", False)
    assert (await portal.build(link)).status_code == 404
    monkeypatch.setattr(settings, "GITHUB_BUILDS_ENABLED", True)
    assert (await portal.build(link, actor=reg.administrator)).status_code == 404
    assert (await portal.build(link, workspace=reg.second_workspace)).status_code == 403
    assert (await portal.build(link, commit="main")).status_code == 422

    sources = fixture_files()
    fetched_blobs = []

    def track_blobs(request):
        if "/git/blobs/" in request.url.path:
            fetched_blobs.append(request.url.path)

    upstream = {**sources, "package.json": b'{"scripts":{"build":"node build.js"}}', "build.js": b"process.exit(1);"}
    owner = session_headers(reg.publisher)
    queued = data(await portal.build(link), 202)
    assert queued["status"] == "queued" and queued["attempts"] == 0 and queued["submission_id"] is None
    assert data(await portal.build(link), 202) == queued
    assert data(await portal.list_builds()) == [queued]
    assert (await portal.list_builds(actor=reg.administrator)).status_code == 404
    assert (await portal.retry(queued)).status_code == 409
    assert data(await reg.client.get(portal.history, headers=owner)) == []
    async with db_sessions() as session:
        assert await SchedulingService.process_due_jobs(session) == 0
    assert fetched_blobs == []

    await process_build(db_sessions, GitHubSourceVerifier(github_transport(upstream, on_request=track_blobs)))
    (submission,) = data(await reg.client.get(portal.history, headers=owner))
    assert len(fetched_blobs) == len(sources)
    digest = submission["artifact_digest"]
    assert submission["status"] == "pending"
    assert submission["repository_id"] == REPOSITORY_ID and submission["commit_sha"] == COMMIT
    assert submission["build"] == {"tree_sha": TREE, "runner": BUILDER}
    async with db_sessions() as session:
        payload = await session.scalar(select(RegistryAppArtifact.payload).where(RegistryAppArtifact.digest == digest))
    assert sha256(payload).hexdigest() == digest
    with ZipFile(BytesIO(payload)) as artifact:
        assert {name: artifact.read(name) for name in artifact.namelist()} == {
            "manifest.json" if path == "void.manifest.json" else path: raw for path, raw in sources.items()
        }
    (completed,) = data(await portal.list_builds())
    assert completed == data(await portal.build(link), 202)
    assert completed["status"] == "completed" and completed["attempts"] == 1
    assert completed["submission_id"] == submission["id"]
    assert (await portal.retry(completed)).status_code == 409
    assert (await portal.cancel(completed)).status_code == 409
    logs = data(await portal.logs(completed))
    assert [entry["position"] for entry in logs] == [0, 1, 2, 3, 4]
    assert all(entry["created_at"] for entry in logs)
    assert "Submitted the verified artifact" in logs[-1]["message"]
    async with db_sessions.begin() as session:
        assert await claim_build(session) is None
    reviewer = session_headers(reg.administrator)
    assert data(await reg.client.get(reg.workspace_path(reg.workspace, "offers"), headers=reviewer)) == []
    review = f"/api/v1/marketplace/workspaces/{reg.workspace.id}/submissions/{submission['id']}/review"
    decision = {"decision": "approved", "artifact_digest": digest, "review_note": "Verified build."}
    assert (await reg.client.post(review, headers=session_headers(reg.publisher), json=decision)).status_code == 403
    assert (await reg.client.post(review, headers=reviewer, json={**decision, "artifact_digest": "a" * 64})).status_code == 409
    approved = data(await reg.client.post(review, headers=reviewer, json=decision))
    assert approved["build"] == submission["build"]
    assert data(await reg.client.get(portal.history, headers=session_headers(reg.publisher))) == [approved]
    assert len(data(await reg.client.get(reg.workspace_path(reg.workspace, "offers"), headers=reviewer))) == 1
    assert data(await reg.client.get(reg.workspace_path(reg.workspace, "installations"), headers=reviewer)) == []


async def test_failed_build_retries_without_creating_duplicate_submission(portal, monkeypatch, db_sessions):
    monkeypatch.setattr(settings, "GITHUB_BUILDS_ENABLED", True)
    reg = portal.registry
    link = data(await portal.link(), 201)
    sources = fixture_files()
    queued = data(await portal.build(link), 202)
    await process_build(db_sessions, GitHubSourceVerifier(github_transport(sources, modes={"ui/canvas.json": "120000"})))
    (failed,) = data(await portal.list_builds())
    assert failed["status"] == "failed" and failed["attempts"] == 1 and "regular file" in failed["error"]
    assert failed == data(await portal.build(link), 202)
    assert (await portal.retry(queued, actor=reg.administrator)).status_code == 404
    wrong_workspace = portal.builds.replace(str(reg.workspace.id), str(reg.second_workspace.id))
    assert (await portal.retry(queued, path=wrong_workspace)).status_code == 403
    requeued = data(await portal.retry(queued), 202)
    assert requeued["id"] == queued["id"] and requeued["attempts"] == 1
    assert requeued["status"] == "queued" and requeued["error"] is None
    assert (await portal.retry(queued)).status_code == 409

    def changed_blob(request):
        if "/git/blobs/" in request.url.path:
            return httpx.Response(200, json={
                "sha": request.url.path.rsplit("/", 1)[-1],
                "encoding": "base64",
                "content": b64encode(b" " * len(sources["void.manifest.json"])).decode(),
            })

    await process_build(db_sessions, GitHubSourceVerifier(github_transport(sources, on_request=changed_blob)))
    (failed,) = data(await portal.list_builds())
    assert failed["status"] == "failed" and failed["attempts"] == 2 and "pinned blob" in failed["error"]
    assert (await portal.retry(queued, expected_attempt=1)).status_code == 409
    assert data(await portal.retry(queued, expected_attempt=2), 202)["status"] == "queued"
    invalid = {**sources, "ui/canvas.json": b"not valid JSON"}
    await process_build(db_sessions, GitHubSourceVerifier(github_transport(invalid)))
    (failed,) = data(await portal.list_builds())
    assert failed["status"] == "failed" and failed["attempts"] == 3 and "valid package" in failed["error"]
    assert data(await portal.retry(queued, expected_attempt=3), 202)["status"] == "queued"
    invalid_descriptor = {**sources, "ui/canvas.json": b'{"hostVersion":1,"type":"unknown"}'}
    await process_build(db_sessions, GitHubSourceVerifier(github_transport(invalid_descriptor)))
    (failed,) = data(await portal.list_builds())
    assert failed["status"] == "failed" and failed["attempts"] == 4
    owner = session_headers(reg.publisher)
    assert data(await reg.client.get(f"/api/v1/app-registry/publishers/{portal.publisher_id}/versions", headers=owner)) == []
    assert data(await reg.client.get(portal.history, headers=owner)) == []
    assert data(await portal.retry(queued, expected_attempt=4), 202)["status"] == "queued"
    await process_build(db_sessions, GitHubSourceVerifier(github_transport(sources)))
    (finished,) = data(await portal.list_builds())
    (submission,) = data(await reg.client.get(portal.history, headers=owner))
    assert finished["id"] == queued["id"] and finished["submission_id"] == submission["id"]
    assert finished["status"] == "completed" and finished["attempts"] == 5 and finished["error"] is None
    assert "regular file" in data(await portal.logs(finished, attempt=1))[-1]["message"]
    assert "pinned blob" in data(await portal.logs(finished, attempt=2))[-1]["message"]
    assert "Submitted the verified artifact" in data(await portal.logs(finished, attempt=5))[-1]["message"]


async def test_worker_reclaims_expired_lease_without_publishing_stale_result(portal, monkeypatch, db_sessions):
    monkeypatch.setattr(settings, "GITHUB_BUILDS_ENABLED", True)
    link = data(await portal.link(), 201)
    queued = data(await portal.build(link), 202)
    async with db_sessions.begin() as session:
        first = await claim_build(session)
    assert first is not None
    (running,) = data(await portal.list_builds())
    assert running["status"] == "running" and running["attempts"] == 1
    assert (await portal.retry(queued)).status_code == 409
    async with db_sessions.begin() as session:
        assert await claim_build(session) is None
        await session.execute(update(ScheduledJob).where(ScheduledJob.id == first.job_id).values(locked_until=func.now()))
    async with db_sessions.begin() as session:
        recovered = await claim_build(session)
    assert recovered is not None and recovered.job_id == first.job_id and recovered.attempt == 2
    source = GitHubSourceVerifier(github_transport(fixture_files()))
    owner = session_headers(portal.registry.publisher)
    await run_claim(db_sessions, source, PLATFORM_API_VERSION, first)
    assert data(await portal.registry.client.get(portal.history, headers=owner)) == []
    await run_claim(db_sessions, source, PLATFORM_API_VERSION, recovered)
    (finished,) = data(await portal.list_builds())
    (submission,) = data(await portal.registry.client.get(portal.history, headers=owner))
    assert finished["status"] == "completed" and finished["attempts"] == 2
    assert finished["submission_id"] == submission["id"]
    assert data(await portal.logs(finished))[-1]["message"] == "The worker lease expired."


async def test_worker_rechecks_requester_before_fetching_source(portal, monkeypatch, db_sessions):
    monkeypatch.setattr(settings, "GITHUB_BUILDS_ENABLED", True)
    link = data(await portal.link(), 201)
    queued = data(await portal.build(link), 202)
    publisher_id = portal.registry.publisher.id
    async with db_sessions.begin() as session:
        await session.execute(update(User).where(User.id == publisher_id).values(is_active=False))

    def unexpected_request(_request):
        pytest.fail("An inactive publisher's build contacted GitHub")

    await process_build(db_sessions, GitHubSourceVerifier(httpx.MockTransport(unexpected_request)))
    async with db_sessions.begin() as session:
        await session.execute(update(User).where(User.id == publisher_id).values(is_active=True))
    (failed,) = data(await portal.list_builds())
    assert failed["id"] == queued["id"] and failed["status"] == "failed"
    assert "no longer has access" in failed["error"]


async def test_cancel_queued_build_is_scoped_and_idempotent(portal, monkeypatch, db_sessions):
    monkeypatch.setattr(settings, "GITHUB_BUILDS_ENABLED", True)
    reg = portal.registry
    link = data(await portal.link(), 201)
    queued = data(await portal.build(link), 202)
    other_workspace = portal.builds.replace(str(reg.workspace.id), str(reg.second_workspace.id))
    assert (await portal.cancel(queued, actor=reg.administrator)).status_code == 404
    assert (await portal.logs(queued, actor=reg.administrator)).status_code == 404
    assert (await portal.cancel(queued, path=other_workspace)).status_code == 403
    assert (await portal.logs(queued, path=other_workspace)).status_code == 403
    assert (await portal.cancel(queued, attempt=2)).status_code == 409
    cancelled = data(await portal.cancel(queued))
    assert cancelled["status"] == "cancelled" and cancelled["attempts"] == 1
    assert cancelled["submission_id"] is None
    assert data(await portal.cancel(queued)) == cancelled
    assert data(await portal.build(link), 202) == cancelled
    (entry,) = data(await portal.logs(cancelled))
    assert entry["message"] == "Cancelled by the publisher before the worker started."
    async with db_sessions.begin() as session:
        assert await claim_build(session) is None
    assert data(await portal.retry(cancelled), 202)["status"] == "queued"
    assert (await portal.cancel(queued)).status_code == 409
    await process_build(db_sessions, GitHubSourceVerifier(github_transport(fixture_files())))
    assert data(await portal.logs(cancelled)) == [entry]
    assert "Submitted" in data(await portal.logs(cancelled, attempt=2))[-1]["message"]


@pytest.mark.parametrize("stage", ["source", "package"])
async def test_cancel_running_build_interrupts_work(portal, monkeypatch, db_sessions, stage):
    monkeypatch.setattr(settings, "GITHUB_BUILDS_ENABLED", True)
    monkeypatch.setattr("src.services.build_queue.CANCELLATION_POLL_SECONDS", 0.05)
    link = data(await portal.link(), 201)
    queued = data(await portal.build(link), 202)
    entered = asyncio.Event()
    interrupted = asyncio.Event()

    async def pause(*_args):
        entered.set()
        try:
            await asyncio.Future()
        finally:
            interrupted.set()

    source = GitHubSourceVerifier(github_transport(fixture_files()))
    if stage == "source":
        monkeypatch.setattr(source, "build_source", pause)
    else:
        monkeypatch.setattr("src.services.build_queue.build_package", pause)

    async with db_sessions.begin() as session:
        claim = await claim_build(session)
    assert claim is not None
    worker = asyncio.create_task(run_claim(db_sessions, source, PLATFORM_API_VERSION, claim))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        cancelled = data(await portal.cancel(queued))
        assert cancelled["status"] == "cancelled" and cancelled["attempts"] == 1
        await asyncio.wait_for(worker, timeout=5)
        assert interrupted.is_set()
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)

    owner = session_headers(portal.registry.publisher)
    assert data(await portal.registry.client.get(portal.history, headers=owner)) == []
    versions = f"/api/v1/app-registry/publishers/{portal.publisher_id}/versions"
    assert data(await portal.registry.client.get(versions, headers=owner)) == []
    logs = data(await portal.logs(cancelled))
    assert [item["position"] for item in logs] == ([0, 1, 4] if stage == "source" else [0, 1, 2, 4])
    assert logs[-1]["message"] == "Cancelled by the publisher."
