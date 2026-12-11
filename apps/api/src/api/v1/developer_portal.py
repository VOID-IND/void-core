"""Loopback-only publisher developer portal API."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import read_bounded_body, require_private_app_registry
from src.api.v1.app_registry import PLATFORM_API_VERSION
from src.api.v1.marketplace import Actor, github_source, require_local_marketplace, submission_response
from src.core.config import settings
from src.core.database import get_db
from src.schemas.common import ResponseEnvelope
from src.schemas.developer_portal import (
    BuildLogResponse, BuildReleaseRequest, BuildResponse, CancelBuildRequest, RepositoryLinkCreate,
    RepositoryLinkResponse, RetryBuildRequest,
)
from src.schemas.marketplace import CommitSha, SubmissionResponse
from src.services.app_artifact import MAX_ARTIFACT_BYTES
from src.services.build_queue import BuildQueue
from src.services.developer_portal import DeveloperPortal
from src.services.github_marketplace import GitHubSourceVerifier


def require_developer_portal() -> None:
    if not settings.DEVELOPER_PORTAL_ENABLED:
        raise HTTPException(status_code=404, detail="Not Found")


def developer_portal(
    db: Annotated[AsyncSession, Depends(get_db)], source: Annotated[GitHubSourceVerifier, Depends(github_source)],
) -> DeveloperPortal:
    return DeveloperPortal(db, source)


router = APIRouter(
    prefix="/developer-portal", tags=["Developer Portal"],
    dependencies=[Depends(require_private_app_registry), Depends(require_local_marketplace), Depends(require_developer_portal)],
)
Portal = Annotated[DeveloperPortal, Depends(developer_portal)]
Limit = Annotated[int, Query(ge=1, le=100)]
REPOSITORIES = "/publishers/{publisher_id}/repositories"
SUBMISSIONS = "/publishers/{publisher_id}/workspaces/{workspace_id}/submissions"
WORKSPACE_BUILDS = "/publishers/{publisher_id}/workspaces/{workspace_id}/builds"


@router.post(REPOSITORIES, response_model=ResponseEnvelope[RepositoryLinkResponse], status_code=201)
async def link_repository(
    publisher_id: UUID, payload: RepositoryLinkCreate, actor: Actor, portal: Portal,
):
    link = await portal.link(actor, publisher_id, payload)
    return ResponseEnvelope(data=RepositoryLinkResponse.model_validate(link))


@router.get(REPOSITORIES, response_model=ResponseEnvelope[list[RepositoryLinkResponse]])
async def list_repository_links(
    publisher_id: UUID, actor: Actor, portal: Portal, before: UUID | None = None, limit: Limit = 25,
):
    links = await portal.list_links(actor, publisher_id, before, limit)
    return ResponseEnvelope(data=[RepositoryLinkResponse.model_validate(link) for link in links])


@router.post(
    f"{REPOSITORIES}/{{link_id}}/submissions",
    response_model=ResponseEnvelope[SubmissionResponse],
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
        },
    },
)
async def upload_release(
    publisher_id: UUID, link_id: UUID, workspace_id: UUID, commit_sha: CommitSha,
    request: Request, actor: Actor, portal: Portal,
):
    package = await read_bounded_body(request, "application/zip", MAX_ARTIFACT_BYTES)
    submission, release = await portal.submit(
        actor, publisher_id, link_id, workspace_id, commit_sha, package, PLATFORM_API_VERSION,
    )
    return ResponseEnvelope(data=submission_response(submission, release))


@router.get(SUBMISSIONS, response_model=ResponseEnvelope[list[SubmissionResponse]])
async def list_publisher_submissions(
    publisher_id: UUID, workspace_id: UUID, actor: Actor, portal: Portal,
    before: UUID | None = None, limit: Limit = 25,
):
    rows = await portal.marketplace.list_publisher(actor, publisher_id, workspace_id, before, limit)
    return ResponseEnvelope(data=[submission_response(submission, release) for submission, release in rows])


def require_github_builds() -> None:
    if not settings.github_builds_available:
        raise HTTPException(status_code=404, detail="Not Found")


@router.post(
    f"{REPOSITORIES}/{{link_id}}/builds",
    response_model=ResponseEnvelope[BuildResponse], status_code=202,
    dependencies=[Depends(require_github_builds)],
)
async def build_release(
    publisher_id: UUID, link_id: UUID, payload: BuildReleaseRequest, actor: Actor, portal: Portal,
):
    build = await BuildQueue(portal).enqueue(
        actor, publisher_id, link_id, payload.workspace_id, payload.commit_sha,
    )
    return ResponseEnvelope(data=build)


@router.get(WORKSPACE_BUILDS, response_model=ResponseEnvelope[list[BuildResponse]], dependencies=[Depends(require_github_builds)])
async def list_builds(
    publisher_id: UUID, workspace_id: UUID, actor: Actor, portal: Portal, before: UUID | None = None, limit: Limit = 25,
):
    return ResponseEnvelope(data=await BuildQueue(portal).list_builds(actor, publisher_id, workspace_id, before, limit))


@router.post(
    f"{WORKSPACE_BUILDS}/{{build_id}}/retry", response_model=ResponseEnvelope[BuildResponse], status_code=202,
    dependencies=[Depends(require_github_builds)],
)
async def retry_build(
    publisher_id: UUID, workspace_id: UUID, build_id: UUID, payload: RetryBuildRequest, actor: Actor, portal: Portal,
):
    return ResponseEnvelope(data=await BuildQueue(portal).retry(
        actor, publisher_id, workspace_id, build_id, payload.expected_attempt,
    ))


@router.get(
    f"{WORKSPACE_BUILDS}/{{build_id}}/logs", response_model=ResponseEnvelope[list[BuildLogResponse]],
    dependencies=[Depends(require_github_builds)],
)
async def build_logs(
    publisher_id: UUID, workspace_id: UUID, build_id: UUID, actor: Actor, portal: Portal,
    attempt: Annotated[int, Query(ge=1, le=2_147_483_647)],
):
    return ResponseEnvelope(data=await BuildQueue(portal).logs(actor, publisher_id, workspace_id, build_id, attempt))


@router.post(
    f"{WORKSPACE_BUILDS}/{{build_id}}/cancel", response_model=ResponseEnvelope[BuildResponse],
    dependencies=[Depends(require_github_builds)],
)
async def cancel_build(
    publisher_id: UUID, workspace_id: UUID, build_id: UUID, payload: CancelBuildRequest, actor: Actor, portal: Portal,
):
    return ResponseEnvelope(data=await BuildQueue(portal).cancel(actor, publisher_id, workspace_id, build_id, payload.attempt))
