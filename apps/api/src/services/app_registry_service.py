"""Private publisher, release, and workspace consent operations."""

from hashlib import sha256
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.app_registry import (
    AppPublisher,
    RegistryApp,
    RegistryAppVersion,
    WorkspaceAppInstallation,
    WorkspaceAppOffer,
)
from src.models.user import User
from src.schemas.app_registry import PublisherCreate, WorkspaceInstallationCreate
from src.schemas.extension_manifest import ExtensionManifest
from src.services.authorization_service import AuthorizationService


class AppRegistryService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.auth = AuthorizationService(db)

    @staticmethod
    def _require_publisher_account(actor: User) -> None:
        if not actor.is_email_verified or actor.is_private_member:
            raise HTTPException(status_code=403, detail="A verified standard account is required for publishing.")

    async def _owned_publisher(self, actor: User, publisher_id: UUID) -> AppPublisher:
        self._require_publisher_account(actor)
        publisher = await self.db.scalar(
            select(AppPublisher).where(AppPublisher.id == publisher_id, AppPublisher.owner_id == actor.id)
        )
        if publisher is None:
            raise HTTPException(status_code=404, detail="Publisher not found.")
        return publisher

    async def _require_workspace_manager(self, actor: User, workspace_id: UUID) -> None:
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

        manifest_data = manifest.model_dump(mode="json")
        manifest_bytes = json.dumps(manifest_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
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

    async def offer(
        self, actor: User, publisher_id: UUID, version_id: UUID, workspace_id: UUID
    ) -> tuple[WorkspaceAppOffer, RegistryAppVersion]:
        await self._owned_publisher(actor, publisher_id)
        await self.auth.assert_capability(actor, workspace_id, "workspace.read")
        release = await self.db.scalar(
            select(RegistryAppVersion)
            .join(RegistryApp, RegistryApp.id == RegistryAppVersion.app_id)
            .where(RegistryAppVersion.id == version_id, RegistryApp.publisher_id == publisher_id)
        )
        if release is None:
            raise HTTPException(status_code=404, detail="Application version not found.")

        await self.db.execute(
            insert(WorkspaceAppOffer)
            .values(workspace_id=workspace_id, version_id=version_id, offered_by=actor.id)
            .on_conflict_do_nothing(constraint="uq_workspace_app_offer_release")
        )
        offer = (
            await self.db.scalars(
                select(WorkspaceAppOffer).where(
                    WorkspaceAppOffer.workspace_id == workspace_id, WorkspaceAppOffer.version_id == version_id
                )
            )
        ).one()
        return offer, release

    async def list_offers(
        self, actor: User, workspace_id: UUID, before: UUID | None, limit: int
    ) -> list[tuple[WorkspaceAppOffer, RegistryAppVersion]]:
        await self._require_workspace_manager(actor, workspace_id)
        query = (
            select(WorkspaceAppOffer, RegistryAppVersion)
            .join(RegistryAppVersion, RegistryAppVersion.id == WorkspaceAppOffer.version_id)
            .where(WorkspaceAppOffer.workspace_id == workspace_id)
        )
        if before is not None:
            query = query.where(WorkspaceAppOffer.id < before)
        rows = await self.db.execute(query.order_by(WorkspaceAppOffer.id.desc()).limit(limit))
        return [(offer, release) for offer, release in rows]

    async def install(
        self, actor: User, workspace_id: UUID, payload: WorkspaceInstallationCreate
    ) -> WorkspaceAppInstallation:
        await self._require_workspace_manager(actor, workspace_id)
        release = await self.db.scalar(
            select(RegistryAppVersion)
            .join(WorkspaceAppOffer, WorkspaceAppOffer.version_id == RegistryAppVersion.id)
            .where(WorkspaceAppOffer.workspace_id == workspace_id, RegistryAppVersion.id == payload.version_id)
        )
        if release is None:
            raise HTTPException(status_code=404, detail="No offer for this version in the workspace.")

        approved_scopes = sorted(ExtensionManifest.model_validate(release.manifest).permissions.scopes)
        if release.manifest_digest != payload.manifest_digest or approved_scopes != sorted(payload.approved_scopes):
            raise HTTPException(status_code=409, detail="Consent must match the exact release digest and requested scopes.")

        await self.db.execute(
            insert(WorkspaceAppInstallation)
            .values(
                workspace_id=workspace_id,
                app_id=release.app_id,
                version_id=release.id,
                approved_scopes=approved_scopes,
                consented_by=actor.id,
            )
            .on_conflict_do_nothing(constraint="uq_workspace_installed_app")
        )
        installation = (
            await self.db.scalars(
                select(WorkspaceAppInstallation).where(
                    WorkspaceAppInstallation.workspace_id == workspace_id,
                    WorkspaceAppInstallation.app_id == release.app_id,
                )
            )
        ).one()
        if installation.version_id != release.id:
            raise HTTPException(status_code=409, detail="A different version is already installed in this workspace.")
        return installation

    async def list_installations(
        self, actor: User, workspace_id: UUID, before: UUID | None, limit: int
    ) -> list[WorkspaceAppInstallation]:
        await self._require_workspace_manager(actor, workspace_id)
        query = select(WorkspaceAppInstallation).where(WorkspaceAppInstallation.workspace_id == workspace_id)
        if before is not None:
            query = query.where(WorkspaceAppInstallation.id < before)
        return list(await self.db.scalars(query.order_by(WorkspaceAppInstallation.id.desc()).limit(limit)))
