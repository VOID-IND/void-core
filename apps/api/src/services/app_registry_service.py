"""Private publisher, release, and workspace consent operations."""

from datetime import datetime, timezone
from hashlib import sha256
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.core.config import settings
from src.models.app_registry import (
    AppPublisher,
    RegistryApp,
    RegistryAppArtifact,
    RegistryAppVersion,
    WorkspaceAppInstallation,
    WorkspaceAppOffer,
    WorkspaceInstallationEvent,
)
from src.models.extension_storage import ExtensionCollection, ExtensionRecord
from src.models.marketplace import MarketplaceSubmission
from src.models.user import User
from src.schemas.app_registry import (
    PublisherCreate,
    ReleaseTarget,
    WorkspaceInstallationCreate,
    WorkspaceInstallationTransition,
    WorkspaceScopeConsent,
)
from src.schemas.extension_manifest import ExtensionManifest
from src.services.app_artifact import verify_artifact
from src.services.extension_storage_schema import canonical_json
from src.services.authorization_service import AuthorizationService


class AppRegistryService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.auth = AuthorizationService(db)

    @staticmethod
    def _require_publisher_account(actor: User) -> None:
        if not actor.is_email_verified or actor.is_private_member:
            raise HTTPException(status_code=403, detail="A verified standard account is required for publishing.")
        if settings.CENTRAL_MARKETPLACE_ENABLED and not actor.developer_enabled:
            raise HTTPException(status_code=403, detail="Enable developer access in Settings & CapBAC.")

    async def _owned_publisher(self, actor: User, publisher_id: UUID) -> AppPublisher:
        self._require_publisher_account(actor)
        publisher = await self.db.scalar(
            select(AppPublisher).where(AppPublisher.id == publisher_id, AppPublisher.owner_id == actor.id)
        )
        if publisher is None:
            raise HTTPException(status_code=404, detail="Publisher not found.")
        return publisher

    async def require_workspace_manager(self, actor: User, workspace_id: UUID) -> None:
        if actor.is_private_member:
            raise HTTPException(status_code=403, detail="A standard account is required for workspace app consent.")
        await self.auth.assert_capability(actor, workspace_id, "workspace.settings")

    async def create_publisher(self, actor: User, payload: PublisherCreate) -> AppPublisher:
        self._require_publisher_account(actor)
        publisher = await self.db.scalar(
            insert(AppPublisher)
            .values(**payload.model_dump(), owner_id=actor.id)
            .on_conflict_do_nothing()
            .returning(AppPublisher)
        )
        if publisher is None:
            raise HTTPException(status_code=409, detail="Publisher identifier or namespace is unavailable.")
        return publisher

    async def list_publishers(self, actor: User, before: UUID | None, limit: int) -> list[AppPublisher]:
        self._require_publisher_account(actor)
        query = select(AppPublisher).where(AppPublisher.owner_id == actor.id)
        if before is not None:
            query = query.where(AppPublisher.id < before)
        return list(await self.db.scalars(query.order_by(AppPublisher.id.desc()).limit(limit)))

    async def publish(
        self, actor: User, publisher_id: UUID, manifest: ExtensionManifest
    ) -> RegistryAppVersion:
        publisher = await self._owned_publisher(actor, publisher_id)
        if manifest.publisher != publisher.slug or manifest.namespace != publisher.namespace:
            raise HTTPException(status_code=403, detail="Manifest publisher and namespace must match the publisher.")

        manifest_data = manifest.canonical_document()
        manifest_bytes = canonical_json(manifest_data)
        digest = sha256(manifest_bytes).hexdigest()

        await self.db.execute(
            insert(RegistryApp)
            .values(app_key=manifest.id, publisher_id=publisher.id)
            .on_conflict_do_nothing(index_elements=[RegistryApp.app_key])
        )
        app_id = await self.db.scalar(
            select(RegistryApp.id).where(
                RegistryApp.app_key == manifest.id, RegistryApp.publisher_id == publisher.id
            )
        )
        if app_id is None:
            raise HTTPException(status_code=409, detail="Application identifier is unavailable.")

        await self.db.execute(
            insert(RegistryAppVersion)
            .values(app_id=app_id, version=manifest.version, manifest=manifest_data, manifest_digest=digest)
            .on_conflict_do_nothing(constraint="uq_registry_app_release")
        )
        # Under READ COMMITTED this statement also sees the row committed by a concurrent publisher.
        release = (
            await self.db.scalars(
                select(RegistryAppVersion).where(
                    RegistryAppVersion.app_id == app_id, RegistryAppVersion.version == manifest.version
                )
            )
        ).one()
        if release.manifest_digest != digest:
            raise HTTPException(status_code=409, detail="This application version already has a different manifest.")
        return release

    async def list_versions(
        self, actor: User, publisher_id: UUID, before: UUID | None, limit: int
    ) -> list[RegistryAppVersion]:
        await self._owned_publisher(actor, publisher_id)
        query = (
            select(RegistryAppVersion)
            .join(RegistryApp, RegistryApp.id == RegistryAppVersion.app_id)
            .where(RegistryApp.publisher_id == publisher_id)
        )
        if before is not None:
            query = query.where(RegistryAppVersion.id < before)
        return list(await self.db.scalars(query.order_by(RegistryAppVersion.id.desc()).limit(limit)))

    async def _publisher_release(self, publisher_id: UUID, version_id: UUID) -> RegistryAppVersion:
        release = await self.db.scalar(
            select(RegistryAppVersion)
            .join(RegistryApp, RegistryApp.id == RegistryAppVersion.app_id)
            .where(RegistryAppVersion.id == version_id, RegistryApp.publisher_id == publisher_id)
        )
        if release is None:
            raise HTTPException(status_code=404, detail="Application version not found.")

        return release

    async def offer(
        self, actor: User, publisher_id: UUID, version_id: UUID, workspace_id: UUID
    ) -> tuple[WorkspaceAppOffer, RegistryAppVersion, RegistryAppArtifact | None]:
        await self._owned_publisher(actor, publisher_id)
        await self.auth.assert_capability(actor, workspace_id, "workspace.read")
        release = await self._publisher_release(publisher_id, version_id)
        if settings.marketplace_available or settings.CENTRAL_MARKETPLACE_ENABLED:
            raise HTTPException(status_code=409, detail="New offers require marketplace approval.")
        offer = await self.record_offer(workspace_id, version_id, actor.id)
        artifact = await self.db.scalar(
            select(RegistryAppArtifact).where(RegistryAppArtifact.version_id == release.id)
        )
        return offer, release, artifact

    async def record_offer(self, workspace_id: UUID, version_id: UUID, offered_by: UUID | None) -> WorkspaceAppOffer:
        """Create the offer after the calling workflow has authorized it."""
        await self.db.execute(
            insert(WorkspaceAppOffer)
            .values(workspace_id=workspace_id, version_id=version_id, offered_by=offered_by)
            .on_conflict_do_nothing(constraint="uq_workspace_app_offer_release")
        )
        return (
            await self.db.scalars(
                select(WorkspaceAppOffer).where(
                    WorkspaceAppOffer.workspace_id == workspace_id, WorkspaceAppOffer.version_id == version_id
                )
            )
        ).one()

    async def admit_artifact(
        self, actor: User, publisher_id: UUID, version_id: UUID, raw: bytes,
        expected_digest: str, platform_api_version: str,
    ) -> RegistryAppArtifact:
        await self._owned_publisher(actor, publisher_id)
        release = await self._publisher_release(publisher_id, version_id)
        try:
            verified = await run_in_threadpool(
                verify_artifact, raw, expected_digest, release.manifest_digest, platform_api_version,
                allow_sandbox=settings.sandbox_ui_available, allow_app=settings.app_runtime_available,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        await self.db.execute(
            insert(RegistryAppArtifact)
            .values(
                version_id=version_id, digest=verified.digest,
                storage_digest=verified.storage_digest, payload=raw,
            )
            .on_conflict_do_nothing(constraint="uq_registry_artifact_release")
        )
        artifact = (
            await self.db.scalars(select(RegistryAppArtifact).where(RegistryAppArtifact.version_id == version_id))
        ).one()
        if artifact.digest != verified.digest:
            raise HTTPException(status_code=409, detail="This release already has a different verified artifact.")
        if artifact.revoked_at is not None:
            raise HTTPException(status_code=409, detail="This release artifact has been revoked.")
        return artifact

    async def revoke_artifact(self, actor: User, publisher_id: UUID, version_id: UUID) -> RegistryAppArtifact:
        await self._owned_publisher(actor, publisher_id)
        await self._publisher_release(publisher_id, version_id)
        artifact = await self.db.scalar(
            select(RegistryAppArtifact).where(RegistryAppArtifact.version_id == version_id).with_for_update()
        )
        if artifact is None:
            raise HTTPException(status_code=404, detail="Verified artifact not found.")
        if artifact.revoked_at is None:
            artifact.revoked_at = datetime.now(timezone.utc)
        return artifact

    async def list_offers(
        self, actor: User, workspace_id: UUID, before: UUID | None, limit: int, *, browse: bool = False,
    ) -> list[tuple[WorkspaceAppOffer, RegistryAppVersion, RegistryAppArtifact | None]]:
        if browse:
            await self.auth.assert_capability(actor, workspace_id, "workspace.read")
        else:
            await self.require_workspace_manager(actor, workspace_id)
        query = (
            select(WorkspaceAppOffer, RegistryAppVersion, RegistryAppArtifact)
            .join(RegistryAppVersion, RegistryAppVersion.id == WorkspaceAppOffer.version_id)
            .outerjoin(RegistryAppArtifact, RegistryAppArtifact.version_id == RegistryAppVersion.id)
            .where(WorkspaceAppOffer.workspace_id == workspace_id, WorkspaceAppOffer.withdrawn_at.is_(None))
        )
        if browse:
            query = query.where(RegistryAppArtifact.id.is_not(None), RegistryAppArtifact.revoked_at.is_(None))
        if settings.CENTRAL_MARKETPLACE_ENABLED:
            # Existing installs retain their management metadata. New catalog entries come from Control.
            current = select(WorkspaceAppInstallation.id).where(
                WorkspaceAppInstallation.workspace_id == workspace_id,
                WorkspaceAppInstallation.version_id == WorkspaceAppOffer.version_id,
                WorkspaceAppInstallation.status != "revoked",
            ).exists()
            query = query.where(current)
        if before is not None:
            query = query.where(WorkspaceAppOffer.id < before)
        rows = await self.db.execute(query.order_by(WorkspaceAppOffer.id.desc()).limit(limit))
        return [(offer, release, artifact) for offer, release, artifact in rows]

    async def withdraw_offer(self, actor: User, workspace_id: UUID, offer_id: UUID) -> None:
        await self.require_workspace_manager(actor, workspace_id)
        offer = await self.db.scalar(select(WorkspaceAppOffer).where(
            WorkspaceAppOffer.workspace_id == workspace_id, WorkspaceAppOffer.id == offer_id,
        ).with_for_update())
        if offer is None:
            raise HTTPException(404, "Workspace offer not found.")
        if offer.withdrawn_at is not None:
            return
        if settings.CENTRAL_MARKETPLACE_ENABLED and await self.db.scalar(select(MarketplaceSubmission.id).where(
            MarketplaceSubmission.version_id == offer.version_id, MarketplaceSubmission.status == "approved",
            MarketplaceSubmission.control_reviewer.is_not(None),
        )):
            raise HTTPException(409, "A workspace cannot withdraw a published market release.")
        installed = await self.db.scalar(select(WorkspaceAppInstallation.id).where(
            WorkspaceAppInstallation.workspace_id == workspace_id,
            WorkspaceAppInstallation.version_id == offer.version_id,
            WorkspaceAppInstallation.status != "revoked",
        ))
        if installed is not None:
            raise HTTPException(409, "Uninstall the current release before removing its listing.")
        offer.withdrawn_at = datetime.now(timezone.utc)

    async def _offered_release(self, workspace_id: UUID, payload: ReleaseTarget) -> RegistryAppVersion:
        approval = None
        if settings.CENTRAL_MARKETPLACE_ENABLED:
            approval = await self.db.scalar(select(MarketplaceSubmission.id).where(
                MarketplaceSubmission.version_id == payload.version_id,
                MarketplaceSubmission.status == "approved", MarketplaceSubmission.control_reviewer.is_not(None),
                MarketplaceSubmission.artifact_digest == payload.artifact_digest,
            ))
            if approval is None:
                current = await self.db.scalar(select(WorkspaceAppInstallation.id).where(
                    WorkspaceAppInstallation.workspace_id == workspace_id,
                    WorkspaceAppInstallation.version_id == payload.version_id,
                    WorkspaceAppInstallation.status != "revoked",
                ))
                if current is None:
                    raise HTTPException(404, "This release has not been published by VOID Control.")
        release = await self.db.scalar(
            select(RegistryAppVersion)
            .join(WorkspaceAppOffer, WorkspaceAppOffer.version_id == RegistryAppVersion.id)
            .where(WorkspaceAppOffer.workspace_id == workspace_id, RegistryAppVersion.id == payload.version_id,
                   WorkspaceAppOffer.withdrawn_at.is_(None))
            .with_for_update(read=True, of=WorkspaceAppOffer)
        )
        if release is None and approval is not None:
            offer = await self.record_offer(workspace_id, payload.version_id, None)
            if offer.withdrawn_at is None:
                release = await self.db.get(RegistryAppVersion, payload.version_id)
        if release is None:
            raise HTTPException(status_code=404, detail="No offer for this version in the workspace.")
        if release.manifest_digest != payload.manifest_digest:
            raise HTTPException(status_code=409, detail="Manifest digest does not match the offered release.")
        return release

    async def list_publications(self, actor: User, workspace_id: UUID, before: UUID | None, limit: int):
        await self.auth.assert_capability(actor, workspace_id, "workspace.read")
        if not settings.CENTRAL_MARKETPLACE_ENABLED:
            return []
        statement = (
            select(MarketplaceSubmission, RegistryAppVersion, RegistryAppArtifact)
            .join(RegistryAppVersion, RegistryAppVersion.id == MarketplaceSubmission.version_id)
            .join(RegistryAppArtifact, and_(RegistryAppArtifact.version_id == MarketplaceSubmission.version_id,
                                           RegistryAppArtifact.digest == MarketplaceSubmission.artifact_digest))
            .where(MarketplaceSubmission.status == "approved", MarketplaceSubmission.control_reviewer.is_not(None),
                   RegistryAppArtifact.revoked_at.is_(None))
        )
        if before is not None:
            statement = statement.where(MarketplaceSubmission.id < before)
        return (await self.db.execute(statement.order_by(MarketplaceSubmission.id.desc()).limit(limit))).all()

    async def _verified_artifact(self, payload: ReleaseTarget) -> RegistryAppArtifact:
        artifact = await self.db.scalar(
            select(RegistryAppArtifact)
            .where(
                RegistryAppArtifact.version_id == payload.version_id,
                RegistryAppArtifact.digest == payload.artifact_digest,
            )
            .with_for_update(read=True)
        )
        if artifact is None or artifact.revoked_at is not None:
            raise HTTPException(status_code=409, detail="The offered artifact is unverified or revoked.")
        return artifact

    @staticmethod
    def _scopes(release: RegistryAppVersion) -> list[str]:
        return sorted(ExtensionManifest.model_validate(release.manifest).permissions.scopes)

    @staticmethod
    def _check_approval(scopes: list[str], approval: WorkspaceScopeConsent) -> None:
        if scopes != sorted(approval.approved_scopes):
            raise HTTPException(status_code=409, detail="Consent must match the exact requested scopes.")

    def _record_event(
        self, installation: WorkspaceAppInstallation, actor: User, action: str, *, fresh_consent: bool = False
    ) -> None:
        self.db.add(WorkspaceInstallationEvent(
            workspace_id=installation.workspace_id,
            installation_id=installation.id,
            version_id=installation.version_id,
            artifact_digest=installation.artifact_digest,
            revision=installation.revision,
            approved_scopes=list(installation.approved_scopes),
            actor_id=actor.id,
            action=action,
            fresh_consent=fresh_consent,
        ))

    async def install(
        self, actor: User, workspace_id: UUID, payload: WorkspaceInstallationCreate
    ) -> WorkspaceAppInstallation:
        await self.require_workspace_manager(actor, workspace_id)
        release = await self._offered_release(workspace_id, payload)
        approved_scopes = self._scopes(release)
        self._check_approval(approved_scopes, payload)
        # Establish the installation row before taking the artifact lock in every lifecycle path.
        created = await self.db.scalar(
            insert(WorkspaceAppInstallation)
            .values(
                workspace_id=workspace_id, app_id=release.app_id, version_id=release.id,
                approved_scopes=approved_scopes, consented_by=actor.id,
            )
            .on_conflict_do_nothing()
            .returning(WorkspaceAppInstallation)
        )
        installation = created
        if installation is None:
            installation = (
                await self.db.scalars(
                    select(WorkspaceAppInstallation)
                    .where(
                        WorkspaceAppInstallation.workspace_id == workspace_id,
                        WorkspaceAppInstallation.app_id == release.app_id,
                        WorkspaceAppInstallation.status != "revoked",
                    )
                    .with_for_update()
                )
            ).one_or_none()
        if installation is None or installation.version_id != release.id:
            raise HTTPException(status_code=409, detail="The installation changed. Refresh the catalog and try again.")
        artifact = await self._verified_artifact(payload)
        if installation.status == "pending_verification":
            installation.artifact_digest = artifact.digest
            installation.status = "active"
            installation.revision += 1
            installation.approved_scopes = approved_scopes
            installation.consented_by = actor.id
            self._record_event(installation, actor, "install" if created is not None else "verify", fresh_consent=True)
            await self._provision_collections(installation, release)
        return installation

    async def _provision_collections(
        self, installation: WorkspaceAppInstallation, release: RegistryAppVersion
    ) -> None:
        collections = ExtensionManifest.model_validate(release.manifest).storage.collections
        if collections:
            await self.db.execute(insert(ExtensionCollection).values([
                {"workspace_id": installation.workspace_id, "installation_id": installation.id, "name": item.name}
                for item in collections
            ]).on_conflict_do_nothing(constraint="uq_extension_collection_name"))

    async def _locked_installation(
        self, actor: User, workspace_id: UUID, installation_id: UUID, expected_revision: int
    ) -> WorkspaceAppInstallation:
        await self.require_workspace_manager(actor, workspace_id)
        installation = await self.db.scalar(
            select(WorkspaceAppInstallation)
            .where(WorkspaceAppInstallation.workspace_id == workspace_id, WorkspaceAppInstallation.id == installation_id)
            .with_for_update()
        )
        if installation is None:
            raise HTTPException(status_code=404, detail="Installation not found.")
        if installation.revision != expected_revision:
            raise HTTPException(status_code=409, detail="Installation revision is stale.")
        return installation

    async def transition(
        self, actor: User, workspace_id: UUID, installation_id: UUID,
        payload: WorkspaceInstallationTransition, action: Literal["update", "rollback"],
    ) -> WorkspaceAppInstallation:
        installation = await self._locked_installation(actor, workspace_id, installation_id, payload.expected_revision)
        if installation.status != "active":
            raise HTTPException(status_code=409, detail="Only a verified active installation can change versions.")
        release = await self._offered_release(workspace_id, payload)
        if release.app_id != installation.app_id or release.id == installation.version_id:
            raise HTTPException(status_code=409, detail="Target must be a different version of the installed app.")
        artifact = await self._verified_artifact(payload)

        current_schema = await self.db.scalar(
            select(RegistryAppArtifact.storage_digest).where(
                RegistryAppArtifact.version_id == installation.version_id,
                RegistryAppArtifact.digest == installation.artifact_digest,
            )
        )
        if action == "update" and current_schema != artifact.storage_digest:
            populated = await self.db.scalar(select(
                select(ExtensionRecord.id)
                .where(ExtensionRecord.workspace_id == workspace_id, ExtensionRecord.installation_id == installation.id)
                .exists()
            ))
            if populated:
                raise HTTPException(status_code=409, detail="Changing a populated storage contract requires a data migration.")

        if action == "update":
            current_version = await self.db.scalar(
                select(RegistryAppVersion.version).where(RegistryAppVersion.id == installation.version_id)
            )
            target_key = tuple(map(int, release.version.split(".")))
            if current_version is None or target_key <= tuple(map(int, current_version.split("."))):
                raise HTTPException(
                    status_code=409, detail="Update requires a newer release. Use rollback for a previous release."
                )
        else:
            previous = await self.db.scalar(
                select(WorkspaceInstallationEvent.id)
                .where(
                    WorkspaceInstallationEvent.workspace_id == workspace_id,
                    WorkspaceInstallationEvent.installation_id == installation.id,
                    WorkspaceInstallationEvent.version_id == release.id,
                    WorkspaceInstallationEvent.artifact_digest == artifact.digest,
                    WorkspaceInstallationEvent.action.in_(("install", "verify", "update", "rollback")),
                )
                .limit(1)
            )
            if previous is None:
                raise HTTPException(status_code=409, detail="Rollback requires a previously activated artifact.")
            if current_schema != artifact.storage_digest:
                raise HTTPException(status_code=409, detail="Rollback requires unchanged storage schemas.")

        scopes = self._scopes(release)
        added = sorted(set(scopes) - set(installation.approved_scopes))
        # A new artifact can change which records and fields are disclosed with the same scope set.
        knowledge_review_required = bool({"intelligence:read", "lattice:read", "tools:execute"} & set(scopes))
        reviewed_contract = tuple(map(int, release.manifest["platformApi"]["minimum"].split("."))) >= (1, 2, 0)
        if (added or knowledge_review_required or reviewed_contract) and payload.approval is None:
            detail: dict[str, str | list[str] | bool] = {"code": "FRESH_CONSENT_REQUIRED", "added_scopes": added}
            if knowledge_review_required:
                detail["knowledge_review_required"] = True
            raise HTTPException(status_code=409, detail=detail)
        if payload.approval is not None:
            self._check_approval(scopes, payload.approval)
            installation.consented_by = actor.id

        installation.version_id = release.id
        installation.artifact_digest = artifact.digest
        installation.approved_scopes = scopes
        installation.revision += 1
        self._record_event(installation, actor, action, fresh_consent=payload.approval is not None)
        return installation

    async def set_installation_enabled(
        self, actor: User, workspace_id: UUID, installation_id: UUID, expected_revision: int, *, enabled: bool
    ) -> WorkspaceAppInstallation:
        installation = await self._locked_installation(actor, workspace_id, installation_id, expected_revision)
        if installation.status not in {"active", "disabled"} or installation.artifact_digest is None:
            raise HTTPException(status_code=409, detail="Only a verified installation can be enabled or disabled.")
        if enabled:
            artifact = await self.db.scalar(select(RegistryAppArtifact.id).where(
                RegistryAppArtifact.version_id == installation.version_id,
                RegistryAppArtifact.digest == installation.artifact_digest,
                RegistryAppArtifact.revoked_at.is_(None),
            ).with_for_update(read=True))
            if artifact is None:
                raise HTTPException(status_code=409, detail="The pinned artifact is no longer available.")
        status = "active" if enabled else "disabled"
        if installation.status != status:
            installation.status = status
            installation.revision += 1
            self._record_event(installation, actor, "enable" if enabled else "disable")
        return installation

    async def revoke_installation(
        self, actor: User, workspace_id: UUID, installation_id: UUID, expected_revision: int
    ) -> tuple[WorkspaceAppInstallation, bool]:
        installation = await self._locked_installation(actor, workspace_id, installation_id, expected_revision)
        if installation.status != "revoked":
            from src.models.lattice import references
            from src.models.extension_storage import private_slots, receipts
            ids = select(ExtensionRecord.id).where(ExtensionRecord.installation_id == installation.id)
            await self.db.execute(references.delete().where(
                references.c.workspace_id == workspace_id,
                or_(references.c.record_id.in_(ids),
                    and_(references.c.target_kind == "record", references.c.target_id.in_(ids))),
            ))
            for table in (private_slots, receipts):
                await self.db.execute(table.delete().where(table.c.installation_id == installation.id))
            installation.status = "revoked"
            installation.approved_scopes = []
            installation.revision += 1
            self._record_event(installation, actor, "revoke")
        revoked_at = await self.db.scalar(
            select(RegistryAppArtifact.revoked_at).where(
                RegistryAppArtifact.version_id == installation.version_id,
                RegistryAppArtifact.digest == installation.artifact_digest,
            )
        )
        return installation, revoked_at is not None

    async def list_installations(
        self, actor: User, workspace_id: UUID, before: UUID | None, limit: int
    ) -> list[tuple[WorkspaceAppInstallation, bool]]:
        await self.require_workspace_manager(actor, workspace_id)
        query = (
            select(WorkspaceAppInstallation, RegistryAppArtifact.revoked_at.is_not(None))
            .outerjoin(
                RegistryAppArtifact,
                and_(
                    RegistryAppArtifact.version_id == WorkspaceAppInstallation.version_id,
                    RegistryAppArtifact.digest == WorkspaceAppInstallation.artifact_digest,
                ),
            )
            .where(WorkspaceAppInstallation.workspace_id == workspace_id)
        )
        if before is not None:
            query = query.where(WorkspaceAppInstallation.id < before)
        rows = await self.db.execute(query.order_by(WorkspaceAppInstallation.id.desc()).limit(limit))
        return [(installation, revoked) for installation, revoked in rows]

    async def installation_events(
        self, actor: User, workspace_id: UUID, installation_id: UUID, before: int | None, limit: int,
    ) -> list[WorkspaceInstallationEvent]:
        await self.require_workspace_manager(actor, workspace_id)
        exists = await self.db.scalar(
            select(WorkspaceAppInstallation.id).where(
                WorkspaceAppInstallation.workspace_id == workspace_id,
                WorkspaceAppInstallation.id == installation_id,
            )
        )
        if exists is None:
            raise HTTPException(status_code=404, detail="Installation not found.")
        query = select(WorkspaceInstallationEvent).where(
            WorkspaceInstallationEvent.workspace_id == workspace_id,
            WorkspaceInstallationEvent.installation_id == installation_id,
        )
        if before is not None:
            query = query.where(WorkspaceInstallationEvent.revision < before)
        return list(await self.db.scalars(query.order_by(WorkspaceInstallationEvent.revision.desc()).limit(limit)))
