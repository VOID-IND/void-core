import uuid
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_authorization_service, get_current_user
from src.core.database import get_db
from src.models.discover import DiscoverSource
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.schemas.discover import (
    DiscoverInterestUpdate,
    DiscoverItemResponse,
    DiscoverSourceCreate,
    DiscoverSourceResponse,
    DiscoverSourceUpdate,
    DiscoverSyncResponse,
    DiscoverTrackRequest,
)
from src.services.authorization_service import AuthorizationService
from src.services.discover_service import DiscoverService

router = APIRouter(prefix="/discover", tags=["Discover"])


@router.get("/sources", response_model=ResponseEnvelope[List[DiscoverSourceResponse]])
async def list_sources(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    workspace_id: Optional[uuid.UUID] = Query(default=None),
):
    svc = DiscoverService(db)
    sources = await svc.list_sources(current_user, workspace_id=workspace_id, auth_service=auth_service)
    return ResponseEnvelope(data=[DiscoverSourceResponse.model_validate(s) for s in sources])


@router.post(
    "/sources",
    response_model=ResponseEnvelope[DiscoverSourceResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_source(
    payload: DiscoverSourceCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    auto_sync: bool = Query(default=True),
    model: Optional[str] = Query(default=None),
    workspace_id: Optional[uuid.UUID] = Query(default=None),
):
    svc = DiscoverService(db)
    src = await svc.create_source(
        current_user,
        url=payload.url,
        name=payload.name,
        is_active=payload.is_active,
        workspace_id=workspace_id,
        auth_service=auth_service,
    )
    if auto_sync and src.is_active:
        await svc.sync_source(current_user, src, model=model)
        await db.refresh(src)
    return ResponseEnvelope(data=DiscoverSourceResponse.model_validate(src))


@router.patch("/sources/{source_id}", response_model=ResponseEnvelope[DiscoverSourceResponse])
async def update_source(
    source_id: uuid.UUID,
    payload: DiscoverSourceUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    workspace_id: Optional[uuid.UUID] = Query(default=None),
):
    svc = DiscoverService(db)
    src = await svc.update_source(
        current_user,
        source_id=source_id,
        name=payload.name,
        url=payload.url,
        is_active=payload.is_active,
        workspace_id=workspace_id,
        auth_service=auth_service,
    )
    return ResponseEnvelope(data=DiscoverSourceResponse.model_validate(src))


@router.delete("/sources/{source_id}", response_model=ResponseEnvelope[dict])
async def delete_source(
    source_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    workspace_id: Optional[uuid.UUID] = Query(default=None),
):
    svc = DiscoverService(db)
    await svc.delete_source(current_user, source_id, workspace_id=workspace_id, auth_service=auth_service)
    return ResponseEnvelope(data={"deleted": True, "source_id": str(source_id)})


@router.post("/sources/{source_id}/sync", response_model=ResponseEnvelope[DiscoverSyncResponse])
async def sync_single_source(
    source_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    model: Optional[str] = Query(default=None),
    workspace_id: Optional[uuid.UUID] = Query(default=None),
):
    svc = DiscoverService(db)
    await svc._assert_workspace_access(current_user, workspace_id, auth_service)
    stmt = select(DiscoverSource).where(DiscoverSource.id == source_id)
    if workspace_id is not None:
        stmt = stmt.where(DiscoverSource.workspace_id == workspace_id)
    else:
        stmt = stmt.where(DiscoverSource.user_id == current_user.id)
    res = await db.execute(stmt)
    src = res.scalar_one_or_none()
    if not src:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Discover source not found.")
    if src.workspace_id is not None:
        await svc._assert_workspace_access(current_user, src.workspace_id, auth_service)

    c, u, err = await svc.sync_source(current_user, src, model=model)
    return ResponseEnvelope(
        data=DiscoverSyncResponse(
            sources_synced=1,
            items_discovered=c,
            items_updated=u,
            errors=[err] if err else [],
        )
    )


@router.post("/sync", response_model=ResponseEnvelope[DiscoverSyncResponse])
async def sync_all_sources(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    model: Optional[str] = Query(default=None),
    workspace_id: Optional[uuid.UUID] = Query(default=None),
):
    svc = DiscoverService(db)
    summary = await svc.sync_all_sources(current_user, model=model, workspace_id=workspace_id, auth_service=auth_service)
    return ResponseEnvelope(data=DiscoverSyncResponse(**summary))


@router.get("/items", response_model=ResponseEnvelope[List[DiscoverItemResponse]])
async def list_discover_items(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    status_filter: Optional[str] = Query(default=None, alias="status"),
    tags: Optional[str] = Query(default=None, description="Comma-separated domain tags"),
    source_id: Optional[uuid.UUID] = Query(default=None),
    q: Optional[str] = Query(default=None),
    sort: str = Query(default="latest", pattern="^(latest|days_left_desc|days_left_asc)$"),
    workspace_id: Optional[uuid.UUID] = Query(default=None),
):
    svc = DiscoverService(db)
    tags_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
    items = await svc.list_items(
        current_user,
        status_filter=status_filter,
        tags_filter=tags_list,
        source_id=source_id,
        query=q,
        sort=sort,
        workspace_id=workspace_id,
        auth_service=auth_service,
    )
    return ResponseEnvelope(data=[DiscoverItemResponse(**it) for it in items])


@router.patch("/items/{item_id}/interest", response_model=ResponseEnvelope[DiscoverItemResponse])
async def update_item_interest(
    item_id: uuid.UUID,
    payload: DiscoverInterestUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    workspace_id: Optional[uuid.UUID] = Query(default=None),
):
    from datetime import datetime, timezone

    svc = DiscoverService(db)
    item = await svc.set_interest(
        current_user,
        item_id,
        payload.status,
        workspace_id=workspace_id,
        auth_service=auth_service,
    )
    now = datetime.now(timezone.utc)
    days_left = None
    if item.deadline_at:
        dl = item.deadline_at if item.deadline_at.tzinfo else item.deadline_at.replace(tzinfo=timezone.utc)
        days_left = int((dl - now).total_seconds() // 86400)
    return ResponseEnvelope(
        data=DiscoverItemResponse(
            id=item.id,
            source_id=item.source_id,
            source_name=item.source_name,
            source_url=item.source_url,
            title=item.title,
            event_url=item.event_url,
            organizer=item.organizer,
            summary=item.summary,
            prize_pool=item.prize_pool,
            format=item.format,
            location=item.location,
            deadline_at=item.deadline_at,
            start_at=item.start_at,
            published_at=item.published_at,
            discovered_at=item.discovered_at,
            days_left=days_left,
            tags=list(item.tags or []),
            status=item.status,
            imported_competition_id=item.imported_competition_id,
        )
    )


@router.post("/items/{item_id}/track", response_model=ResponseEnvelope[DiscoverItemResponse])
async def track_item_in_workspace(
    item_id: uuid.UUID,
    payload: DiscoverTrackRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
):
    from datetime import datetime, timezone

    svc = DiscoverService(db)
    item = await svc.track_in_workspace(current_user, item_id, payload.workspace_id, auth_service)
    now = datetime.now(timezone.utc)
    days_left = None
    if item.deadline_at:
        dl = item.deadline_at if item.deadline_at.tzinfo else item.deadline_at.replace(tzinfo=timezone.utc)
        days_left = int((dl - now).total_seconds() // 86400)
    return ResponseEnvelope(
        data=DiscoverItemResponse(
            id=item.id,
            source_id=item.source_id,
            source_name=item.source_name,
            source_url=item.source_url,
            title=item.title,
            event_url=item.event_url,
            organizer=item.organizer,
            summary=item.summary,
            prize_pool=item.prize_pool,
            format=item.format,
            location=item.location,
            deadline_at=item.deadline_at,
            start_at=item.start_at,
            published_at=item.published_at,
            discovered_at=item.discovered_at,
            days_left=days_left,
            tags=list(item.tags or []),
            status=item.status,
            imported_competition_id=item.imported_competition_id,
        )
    )
