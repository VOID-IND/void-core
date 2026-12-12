"""Durable local GitHub builds backed by the shared scheduled_jobs table."""

import asyncio
from collections.abc import Coroutine
import logging
from dataclasses import dataclass
from datetime import timedelta
from enum import IntEnum
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.models.developer_portal import PublisherBuild, PublisherBuildLog, PublisherRepository
from src.models.scheduling import ScheduledJob
from src.models.user import User
from src.schemas.developer_portal import BuildLogResponse, BuildResponse
from src.services.developer_portal import DeveloperPortal
from src.services.github_build import BuildFailed, BuildUnavailable, build_package
from src.services.github_marketplace import GitHubSourceVerifier, GitHubUnavailable

BUILD_JOB = "build_github_release"
LOCAL_BUILD_QUEUE = "github_builds"
HOSTED_BUILD_QUEUE = "hosted_github_builds"
LEASE = timedelta(seconds=90)
CANCELLATION_POLL_SECONDS = 0.25
logger = logging.getLogger(__name__)


class LogPosition(IntEnum):
    START = 0
    FETCH = 1
    PACKAGE = 2
    SUBMIT = 3
    OUTCOME = 4


def _log(db: AsyncSession, build_id: UUID, attempt: int, position: LogPosition, message: str) -> None:
    db.add(PublisherBuildLog(build_id=build_id, attempt=attempt, position=position, message=message[:500]))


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
        link = await self.portal.authorize_release_link(actor, publisher_id, link_id, workspace_id, for_build=True)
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
            publisher_build_id=build.id,
            queue_name=HOSTED_BUILD_QUEUE if settings.hosted_extension_platform else LOCAL_BUILD_QUEUE,
            job_type=BUILD_JOB,
            scheduled_for=func.now(), max_attempts=1,
        )
        self.db.add(job)
        await self.db.flush()
        return _response(build, job, link.repository)

    async def list_builds(
        self, actor: User, publisher_id: UUID, workspace_id: UUID, before: UUID | None, limit: int,
    ) -> list[BuildResponse]:
        await self.portal.registry._owned_publisher(actor, publisher_id)
        await self.portal.registry.auth.assert_capability(actor, workspace_id, "workspace.read")
        stmt = self._scoped(publisher_id, workspace_id)
        if before is not None:
            stmt = stmt.where(PublisherBuild.id < before)
        rows = await self.db.execute(stmt.order_by(PublisherBuild.id.desc()).limit(limit))
        return [_response(*row) for row in rows]

    async def _find_build(self, actor: User, publisher_id: UUID, workspace_id: UUID, build_id: UUID, *, lock: bool):
        await self.portal.registry._owned_publisher(actor, publisher_id)
        await self.portal.registry.auth.assert_capability(actor, workspace_id, "workspace.read")
        stmt = self._scoped(publisher_id, workspace_id).where(PublisherBuild.id == build_id)
        if lock:
            stmt = stmt.with_for_update(of=ScheduledJob)
        row = (await self.db.execute(stmt)).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Build not found.")
        return row

    async def logs(
        self, actor: User, publisher_id: UUID, workspace_id: UUID, build_id: UUID, attempt: int,
    ) -> list[BuildLogResponse]:
        build, _, _ = await self._find_build(actor, publisher_id, workspace_id, build_id, lock=False)
        rows = await self.db.scalars(select(PublisherBuildLog).where(
            PublisherBuildLog.build_id == build.id, PublisherBuildLog.attempt == attempt,
        ).order_by(PublisherBuildLog.position))
        return [BuildLogResponse.model_validate(row) for row in rows]

    async def cancel(
        self, actor: User, publisher_id: UUID, workspace_id: UUID, build_id: UUID, attempt: int,
    ) -> BuildResponse:
        build, job, repository = await self._find_build(actor, publisher_id, workspace_id, build_id, lock=True)
        if job.status == "cancelled" and job.attempts == attempt:
            return _response(build, job, repository)
        if job.status not in {"queued", "running"}:
            raise HTTPException(status_code=409, detail="Only queued or running builds can be cancelled.")
        queued = job.status == "queued"
        active_attempt = job.attempts + 1 if queued else job.attempts
        if active_attempt != attempt:
            raise HTTPException(status_code=409, detail="The build attempt changed. Refresh builds before cancelling.")
        job.attempts = attempt
        job.status = "cancelled"
        job.locked_until = None
        job.last_error = None
        message = "Cancelled by the publisher before the worker started." if queued else "Cancelled by the publisher."
        _log(self.db, build.id, attempt, LogPosition.OUTCOME, message)
        return _response(build, job, repository)

    async def retry(
        self, actor: User, publisher_id: UUID, workspace_id: UUID, build_id: UUID, expected_attempt: int,
    ) -> BuildResponse:
        build, job, repository = await self._find_build(actor, publisher_id, workspace_id, build_id, lock=True)
        await self.portal.authorize_release_link(actor, publisher_id, build.link_id, workspace_id, for_build=True)
        if job.status not in {"failed", "cancelled"}:
            raise HTTPException(status_code=409, detail="Only failed or cancelled builds can be retried.")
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


async def claim_build(db: AsyncSession, queue_name: str = LOCAL_BUILD_QUEUE) -> Claim | None:
    job = await db.scalar(
        select(ScheduledJob).where(
            ScheduledJob.job_type == BUILD_JOB, ScheduledJob.publisher_build_id.is_not(None),
            ScheduledJob.queue_name == queue_name,
            or_(
                and_(ScheduledJob.status == "queued", ScheduledJob.scheduled_for <= func.now()),
                and_(ScheduledJob.status == "running", ScheduledJob.locked_until <= func.now()),
            ),
        ).order_by(ScheduledJob.scheduled_for, ScheduledJob.id).limit(1).with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    if job.status == "running":
        _log(db, job.publisher_build_id, job.attempts, LogPosition.OUTCOME, "The worker lease expired.")
    job.status = "running"
    job.attempts += 1
    job.locked_until = func.now() + LEASE
    _log(db, job.publisher_build_id, job.attempts, LogPosition.START, "The worker started this attempt.")
    return Claim(job.id, job.publisher_build_id, job.attempts)


async def _active_job(db: AsyncSession, claim: Claim, *, lock: bool = False) -> ScheduledJob | None:
    stmt = select(ScheduledJob).where(
        ScheduledJob.id == claim.job_id, ScheduledJob.status == "running", ScheduledJob.attempts == claim.attempt,
        ScheduledJob.locked_until > func.now(),
    )
    return await db.scalar(stmt.with_for_update() if lock else stmt)


class InactiveClaim(Exception):
    """The worker no longer owns the active attempt."""


async def _stage(
    sessions: async_sessionmaker[AsyncSession], claim: Claim, position: LogPosition, message: str,
) -> None:
    async with sessions.begin() as db:
        if await _active_job(db, claim, lock=True) is None:
            raise InactiveClaim
        _log(db, claim.build_id, claim.attempt, position, message)


async def _cancellable[T](
    sessions: async_sessionmaker[AsyncSession], claim: Claim, operation: Coroutine[Any, Any, T],
) -> T:
    task = asyncio.create_task(operation)
    try:
        while not (await asyncio.wait({task}, timeout=CANCELLATION_POLL_SECONDS))[0]:
            async with sessions() as db:
                if await _active_job(db, claim) is None:
                    raise InactiveClaim
        return await task
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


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
    await portal.authorize_release_link(actor, link.publisher_id, link.id, build.workspace_id, for_build=True)
    return build, actor, link


async def run_claim(
    sessions: async_sessionmaker[AsyncSession], source: GitHubSourceVerifier, platform_api_version: str, claim: Claim,
) -> None:
    try:
        async with sessions() as db:
            if await _active_job(db, claim) is None:
                return
            portal = DeveloperPortal(db, source)
            build, _, link = await _authorized_source(portal, claim)
            commit = build.commit_sha
        # GitHub and the VDK have their own deadlines. No database transaction is held while they run.
        await _stage(sessions, claim, LogPosition.FETCH, "Fetching the pinned GitHub commit and declared files.")
        source_files = await _cancellable(sessions, claim, source.build_source(
            link.repository, link.repository_id, commit, link.app_key, platform_api_version,
        ))
        await _stage(sessions, claim, LogPosition.PACKAGE, "Packaging and verifying the files with the local VDK.")
        package, provenance = await _cancellable(sessions, claim, build_package(source_files))
        await _stage(sessions, claim, LogPosition.SUBMIT, "Verifying the artifact for marketplace review.")
        async with sessions.begin() as db:
            job = await _active_job(db, claim, lock=True)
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
            _log(db, claim.build_id, claim.attempt, LogPosition.OUTCOME, "Submitted the verified artifact for marketplace review.")
        return
    except InactiveClaim:
        return
    except HTTPException as exc:
        error = str(exc.detail)
    except (GitHubUnavailable, BuildUnavailable, BuildFailed) as exc:
        error = str(exc)
    except OSError:
        error = "The local builder could not use its scratch directory."
    except ValidationError:
        error = "GitHub commit contains an invalid manifest."
    except ValueError as exc:
        error = str(exc)
    except Exception as exc:
        logger.error("Local GitHub build %s failed with %s", claim.build_id, type(exc).__name__)
        error = "The local build worker encountered an error. Retry the build."

    async with sessions.begin() as db:
        job = await _active_job(db, claim, lock=True)
        if job is not None:
            job.status = "failed"
            job.last_error = error[:500]
            job.locked_until = None
            _log(db, claim.build_id, claim.attempt, LogPosition.OUTCOME, job.last_error)


async def build_worker_loop(
    sessions: async_sessionmaker[AsyncSession], source: GitHubSourceVerifier, platform_api_version: str,
    *, queue_name: str = LOCAL_BUILD_QUEUE,
) -> None:
    while True:
        try:
            async with sessions.begin() as db:
                claim = await claim_build(db, queue_name)
            if claim is not None:
                await run_claim(sessions, source, platform_api_version, claim)
                continue
        except Exception as exc:
            logger.error("Local GitHub build worker could not process the queue (%s)", type(exc).__name__)
        await asyncio.sleep(1)
