"""Resolve declarative modules from verified artifacts, then apply human CapBAC."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.core.config import settings
from src.models.app_registry import RegistryAppArtifact, RegistryAppVersion, WorkspaceAppInstallation
from src.models.project import Project
from src.models.user import User
from src.schemas.declarative_host import AppRuntimeModule, BoardModule, HostedModule, ModuleDescriptor, SandboxModule
from src.schemas.extension_manifest import Contribution, ExtensionManifest
from src.services.app_artifact import read_board_modules
from src.services.app_registry_service import AppRegistryService
from src.services.authorization_service import AuthorizationService
from src.services.extension_storage_service import StorageContext


@dataclass(frozen=True)
class HostSurface:
    kind: Literal["workspace.page", "project.tab"]
    context_key: str
    can_write: bool


@dataclass(frozen=True)
class ResolvedBoard:
    view: HostedModule
    storage: StorageContext
    collection: str
    descriptor: ModuleDescriptor | AppRuntimeModule
    manifest: ExtensionManifest | None = None


class DeclarativeHost:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.auth = AuthorizationService(db)

    async def surface(self, actor: User, workspace_id: UUID, project_id: UUID | None) -> HostSurface:
        if project_id is None:
            await AppRegistryService(self.db).require_workspace_manager(actor, workspace_id)
            return HostSurface("workspace.page", "workspace", True)

        await self.auth.assert_capability(actor, workspace_id, "project.read", "project", project_id)
        project = await self.db.scalar(select(Project.id).where(
            Project.id == project_id, Project.workspace_id == workspace_id, Project.is_deleted.is_(False),
        ))
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        can_write = await self.auth.check_capability(actor, workspace_id, "project.update", "project", project_id)
        return HostSurface("project.tab", f"project:{project_id}", can_write)

    @staticmethod
    def _artifact_binding():
        return and_(
            RegistryAppArtifact.version_id == WorkspaceAppInstallation.version_id,
            RegistryAppArtifact.digest == WorkspaceAppInstallation.artifact_digest,
        )

    @staticmethod
    def _view(
        installation: WorkspaceAppInstallation, surface: HostSurface, module: Contribution,
        board: ModuleDescriptor | AppRuntimeModule, manifest: ExtensionManifest,
    ) -> HostedModule:
        app = isinstance(board, AppRuntimeModule)
        return HostedModule(
            installation_id=installation.id, version_id=installation.version_id, module_id=module.id,
            installation_revision=installation.revision,
            title=module.title, type=board.type, lanes=board.lanes if isinstance(board, BoardModule) else [],
            lattice_enabled="lattice:read" in installation.approved_scopes and any(
                item.moduleId == module.id for item in manifest.elements
            ),
            can_write=surface.can_write and "storage:write" in installation.approved_scopes,
            app_id=manifest.id if app else None, app_version=manifest.version if app else None,
            artifact_digest=installation.artifact_digest if app else None,
        )

    async def discover(
        self, actor: User, workspace_id: UUID, project_id: UUID | None, before: UUID | None, limit: int,
    ) -> tuple[list[HostedModule], UUID | None]:
        surface = await self.surface(actor, workspace_id, project_id)
        # Code apps may have no storage, so storage:read is checked per runtime below.
        required = ["projects:read"] if project_id is not None else []
        query = (
            select(WorkspaceAppInstallation, RegistryAppVersion.manifest, RegistryAppArtifact.id)
            .join(RegistryAppVersion, RegistryAppVersion.id == WorkspaceAppInstallation.version_id)
            .join(RegistryAppArtifact, self._artifact_binding())
            .where(
                WorkspaceAppInstallation.workspace_id == workspace_id,
                WorkspaceAppInstallation.status == "active",
                WorkspaceAppInstallation.approved_scopes.contains(required),
                RegistryAppArtifact.revoked_at.is_(None),
            )
        )
        if before is not None:
            query = query.where(WorkspaceAppInstallation.id < before)
        rows = (await self.db.execute(query.order_by(WorkspaceAppInstallation.id.desc()).limit(limit + 1))).all()
        cursor = rows[limit - 1][0].id if len(rows) > limit else None
        found = []
        for installation, data, artifact_id in rows[:limit]:
            manifest = ExtensionManifest.model_validate(data)
            candidates = [module for module in manifest.modules if module.type == surface.kind]
            if not candidates:
                continue
            if manifest.is_sandbox:
                if settings.app_runtime_available:
                    found.extend(self._view(installation, surface, module, AppRuntimeModule(), manifest)
                                 for module in candidates)
                continue
            if "storage:read" not in installation.approved_scopes:
                continue
            package = await self.db.scalar(select(RegistryAppArtifact.payload).where(
                RegistryAppArtifact.id == artifact_id, RegistryAppArtifact.revoked_at.is_(None)
            ))
            if package is None:
                continue
            try:
                boards = await run_in_threadpool(read_board_modules, package, {module.entry for module in candidates})
            except ValueError:
                # A failing package does not hide other installed contributions.
                continue
            for module in candidates:
                board = boards.get(module.entry)
                if board is not None and (not isinstance(board, SandboxModule) or settings.sandbox_ui_available):
                    found.append(self._view(installation, surface, module, board, manifest))
        return found, cursor

    async def resolve(
        self, actor: User, workspace_id: UUID, installation_id: UUID, module_id: str, project_id: UUID | None,
        *, write: bool = False, revision: int | None = None, collection: str | None = None,
    ) -> ResolvedBoard:
        """Resolve one hosted module. Code apps can use any declared collection, so they pass `collection`."""
        surface = await self.surface(actor, workspace_id, project_id)
        if write and not surface.can_write:
            raise HTTPException(status_code=403, detail="Project edit capability is required.")
        installation = await self.db.scalar(
            select(WorkspaceAppInstallation)
            .where(
                WorkspaceAppInstallation.workspace_id == workspace_id,
                WorkspaceAppInstallation.id == installation_id,
                WorkspaceAppInstallation.status == "active",
            )
            .with_for_update(read=not write)
        )
        if installation is None:
            raise HTTPException(status_code=404, detail="Active installation not found.")

        if revision is not None and installation.revision != revision:
            raise HTTPException(status_code=409, detail="The app installation changed.")

        required = {"storage:read"}
        if project_id is not None:
            required.add("projects:read")
        if write:
            required.add("storage:write")
        if not required <= set(installation.approved_scopes):
            raise HTTPException(status_code=403, detail="Required module scopes are not granted.")

        row = (await self.db.execute(
            select(RegistryAppVersion.manifest, RegistryAppArtifact.id, RegistryAppArtifact.payload)
            .join(RegistryAppArtifact, RegistryAppArtifact.version_id == RegistryAppVersion.id)
            .where(
                RegistryAppVersion.id == installation.version_id,
                RegistryAppArtifact.digest == installation.artifact_digest,
                RegistryAppArtifact.revoked_at.is_(None),
            )
            .with_for_update(read=True, of=RegistryAppArtifact)
        )).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Active module artifact not found.")
        data, artifact_id, package = row
        manifest = ExtensionManifest.model_validate(data)
        module = next((item for item in manifest.modules if item.id == module_id and item.type == surface.kind), None)
        if module is None:
            raise HTTPException(status_code=404, detail="Module not found on this surface.")
        required = set()
        if project_id is not None:
            required.add("projects:read")
        if not manifest.is_sandbox or collection is not None:
            required.add("storage:read")
        if write:
            required.add("storage:write")
        if not required <= set(installation.approved_scopes):
            raise HTTPException(status_code=403, detail="Required module scopes are not granted.")
        collections = {item.name: item for item in manifest.storage.collections}
        if manifest.is_sandbox:
            if not settings.app_runtime_available:
                raise HTTPException(status_code=404, detail="Code apps are not enabled.")
            if collection is not None and collection not in collections:
                raise HTTPException(status_code=404, detail="Collection is not declared by this app.")
            # Same partitions as hosted boards, so Lattice, Intelligence and quotas treat code apps identically.
            return ResolvedBoard(
                view=self._view(installation, surface, module, AppRuntimeModule(), manifest),
                storage=StorageContext(
                    workspace_id, installation.id, artifact_id,
                    {collection: collections[collection]} if collection is not None else {},
                    context_key=surface.context_key,
                ),
                collection=collection or "", descriptor=AppRuntimeModule(), manifest=manifest,
            )

        try:
            boards = await run_in_threadpool(read_board_modules, package, {module.entry})
        except ValueError as exc:
            raise HTTPException(status_code=409, detail="Module descriptor is unavailable.") from exc
        board = boards.get(module.entry)
        if board is None or board.collection not in collections:
            raise HTTPException(status_code=404, detail="Hosted board not found.")
        if isinstance(board, SandboxModule):
            if not settings.sandbox_ui_available or project_id is not None:
                raise HTTPException(status_code=404, detail="Sandbox module unavailable.")
            context_key = f"ui:{module.id}"
        else:
            context_key = surface.context_key
        return ResolvedBoard(
            view=self._view(installation, surface, module, board, manifest),
            storage=StorageContext(
                workspace_id, installation.id, artifact_id, {board.collection: collections[board.collection]},
                context_key=context_key,
            ),
            collection=board.collection, descriptor=board, manifest=manifest,
        )
