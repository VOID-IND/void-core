import base64
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from fastapi import HTTPException, status
from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import async_session_maker
from src.models.chat import (
    ChatAttachment,
    ChatMessage,
    ChatParticipant,
    ChatPresence,
    ChatThread,
    ChatUserMute,
)
from src.models.competition import Competition
from src.models.project import Project
from src.models.research import Research
from src.models.scheduling import Notification
from src.models.user import User
from src.models.workspace import Workspace, WorkspaceMembership
from src.schemas.chat import ChatAttachmentUploadRequest, SendMessageRequest
from src.services.authorization_service import AuthorizationService
from src.services.push_service import PushService

logger = logging.getLogger(__name__)

ONLINE_THRESHOLD_SECONDS = 45
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB


def _serialize_presence(
    pres: Optional[ChatPresence],
    now: datetime,
) -> Tuple[Optional[bool], Optional[datetime], bool]:
    if not pres:
        return False, None, False

    show_online = pres.show_online_status
    show_last = pres.show_last_seen
    last_seen = pres.last_seen_at if pres.last_seen_at.tzinfo else pres.last_seen_at.replace(tzinfo=timezone.utc)
    is_online_raw = (now - last_seen) <= timedelta(seconds=ONLINE_THRESHOLD_SECONDS)

    is_online = is_online_raw if show_online else None
    visible_last_seen = last_seen if show_last else None
    hidden = (not show_online) and (not show_last)
    return is_online, visible_last_seen, hidden


class ChatService:
    """Workspace-scoped Chat, Presence, Audio/File Attachments, Context Sharing & Mute Engine."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def _require_ws_member(
        self,
        user: User,
        workspace_id: uuid.UUID,
        auth_service: Optional[AuthorizationService] = None,
    ) -> str:
        auth = auth_service or AuthorizationService(self.db)
        role = await auth.get_workspace_role(user.id, workspace_id)
        if not role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to this workspace.",
            )
        return role

    async def heartbeat(self, user: User) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        pres = await self.db.get(ChatPresence, user.id)
        if not pres:
            pres = ChatPresence(
                user_id=user.id,
                last_seen_at=now,
                show_online_status=True,
                show_last_seen=True,
            )
            self.db.add(pres)
        else:
            pres.last_seen_at = now
        await self.db.flush()
        return {
            "user_id": str(user.id),
            "last_seen_at": now.isoformat(),
            "show_online_status": pres.show_online_status,
            "show_last_seen": pres.show_last_seen,
        }

    async def get_presence_settings(self, user: User) -> Dict[str, Any]:
        pres = await self.db.get(ChatPresence, user.id)
        if not pres:
            return {
                "show_online_status": True,
                "show_last_seen": True,
                "show_read_receipts": True,
                "last_seen_at": None,
            }
        return {
            "show_online_status": pres.show_online_status,
            "show_last_seen": pres.show_last_seen,
            "show_read_receipts": pres.show_read_receipts,
            "last_seen_at": pres.last_seen_at.isoformat(),
        }

    async def update_presence_settings(
        self,
        user: User,
        show_online_status: Optional[bool] = None,
        show_last_seen: Optional[bool] = None,
        show_read_receipts: Optional[bool] = None,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        pres = await self.db.get(ChatPresence, user.id)
        if not pres:
            pres = ChatPresence(
                user_id=user.id,
                last_seen_at=now,
                show_online_status=True if show_online_status is None else show_online_status,
                show_last_seen=True if show_last_seen is None else show_last_seen,
                show_read_receipts=True if show_read_receipts is None else show_read_receipts,
            )
            self.db.add(pres)
        else:
            if show_online_status is not None:
                pres.show_online_status = show_online_status
            if show_last_seen is not None:
                pres.show_last_seen = show_last_seen
            if show_read_receipts is not None:
                pres.show_read_receipts = show_read_receipts
        await self.db.flush()
        return {
            "show_online_status": pres.show_online_status,
            "show_last_seen": pres.show_last_seen,
            "show_read_receipts": pres.show_read_receipts,
            "last_seen_at": pres.last_seen_at.isoformat(),
        }

    async def list_workspace_members(
        self,
        user: User,
        workspace_id: uuid.UUID,
        auth_service: Optional[AuthorizationService] = None,
    ) -> List[Dict[str, Any]]:
        await self._require_ws_member(user, workspace_id, auth_service)
        now = datetime.now(timezone.utc)

        res = await self.db.execute(
            select(User, WorkspaceMembership.role)
            .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
            .where(WorkspaceMembership.workspace_id == workspace_id)
        )
        rows = res.all()
        user_ids = [u.id for u, _ in rows]

        pres_map: Dict[uuid.UUID, ChatPresence] = {}
        if user_ids:
            pres_res = await self.db.execute(
                select(ChatPresence).where(ChatPresence.user_id.in_(user_ids))
            )
            for p in pres_res.scalars().all():
                pres_map[p.user_id] = p

        mute_res = await self.db.execute(
            select(ChatUserMute.muted_user_id).where(
                ChatUserMute.workspace_id == workspace_id,
                ChatUserMute.user_id == user.id,
            )
        )
        muted_ids: Set[uuid.UUID] = set(mute_res.scalars().all())

        members: List[Dict[str, Any]] = []
        for u, role in rows:
            is_online, visible_last_seen, hidden = _serialize_presence(pres_map.get(u.id), now)
            members.append(
                {
                    "user_id": str(u.id),
                    "display_name": u.display_name or u.email or "Member",
                    "email": u.email,
                    "role": role,
                    "is_online": is_online,
                    "last_seen_at": visible_last_seen.isoformat() if visible_last_seen else None,
                    "presence_hidden": hidden,
                    "is_muted_by_me": u.id in muted_ids,
                }
            )
        members.sort(key=lambda m: (m["user_id"] != str(user.id), (m["display_name"] or "").lower()))
        return members

    async def create_or_get_dm(
        self,
        user: User,
        workspace_id: uuid.UUID,
        peer_user_id: uuid.UUID,
        auth_service: Optional[AuthorizationService] = None,
    ) -> ChatThread:
        await self._require_ws_member(user, workspace_id, auth_service)
        auth = auth_service or AuthorizationService(self.db)
        peer_role = await auth.get_workspace_role(peer_user_id, workspace_id)
        if not peer_role:
            raise HTTPException(status_code=404, detail="Target user is not a member of this workspace.")
        if peer_user_id == user.id:
            raise HTTPException(status_code=400, detail="Cannot create a DM with yourself.")

        # Find existing DM thread containing both users
        my_threads_res = await self.db.execute(
            select(ChatThread)
            .join(ChatParticipant, ChatParticipant.thread_id == ChatThread.id)
            .where(
                ChatThread.workspace_id == workspace_id,
                ChatThread.thread_type == "dm",
                ChatParticipant.user_id == user.id,
            )
        )
        for th in my_threads_res.scalars().all():
            parts_res = await self.db.execute(
                select(ChatParticipant.user_id).where(ChatParticipant.thread_id == th.id)
            )
            pids = set(parts_res.scalars().all())
            if pids == {user.id, peer_user_id}:
                return th

        thread = ChatThread(
            workspace_id=workspace_id,
            thread_type="dm",
            title=None,
            created_by=user.id,
            last_message_at=datetime.now(timezone.utc),
        )
        self.db.add(thread)
        await self.db.flush()

        self.db.add(ChatParticipant(thread_id=thread.id, user_id=user.id, role="member"))
        self.db.add(ChatParticipant(thread_id=thread.id, user_id=peer_user_id, role="member"))
        await self.db.flush()
        await self.db.refresh(thread)
        return thread

    async def create_group(
        self,
        user: User,
        workspace_id: uuid.UUID,
        title: str,
        member_ids: List[uuid.UUID],
        auth_service: Optional[AuthorizationService] = None,
    ) -> ChatThread:
        await self._require_ws_member(user, workspace_id, auth_service)
        auth = auth_service or AuthorizationService(self.db)

        unique_ids = list(dict.fromkeys([user.id] + [m for m in member_ids if m != user.id]))
        for mid in unique_ids:
            if mid != user.id:
                r = await auth.get_workspace_role(mid, workspace_id)
                if not r:
                    raise HTTPException(
                        status_code=400,
                        detail=f"User {mid} is not a member of this workspace.",
                    )

        thread = ChatThread(
            workspace_id=workspace_id,
            thread_type="group",
            title=title.strip()[:160],
            created_by=user.id,
            last_message_at=datetime.now(timezone.utc),
        )
        self.db.add(thread)
        await self.db.flush()

        for mid in unique_ids:
            self.db.add(
                ChatParticipant(
                    thread_id=thread.id,
                    user_id=mid,
                    role="admin" if mid == user.id else "member",
                )
            )
        await self.db.flush()
        await self.db.refresh(thread)
        return thread

    async def list_threads(
        self,
        user: User,
        workspace_id: uuid.UUID,
        auth_service: Optional[AuthorizationService] = None,
    ) -> List[Dict[str, Any]]:
        await self._require_ws_member(user, workspace_id, auth_service)
        now = datetime.now(timezone.utc)

        res = await self.db.execute(
            select(ChatThread, ChatParticipant)
            .join(ChatParticipant, ChatParticipant.thread_id == ChatThread.id)
            .where(
                ChatThread.workspace_id == workspace_id,
                ChatParticipant.user_id == user.id,
            )
            .order_by(ChatThread.last_message_at.desc().nullslast(), ChatThread.created_at.desc())
        )
        rows = res.all()
        if not rows:
            return []

        thread_ids = [th.id for th, _ in rows]

        # Mark all threads as delivered for this user in 1 query
        await self.db.execute(
            update(ChatParticipant)
            .where(ChatParticipant.thread_id.in_(thread_ids), ChatParticipant.user_id == user.id)
            .values(last_delivered_at=now)
        )

        # All participants for these threads
        all_parts_res = await self.db.execute(
            select(ChatParticipant, User)
            .join(User, User.id == ChatParticipant.user_id)
            .where(ChatParticipant.thread_id.in_(thread_ids))
        )
        parts_by_thread: Dict[uuid.UUID, List[Tuple[ChatParticipant, User]]] = {}
        all_user_ids: Set[uuid.UUID] = set()
        for cp, u in all_parts_res.all():
            parts_by_thread.setdefault(cp.thread_id, []).append((cp, u))
            all_user_ids.add(u.id)

        pres_map: Dict[uuid.UUID, ChatPresence] = {}
        if all_user_ids:
            pres_res = await self.db.execute(
                select(ChatPresence).where(ChatPresence.user_id.in_(list(all_user_ids)))
            )
            for p in pres_res.scalars().all():
                pres_map[p.user_id] = p

        mute_res = await self.db.execute(
            select(ChatUserMute.muted_user_id).where(
                ChatUserMute.workspace_id == workspace_id,
                ChatUserMute.user_id == user.id,
            )
        )
        muted_user_ids = set(mute_res.scalars().all())

        # Batch load recent messages across all threads (zero N+1 queries)
        batch_msgs_res = await self.db.execute(
            select(ChatMessage)
            .where(ChatMessage.thread_id.in_(thread_ids), ChatMessage.is_deleted.is_(False))
            .order_by(ChatMessage.created_at.desc())
            .limit(400)
        )
        last_msg_by_thread: Dict[uuid.UUID, ChatMessage] = {}
        msgs_by_thread: Dict[uuid.UUID, List[ChatMessage]] = {}
        for m in batch_msgs_res.scalars().all():
            if m.thread_id not in last_msg_by_thread:
                last_msg_by_thread[m.thread_id] = m
            msgs_by_thread.setdefault(m.thread_id, []).append(m)

        out: List[Dict[str, Any]] = []
        for th, my_part in rows:
            participants = parts_by_thread.get(th.id, [])
            peer_info = None
            if th.thread_type == "dm":
                for _cp, u in participants:
                    if u.id != user.id:
                        is_online, last_seen, hidden = _serialize_presence(pres_map.get(u.id), now)
                        peer_info = {
                            "user_id": str(u.id),
                            "display_name": u.display_name or u.email or "Member",
                            "email": u.email,
                            "is_online": is_online,
                            "last_seen_at": last_seen.isoformat() if last_seen else None,
                            "presence_hidden": hidden,
                            "is_muted_by_me": u.id in muted_user_ids,
                        }
                        break

            last_msg = last_msg_by_thread.get(th.id)
            my_last_read = (
                my_part.last_read_at
                if (my_part.last_read_at and my_part.last_read_at.tzinfo)
                else (my_part.last_read_at.replace(tzinfo=timezone.utc) if my_part.last_read_at else None)
            )
            unread_count = 0
            for m in msgs_by_thread.get(th.id, []):
                if m.sender_id == user.id:
                    continue
                mc = m.created_at if m.created_at.tzinfo else m.created_at.replace(tzinfo=timezone.utc)
                if my_last_read is None or mc > my_last_read:
                    unread_count += 1

            display_title = (
                th.title
                if th.thread_type == "group"
                else (peer_info["display_name"] if peer_info else "Direct Message")
            )

            last_preview = None
            if last_msg:
                if last_msg.content:
                    last_preview = last_msg.content[:90]
                elif last_msg.message_type == "audio":
                    last_preview = "Voice note"
                elif last_msg.attachments:
                    last_preview = f"Attachment: {last_msg.attachments[0].get('name', 'File')}"
                elif last_msg.context_refs:
                    last_preview = f"Shared {last_msg.context_refs[0].get('resource_type', 'context')}"

            out.append(
                {
                    "id": str(th.id),
                    "workspace_id": str(th.workspace_id),
                    "thread_type": th.thread_type,
                    "title": display_title,
                    "is_muted": my_part.is_muted,
                    "unread_count": unread_count,
                    "last_message_preview": last_preview,
                    "last_message_at": th.last_message_at.isoformat() if th.last_message_at else None,
                    "peer": peer_info,
                    "participant_count": len(participants),
                    "participants": [
                        {
                            "user_id": str(u.id),
                            "display_name": u.display_name or u.email or "Member",
                            "role": cp.role,
                        }
                        for cp, u in participants
                    ],
                }
            )
        return out

    async def _require_thread_participant(
        self, user: User, thread_id: uuid.UUID
    ) -> Tuple[ChatThread, ChatParticipant]:
        th = await self.db.get(ChatThread, thread_id)
        if not th:
            raise HTTPException(status_code=404, detail="Chat thread not found.")
        await self._require_ws_member(user, th.workspace_id)
        part_res = await self.db.execute(
            select(ChatParticipant).where(
                ChatParticipant.thread_id == thread_id,
                ChatParticipant.user_id == user.id,
            )
        )
        part = part_res.scalar_one_or_none()
        if not part:
            raise HTTPException(status_code=403, detail="You are not a participant in this chat.")
        return th, part

    async def list_messages(self, user: User, thread_id: uuid.UUID) -> List[Dict[str, Any]]:
        now = datetime.now(timezone.utc)
        _th, my_part = await self._require_thread_participant(user, thread_id)
        my_part.last_read_at = now
        my_part.last_delivered_at = now
        await self.db.flush()

        # Load other participants and presence for sent/delivered/read ticks
        parts_res = await self.db.execute(
            select(ChatParticipant).where(ChatParticipant.thread_id == thread_id)
        )
        all_parts = list(parts_res.scalars().all())
        other_parts = [p for p in all_parts if p.user_id != user.id]
        part_uids = [p.user_id for p in all_parts]
        pres_map: Dict[uuid.UUID, ChatPresence] = {}
        if part_uids:
            pres_res = await self.db.execute(
                select(ChatPresence).where(ChatPresence.user_id.in_(part_uids))
            )
            for pr in pres_res.scalars().all():
                pres_map[pr.user_id] = pr

        my_pres = pres_map.get(user.id)
        my_show_receipts = my_pres.show_read_receipts if my_pres else True

        res = await self.db.execute(
            select(ChatMessage, User)
            .join(User, User.id == ChatMessage.sender_id)
            .where(ChatMessage.thread_id == thread_id, ChatMessage.is_deleted.is_(False))
            .order_by(ChatMessage.created_at.asc())
            .limit(200)
        )
        rows = res.all()

        def _compute_status(msg_created: datetime) -> str:
            mc = msg_created if msg_created.tzinfo else msg_created.replace(tzinfo=timezone.utc)
            is_read = False
            is_delivered = False
            for op in other_parts:
                op_pres = pres_map.get(op.user_id)
                op_show_receipts = op_pres.show_read_receipts if op_pres else True
                if my_show_receipts and op_show_receipts and op.last_read_at:
                    lr = op.last_read_at if op.last_read_at.tzinfo else op.last_read_at.replace(tzinfo=timezone.utc)
                    if lr >= mc:
                        is_read = True
                        break
                deliv_ts = op.last_delivered_at or (op_pres.last_seen_at if op_pres else None)
                if deliv_ts:
                    dt = deliv_ts if deliv_ts.tzinfo else deliv_ts.replace(tzinfo=timezone.utc)
                    if dt >= mc:
                        is_delivered = True
            if is_read:
                return "read"
            if is_delivered:
                return "delivered"
            return "sent"

        return [
            {
                "id": str(m.id),
                "thread_id": str(m.thread_id),
                "sender_id": str(m.sender_id),
                "sender_name": u.display_name or u.email or "Member",
                "content": m.content,
                "message_type": m.message_type,
                "attachments": m.attachments or [],
                "context_refs": m.context_refs or [],
                "mentions": m.mentions or [],
                "delivery_status": _compute_status(m.created_at) if m.sender_id == user.id else None,
                "created_at": (
                    m.created_at if m.created_at.tzinfo else m.created_at.replace(tzinfo=timezone.utc)
                ).isoformat(),
            }
            for m, u in rows
        ]

    async def send_message(
        self,
        user: User,
        thread_id: uuid.UUID,
        payload: SendMessageRequest,
    ) -> Dict[str, Any]:
        th, my_part = await self._require_thread_participant(user, thread_id)
        now = datetime.now(timezone.utc)

        if (
            not payload.content.strip()
            and not payload.attachments
            and not payload.context_refs
        ):
            raise HTTPException(status_code=400, detail="Message cannot be empty.")

        attachments = [attachment.model_dump() for attachment in payload.attachments]
        uploaded = [attachment for attachment in attachments if attachment["kind"] != "link"]
        if uploaded:
            try:
                upload_ids = [uuid.UUID(attachment["id"] or "") for attachment in uploaded]
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Invalid chat attachment reference.") from exc
            records = await self.db.execute(
                select(
                    ChatAttachment.id,
                    ChatAttachment.filename,
                    ChatAttachment.mime_type,
                    ChatAttachment.size_bytes,
                    ChatAttachment.kind,
                ).where(
                    ChatAttachment.id.in_(upload_ids),
                    ChatAttachment.workspace_id == th.workspace_id,
                    ChatAttachment.uploader_id == user.id,
                )
            )
            by_id = {record.id: record for record in records}
            for attachment, upload_id in zip(uploaded, upload_ids, strict=True):
                record = by_id.get(upload_id)
                if record is None:
                    raise HTTPException(status_code=403, detail="Access denied to this chat attachment.")
                attachment.update(
                    id=str(record.id),
                    name=record.filename,
                    mime_type=record.mime_type,
                    size_bytes=record.size_bytes,
                    kind=record.kind,
                    url=f"/api/v1/chat/attachments/{record.id}",
                )

        mention_strs = [str(uid) for uid in dict.fromkeys(payload.mentions)]
        msg = ChatMessage(
            thread_id=th.id,
            sender_id=user.id,
            content=payload.content.strip(),
            message_type=payload.message_type,
            attachments=attachments,
            context_refs=[c.model_dump() for c in payload.context_refs],
            mentions=mention_strs,
        )
        self.db.add(msg)
        th.last_message_at = now
        my_part.last_read_at = now
        my_part.last_delivered_at = now
        await self.db.flush()

        # Dispatch notifications to non-muted recipients (collect push payloads for async background task)
        push_jobs: List[Dict[str, Any]] = []
        parts_res = await self.db.execute(
            select(ChatParticipant)
            .join(User, User.id == ChatParticipant.user_id)
            .join(Workspace, Workspace.id == th.workspace_id)
            .outerjoin(
                WorkspaceMembership,
                and_(
                    WorkspaceMembership.user_id == User.id,
                    WorkspaceMembership.workspace_id == th.workspace_id,
                ),
            )
            .where(
                ChatParticipant.thread_id == th.id,
                User.id != user.id,
                User.is_active.is_(True),
                or_(WorkspaceMembership.id.is_not(None), Workspace.owner_id == User.id),
                or_(User.is_private_member.is_(False), User.scoped_workspace_id == th.workspace_id),
            )
        )
        recipients = list(parts_res.scalars().all())
        if recipients:
            mutes_res = await self.db.execute(
                select(ChatUserMute.user_id).where(
                    ChatUserMute.workspace_id == th.workspace_id,
                    ChatUserMute.muted_user_id == user.id,
                )
            )
            users_who_muted_sender = set(mutes_res.scalars().all())

            sender_name = user.display_name or user.email or "Someone"
            preview = msg.content[:120] if msg.content else (
                "Sent a voice note" if msg.message_type == "audio" else "Shared an attachment"
            )
            mention_set = set(mention_strs)
            for rec in recipients:
                if rec.is_muted or rec.user_id in users_who_muted_sender:
                    continue
                is_mentioned = str(rec.user_id) in mention_set
                if th.thread_type == "group":
                    push_title = (
                        f"{sender_name} tagged you in {th.title or 'Group Chat'}"
                        if is_mentioned
                        else f"{sender_name} in {th.title or 'Group Chat'}"
                    )
                else:
                    push_title = f"{sender_name}" if not is_mentioned else f"{sender_name} mentioned you"

                self.db.add(
                    Notification(
                        workspace_id=th.workspace_id,
                        user_id=rec.user_id,
                        title=push_title[:195],
                        body=preview,
                        resource_type="chat",
                        resource_id=th.id,
                    )
                )
                push_jobs.append(
                    {
                        "user_id": rec.user_id,
                        "title": push_title[:120],
                        "body": preview,
                        "url": f"/dashboard/chat?thread={th.id}",
                        "tag": f"chat-{th.id}-{msg.id}",
                    }
                )
            await self.db.flush()

        return {
            "id": str(msg.id),
            "thread_id": str(msg.thread_id),
            "sender_id": str(msg.sender_id),
            "sender_name": user.display_name or user.email or "Member",
            "content": msg.content,
            "message_type": msg.message_type,
            "attachments": msg.attachments or [],
            "context_refs": msg.context_refs or [],
            "mentions": msg.mentions or [],
            "delivery_status": "sent",
            "created_at": now.isoformat(),
            "_push_jobs": push_jobs,
        }

    async def mute_thread(self, user: User, thread_id: uuid.UUID, is_muted: bool) -> Dict[str, Any]:
        _th, part = await self._require_thread_participant(user, thread_id)
        part.is_muted = is_muted
        await self.db.flush()
        return {"thread_id": str(thread_id), "is_muted": is_muted}

    async def _delete_thread_attachments(self, thread_id: uuid.UUID) -> None:
        msgs_res = await self.db.execute(
            select(ChatMessage.attachments).where(ChatMessage.thread_id == thread_id)
        )
        att_ids: List[uuid.UUID] = []
        for att_list in msgs_res.scalars().all():
            if not isinstance(att_list, list):
                continue
            for att in att_list:
                raw_id = att.get("id") if isinstance(att, dict) else None
                if raw_id:
                    try:
                        att_ids.append(uuid.UUID(str(raw_id)))
                    except ValueError:
                        pass
        if att_ids:
            await self.db.execute(delete(ChatAttachment).where(ChatAttachment.id.in_(att_ids)))

    async def clear_thread_messages(self, user: User, thread_id: uuid.UUID) -> Dict[str, Any]:
        th, _part = await self._require_thread_participant(user, thread_id)
        await self._delete_thread_attachments(thread_id)
        await self.db.execute(delete(ChatMessage).where(ChatMessage.thread_id == thread_id))
        th.last_message_at = None
        await self.db.flush()
        return {"cleared": True, "thread_id": str(thread_id)}

    async def delete_thread(self, user: User, thread_id: uuid.UUID) -> Dict[str, Any]:
        th, part = await self._require_thread_participant(user, thread_id)
        if th.thread_type == "dm" or part.role == "admin" or th.created_by == user.id:
            await self._delete_thread_attachments(thread_id)
            await self.db.delete(th)
        else:
            await self.db.delete(part)
        await self.db.flush()
        return {"deleted": True, "thread_id": str(thread_id)}

    async def mute_user(
        self,
        user: User,
        workspace_id: uuid.UUID,
        target_user_id: uuid.UUID,
        is_muted: bool,
        auth_service: Optional[AuthorizationService] = None,
    ) -> Dict[str, Any]:
        await self._require_ws_member(user, workspace_id, auth_service)
        if target_user_id == user.id:
            raise HTTPException(status_code=400, detail="Cannot mute yourself.")

        existing_res = await self.db.execute(
            select(ChatUserMute).where(
                ChatUserMute.workspace_id == workspace_id,
                ChatUserMute.user_id == user.id,
                ChatUserMute.muted_user_id == target_user_id,
            )
        )
        existing = existing_res.scalar_one_or_none()
        if is_muted and not existing:
            self.db.add(
                ChatUserMute(
                    workspace_id=workspace_id,
                    user_id=user.id,
                    muted_user_id=target_user_id,
                )
            )
        elif not is_muted and existing:
            await self.db.delete(existing)
        await self.db.flush()
        return {"target_user_id": str(target_user_id), "is_muted": is_muted}

    async def upload_attachment(
        self,
        user: User,
        payload: ChatAttachmentUploadRequest,
        auth_service: Optional[AuthorizationService] = None,
    ) -> Dict[str, Any]:
        await self._require_ws_member(user, payload.workspace_id, auth_service)

        b64_data = payload.data_base64.strip()
        if "," in b64_data and b64_data.startswith("data:"):
            b64_data = b64_data.split(",", 1)[1]

        try:
            raw = base64.b64decode(b64_data, validate=True)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid base64 attachment payload.")

        if len(raw) > MAX_ATTACHMENT_BYTES:
            raise HTTPException(status_code=400, detail="Attachment exceeds 5 MB limit.")

        att = ChatAttachment(
            workspace_id=payload.workspace_id,
            uploader_id=user.id,
            filename=payload.filename[:250],
            mime_type=payload.mime_type[:115],
            size_bytes=len(raw),
            kind=payload.kind,
            data_base64=b64_data,
        )
        self.db.add(att)
        await self.db.flush()
        await self.db.refresh(att)

        return {
            "id": str(att.id),
            "name": att.filename,
            "mime_type": att.mime_type,
            "size_bytes": att.size_bytes,
            "kind": att.kind,
            "url": f"/api/v1/chat/attachments/{att.id}",
        }

    async def get_attachment(
        self,
        user: User,
        attachment_id: uuid.UUID,
        auth_service: Optional[AuthorizationService] = None,
    ) -> Tuple[bytes, str, str]:
        owner = (
            await self.db.execute(
                select(ChatAttachment.workspace_id, ChatAttachment.uploader_id).where(
                    ChatAttachment.id == attachment_id
                )
            )
        ).one_or_none()
        if owner is None:
            raise HTTPException(status_code=404, detail="Attachment not found.")
        workspace_id, uploader_id = owner
        await self._require_ws_member(user, workspace_id, auth_service)
        if uploader_id != user.id:
            linked_to_chat = (
                select(ChatMessage.id)
                .join(ChatThread, ChatThread.id == ChatMessage.thread_id)
                .join(ChatParticipant, ChatParticipant.thread_id == ChatThread.id)
                .where(
                    ChatThread.workspace_id == workspace_id,
                    ChatParticipant.user_id == user.id,
                    ChatMessage.is_deleted.is_(False),
                    ChatMessage.attachments.contains([{"id": str(attachment_id)}]),
                )
                .exists()
            )
            if not await self.db.scalar(select(linked_to_chat)):
                raise HTTPException(status_code=404, detail="Attachment not found.")
        data = (
            await self.db.execute(
                select(ChatAttachment.data_base64, ChatAttachment.mime_type, ChatAttachment.filename).where(
                    ChatAttachment.id == attachment_id,
                    ChatAttachment.workspace_id == workspace_id,
                )
            )
        ).one_or_none()
        if data is None:
            raise HTTPException(status_code=404, detail="Attachment not found.")
        return base64.b64decode(data.data_base64), data.mime_type, data.filename

    async def get_context_options(
        self,
        user: User,
        workspace_id: uuid.UUID,
        auth_service: Optional[AuthorizationService] = None,
    ) -> Dict[str, Any]:
        auth = auth_service or AuthorizationService(self.db)
        role = await self._require_ws_member(user, workspace_id, auth)
        options = {}
        for key, resource_type, model, title in (
            ("projects", "project", Project, Project.name),
            ("competitions", "competition", Competition, Competition.name),
            ("researches", "research", Research, Research.title),
        ):
            rows = await self.db.execute(
                select(model.id, title)
                .where(
                    model.workspace_id == workspace_id,
                    model.is_deleted.is_(False),
                    auth.resource_read_filter(user.id, workspace_id, role, resource_type, model.id),
                )
                .order_by(model.updated_at.desc())
                .limit(40)
            )
            options[key] = [{"id": str(resource_id), "title": name} for resource_id, name in rows]
        return options


async def dispatch_chat_pushes_background(push_jobs: List[Dict[str, Any]]) -> None:
    """Send Web Push notifications concurrently in background so send_message returns immediately."""
    if not push_jobs:
        return
    import asyncio

    async def _send_one(job: Dict[str, Any]) -> None:
        async with async_session_maker() as session:
            await PushService(session).send_push_to_user(
                user_id=job["user_id"],
                title=job["title"],
                body=job["body"],
                url=job["url"],
                tag=job["tag"],
            )
            await session.commit()

    await asyncio.gather(*(_send_one(j) for j in push_jobs), return_exceptions=True)
