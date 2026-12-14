import asyncio
import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Depends, Response, Query
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.api.deps import get_current_access_user, security_scheme
from src.core.config import settings
from src.services.lattice_live import subscribe, mark_changed
from src.core.database import get_db
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.models.lattice import views
from src.services.lattice_views import SaveView, private_views
from src.services.lattice import Change, mutate, project_graph, authorize, find_path

router = APIRouter(prefix="/lattice", tags=["Lattice"])
Actor = Annotated[User, Depends(get_current_access_user)]
DB = Annotated[AsyncSession, Depends(get_db)]
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(security_scheme)]


async def snapshot_actor(credentials: Credentials, db: DB) -> User:
    # Authentication, visible nodes, edges and current targets must share an MVCC
    # snapshot. A caller supplying its own connection controls its outer transaction.
    if isinstance(db.bind, AsyncEngine):
        await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    actor = await get_current_access_user(credentials, db)
    await db.execute(text("SET LOCAL statement_timeout = '5s'"))
    return actor


@router.get("/{workspace_id}")
async def graph(credentials: Credentials, workspace_id: UUID, db: DB, response: Response,
                since: str | None = Query(None, pattern="^[a-f0-9]{64}$"),
                focus: UUID | None = None, after: UUID | None = None,
                limit: int = Query(160, ge=1, le=200), search: str = Query("", max_length=120),
                kind: str | None = Query(None, max_length=32)):
    response.headers["Cache-Control"] = "no-store"
    live = settings.local_extension_platform
    deadline = asyncio.get_running_loop().time() + 14
    while True:
        signal = subscribe(workspace_id) if live else None
        actor = await snapshot_actor(credentials, db)
        page = await project_graph(db, actor, workspace_id, focus=focus, after=after,
                                   limit=limit, search=search, kind=kind)
        # Compare the authorized page only. Hidden writes never emit a client signal.
        digest = hashlib.sha256(json.dumps(page, default=str, sort_keys=True).encode()).hexdigest()
        if not signal:
            # Stateless hosts never park a request. Compare only after full authorization.
            if since == digest:
                return ResponseEnvelope(data={"unchanged": True})
            return ResponseEnvelope(data={**page, "revision": digest})
        if not since or since != digest:
            return ResponseEnvelope(data={**page, "watch": digest})
        # Release the connection while idle. Reauthenticate every time we wake.
        await db.commit()
        db.expire_all()
        try:
            await asyncio.wait_for(signal.wait(), timeout=deadline - asyncio.get_running_loop().time())
        except TimeoutError:
            return ResponseEnvelope(data={"unchanged": True})
        await asyncio.sleep(0.08)


@router.post("/{workspace_id}")
async def change_relation(workspace_id: UUID, change: Change, actor: Actor, db: DB):
    await mutate(db, actor, workspace_id, change)
    mark_changed(db, workspace_id)
    return ResponseEnvelope(data={"saved": True})


@router.get("/{workspace_id}/views")
async def list_views(workspace_id: UUID, actor: Actor, db: DB, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return ResponseEnvelope(data=await private_views(db, actor, workspace_id))


@router.put("/{workspace_id}/views")
async def save_view(workspace_id: UUID, change: SaveView, actor: Actor, db: DB, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return ResponseEnvelope(data=await private_views(db, actor, workspace_id, change))


@router.delete("/{workspace_id}/views")
async def remove_view(workspace_id: UUID, name: str, revision: int, actor: Actor, db: DB):
    await authorize(db, actor, workspace_id, write=True)
    removed = await db.scalar(views.delete().where(
        views.c.workspace_id == workspace_id, views.c.user_id == actor.id, views.c.name == name,
        views.c.revision == revision).returning(views.c.name))
    if not removed:
        raise HTTPException(409, "View changed or unavailable.")
    return ResponseEnvelope(data={"removed": True})


@router.get("/{workspace_id}/path")
async def path(workspace_id: UUID, start: UUID, end: UUID, credentials: Credentials, db: DB, response: Response,
               direction: Literal["incoming", "outgoing", "either"] = "either",
               depth: int = Query(5, ge=1, le=8)):
    response.headers["Cache-Control"] = "no-store"
    actor = await snapshot_actor(credentials, db)
    return ResponseEnvelope(data=await find_path(db, actor, workspace_id, start, end, direction, depth))
