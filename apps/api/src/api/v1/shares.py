import secrets
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import flag_modified

from src.api.deps import (
    get_authorization_service,
    get_current_user,
    get_optional_current_user,
)
from src.core.config import settings
from src.core.database import get_db
from src.models.competition import Competition
from src.models.project import Project
from src.models.research import Research
from src.models.task import Task
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.services.authorization_service import AuthorizationService

router = APIRouter(prefix="/share", tags=["Sharing"])


class ShareConfigRequest(BaseModel):
    enabled: bool = True
    visibility: Literal["anyone", "emails"] = "anyone"
    allowed_emails: List[str] = Field(default_factory=list)
    regenerate_token: bool = False


class ShareConfigResponse(BaseModel):
    enabled: bool
    visibility: Literal["anyone", "emails"]
    allowed_emails: List[str]
    token: Optional[str] = None
    share_url: Optional[str] = None


def _normalize_emails(emails: List[str]) -> List[str]:
    seen: set[str] = set()
    cleaned: List[str] = []
    for raw in emails:
        e = raw.strip().lower()
        if e and "@" in e and e not in seen:
            seen.add(e)
            cleaned.append(e)
    return cleaned


def _extract_share_config(cfv: Dict[str, Any] | None) -> ShareConfigResponse:
    raw = (cfv or {}).get("share_config")
    if not isinstance(raw, dict):
        return ShareConfigResponse(
            enabled=False,
            visibility="anyone",
            allowed_emails=[],
            token=None,
            share_url=None,
        )
    token = raw.get("token")
    visibility = raw.get("visibility") if raw.get("visibility") in ("anyone", "emails") else "anyone"
    allowed_emails = raw.get("allowed_emails") if isinstance(raw.get("allowed_emails"), list) else []
    enabled = bool(raw.get("enabled", False))
    share_url = f"{settings.FRONTEND_ORIGIN}/share/{token}" if token else None
    return ShareConfigResponse(
        enabled=enabled,
        visibility=visibility,
        allowed_emails=[str(e) for e in allowed_emails],
        token=token,
        share_url=share_url,
    )


@router.get("/public/{token}", response_model=ResponseEnvelope[Dict[str, Any]])
async def view_shared_brief(
    token: str,
    current_user: Annotated[Optional[User], Depends(get_optional_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Resolve a shared link token for a Project or Hackathon brief."""
    proj_stmt = select(Project).where(
        Project.is_deleted.is_(False),
        func.jsonb_extract_path_text(Project.custom_field_values, "share_config", "token") == token,
    )
    project = (await db.execute(proj_stmt)).scalar_one_or_none()
    if project:
        cfg = _extract_share_config(project.custom_field_values)
        if not cfg.enabled:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared link is disabled or expired")
        if cfg.visibility == "emails":
            if not current_user:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Sign in required to view this shared brief",
                )
            if (current_user.email or "").lower() not in cfg.allowed_emails:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Your email address does not have access to this shared brief",
                )

        total_tasks = (
            await db.execute(
                select(func.count(Task.id)).where(Task.project_id == project.id, Task.status != "cancelled")
            )
        ).scalar_one()
        done_tasks = (
            await db.execute(
                select(func.count(Task.id)).where(
                    Task.project_id == project.id,
                    Task.status == "done",
                )
            )
        ).scalar_one()

        cfv = dict(project.custom_field_values or {})
        cfv.pop("share_config", None)
        return ResponseEnvelope(
            data={
                "resource_type": "project",
                "id": str(project.id),
                "name": project.name,
                "short_description": project.short_description,
                "purpose": project.purpose,
                "readme_markdown": project.readme_markdown,
                "status": project.status,
                "priority": project.priority,
                "start_date": project.start_date.isoformat() if project.start_date else None,
                "target_date": project.target_date.isoformat() if project.target_date else None,
                "github_url": project.github_url,
                "deployment_url": project.deployment_url,
                "demo_video_url": project.demo_video_url,
                "docs_url": project.docs_url,
                "pitch_deck_url": project.pitch_deck_url,
                "figma_url": project.figma_url,
                "tech_stack": project.tech_stack,
                "custom_field_values": cfv,
                "tasks_summary": {"total": total_tasks, "completed": done_tasks},
            }
        )

    comp_stmt = (
        select(Competition)
        .options(selectinload(Competition.tracks), selectinload(Competition.rounds))
        .where(
            Competition.is_deleted.is_(False),
            func.jsonb_extract_path_text(Competition.custom_field_values, "share_config", "token") == token,
        )
    )
    comp = (await db.execute(comp_stmt)).scalar_one_or_none()
    if comp:
        cfg = _extract_share_config(comp.custom_field_values)
        if not cfg.enabled:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared link is disabled or expired")
        if cfg.visibility == "emails":
            if not current_user:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Sign in required to view this shared brief",
                )
            if (current_user.email or "").lower() not in cfg.allowed_emails:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Your email address does not have access to this shared brief",
                )

        comp_cfv = dict(comp.custom_field_values or {})
        comp_cfv.pop("share_config", None)
        return ResponseEnvelope(
            data={
                "resource_type": "competition",
                "id": str(comp.id),
                "name": comp.name,
                "organizer": comp.organizer,
                "short_description": comp.short_description,
                "official_website": comp.official_website,
                "registration_url": comp.registration_url,
                "submission_url": comp.submission_url,
                "status": comp.status,
                "format": comp.format,
                "location": comp.location,
                "prize_pool": comp.prize_pool,
                "rules_summary": comp.rules_summary,
                "judging_criteria": comp.judging_criteria,
                "team_size_min": comp.team_size_min,
                "team_size_max": comp.team_size_max,
                "registration_deadline": comp.registration_deadline.isoformat() if comp.registration_deadline else None,
                "competition_start_at": comp.competition_start_at.isoformat() if comp.competition_start_at else None,
                "competition_end_at": comp.competition_end_at.isoformat() if comp.competition_end_at else None,
                "submission_deadline": comp.submission_deadline.isoformat() if comp.submission_deadline else None,
                "custom_field_values": comp_cfv,
                "tracks": [
                    {"id": str(t.id), "name": t.name, "description": t.description, "prize_details": t.prize_details}
                    for t in comp.tracks
                ],
                "rounds": [
                    {
                        "id": str(r.id),
                        "name": r.name,
                        "round_order": r.round_order,
                        "status": r.status,
                        "deadline": r.deadline.isoformat() if r.deadline else None,
                        "deliverables": r.deliverables,
                    }
                    for r in comp.rounds
                ],
            }
        )

    research_data = await _resolve_research_share(token, current_user, db)
    if research_data:
        return ResponseEnvelope(data=research_data)

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared link not found")


async def _resolve_research_share(token: str, current_user: Optional[User], db: AsyncSession) -> Optional[Dict[str, Any]]:

    res_stmt = select(Research).where(
        Research.is_deleted.is_(False),
        func.jsonb_extract_path_text(Research.custom_field_values, "share_config", "token") == token,
    )
    research = (await db.execute(res_stmt)).scalar_one_or_none()
    if not research:
        return None
    cfg = _extract_share_config(research.custom_field_values)
    if not cfg.enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared link is disabled or expired")
    if cfg.visibility == "emails":
        if not current_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sign in required to view this shared brief",
            )
        if (current_user.email or "").lower() not in cfg.allowed_emails:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your email address does not have access to this shared brief",
            )
    proj = await db.get(Project, research.project_id) if research.project_id else None
    comp = await db.get(Competition, research.competition_id) if research.competition_id else None
    return {
        "resource_type": "research",
        "id": str(research.id),
        "name": research.title,
        "title": research.title,
        "summary": research.summary,
        "pages": research.pages or [],
        "project_name": proj.name if proj and not proj.is_deleted else None,
        "competition_name": comp.name if comp and not comp.is_deleted else None,
        "updated_at": research.updated_at.isoformat() if research.updated_at else None,
    }


@router.get("/{resource_type}/{resource_id}", response_model=ResponseEnvelope[ShareConfigResponse])
async def get_share_config(
    resource_type: Literal["project", "competition", "research"],
    resource_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Get share link configuration for a project, competition, or research paper."""
    req_cap = (
        "project.read"
        if resource_type == "project"
        else "competition.read"
        if resource_type == "competition"
        else "research.read"
    )
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability=req_cap,
        resource_type=resource_type,
        resource_id=resource_id,
    )

    model = Project if resource_type == "project" else Competition if resource_type == "competition" else Research
    obj = await db.get(model, resource_id)
    if not obj or obj.is_deleted or obj.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{resource_type.title()} not found")

    return ResponseEnvelope(data=_extract_share_config(obj.custom_field_values))


@router.post("/{resource_type}/{resource_id}", response_model=ResponseEnvelope[ShareConfigResponse])
async def update_share_config(
    resource_type: Literal["project", "competition", "research"],
    resource_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    payload: ShareConfigRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Create or update share link settings (public or email-restricted) for a project, competition, or research."""
    req_cap = (
        "project.update"
        if resource_type == "project"
        else "competition.update"
        if resource_type == "competition"
        else "research.update"
    )
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability=req_cap,
        resource_type=resource_type,
        resource_id=resource_id,
    )

    model = Project if resource_type == "project" else Competition if resource_type == "competition" else Research
    obj = await db.get(model, resource_id)
    if not obj or obj.is_deleted or obj.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{resource_type.title()} not found")

    cfv = dict(obj.custom_field_values or {})
    existing = cfv.get("share_config") if isinstance(cfv.get("share_config"), dict) else {}
    token = existing.get("token")
    if not token or payload.regenerate_token:
        token = secrets.token_urlsafe(24)

    cleaned_emails = _normalize_emails(payload.allowed_emails)
    cfv["share_config"] = {
        "enabled": payload.enabled,
        "visibility": payload.visibility,
        "allowed_emails": cleaned_emails,
        "token": token,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    obj.custom_field_values = cfv
    flag_modified(obj, "custom_field_values")
    await db.flush()

    return ResponseEnvelope(data=_extract_share_config(obj.custom_field_values))
