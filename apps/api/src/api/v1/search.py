import uuid
from typing import Annotated, List, Optional
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_authorization_service, get_current_user
from src.core.database import get_db
from src.models.access_grant import ResourceAccessGrant
from src.models.competition import Competition, CompetitionRound
from src.models.project import Project
from src.models.scheduling import CalendarEvent
from src.models.task import Task, TaskAssignee
from src.models.user import User
from src.models.workspace import WorkspaceMembership
from src.schemas.common import ResponseEnvelope
from src.services.authorization_service import AuthorizationService

router = APIRouter(prefix="/search", tags=["Search"])


class SearchResultItem(BaseModel):
    id: str
    category: str  # 'project' | 'competition' | 'task' | 'event' | 'member'
    title: str
    subtitle: Optional[str] = None
    url: str


@router.get("", response_model=ResponseEnvelope[List[SearchResultItem]])
async def search_workspace(
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
    q: Annotated[str, Query()] = "",
    types: Annotated[Optional[str], Query()] = None,
):
    """CapBAC-filtered workspace search across projects, competitions, tasks, events, and members."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="workspace.read",
    )

    query_text = q.strip()
    like_pattern = f"%{query_text}%"
    allowed_types = (
        {t.strip().lower() for t in types.split(",") if t.strip()}
        if types
        else {"project", "competition", "task", "event", "member"}
    )

    results: List[SearchResultItem] = []

    # 1. Projects
    if "project" in allowed_types:
        has_ws_proj_read = await authz_service.check_capability(
            user=current_user, workspace_id=workspace_id, required_capability="project.read"
        )
        proj_stmt = select(Project).where(
            Project.workspace_id == workspace_id,
            Project.is_deleted.is_(False),
        )
        if not has_ws_proj_read:
            proj_stmt = proj_stmt.join(
                ResourceAccessGrant,
                (ResourceAccessGrant.resource_id == Project.id)
                & (ResourceAccessGrant.resource_type == "project")
                & (ResourceAccessGrant.user_id == current_user.id)
                & (ResourceAccessGrant.workspace_id == workspace_id),
            )
        if query_text:
            proj_stmt = proj_stmt.where(
                or_(
                    Project.name.ilike(like_pattern),
                    Project.slug.ilike(like_pattern),
                    Project.short_description.ilike(like_pattern),
                    Project.tech_stack.ilike(like_pattern),
                )
            )
        proj_res = await db.execute(proj_stmt.order_by(Project.updated_at.desc()).limit(10))
        for p in proj_res.scalars().unique().all():
            results.append(
                SearchResultItem(
                    id=f"project:{p.id}",
                    category="project",
                    title=p.name,
                    subtitle=f"/{p.slug} · {p.status} · {p.priority}",
                    url=f"/dashboard/projects/{p.id}",
                )
            )

    # 2. Competitions
    if "competition" in allowed_types:
        has_ws_comp_read = await authz_service.check_capability(
            user=current_user, workspace_id=workspace_id, required_capability="competition.read"
        )
        comp_stmt = select(Competition).where(
            Competition.workspace_id == workspace_id,
            Competition.is_deleted.is_(False),
        )
        if not has_ws_comp_read:
            comp_stmt = comp_stmt.join(
                ResourceAccessGrant,
                (ResourceAccessGrant.resource_id == Competition.id)
                & (ResourceAccessGrant.resource_type == "competition")
                & (ResourceAccessGrant.user_id == current_user.id)
                & (ResourceAccessGrant.workspace_id == workspace_id),
            )
        if query_text:
            comp_stmt = comp_stmt.where(
                or_(
                    Competition.name.ilike(like_pattern),
                    Competition.organizer.ilike(like_pattern),
                    Competition.short_description.ilike(like_pattern),
                )
            )
        comp_res = await db.execute(comp_stmt.order_by(Competition.updated_at.desc()).limit(10))
        for c in comp_res.scalars().unique().all():
            results.append(
                SearchResultItem(
                    id=f"competition:{c.id}",
                    category="competition",
                    title=c.name,
                    subtitle=f"{c.organizer or 'Independent'} · {c.status.replace('_', ' ')}",
                    url=f"/dashboard/competitions/{c.id}",
                )
            )

    # 3. Tasks
    if "task" in allowed_types:
        has_ws_task_read = await authz_service.check_capability(
            user=current_user, workspace_id=workspace_id, required_capability="task.read"
        )
        task_stmt = select(Task).where(Task.workspace_id == workspace_id)
        if not has_ws_task_read:
            granted_projects = select(ResourceAccessGrant.resource_id).where(
                ResourceAccessGrant.workspace_id == workspace_id,
                ResourceAccessGrant.user_id == current_user.id,
                ResourceAccessGrant.resource_type == "project",
            )
            granted_comps = select(ResourceAccessGrant.resource_id).where(
                ResourceAccessGrant.workspace_id == workspace_id,
                ResourceAccessGrant.user_id == current_user.id,
                ResourceAccessGrant.resource_type == "competition",
            )
            granted_tasks = select(ResourceAccessGrant.resource_id).where(
                ResourceAccessGrant.workspace_id == workspace_id,
                ResourceAccessGrant.user_id == current_user.id,
                ResourceAccessGrant.resource_type == "task",
            )
            assigned_tasks = select(TaskAssignee.task_id).where(
                TaskAssignee.user_id == current_user.id
            )
            task_stmt = task_stmt.where(
                or_(
                    Task.created_by == current_user.id,
                    Task.id.in_(assigned_tasks),
                    Task.id.in_(granted_tasks),
                    Task.project_id.in_(granted_projects),
                    Task.competition_id.in_(granted_comps),
                )
            )
        if query_text:
            task_stmt = task_stmt.where(
                or_(
                    Task.title.ilike(like_pattern),
                    Task.description.ilike(like_pattern),
                )
            )
        task_res = await db.execute(task_stmt.order_by(Task.updated_at.desc()).limit(10))
        for t in task_res.scalars().unique().all():
            url = (
                f"/dashboard/projects/{t.project_id}"
                if t.project_id
                else f"/dashboard/competitions/{t.competition_id}"
                if t.competition_id
                else "/dashboard/tasks"
            )
            results.append(
                SearchResultItem(
                    id=f"task:{t.id}",
                    category="task",
                    title=t.title,
                    subtitle=f"{t.status.replace('_', ' ')} · {t.priority} priority",
                    url=url,
                )
            )

    # 4. Calendar Events & Authorized Competition Rounds
    if "event" in allowed_types:
        evt_stmt = select(CalendarEvent).where(CalendarEvent.workspace_id == workspace_id)
        if query_text:
            evt_stmt = evt_stmt.where(
                or_(
                    CalendarEvent.title.ilike(like_pattern),
                    CalendarEvent.description.ilike(like_pattern),
                )
            )
        evt_res = await db.execute(evt_stmt.order_by(CalendarEvent.start_at.asc()).limit(8))
        for ev in evt_res.scalars().all():
            results.append(
                SearchResultItem(
                    id=f"event:{ev.id}",
                    category="event",
                    title=ev.title,
                    subtitle=f"{ev.event_type} · {ev.start_at.strftime('%b %d, %Y %H:%M')}",
                    url="/dashboard/calendar",
                )
            )

        # Also include authorized competition rounds
        has_ws_comp_read = await authz_service.check_capability(
            user=current_user, workspace_id=workspace_id, required_capability="competition.read"
        )
        rnd_stmt = (
            select(CompetitionRound, Competition.name)
            .join(Competition, Competition.id == CompetitionRound.competition_id)
            .where(
                Competition.workspace_id == workspace_id,
                Competition.is_deleted.is_(False),
            )
        )
        if not has_ws_comp_read:
            rnd_stmt = rnd_stmt.join(
                ResourceAccessGrant,
                (ResourceAccessGrant.resource_id == Competition.id)
                & (ResourceAccessGrant.resource_type == "competition")
                & (ResourceAccessGrant.user_id == current_user.id),
            )
        if query_text:
            rnd_stmt = rnd_stmt.where(
                or_(
                    CompetitionRound.name.ilike(like_pattern),
                    Competition.name.ilike(like_pattern),
                )
            )
        rnd_res = await db.execute(rnd_stmt.limit(6))
        for rnd, comp_name in rnd_res.all():
            dt_str = rnd.deadline.strftime("%b %d, %Y") if rnd.deadline else rnd.status
            results.append(
                SearchResultItem(
                    id=f"round:{rnd.id}",
                    category="event",
                    title=f"{comp_name} · {rnd.name}",
                    subtitle=f"Round · {dt_str}",
                    url=f"/dashboard/competitions/{rnd.competition_id}",
                )
            )

    # 5. Workspace Members
    if "member" in allowed_types:
        mem_stmt = (
            select(WorkspaceMembership, User)
            .join(User, User.id == WorkspaceMembership.user_id)
            .where(WorkspaceMembership.workspace_id == workspace_id)
        )
        if query_text:
            mem_stmt = mem_stmt.where(
                or_(
                    User.display_name.ilike(like_pattern),
                    User.email.ilike(like_pattern),
                    User.designation.ilike(like_pattern),
                    User.company_name.ilike(like_pattern),
                )
            )
        mem_res = await db.execute(mem_stmt.limit(8))
        for mem, u in mem_res.all():
            sub_parts = [mem.role]
            if u.designation:
                sub_parts.append(u.designation)
            if u.email:
                sub_parts.append(u.email)
            results.append(
                SearchResultItem(
                    id=f"member:{u.id}",
                    category="member",
                    title=u.display_name,
                    subtitle=" · ".join(sub_parts),
                    url="/dashboard/members",
                )
            )

    return ResponseEnvelope(data=results[:35])
