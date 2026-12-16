from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_current_access_user, read_bounded_body, require_private_app_registry, security_scheme
from src.core.database import get_db
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.schemas.declarative_host import Whiteboard
from src.schemas.extension_manifest import Slug
from src.schemas.extension_storage import (
    StorageCollectionResponse,
    StorageCredentialCreate,
    StorageCredentialResponse,
    StorageRecordPage,
    StorageRecordResponse,
)
from src.services.declarative_host import DeclarativeHost
from src.services.extension_storage_schema import MAX_RECORD_BYTES, canonical_json, json_object
from src.services.extension_storage_service import ExtensionStorageService


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _service(db: Annotated[AsyncSession, Depends(get_db)]) -> ExtensionStorageService:
    return ExtensionStorageService(db)


router = APIRouter(
    prefix="/extension-storage", tags=["Extension Storage"],
    dependencies=[Depends(require_private_app_registry), Depends(_no_store)],
)
credential_router = APIRouter(
    prefix="/app-registry", tags=["Extension Storage"],
    dependencies=[Depends(require_private_app_registry), Depends(_no_store)],
)

Actor = Annotated[User, Depends(get_current_access_user)]
Storage = Annotated[ExtensionStorageService, Depends(_service)]
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(security_scheme)]
Limit = Annotated[int, Query(ge=1, le=100)]

CREDENTIAL_PATH = "/workspaces/{workspace_id}/installations/{installation_id}/storage-credentials"
RECORD_PATH = "/collections/{name}/records"
HOSTED_RECORDS = "/workspaces/{workspace_id}/modules/{installation_id}/{module_id}/records"
DB = Annotated[AsyncSession, Depends(get_db)]
RECORD_BODY = {
    "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object"}}}},
}


@credential_router.post(CREDENTIAL_PATH, response_model=ResponseEnvelope[StorageCredentialResponse], status_code=201)
async def issue_storage_credential(
    workspace_id: UUID, installation_id: UUID, payload: StorageCredentialCreate, actor: Actor, storage: Storage
):
    credential, token = await storage.issue(actor, workspace_id, installation_id, payload.scopes)
    return ResponseEnvelope(data=StorageCredentialResponse(
        id=credential.id, token=token, expires_at=credential.expires_at, scopes=payload.scopes
    ))


@credential_router.delete(f"{CREDENTIAL_PATH}/{{credential_id}}", status_code=204)
async def revoke_storage_credential(
    workspace_id: UUID, installation_id: UUID, credential_id: UUID, actor: Actor, storage: Storage
):
    await storage.revoke(actor, workspace_id, installation_id, credential_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/collections", response_model=ResponseEnvelope[list[StorageCollectionResponse]])
async def list_storage_collections(credential: Bearer, storage: Storage):
    context = await storage.authorize(credential.credentials if credential else "", "storage:read")
    return ResponseEnvelope(data=[
        StorageCollectionResponse(name=decl.name, schema_version=decl.schemaVersion)
        for decl in sorted(context.collections.values(), key=lambda item: item.name)
    ])


@router.get(RECORD_PATH, response_model=ResponseEnvelope[StorageRecordPage])
async def list_storage_records(name: Slug, credential: Bearer, storage: Storage, after: UUID | None = None, limit: Limit = 25):
    context = await storage.authorize(credential.credentials if credential else "", "storage:read")
    records, cursor = await storage.page(context, name, after, limit)
    return ResponseEnvelope(data=StorageRecordPage(
        items=[StorageRecordResponse.model_validate(record) for record in records], next_cursor=cursor,
    ))


@router.get(f"{RECORD_PATH}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def get_storage_record(name: Slug, record_id: UUID, credential: Bearer, storage: Storage):
    context = await storage.authorize(credential.credentials if credential else "", "storage:read")
    record = await storage.get(context, name, record_id)
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@router.post(RECORD_PATH, response_model=ResponseEnvelope[StorageRecordResponse], status_code=201, openapi_extra=RECORD_BODY)
async def create_storage_record(name: Slug, request: Request, credential: Bearer, storage: Storage):
    raw = await read_bounded_body(request, "application/json", MAX_RECORD_BYTES)
    context = await storage.authorize(credential.credentials if credential else "", "storage:write")
    record = await storage.save(context, name, raw)
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@router.put(f"{RECORD_PATH}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse], openapi_extra=RECORD_BODY)
async def replace_storage_record(name: Slug, record_id: UUID, request: Request, credential: Bearer, storage: Storage):
    raw = await read_bounded_body(request, "application/json", MAX_RECORD_BYTES)
    context = await storage.authorize(credential.credentials if credential else "", "storage:write")
    record = await storage.save(context, name, raw, record_id)
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@router.delete(f"{RECORD_PATH}/{{record_id}}", status_code=204)
async def delete_storage_record(name: Slug, record_id: UUID, credential: Bearer, storage: Storage):
    context = await storage.authorize(credential.credentials if credential else "", "storage:write")
    await storage.remove(context, name, record_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get(HOSTED_RECORDS, response_model=ResponseEnvelope[StorageRecordPage])
async def list_whiteboards(
    workspace_id: UUID, installation_id: UUID, module_id: Slug, actor: Actor, db: DB,
    project_id: UUID | None = None, after: UUID | None = None, limit: Limit = 25,
):
    board = await DeclarativeHost(db).resolve(actor, workspace_id, installation_id, module_id, project_id)
    if board.view.type != "whiteboard":
        raise HTTPException(status_code=404, detail="This module does not support whiteboard records.")
    records, cursor = await ExtensionStorageService(db).page(board.storage, board.collection, after, limit)
    return ResponseEnvelope(data=StorageRecordPage(
        items=[StorageRecordResponse.model_validate(record) for record in records], next_cursor=cursor,
    ))


@router.get(f"{HOSTED_RECORDS}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def get_whiteboard(
    workspace_id: UUID, installation_id: UUID, module_id: Slug, record_id: UUID,
    actor: Actor, db: DB, project_id: UUID | None = None,
):
    board = await DeclarativeHost(db).resolve(actor, workspace_id, installation_id, module_id, project_id)
    if board.view.type != "whiteboard":
        raise HTTPException(status_code=404, detail="This module does not support whiteboard records.")
    record = await ExtensionStorageService(db).get(board.storage, board.collection, record_id)
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


async def _save_whiteboard(
    workspace_id: UUID, installation_id: UUID, module_id: str, request: Request,
    actor: User, db: AsyncSession, project_id: UUID | None, record_id: UUID | None = None,
) -> ResponseEnvelope[StorageRecordResponse]:
    board = await DeclarativeHost(db).resolve(actor, workspace_id, installation_id, module_id, project_id, write=True)
    if board.view.type != "whiteboard":
        raise HTTPException(status_code=404, detail="This module does not support whiteboard records.")
    raw = await read_bounded_body(request, "application/json", MAX_RECORD_BYTES)
    try:
        # Parse through the strict shared record parser before normalizing the renderer's fields.
        payload = Whiteboard.model_validate(json_object(raw), strict=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid whiteboard document.") from exc
    record = await ExtensionStorageService(db).save(
        board.storage, board.collection, canonical_json(payload.model_dump(mode="json", exclude_none=True)), record_id,
    )
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@router.post(HOSTED_RECORDS, response_model=ResponseEnvelope[StorageRecordResponse], status_code=201, openapi_extra=RECORD_BODY)
async def create_whiteboard(
    workspace_id: UUID, installation_id: UUID, module_id: Slug, request: Request,
    actor: Actor, db: DB, project_id: UUID | None = None,
):
    return await _save_whiteboard(workspace_id, installation_id, module_id, request, actor, db, project_id)


@router.put(f"{HOSTED_RECORDS}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse], openapi_extra=RECORD_BODY)
async def replace_whiteboard(
    workspace_id: UUID, installation_id: UUID, module_id: Slug, record_id: UUID, request: Request,
    actor: Actor, db: DB, project_id: UUID | None = None,
):
    return await _save_whiteboard(workspace_id, installation_id, module_id, request, actor, db, project_id, record_id)


@router.post("/commands")
async def storage_command(request: Request, credential: Bearer, storage: Storage):
    from src.services.storage_commands import Batch, execute, parse_command
    cmd = parse_command(await read_bounded_body(request, "application/json", 262144))
    token = credential.credentials if credential else ""
    context = await storage.authorize(token, "storage:write" if isinstance(cmd, Batch) else "storage:read")
    return ResponseEnvelope(data=await execute(storage, context, cmd, context.principal))
