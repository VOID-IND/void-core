import uuid
from typing import Annotated, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_authorization_service, get_current_user
from src.core.database import get_db
from src.core.security import decode_token
from src.models.user import User
from src.schemas.chat import (
    ChatAttachmentUploadRequest,
    CreateDmRequest,
    CreateGroupRequest,
    MuteThreadRequest,
    MuteUserRequest,
    PresenceSettingsUpdate,
    SendMessageRequest,
)
from src.schemas.common import ResponseEnvelope
from src.services.authorization_service import AuthorizationService
from src.services.chat_service import ChatService, dispatch_chat_pushes_background

router = APIRouter(prefix="/chat", tags=["Chat"])


async def _resolve_user_from_header_or_query(
    db: AsyncSession,
    authorization: Optional[str] = None,
    token: Optional[str] = None,
) -> User:
    raw = None
    if authorization and authorization.lower().startswith("bearer "):
        raw = authorization.split(" ", 1)[1].strip()
    elif token:
        raw = token.strip()
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    try:
        payload = decode_token(raw)
        if payload.get("type") != "access":
            raise ValueError("Access token required")
        user = await db.get(User, uuid.UUID(payload["sub"]))
        if not user or not user.is_active:
            raise ValueError("Inactive user")
        return user
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.")


@router.post("/presence/heartbeat", response_model=ResponseEnvelope[dict])
async def presence_heartbeat(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ChatService(db)
    data = await svc.heartbeat(current_user)
    return ResponseEnvelope(data=data)


@router.get("/presence/settings", response_model=ResponseEnvelope[dict])
async def get_presence_settings(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ChatService(db)
    data = await svc.get_presence_settings(current_user)
    return ResponseEnvelope(data=data)


@router.patch("/presence/settings", response_model=ResponseEnvelope[dict])
async def update_presence_settings(
    payload: PresenceSettingsUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ChatService(db)
    data = await svc.update_presence_settings(
        current_user,
        show_online_status=payload.show_online_status,
        show_last_seen=payload.show_last_seen,
        show_read_receipts=payload.show_read_receipts,
    )
    return ResponseEnvelope(data=data)


@router.get("/members", response_model=ResponseEnvelope[list])
async def list_chat_members(
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
):
    svc = ChatService(db)
    data = await svc.list_workspace_members(current_user, workspace_id, auth_service)
    return ResponseEnvelope(data=data)


@router.get("/context-options", response_model=ResponseEnvelope[dict])
async def get_chat_context_options(
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
):
    svc = ChatService(db)
    data = await svc.get_context_options(current_user, workspace_id, auth_service)
    return ResponseEnvelope(data=data)


@router.get("/threads", response_model=ResponseEnvelope[list])
async def list_threads(
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
):
    svc = ChatService(db)
    data = await svc.list_threads(current_user, workspace_id, auth_service)
    return ResponseEnvelope(data=data)


@router.post("/threads/dm", response_model=ResponseEnvelope[dict])
async def create_or_get_dm(
    payload: CreateDmRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
):
    svc = ChatService(db)
    th = await svc.create_or_get_dm(
        current_user, payload.workspace_id, payload.peer_user_id, auth_service
    )
    return ResponseEnvelope(data={"id": str(th.id), "thread_type": th.thread_type})


@router.post("/threads/group", response_model=ResponseEnvelope[dict])
async def create_group_chat(
    payload: CreateGroupRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
):
    svc = ChatService(db)
    th = await svc.create_group(
        current_user, payload.workspace_id, payload.title, payload.member_ids, auth_service
    )
    return ResponseEnvelope(data={"id": str(th.id), "thread_type": th.thread_type, "title": th.title})


@router.get("/threads/{thread_id}/messages", response_model=ResponseEnvelope[list])
async def list_messages(
    thread_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ChatService(db)
    data = await svc.list_messages(current_user, thread_id)
    return ResponseEnvelope(data=data)


@router.post("/threads/{thread_id}/messages", response_model=ResponseEnvelope[dict])
async def send_message(
    thread_id: uuid.UUID,
    payload: SendMessageRequest,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ChatService(db)
    data = await svc.send_message(current_user, thread_id, payload)
    push_jobs = data.pop("_push_jobs", [])
    if push_jobs:
        background_tasks.add_task(dispatch_chat_pushes_background, push_jobs)
    return ResponseEnvelope(data=data)


@router.patch("/threads/{thread_id}/mute", response_model=ResponseEnvelope[dict])
async def mute_thread(
    thread_id: uuid.UUID,
    payload: MuteThreadRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ChatService(db)
    data = await svc.mute_thread(current_user, thread_id, payload.is_muted)
    return ResponseEnvelope(data=data)


@router.post("/threads/{thread_id}/clear", response_model=ResponseEnvelope[dict])
async def clear_thread(
    thread_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ChatService(db)
    data = await svc.clear_thread_messages(current_user, thread_id)
    return ResponseEnvelope(data=data)


@router.delete("/threads/{thread_id}", response_model=ResponseEnvelope[dict])
async def delete_thread(
    thread_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ChatService(db)
    data = await svc.delete_thread(current_user, thread_id)
    return ResponseEnvelope(data=data)


@router.post("/mutes/user", response_model=ResponseEnvelope[dict])
async def mute_user(
    payload: MuteUserRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
):
    svc = ChatService(db)
    data = await svc.mute_user(
        current_user, payload.workspace_id, payload.target_user_id, payload.is_muted, auth_service
    )
    return ResponseEnvelope(data=data)


@router.post("/attachments", response_model=ResponseEnvelope[dict])
async def upload_chat_attachment(
    payload: ChatAttachmentUploadRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
):
    svc = ChatService(db)
    data = await svc.upload_attachment(current_user, payload, auth_service)
    return ResponseEnvelope(data=data)


@router.get("/attachments/{attachment_id}")
async def download_chat_attachment(
    attachment_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    authorization: Annotated[Optional[str], Header()] = None,
    token: Optional[str] = Query(default=None),
):
    user = await _resolve_user_from_header_or_query(db, authorization=authorization, token=token)
    svc = ChatService(db)
    raw_bytes, mime_type, filename = await svc.get_attachment(user, attachment_id, auth_service)
    return Response(
        content=raw_bytes,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )
