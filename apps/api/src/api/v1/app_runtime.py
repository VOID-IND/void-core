"""Human-session boundary for code apps (`runtime.type: "sandbox"`) built with @void-platform/sdk.

The browser frame never receives a VOID credential. Core's dashboard calls these routes on the app's behalf and
every call rechecks CapBAC, the active installation, consented scopes, the pinned unrevoked artifact, the
installation revision and that the collection is declared. See void-sdk/docs/HOST_SPEC.md.
"""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_current_access_user, read_bounded_body, require_private_app_registry
from src.core.config import settings
from src.core.database import get_db
from src.models.app_registry import RegistryAppArtifact
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.schemas.extension_manifest import Slug
from src.schemas.extension_storage import StorageRecordPage, StorageRecordResponse
from src.services.declarative_host import DeclarativeHost, ResolvedBoard
from src.services.extension_storage_schema import MAX_RECORD_BYTES
from src.services.extension_storage_service import ExtensionStorageService


def require_app_runtime(response: Response) -> None:
    if not settings.app_runtime_available:
        raise HTTPException(status_code=404, detail="Not Found")
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/extension-host", tags=["App Runtime"],
    dependencies=[Depends(require_private_app_registry), Depends(require_app_runtime)],
)

Actor = Annotated[User, Depends(get_current_access_user)]
DB = Annotated[AsyncSession, Depends(get_db)]
Revision = Annotated[int, Query(ge=1, le=2_147_483_647)]
Limit = Annotated[int, Query(ge=1, le=50)]
MODULE = "/workspaces/{workspace_id}/modules/{installation_id}/{module_id}/app"
RECORDS = f"{MODULE}/collections/{{collection}}/records"


class AppAccess:
    def __init__(
        self, workspace_id: UUID, installation_id: UUID, module_id: Slug, revision: Revision, actor: Actor, db: DB,
        project_id: UUID | None = None,
    ):
        self.workspace_id = workspace_id
        self.installation_id = installation_id
        self.module_id = module_id
        self.revision = revision
        self.project_id = project_id
        self.actor = actor
        self.db = db
        self.storage = ExtensionStorageService(db)

    async def resolve(self, *, collection: str | None = None, write: bool = False) -> ResolvedBoard:
        module = await DeclarativeHost(self.db).resolve(
            self.actor, self.workspace_id, self.installation_id, self.module_id, self.project_id,
            write=write, revision=self.revision, collection=collection,
        )
        if module.view.type != "app":
            raise HTTPException(status_code=404, detail="This module is not a code app.")
        return module

    async def save(self, collection: str, request: Request, record_id: UUID | None = None):
        raw = await read_bounded_body(request, "application/json", MAX_RECORD_BYTES)
        module = await self.resolve(collection=collection, write=True)
        record = await self.storage.save(module.storage, collection, raw, record_id)
        return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


Access = Annotated[AppAccess, Depends()]


@router.get(f"{MODULE}/package")
async def app_package(access: Access, request: Request):
    """Returns the exact reviewed package. The browser checks its SHA-256 before running anything."""
    module = await access.resolve()
    digest = module.view.artifact_digest
    etag = f'"{digest}"'
    headers = {"Cache-Control": "private, no-cache", "ETag": etag, "X-Artifact-SHA256": digest or ""}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    payload = await access.db.scalar(select(RegistryAppArtifact.payload).where(
        RegistryAppArtifact.id == module.storage.artifact_id, RegistryAppArtifact.revoked_at.is_(None),
    ))
    if payload is None:
        raise HTTPException(status_code=404, detail="Active module artifact not found.")
    return Response(content=payload, media_type="application/zip", headers=headers)


@router.head(MODULE, status_code=204)
async def check_app(access: Access):
    """Cheap liveness probe: 404 or 409 tells the frame to unmount after revocation or an update."""
    await access.resolve()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get(RECORDS, response_model=ResponseEnvelope[StorageRecordPage])
async def list_app_records(collection: Slug, access: Access, after: UUID | None = None, limit: Limit = 50):
    module = await access.resolve(collection=collection)
    records, cursor = await access.storage.page(module.storage, collection, after, limit)
    return ResponseEnvelope(data=StorageRecordPage(
        items=[StorageRecordResponse.model_validate(record) for record in records], next_cursor=cursor,
    ))


@router.get(f"{RECORDS}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def get_app_record(collection: Slug, record_id: UUID, access: Access):
    module = await access.resolve(collection=collection)
    record = await access.storage.get(module.storage, collection, record_id)
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@router.post(RECORDS, response_model=ResponseEnvelope[StorageRecordResponse], status_code=201)
async def create_app_record(collection: Slug, access: Access, request: Request):
    return await access.save(collection, request)


@router.put(f"{RECORDS}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def replace_app_record(collection: Slug, record_id: UUID, access: Access, request: Request):
    return await access.save(collection, request, record_id)


@router.delete(f"{RECORDS}/{{record_id}}", status_code=204)
async def delete_app_record(collection: Slug, record_id: UUID, access: Access):
    module = await access.resolve(collection=collection, write=True)
    await access.storage.remove(module.storage, collection, record_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
