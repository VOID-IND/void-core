"""Durable local GitHub builds backed by the shared scheduled_jobs table."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.models.developer_portal import PublisherBuild, PublisherRepository
from src.models.scheduling import ScheduledJob
from src.models.user import User
from src.schemas.developer_portal import BuildResponse
from src.services.developer_portal import DeveloperPortal
from src.services.github_marketplace import GitHubSourceVerifier

BUILD_JOB = "build_github_release"
LEASE = timedelta(seconds=90)
logger = logging.getLogger(__name__)


def _response(build: PublisherBuild, job: ScheduledJob, repository: str) -> BuildResponse:
    return BuildResponse(
        id=build.id, link_id=build.link_id, repository=repository, commit_sha=build.commit_sha,
        status=job.status, attempts=job.attempts, error=job.last_error, submission_id=build.submission_id,
        created_at=build.created_at,
    )


class BuildQueue:
    def __init__(self, portal: DeveloperPortal):
        self.portal = portal
        self.db = portal.db

    @staticmethod
    def _scoped(publisher_id: UUID, workspace_id: UUID):
        return (
            select(PublisherBuild, ScheduledJob, PublisherRepository.repository)
            .join(ScheduledJob, ScheduledJob.publisher_build_id == PublisherBuild.id)
            .join(PublisherRepository, PublisherBuild.link_id == PublisherRepository.id)
            .where(PublisherRepository.publisher_id == publisher_id, PublisherBuild.workspace_id == workspace_id)
        )

    async def enqueue(
        self, actor: User, publisher_id: UUID, link_id: UUID, workspace_id: UUID, commit_sha: str,
    ) -> BuildResponse:
        link = await self.portal.authorize_release_link(actor, publisher_id, link_id, workspace_id)
        build = await self.db.scalar(
            insert(PublisherBuild).values(link_id=link.id, workspace_id=workspace_id,
                requested_by=actor.id, commit_sha=commit_sha)
            .on_conflict_do_nothing(constraint="uq_publisher_build_source").returning(PublisherBuild)
        )
        if build is None:
            original = (await self.db.execute(self._scoped(publisher_id, workspace_id).where(
                PublisherBuild.link_id == link_id, PublisherBuild.commit_sha == commit_sha,
            ))).one()
            return _response(*original)

        job = ScheduledJob(
            publisher_build_id=build.id, queue_name="github_builds", job_type=BUILD_JOB,
            scheduled_for=func.now(), max_attempts=1,
        )
        self.db.add(job)
        await self.db.flush()
        return _response(build, job, link.repository)

    async def list(
        self, actor: User, publisher_id: UUID, workspace_id: UUID, before: UUID | None, limit: int,
    ) -> list[BuildResponse]:
        await self.portal.registry._owned_publisher(actor, publisher_id)
        await self.portal.registry.auth.assert_capability(actor, workspace_id, "workspace.read")
        stmt = self._scoped(publisher_id, workspace_id)
        if before is not None:
            stmt = stmt.where(PublisherBuild.id < before)
        rows = await self.db.execute(stmt.order_by(PublisherBuild.id.desc()).limit(limit))
        return [_response(*row) for row in rows]

    async def retry(
        self, actor: User, publisher_id: UUID, workspace_id: UUID, build_id: UUID, expected_attempt: int,
    ) -> BuildResponse:
        await self.portal.registry._owned_publisher(actor, publisher_id)
        await self.portal.registry.auth.assert_capability(actor, workspace_id, "workspace.read")
        row = (await self.db.execute(self._scoped(publisher_id, workspace_id).where(
            PublisherBuild.id == build_id,
        ).with_for_update(of=ScheduledJob))).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Build not found.")
        build, job, repository = row
        await self.portal.authorize_release_link(actor, publisher_id, build.link_id, workspace_id)
        if job.status != "failed":
            raise HTTPException(status_code=409, detail="Only failed builds can be retried.")
        if job.attempts != expected_attempt:
            raise HTTPException(status_code=409, detail="The build already ran again. Refresh builds and review the latest result.")
        build.requested_by = actor.id
        job.status = "queued"
        job.scheduled_for = func.now()
        job.last_error = None
        return _response(build, job, repository)


@dataclass(frozen=True)
class Claim:
    job_id: UUID
    build_id: UUID
    attempt: int


async def claim_build(db: AsyncSession) -> Claim | None:
    job = await db.scalar(
        select(ScheduledJob).where(
            ScheduledJob.job_type == BUILD_JOB, ScheduledJob.publisher_build_id.is_not(None),
            or_(
                and_(ScheduledJob.status == "queued", ScheduledJob.scheduled_for <= func.now()),
                and_(ScheduledJob.status == "running", ScheduledJob.locked_until <= func.now()),
            ),
        ).order_by(ScheduledJob.scheduled_for, ScheduledJob.id).limit(1).with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = "running"
    job.attempts += 1
    job.locked_until = func.now() + LEASE
    return Claim(job.id, job.publisher_build_id, job.attempts)


async def _active_job(db: AsyncSession, claim: Claim) -> ScheduledJob | None:
    return await db.scalar(select(ScheduledJob).where(
        ScheduledJob.id == claim.job_id, ScheduledJob.status == "running", ScheduledJob.attempts == claim.attempt,
        ScheduledJob.locked_until > func.now(),
    ).with_for_update())


async def _authorized_source(portal: DeveloperPortal, claim: Claim) -> tuple[PublisherBuild, User, PublisherRepository]:
    row = (await portal.db.execute(
        select(PublisherBuild, User, PublisherRepository)
        .join(User, and_(User.id == PublisherBuild.requested_by, User.is_active.is_(True)))
        .join(PublisherRepository, PublisherRepository.id == PublisherBuild.link_id)
        .where(PublisherBuild.id == claim.build_id)
    )).one_or_none()
    if row is None:
        raise HTTPException(status_code=403, detail="The publisher no longer has access to run this build.")
    build, actor, link = row
    await portal.authorize_release_link(actor, link.publisher_id, link.id, build.workspace_id)
    return build, actor, link


async def run_claim(
    sessions: async_sessionmaker[AsyncSession], source: GitHubSourceVerifier, platform_api_version: str, claim: Claim,
) -> None:
    try:
        async with sessions() as db:
            portal = DeveloperPortal(db, source)
            build, _, link = await _authorized_source(portal, claim)
            commit = build.commit_sha
        # GitHub and the VDK have their own deadlines. No database transaction is held while they run.
        package, provenance = await portal.build_artifact(link, commit, platform_api_version)
        async with sessions.begin() as db:
            job = await _active_job(db, claim)
            if job is None:
                return
            portal = DeveloperPortal(db, source)
            build, actor, link = await _authorized_source(portal, claim)
            submission, _ = await portal.submit_package(
                actor, link, build.workspace_id, build.commit_sha, package, platform_api_version, build=provenance,
            )
            build.submission_id = submission.id
            job.status = "completed"
            job.locked_until = None
        return
    except HTTPException as exc:
        error = str(exc.detail)
    except Exception as exc:
        logger.error("Local GitHub build %s failed with %s", claim.build_id, type(exc).__name__)
        error = "The local build worker encountered an error. Retry the build."

    async with sessions.begin() as db:
        job = await _active_job(db, claim)
        if job is not None:
            job.status = "failed"
            job.last_error = error[:500]
            job.locked_until = None


async def build_worker_loop(
    sessions: async_sessionmaker[AsyncSession], source: GitHubSourceVerifier, platform_api_version: str,
) -> None:
    while True:
        try:
            async with sessions.begin() as db:
                claim = await claim_build(db)
            if claim is not None:
                await run_claim(sessions, source, platform_api_version, claim)
                continue
        except Exception as exc:
            logger.error("Local GitHub build worker could not process the queue (%s)", type(exc).__name__)
        await asyncio.sleep(1)
