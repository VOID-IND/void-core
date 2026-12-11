"""Private marketplace intake and independent workspace review."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_current_access_user, require_private_app_registry
from src.core.config import settings
from src.core.database import get_db
from src.models.app_registry import RegistryAppVersion
from src.models.marketplace import MarketplaceSubmission
from src.models.user import User
from src.schemas.app_registry import AppVersionResponse
from src.schemas.common import ResponseEnvelope
from src.schemas.marketplace import ReviewStatus, SubmissionBuild, SubmissionCreate, SubmissionResponse, SubmissionReview
from src.services.github_marketplace import GitHubSourceVerifier
from src.services.marketplace import MarketplaceService


def require_marketplace(request: Request, response: Response) -> None:
    if not settings.marketplace_available:
        raise HTTPException(status_code=404, detail="Not Found")
    if settings.hosted_extension_platform:
        origin = request.headers.get("origin")
        if origin is not None and origin != settings.HOSTED_EXTENSION_FRONTEND_ORIGIN:
            raise HTTPException(status_code=403, detail="This origin is not authorized for marketplace access.")
    response.headers["Cache-Control"] = "no-store"


def github_source() -> GitHubSourceVerifier:
    return GitHubSourceVerifier()


def marketplace_service(
    db: Annotated[AsyncSession, Depends(get_db)], source: Annotated[GitHubSourceVerifier, Depends(github_source)],
) -> MarketplaceService:
    return MarketplaceService(db, source)


router = APIRouter(
    prefix="/marketplace", tags=["Private Marketplace"],
    dependencies=[Depends(require_private_app_registry), Depends(require_marketplace)],
)
Actor = Annotated[User, Depends(get_current_access_user)]
Marketplace = Annotated[MarketplaceService, Depends(marketplace_service)]
SUBMISSIONS = "/workspaces/{workspace_id}/submissions"


def submission_response(submission: MarketplaceSubmission, release: RegistryAppVersion) -> SubmissionResponse:
    return SubmissionResponse(
        id=submission.id, workspace_id=submission.workspace_id, version=AppVersionResponse.model_validate(release),
        artifact_digest=submission.artifact_digest, repository_id=submission.repository_id,
        repository=submission.repository, commit_sha=submission.commit_sha, submitted_by=submission.submitted_by,
        status=submission.status, reviewed_by=submission.reviewed_by, reviewed_at=submission.reviewed_at,
        build=SubmissionBuild(tree_sha=submission.build_tree_sha, runner=submission.build_runner)
        if submission.build_tree_sha and submission.build_runner else None,
        review_note=submission.review_note, created_at=submission.created_at,
    )


@router.post(SUBMISSIONS, response_model=ResponseEnvelope[SubmissionResponse], status_code=201)
async def submit_release(workspace_id: UUID, payload: SubmissionCreate, actor: Actor, marketplace: Marketplace):
    submission, release = await marketplace.submit(actor, workspace_id, payload)
    return ResponseEnvelope(data=submission_response(submission, release))


@router.get(SUBMISSIONS, response_model=ResponseEnvelope[list[SubmissionResponse]])
async def list_submissions(
    workspace_id: UUID, actor: Actor, marketplace: Marketplace,
    status: ReviewStatus | None = None, before: UUID | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 25,
):
    rows = await marketplace.list(actor, workspace_id, status, before, limit)
    return ResponseEnvelope(data=[submission_response(submission, release) for submission, release in rows])


@router.post(f"{SUBMISSIONS}/{{submission_id}}/review", response_model=ResponseEnvelope[SubmissionResponse])
async def review_submission(
    workspace_id: UUID, submission_id: UUID, payload: SubmissionReview, actor: Actor, marketplace: Marketplace,
):
    submission, release = await marketplace.review(actor, workspace_id, submission_id, payload)
    return ResponseEnvelope(data=submission_response(submission, release))
