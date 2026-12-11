"""Publisher-owned repository links and a transactional upload-to-submission flow."""

from hashlib import sha256
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.models.developer_portal import PublisherRepository
from src.models.user import User
from src.schemas.developer_portal import RepositoryLinkCreate
from src.schemas.marketplace import SubmissionCreate
from src.services.app_artifact import read_package_manifest
from src.services.app_registry_service import AppRegistryService
from src.services.github_build import BuildProvenance, BuildUnavailable, build_package
from src.services.github_marketplace import GitHubSourceVerifier, GitHubUnavailable
from src.services.marketplace import MarketplaceService, require_marketplace_repository


class DeveloperPortal:
    def __init__(self, db: AsyncSession, source: GitHubSourceVerifier):
        self.db = db
        self.source = source
        self.registry = AppRegistryService(db)
        self.marketplace = MarketplaceService(db, source)

    async def link(self, actor: User, publisher_id: UUID, payload: RepositoryLinkCreate) -> PublisherRepository:
        publisher = await self.registry._owned_publisher(actor, publisher_id)
        if payload.app_key.split(".", 1)[0] != publisher.namespace:
            raise HTTPException(status_code=403, detail="The app must use your publisher namespace.")
        require_marketplace_repository(payload.app_key, payload.repository)
        try:
            repository_id = await self.source.repository_id(payload.repository)
        except GitHubUnavailable as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        link = await self.db.scalar(
            insert(PublisherRepository).values(
                publisher_id=publisher_id, app_key=payload.app_key, repository=payload.repository,
                repository_id=repository_id,
            ).on_conflict_do_nothing().returning(PublisherRepository)
        )
        if link is not None:
            return link

        existing = await self.db.scalar(select(PublisherRepository).where(
            PublisherRepository.publisher_id == publisher_id, PublisherRepository.app_key == payload.app_key,
            PublisherRepository.repository == payload.repository, PublisherRepository.repository_id == repository_id,
        ))
        if existing is None:
            raise HTTPException(status_code=409, detail="This app or repository already has a different link.")
        return existing

    async def list_links(self, actor: User, publisher_id: UUID, before: UUID | None, limit: int):
        await self.registry._owned_publisher(actor, publisher_id)
        query = select(PublisherRepository).where(PublisherRepository.publisher_id == publisher_id)
        if before is not None:
            query = query.where(PublisherRepository.id < before)
        return list(await self.db.scalars(query.order_by(PublisherRepository.id.desc()).limit(limit)))

    async def _link_for_release(self, actor: User, publisher_id: UUID, link_id: UUID, workspace_id: UUID) -> PublisherRepository:
        await self.registry._owned_publisher(actor, publisher_id)
        await self.registry.auth.assert_capability(actor, workspace_id, "workspace.read")
        link = await self.db.scalar(select(PublisherRepository).where(
            PublisherRepository.id == link_id, PublisherRepository.publisher_id == publisher_id,
        ))
        if link is None:
            raise HTTPException(status_code=404, detail="Repository link not found.")
        require_marketplace_repository(link.app_key, link.repository)
        return link

    async def submit(
        self, actor: User, publisher_id: UUID, link_id: UUID, workspace_id: UUID,
        commit_sha: str, package: bytes, platform_api_version: str,
    ):
        link = await self._link_for_release(actor, publisher_id, link_id, workspace_id)
        return await self._submit_package(actor, link, workspace_id, commit_sha, package, platform_api_version)

    async def build_release(
        self, actor: User, publisher_id: UUID, link_id: UUID, workspace_id: UUID,
        commit_sha: str, platform_api_version: str,
    ):
        link = await self._link_for_release(actor, publisher_id, link_id, workspace_id)
        try:
            source = await self.source.build_source(link.repository, link.repository_id, commit_sha, link.app_key, platform_api_version)
            package, provenance = await build_package(source)
        except (GitHubUnavailable, BuildUnavailable) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=502, detail="The local builder could not use its scratch directory.") from exc
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="GitHub commit contains an invalid manifest.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return await self._submit_package(
            actor, link, workspace_id, commit_sha, package, platform_api_version, build=provenance,
        )

    async def _submit_package(
        self, actor: User, link: PublisherRepository, workspace_id: UUID, commit_sha: str,
        package: bytes, platform_api_version: str, *, build: BuildProvenance | None = None,
    ):
        try:
            manifest = await run_in_threadpool(read_package_manifest, package, platform_api_version)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if manifest.id != link.app_key:
            raise HTTPException(status_code=409, detail="Package app ID does not match this repository link.")

        release = await self.registry.publish(actor, link.publisher_id, manifest)
        digest = sha256(package).hexdigest()
        await self.registry.admit_artifact(actor, link.publisher_id, release.id, package, digest, platform_api_version)
        return await self.marketplace.submit(actor, workspace_id, SubmissionCreate(
            publisher_id=link.publisher_id, version_id=release.id, artifact_digest=digest,
            repository=link.repository, commit_sha=commit_sha,
        ), linked_repository_id=link.repository_id, build=build)
