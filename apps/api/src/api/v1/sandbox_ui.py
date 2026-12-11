"""The human-session boundary for the local sandbox worker preview."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_current_access_user, read_bounded_body, require_private_app_registry
from src.core.config import settings
from src.core.database import get_db
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.schemas.declarative_host import SandboxModule, SandboxSource
from src.schemas.extension_manifest import Slug
from src.schemas.extension_storage import StorageRecordPage, StorageRecordResponse
from src.services.declarative_host import DeclarativeHost, ResolvedBoard
from src.services.extension_storage_schema import MAX_RECORD_BYTES
from src.services.extension_storage_service import ExtensionStorageService


def require_local_sandbox(response: Response) -> None:
    if not settings.sandbox_ui_available:
        raise HTTPException(status_code=404, detail="Not Found")
    response.headers["Cache-Control"] = "no-store"


dependencies = [Depends(require_private_app_registry), Depends(require_local_sandbox)]
router = APIRouter(prefix="/extension-host", tags=["Sandbox UI"], dependencies=dependencies)
storage_router = APIRouter(prefix="/extension-storage", tags=["Sandbox UI Storage"], dependencies=dependencies)
Actor = Annotated[User, Depends(get_current_access_user)]
DB = Annotated[AsyncSession, Depends(get_db)]
Revision = Annotated[int, Query(ge=1, le=2_147_483_647)]
Limit = Annotated[int, Query(ge=1, le=10)]
MODULE = "/workspaces/{workspace_id}/modules/{installation_id}/{module_id}/sandbox"
RECORDS = f"{MODULE}/records"


class SandboxAccess:
    def __init__(
        self, workspace_id: UUID, installation_id: UUID, module_id: Slug, revision: Revision, actor: Actor, db: DB,
    ):
        self.workspace_id = workspace_id
        self.installation_id = installation_id
        self.module_id = module_id
        self.revision = revision
        self.actor = actor
        self.db = db
        self.storage = ExtensionStorageService(db)

    async def resolve(self, *, write: bool = False) -> tuple[ResolvedBoard, SandboxModule]:
        module = await DeclarativeHost(self.db).resolve(
            self.actor, self.workspace_id, self.installation_id, self.module_id, None,
            write=write, revision=self.revision,
        )
        if not isinstance(module.descriptor, SandboxModule):
            raise HTTPException(status_code=404, detail="Sandbox module not found.")
        return module, module.descriptor

    async def save(self, request: Request, record_id: UUID | None = None) -> ResponseEnvelope[StorageRecordResponse]:
        raw = await read_bounded_body(request, "application/json", MAX_RECORD_BYTES)
        module, _ = await self.resolve(write=True)
        record = await self.storage.save(module.storage, module.collection, raw, record_id)
        return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


Access = Annotated[SandboxAccess, Depends()]


@router.get(MODULE, response_model=ResponseEnvelope[SandboxSource])
async def load_sandbox(access: Access):
    module, descriptor = await access.resolve()
    return ResponseEnvelope(data=SandboxSource(script=descriptor.script, can_write=module.view.can_write))


@router.head(MODULE, status_code=204)
async def check_sandbox(access: Access):
    await access.resolve()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@storage_router.get(RECORDS, response_model=ResponseEnvelope[StorageRecordPage])
async def list_sandbox_records(access: Access, after: UUID | None = None, limit: Limit = 10):
    module, _ = await access.resolve()
    records, cursor = await access.storage.page(module.storage, module.collection, after, limit)
    return ResponseEnvelope(data=StorageRecordPage(
        items=[StorageRecordResponse.model_validate(record) for record in records], next_cursor=cursor,
    ))


@storage_router.get(f"{RECORDS}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def get_sandbox_record(record_id: UUID, access: Access):
    module, _ = await access.resolve()
    record = await access.storage.get(module.storage, module.collection, record_id)
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@storage_router.post(RECORDS, response_model=ResponseEnvelope[StorageRecordResponse], status_code=201)
async def create_sandbox_record(access: Access, request: Request):
    return await access.save(request)


@storage_router.put(f"{RECORDS}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def replace_sandbox_record(record_id: UUID, access: Access, request: Request):
    return await access.save(request, record_id)


@storage_router.delete(f"{RECORDS}/{{record_id}}", status_code=204)
async def delete_sandbox_record(record_id: UUID, access: Access):
    module, _ = await access.resolve(write=True)
    await access.storage.remove(module.storage, module.collection, record_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
