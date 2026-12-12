"""Verify and review private release submissions before exposing an offer."""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.models.app_registry import AppPublisher, RegistryApp, RegistryAppArtifact, RegistryAppVersion
from src.models.developer_portal import PublisherRepository
from src.models.marketplace import MarketplaceSubmission
from src.models.user import User
from src.schemas.marketplace import ReviewStatus, SubmissionCreate, SubmissionReview
from src.services.app_registry_service import AppRegistryService
from src.services.github_build import BuildProvenance
from src.services.github_marketplace import GitHubSourceVerifier, GitHubUnavailable, RepositoryProofMissing


def operator_repository(app_key: str, repo: str) -> bool:
    mappings = {key: value.lower() for key, value in settings.MARKETPLACE_GITHUB_REPOSITORIES.items()}
    return repo not in {"void-ind/void-core", "void-ind/void-control"} and mappings.get(app_key) == repo and (
        list(mappings.values()).count(repo) == 1
    )


def self_service_repository(app_key: str, repo: str) -> bool:
    mappings = settings.MARKETPLACE_GITHUB_REPOSITORIES
    return (settings.CENTRAL_MARKETPLACE_ENABLED and repo not in {"void-ind/void-core", "void-ind/void-control"}
            and app_key not in mappings and repo not in {value.lower() for value in mappings.values()})


def require_marketplace_repository(app_key: str, repo: str) -> None:
    if not operator_repository(app_key, repo):
        raise HTTPException(status_code=403, detail="This app requires its own approved GitHub repository.")



class MarketplaceService:
    def __init__(self, db: AsyncSession, source: GitHubSourceVerifier):
        self.db = db
        self.source = source
        self.registry = AppRegistryService(db)

    async def proved_source(self, app_key: str, repo: str, publisher_id: UUID, expected_id: int | None = None):
        if not self_service_repository(app_key, repo):
            raise HTTPException(403, "This app requires its own approved GitHub repository.")
        try:
            source, repository_id = await self.source.proved_source(repo, app_key, str(publisher_id), expected_id=expected_id)
        except RepositoryProofMissing as exc:
            raise HTTPException(403, str(exc)) from exc
        except GitHubUnavailable as exc:
            raise HTTPException(502, str(exc)) from exc
        self._check_repository_id(repository_id, expected_id)
        return source, repository_id

    def _by_workspace(self, workspace_id: UUID):
        return (
            select(MarketplaceSubmission, RegistryAppVersion)
            .join(RegistryAppVersion, RegistryAppVersion.id == MarketplaceSubmission.version_id)
            .where(MarketplaceSubmission.workspace_id == workspace_id)
        )

    def _submission_query(self, workspace_id: UUID, version_id: UUID):
        if not settings.CENTRAL_MARKETPLACE_ENABLED:
            return self._by_workspace(workspace_id).where(
                MarketplaceSubmission.version_id == version_id, MarketplaceSubmission.central_intake.is_(False),
            )
        return select(MarketplaceSubmission).where(
            MarketplaceSubmission.version_id == version_id, MarketplaceSubmission.central_intake.is_(True),
        )

    async def _artifact(self, version_id: UUID, digest: str, *, lock: bool = False) -> RegistryAppArtifact:
        query = select(RegistryAppArtifact).where(
            RegistryAppArtifact.version_id == version_id, RegistryAppArtifact.digest == digest,
            RegistryAppArtifact.revoked_at.is_(None),
        )
        if lock:
            query = query.with_for_update(read=True)
        artifact = await self.db.scalar(query)
        if artifact is None:
            raise HTTPException(status_code=409, detail="The exact artifact must be verified and active.")
        return artifact

    async def submit(
        self, actor: User, workspace_id: UUID, payload: SubmissionCreate, *, linked_repository_id: int | None = None,
        build: BuildProvenance | None = None,
    ):
        await self.registry.auth.assert_capability(actor, workspace_id, "workspace.read")
        await self.registry._owned_publisher(actor, payload.publisher_id)
        release = await self.registry._publisher_release(payload.publisher_id, payload.version_id)
        repo = payload.repository
        link = await self.db.scalar(select(PublisherRepository).where(PublisherRepository.app_key == release.manifest["id"]))
        operator_source = operator_repository(release.manifest["id"], repo)
        if not operator_source and (link is None or build is not None or not self_service_repository(release.manifest["id"], repo)):
            require_marketplace_repository(release.manifest["id"], repo)
        if link is not None:
            if link.publisher_id != payload.publisher_id or link.repository != repo:
                raise HTTPException(status_code=409, detail="Submission does not match the publisher's repository link.")
            self._check_repository_id(link.repository_id, linked_repository_id)
            linked_repository_id = link.repository_id
        if build is not None and (build.repository, build.commit_sha, build.artifact_digest) != (
            repo, payload.commit_sha, payload.artifact_digest,
        ):
            raise HTTPException(status_code=409, detail="Build provenance does not match the release.")
        artifact = await self._artifact(release.id, payload.artifact_digest)
        verifier = self.source
        if not operator_source:
            verifier, _ = await self.proved_source(release.manifest["id"], repo, payload.publisher_id, linked_repository_id)
        existing = await self.db.scalar(self._submission_query(workspace_id, release.id))
        if existing is not None:
            return self._replay_submission(existing, release, payload, actor.id, linked_repository_id, build)
        if build is None:
            await self.db.refresh(artifact, ["payload"])
            try:
                repository_id = await verifier.verify(repo, payload.commit_sha, artifact.payload)
            except GitHubUnavailable as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        else:
            repository_id = build.repository_id

        self._check_repository_id(repository_id, linked_repository_id)
        await self.registry.auth.assert_capability(actor, workspace_id, "workspace.read")
        if settings.CENTRAL_MARKETPLACE_ENABLED:
            await self.db.scalar(select(RegistryAppVersion.id).where(RegistryAppVersion.id == release.id).with_for_update())
            existing = await self.db.scalar(self._submission_query(workspace_id, release.id))
            if existing is not None:
                return self._replay_submission(existing, release, payload, actor.id, linked_repository_id, build)
        await self._artifact(release.id, payload.artifact_digest, lock=True)
        submission = await self.db.scalar(
            insert(MarketplaceSubmission).values(
                workspace_id=workspace_id, version_id=release.id, artifact_digest=payload.artifact_digest,
                repository_id=repository_id, repository=repo, commit_sha=payload.commit_sha, submitted_by=actor.id,
                central_intake=settings.CENTRAL_MARKETPLACE_ENABLED,
                build_tree_sha=build.tree_sha if build else None, build_runner=build.builder if build else None,
            ).on_conflict_do_nothing().returning(MarketplaceSubmission)
        )
        if submission is None:
            existing = (await self.db.scalars(
                self._submission_query(workspace_id, release.id)
            )).one()
            return self._replay_submission(existing, release, payload, actor.id, linked_repository_id, build)
        return submission, release

    @staticmethod
    def _check_repository_id(repository_id: int, linked_repository_id: int | None) -> None:
        if linked_repository_id is not None and repository_id != linked_repository_id:
            raise HTTPException(status_code=409, detail="GitHub repository identity changed since linking.")

    def _replay_submission(
        self, existing: MarketplaceSubmission, release: RegistryAppVersion, payload: SubmissionCreate,
        actor_id: UUID, linked_repository_id: int | None, build: BuildProvenance | None,
    ):
        self._check_repository_id(existing.repository_id, linked_repository_id)
        if (existing.repository, existing.commit_sha, existing.artifact_digest, existing.submitted_by) != (
            payload.repository, payload.commit_sha, payload.artifact_digest, actor_id,
        ):
            raise HTTPException(status_code=409, detail="This workspace already has a different submission for the version.")
        if build is not None and (existing.build_tree_sha, existing.build_runner) != (build.tree_sha, build.builder):
            raise HTTPException(status_code=409, detail="This version already entered review with different provenance.")
        return existing, release

    async def list(self, actor: User, workspace_id: UUID, status: ReviewStatus | None, before: UUID | None, limit: int):
        if actor.is_private_member:
            raise HTTPException(status_code=403, detail="A standard account is required.")
        await self.registry.auth.assert_capability(actor, workspace_id, "workspace.read")
        query = self._by_workspace(workspace_id)
        if settings.CENTRAL_MARKETPLACE_ENABLED or not await self.registry.auth.check_capability(actor, workspace_id, "workspace.settings"):
            query = query.where(MarketplaceSubmission.submitted_by == actor.id)
        query = query.where(MarketplaceSubmission.central_intake.is_(settings.CENTRAL_MARKETPLACE_ENABLED))
        if status is not None:
            query = query.where(MarketplaceSubmission.status == status)
        if before is not None:
            query = query.where(MarketplaceSubmission.id < before)
        return (await self.db.execute(query.order_by(MarketplaceSubmission.id.desc()).limit(limit))).all()

    async def list_publisher(self, actor: User, publisher_id: UUID, workspace_id: UUID, before: UUID | None, limit: int):
        await self.registry._owned_publisher(actor, publisher_id)
        await self.registry.auth.assert_capability(actor, workspace_id, "workspace.read")
        base = (select(MarketplaceSubmission, RegistryAppVersion)
                .join(RegistryAppVersion, RegistryAppVersion.id == MarketplaceSubmission.version_id))
        if not settings.CENTRAL_MARKETPLACE_ENABLED:
            base = base.where(MarketplaceSubmission.workspace_id == workspace_id)
        base = base.where(MarketplaceSubmission.central_intake.is_(settings.CENTRAL_MARKETPLACE_ENABLED))
        query = base.join(RegistryApp, RegistryApp.id == RegistryAppVersion.app_id).where(
            RegistryApp.publisher_id == publisher_id, MarketplaceSubmission.submitted_by == actor.id,
        )
        if before is not None:
            query = query.where(MarketplaceSubmission.id < before)
        return (await self.db.execute(query.order_by(MarketplaceSubmission.id.desc()).limit(limit))).all()

    async def review(self, actor: User, workspace_id: UUID, submission_id: UUID, payload: SubmissionReview):
        if settings.CENTRAL_MARKETPLACE_ENABLED:
            raise HTTPException(403, "Only VOID Control can review marketplace submissions.")
        await self.registry.require_workspace_manager(actor, workspace_id)
        if not actor.is_email_verified:
            raise HTTPException(status_code=403, detail="A verified reviewer is required.")
        row = (await self.db.execute(self._by_workspace(workspace_id).where(
            MarketplaceSubmission.id == submission_id, MarketplaceSubmission.central_intake.is_(False),
        ).with_for_update(of=MarketplaceSubmission))).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Submission not found.")
        submission, release = row
        if submission.submitted_by == actor.id:
            raise HTTPException(status_code=403, detail="A different workspace manager must review the submission.")
        if submission.artifact_digest != payload.artifact_digest:
            raise HTTPException(status_code=409, detail="Review digest does not match the submission.")
        if submission.status != "pending":
            if (submission.status, submission.reviewed_by, submission.review_note) == (
                payload.decision, actor.id, payload.review_note,
            ):
                return submission, release
            raise HTTPException(status_code=409, detail="This submission has already been reviewed.")
        if payload.decision == "approved":
            require_marketplace_repository(release.manifest["id"], submission.repository)
            link = await self.db.scalar(select(PublisherRepository).where(
                PublisherRepository.app_key == release.manifest["id"],
            ))
            if link is not None:
                self._check_repository_id(submission.repository_id, link.repository_id)
            publisher = await self.db.scalar(select(User).join(AppPublisher, AppPublisher.owner_id == User.id)
                .join(RegistryApp, RegistryApp.publisher_id == AppPublisher.id).where(
                    RegistryApp.id == release.app_id, User.id == submission.submitted_by, User.is_active.is_(True),
                    User.is_private_member.is_(False), User.is_email_verified.is_(True),
                ))
            if publisher is None:
                raise HTTPException(status_code=409, detail="The original publisher is no longer eligible.")
            await self.registry.auth.assert_capability(publisher, workspace_id, "workspace.read")
            await self._artifact(release.id, submission.artifact_digest, lock=True)
            await self.registry.record_offer(workspace_id, release.id, actor.id)
        submission.status = payload.decision
        submission.reviewed_at = datetime.now(timezone.utc)
        submission.reviewed_by = actor.id
        submission.review_note = payload.review_note
        await self.db.flush()
        return submission, release

    async def review_globally(self, reviewer: str, submission_id: UUID, payload: SubmissionReview):
        release = await self.db.scalar(select(RegistryAppVersion).join(
            MarketplaceSubmission, MarketplaceSubmission.version_id == RegistryAppVersion.id,
        ).where(MarketplaceSubmission.id == submission_id, MarketplaceSubmission.central_intake.is_(True))
          .with_for_update(of=RegistryAppVersion))
        if release is None:
            raise HTTPException(404, "Submission not found.")
        submission = await self.db.scalar(select(MarketplaceSubmission).where(
            MarketplaceSubmission.id == submission_id,
        ).with_for_update())
        if submission.artifact_digest != payload.artifact_digest:
            raise HTTPException(409, "The review digest does not match the submitted artifact.")
        if submission.status != "pending":
            if (submission.status, submission.control_reviewer, submission.review_note) == (
                payload.decision, reviewer, payload.review_note,
            ):
                return submission, release
            raise HTTPException(409, "This submission has already been reviewed.")
        if payload.decision == "approved":
            existing = await self.db.scalar(select(MarketplaceSubmission.id).where(
                MarketplaceSubmission.version_id == release.id, MarketplaceSubmission.control_reviewer.is_not(None),
                MarketplaceSubmission.status == "approved",
            ))
            if existing:
                raise HTTPException(409, "This release is already published.")
            publisher = await self.db.scalar(select(User).join(AppPublisher, AppPublisher.owner_id == User.id)
                .join(RegistryApp, RegistryApp.publisher_id == AppPublisher.id).where(
                    RegistryApp.id == release.app_id, User.id == submission.submitted_by, User.is_active.is_(True),
                    User.is_private_member.is_(False), User.is_email_verified.is_(True), User.developer_enabled.is_(True),
                ))
            if publisher is None:
                raise HTTPException(409, "The original publisher is no longer eligible.")
            link = await self.db.scalar(select(PublisherRepository).where(
                PublisherRepository.app_key == release.manifest["id"], PublisherRepository.repository == submission.repository,
            ))
            if link is None:
                raise HTTPException(409, "The publisher must link the source repository.")
            self._check_repository_id(submission.repository_id, link.repository_id)
            if not operator_repository(release.manifest["id"], submission.repository):
                await self.proved_source(release.manifest["id"], submission.repository, link.publisher_id, link.repository_id)
            await self._artifact(release.id, submission.artifact_digest, lock=True)
        submission.status = payload.decision
        submission.control_reviewer = reviewer
        submission.reviewed_at = datetime.now(timezone.utc)
        submission.review_note = payload.review_note
        await self.db.flush()
        return submission, release
