from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_current_access_user, require_private_app_registry
from src.core.database import get_db
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.schemas.declarative_host import BoardNote, HostedModulePage
from src.schemas.extension_manifest import Slug
from src.schemas.extension_knowledge import (
    KnowledgeDiscoveryRequest, KnowledgeProviderPage, KnowledgeSearchPage, KnowledgeSearchRequest, KnowledgeSearchTarget,
)
from src.schemas.extension_storage import StorageRecordPage, StorageRecordResponse
from src.schemas.extension_tools import (
    DEFAULT_TOOL_PAGE_SIZE, InstalledToolPage, ToolDiscoveryRequest, ToolInvocationAuditPage, ToolInvocationRequest,
    ToolInvocationResponse, ToolInvocationTarget,
)
from src.services.declarative_host import DeclarativeHost, ResolvedBoard
from src.services.extension_storage_schema import canonical_json
from src.services.extension_knowledge import discover_knowledge, search_knowledge
from src.services.extension_storage_service import ExtensionStorageService
from src.services.extension_tools import InvocationRejected, discover_installed_tools, invoke_installed_tool, list_tool_invocations


def private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/extension-host", tags=["Declarative App Host"],
    dependencies=[Depends(require_private_app_registry), Depends(private_response)],
)
Actor = Annotated[User, Depends(get_current_access_user)]
DB = Annotated[AsyncSession, Depends(get_db)]
Limit = Annotated[int, Query(ge=1, le=100)]
MODULES = "/workspaces/{workspace_id}/modules"
MODULE = f"{MODULES}/{{installation_id}}/{{module_id}}"
NOTES = f"{MODULE}/notes"


def require_module_type(board: ResolvedBoard, kind: str) -> None:
    if board.view.type != kind:
        raise HTTPException(status_code=404, detail="This module does not support this record type.")


def _note_bytes(payload: BoardNote, board: ResolvedBoard) -> bytes:
    require_module_type(board, "note-board")
    if payload.lane not in {lane.id for lane in board.view.lanes}:
        raise HTTPException(status_code=422, detail="This lane does not exist on the board.")
    return canonical_json(payload.model_dump(mode="json"))


@router.get(MODULES, response_model=ResponseEnvelope[HostedModulePage])
async def discover_modules(
    workspace_id: UUID, actor: Actor, db: DB, project_id: UUID | None = None,
    before: UUID | None = None, limit: Annotated[int, Query(ge=1, le=20)] = 20,
):
    modules, cursor = await DeclarativeHost(db).discover(actor, workspace_id, project_id, before, limit)
    return ResponseEnvelope(data=HostedModulePage(items=modules, next_cursor=cursor))


@router.get("/workspaces/{workspace_id}/tools", response_model=ResponseEnvelope[InstalledToolPage])
async def discover_tools(
    workspace_id: UUID, actor: Actor, db: DB, before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=DEFAULT_TOOL_PAGE_SIZE)] = DEFAULT_TOOL_PAGE_SIZE,
):
    request = ToolDiscoveryRequest(workspace_id=workspace_id, before=before, limit=limit)
    return ResponseEnvelope(data=await discover_installed_tools(db, actor, request))


@router.post(
    "/workspaces/{workspace_id}/tools/{installation_id}/{tool_id}/invoke",
    response_model=ResponseEnvelope[ToolInvocationResponse],
)
async def invoke_tool(
    workspace_id: UUID, installation_id: UUID, tool_id: Slug, payload: ToolInvocationTarget, actor: Actor, db: DB,
):
    request = ToolInvocationRequest(
        workspace_id=workspace_id, installation_id=installation_id, tool_id=tool_id, **payload.model_dump(),
    )
    result = await invoke_installed_tool(db, actor, request)
    if isinstance(result, InvocationRejected):
        headers = {"Cache-Control": "no-store"}
        if result.retry_after is not None:
            headers["Retry-After"] = str(result.retry_after)
        return JSONResponse({"detail": result.message}, status_code=result.status_code, headers=headers)
    return ResponseEnvelope(data=result)


@router.get("/workspaces/{workspace_id}/tool-invocations", response_model=ResponseEnvelope[ToolInvocationAuditPage])
async def invocation_audit(
    workspace_id: UUID, actor: Actor, db: DB, before: UUID | None = None, limit: Limit = 25,
):
    return ResponseEnvelope(data=await list_tool_invocations(db, actor, workspace_id, before, limit))


@router.get("/workspaces/{workspace_id}/knowledge-providers", response_model=ResponseEnvelope[KnowledgeProviderPage])
async def knowledge_providers(
    workspace_id: UUID, actor: Actor, db: DB, before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 20,
):
    request = KnowledgeDiscoveryRequest(workspace_id=workspace_id, before=before, limit=limit)
    return ResponseEnvelope(data=await discover_knowledge(db, actor, request))


@router.post(
    "/workspaces/{workspace_id}/knowledge-providers/{installation_id}/{provider_id}/search",
    response_model=ResponseEnvelope[KnowledgeSearchPage],
)
async def search_provider(
    workspace_id: UUID, installation_id: UUID, provider_id: Slug, payload: KnowledgeSearchTarget, actor: Actor, db: DB,
):
    request = KnowledgeSearchRequest(
        workspace_id=workspace_id, installation_id=installation_id, provider_id=provider_id, **payload.model_dump(),
    )
    return ResponseEnvelope(data=await search_knowledge(db, actor, request))


@router.get(NOTES, response_model=ResponseEnvelope[StorageRecordPage])
async def list_board_notes(
    workspace_id: UUID, installation_id: UUID, module_id: Slug, actor: Actor, db: DB,
    project_id: UUID | None = None, after: UUID | None = None, limit: Limit = 25,
):
    board = await DeclarativeHost(db).resolve(actor, workspace_id, installation_id, module_id, project_id)
    require_module_type(board, "note-board")
    records, cursor = await ExtensionStorageService(db).page(board.storage, board.collection, after, limit)
    return ResponseEnvelope(data=StorageRecordPage(
        items=[StorageRecordResponse.model_validate(record) for record in records], next_cursor=cursor,
    ))


@router.get(f"{NOTES}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def read_board_note(
    workspace_id: UUID, installation_id: UUID, module_id: Slug, record_id: UUID, actor: Actor, db: DB,
    project_id: UUID | None = None,
):
    board = await DeclarativeHost(db).resolve(actor, workspace_id, installation_id, module_id, project_id)
    require_module_type(board, "note-board")
    record = await ExtensionStorageService(db).get(board.storage, board.collection, record_id)
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@router.post(NOTES, response_model=ResponseEnvelope[StorageRecordResponse], status_code=201)
async def create_board_note(
    workspace_id: UUID, installation_id: UUID, module_id: Slug, payload: BoardNote, actor: Actor, db: DB,
    project_id: UUID | None = None,
):
    board = await DeclarativeHost(db).resolve(actor, workspace_id, installation_id, module_id, project_id, write=True)
    record = await ExtensionStorageService(db).save(board.storage, board.collection, _note_bytes(payload, board))
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@router.put(f"{NOTES}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def replace_board_note(
    workspace_id: UUID, installation_id: UUID, module_id: Slug, record_id: UUID, payload: BoardNote,
    actor: Actor, db: DB, project_id: UUID | None = None,
):
    board = await DeclarativeHost(db).resolve(actor, workspace_id, installation_id, module_id, project_id, write=True)
    record = await ExtensionStorageService(db).save(board.storage, board.collection, _note_bytes(payload, board), record_id)
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@router.delete(f"{NOTES}/{{record_id}}", status_code=204)
async def remove_board_note(
    workspace_id: UUID, installation_id: UUID, module_id: Slug, record_id: UUID,
    actor: Actor, db: DB, project_id: UUID | None = None,
):
    board = await DeclarativeHost(db).resolve(actor, workspace_id, installation_id, module_id, project_id, write=True)
    require_module_type(board, "note-board")
    await ExtensionStorageService(db).remove(board.storage, board.collection, record_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
