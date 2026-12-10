import re
import uuid
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_authorization_service, get_current_user
from src.core.database import get_db
from src.models.access_grant import ResourceAccessGrant
from src.models.competition import Competition
from src.models.project import Project
from src.models.research import Research
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.schemas.project import ResourceMemberResponse
from src.schemas.research import (
    ResearchCreate,
    ResearchMemberGrantRequest,
    ResearchResponse,
    ResearchUpdate,
)
from src.services.authorization_service import AuthorizationService
from src.services.markdown_service import markdown_to_html, sanitize_html

router = APIRouter(prefix="/researches", tags=["Researches"])



def _slugify(title: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", title.lower().strip()).strip("-") or "research"
    return f"{base[:120]}-{uuid.uuid4().hex[:6]}"


async def _enrich_researches(
    db: AsyncSession, items: List[Research], my_role_override: Optional[str] = None, role_map: Optional[dict[uuid.UUID, str]] = None
) -> List[ResearchResponse]:
    proj_ids = {r.project_id for r in items if r.project_id}
    comp_ids = {r.competition_id for r in items if r.competition_id}

    proj_names: dict[uuid.UUID, str] = {}
    if proj_ids:
        res = await db.execute(select(Project.id, Project.name).where(Project.id.in_(proj_ids), Project.is_deleted.is_(False)))
        proj_names = {pid: pname for pid, pname in res.all()}

    comp_names: dict[uuid.UUID, str] = {}
    if comp_ids:
        res = await db.execute(select(Competition.id, Competition.name).where(Competition.id.in_(comp_ids), Competition.is_deleted.is_(False)))
        comp_names = {cid: cname for cid, cname in res.all()}

    out: List[ResearchResponse] = []
    for r in items:
        dto = ResearchResponse.model_validate(r)
        dto.project_name = proj_names.get(r.project_id) if r.project_id else None
        dto.competition_name = comp_names.get(r.competition_id) if r.competition_id else None
        if my_role_override:
            dto.my_role = my_role_override
        elif role_map:
            dto.my_role = role_map.get(r.id)
        out.append(dto)
    return out


@router.get("", response_model=ResponseEnvelope[List[ResearchResponse]])
async def list_researches(
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
    project_id: Annotated[Optional[uuid.UUID], Query()] = None,
    competition_id: Annotated[Optional[uuid.UUID], Query()] = None,
):
    """List researches. Owners/co-owners/admins see all; members see only granted researches."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="workspace.read",
    )

    ws_role = await authz_service.get_workspace_role(current_user.id, workspace_id)
    stmt = (
        select(Research)
        .where(Research.workspace_id == workspace_id, Research.is_deleted.is_(False))
        .order_by(Research.updated_at.desc())
    )
    if project_id:
        stmt = stmt.where(Research.project_id == project_id)
    if competition_id:
        stmt = stmt.where(Research.competition_id == competition_id)

    if ws_role in ("owner", "co_owner", "admin"):
        researches = (await db.execute(stmt)).scalars().all()
        return ResponseEnvelope(data=await _enrich_researches(db, list(researches), my_role_override=ws_role))

    grants_res = await db.execute(
        select(ResourceAccessGrant.resource_id, ResourceAccessGrant.role).where(
            ResourceAccessGrant.user_id == current_user.id,
            ResourceAccessGrant.workspace_id == workspace_id,
            ResourceAccessGrant.resource_type == "research",
        )
    )
    role_map = {rid: rrole for rid, rrole in grants_res.all()}
    if not role_map:
        return ResponseEnvelope(data=[])

    researches = (await db.execute(stmt.where(Research.id.in_(role_map.keys())))).scalars().all()
    return ResponseEnvelope(data=await _enrich_researches(db, list(researches), role_map=role_map))


@router.post("", response_model=ResponseEnvelope[ResearchResponse], status_code=status.HTTP_201_CREATED)
async def create_research(
    workspace_id: Annotated[uuid.UUID, Query(...)],
    payload: ResearchCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Create a new research document. Requires 'research.create'."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="research.create",
    )

    if payload.markdown_pages:
        pages = [
            {
                "id": f"page-{uuid.uuid4().hex[:8]}",
                "title": mp.title or f"Page {idx + 1}",
                "html": markdown_to_html(mp.markdown or ""),
                "markdown": mp.markdown or "",
            }
            for idx, mp in enumerate(payload.markdown_pages)
        ]
    elif payload.markdown is not None:
        pages = [
            {
                "id": f"page-{uuid.uuid4().hex[:8]}",
                "title": "Page 1",
                "html": markdown_to_html(payload.markdown),
                "markdown": payload.markdown,
            }
        ]
    elif payload.pages:
        pages = []
        for p in payload.pages:
            d = p.model_dump()
            if d.get("markdown") and not (d.get("html") or "").strip():
                d["html"] = markdown_to_html(d["markdown"])
            else:
                d["html"] = sanitize_html(d.get("html") or "")
            pages.append(d)
    else:
        pages = [{"id": f"page-{uuid.uuid4().hex[:8]}", "title": "Page 1", "html": "<p></p>"}]

    research = Research(
        workspace_id=workspace_id,
        project_id=payload.project_id,
        competition_id=payload.competition_id,
        title=payload.title.strip(),
        slug=_slugify(payload.title),
        summary=payload.summary,
        pages=pages,
        created_by=current_user.id,
    )
    db.add(research)
    await db.flush()

    db.add(
        ResourceAccessGrant(
            workspace_id=workspace_id,
            user_id=current_user.id,
            resource_type="research",
            resource_id=research.id,
            role="maintainer",
            is_inherited=False,
            granted_by=current_user.id,
        )
    )
    await db.flush()

    ws_role = await authz_service.get_workspace_role(current_user.id, workspace_id)
    enriched = await _enrich_researches(db, [research], my_role_override=ws_role or "maintainer")
    return ResponseEnvelope(data=enriched[0])


@router.get("/{research_id}", response_model=ResponseEnvelope[ResearchResponse])
async def get_research(
    research_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="research.read",
        resource_type="research",
        resource_id=research_id,
    )

    research = await db.get(Research, research_id)
    if not research or research.is_deleted or research.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research not found")

    ws_role = await authz_service.get_workspace_role(current_user.id, workspace_id)
    if ws_role in ("owner", "co_owner", "admin"):
        my_role = ws_role
    else:
        my_role = (
            await db.execute(
                select(ResourceAccessGrant.role).where(
                    ResourceAccessGrant.user_id == current_user.id,
                    ResourceAccessGrant.resource_type == "research",
                    ResourceAccessGrant.resource_id == research_id,
                )
            )
        ).scalar_one_or_none() or "viewer"

    enriched = await _enrich_researches(db, [research], my_role_override=my_role)
    return ResponseEnvelope(data=enriched[0])


@router.patch("/{research_id}", response_model=ResponseEnvelope[ResearchResponse])
async def update_research(
    research_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    payload: ResearchUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="research.update",
        resource_type="research",
        resource_id=research_id,
    )

    research = await db.get(Research, research_id)
    if not research or research.is_deleted or research.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research not found")

    if payload.title is not None:
        research.title = payload.title.strip()
    if payload.summary is not None:
        research.summary = payload.summary
    if payload.clear_project:
        research.project_id = None
    elif payload.project_id is not None:
        research.project_id = payload.project_id
    if payload.clear_competition:
        research.competition_id = None
    elif payload.competition_id is not None:
        research.competition_id = payload.competition_id
    if payload.markdown_pages:
        research.pages = [
            {
                "id": f"page-{uuid.uuid4().hex[:8]}",
                "title": mp.title or f"Page {idx + 1}",
                "html": markdown_to_html(mp.markdown or ""),
                "markdown": mp.markdown or "",
            }
            for idx, mp in enumerate(payload.markdown_pages)
        ]
    elif payload.markdown is not None:
        research.pages = [
            {
                "id": f"page-{uuid.uuid4().hex[:8]}",
                "title": "Page 1",
                "html": markdown_to_html(payload.markdown),
                "markdown": payload.markdown,
            }
        ]
    elif payload.pages is not None:
        sanitized_pages = []
        for p in payload.pages:
            d = p.model_dump()
            if d.get("markdown") and not (d.get("html") or "").strip():
                d["html"] = markdown_to_html(d["markdown"])
            else:
                d["html"] = sanitize_html(d.get("html") or "")
            sanitized_pages.append(d)
        research.pages = sanitized_pages

    await db.flush()
    ws_role = await authz_service.get_workspace_role(current_user.id, workspace_id)
    enriched = await _enrich_researches(db, [research], my_role_override=ws_role)
    return ResponseEnvelope(data=enriched[0])


@router.delete("/{research_id}", response_model=ResponseEnvelope[dict])
async def delete_research(
    research_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="research.delete",
        resource_type="research",
        resource_id=research_id,
    )

    research = await db.get(Research, research_id)
    if not research or research.is_deleted or research.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research not found")

    research.is_deleted = True
    await db.flush()
    return ResponseEnvelope(data={"deleted": True, "id": str(research_id)})


@router.get("/{research_id}/members", response_model=ResponseEnvelope[List[ResourceMemberResponse]])
async def list_research_members(
    research_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="research.read",
        resource_type="research",
        resource_id=research_id,
    )
    stmt = (
        select(ResourceAccessGrant, User)
        .join(User, User.id == ResourceAccessGrant.user_id)
        .where(
            ResourceAccessGrant.workspace_id == workspace_id,
            ResourceAccessGrant.resource_type == "research",
            ResourceAccessGrant.resource_id == research_id,
        )
    )
    rows = (await db.execute(stmt)).all()
    return ResponseEnvelope(
        data=[
            ResourceMemberResponse(
                grant_id=g.id,
                user_id=u.id,
                display_name=u.display_name,
                email=u.email,
                is_private_member=u.is_private_member,
                role=g.role,
                is_inherited=g.is_inherited,
            )
            for g, u in rows
        ]
    )


@router.post("/{research_id}/members", response_model=ResponseEnvelope[dict])
async def grant_research_member(
    research_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    payload: ResearchMemberGrantRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="research.manage_members",
        resource_type="research",
        resource_id=research_id,
    )
    existing = (
        await db.execute(
            select(ResourceAccessGrant).where(
                ResourceAccessGrant.workspace_id == workspace_id,
                ResourceAccessGrant.user_id == payload.user_id,
                ResourceAccessGrant.resource_type == "research",
                ResourceAccessGrant.resource_id == research_id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.role = payload.role
        existing.granted_by = current_user.id
        grant = existing
    else:
        grant = ResourceAccessGrant(
            workspace_id=workspace_id,
            user_id=payload.user_id,
            resource_type="research",
            resource_id=research_id,
            role=payload.role,
            is_inherited=False,
            granted_by=current_user.id,
        )
        db.add(grant)
    await db.flush()
    return ResponseEnvelope(data={"granted": True, "grant_id": str(grant.id), "role": grant.role})


@router.delete("/{research_id}/members/{user_id}", response_model=ResponseEnvelope[dict])
async def revoke_research_member(
    research_id: uuid.UUID,
    user_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="research.manage_members",
        resource_type="research",
        resource_id=research_id,
    )
    grant = (
        await db.execute(
            select(ResourceAccessGrant).where(
                ResourceAccessGrant.workspace_id == workspace_id,
                ResourceAccessGrant.user_id == user_id,
                ResourceAccessGrant.resource_type == "research",
                ResourceAccessGrant.resource_id == research_id,
            )
        )
    ).scalar_one_or_none()
    if grant:
        await db.delete(grant)
        await db.flush()
    return ResponseEnvelope(data={"revoked": True})
