import uuid
from typing import Annotated, List
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from src.core.database import get_db
from src.api.deps import get_current_user, get_authorization_service
from src.models.user import User
from src.models.project import Project
from src.models.access_grant import ResourceAccessGrant
from src.services.authorization_service import AuthorizationService
from src.services.task_service import TaskService
from src.schemas.common import ResponseEnvelope
from src.schemas.project import (
    ProjectCreate,
    ProjectUpdate,
    ProjectResponse,
    ProjectMemberGrantRequest,
    ResourceMemberResponse,
)
from src.schemas.task import ProjectProgressResponse

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.get("", response_model=ResponseEnvelope[List[ProjectResponse]])
async def list_projects(
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)]
):
    """List projects in workspace filtered by CapBAC permissions."""
    workspace_role = await authz_service.get_workspace_role(current_user.id, workspace_id)
    if not workspace_role:
        raise HTTPException(status_code=403, detail="Access denied to this workspace.")
    stmt = select(Project).where(
        Project.workspace_id == workspace_id,
        Project.is_deleted.is_(False),
        authz_service.resource_read_filter(current_user.id, workspace_id, workspace_role, "project", Project.id),
    )

    result = await db.execute(stmt)
    projects = result.scalars().all()
    return ResponseEnvelope(data=[ProjectResponse.model_validate(p) for p in projects])


@router.post("", response_model=ResponseEnvelope[ProjectResponse], status_code=status.HTTP_201_CREATED)
async def create_project(
    workspace_id: Annotated[uuid.UUID, Query(...)],
    payload: ProjectCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)]
):
    """Create a new project in the workspace. Requires 'project.create'."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="project.create"
    )

    project = Project(
        workspace_id=workspace_id,
        name=payload.name,
        slug=payload.slug,
        short_description=payload.short_description,
        purpose=payload.purpose,
        github_url=payload.github_url,
        deployment_url=payload.deployment_url,
        demo_video_url=payload.demo_video_url,
        docs_url=payload.docs_url,
        pitch_deck_url=payload.pitch_deck_url,
        figma_url=payload.figma_url,
        tech_stack=payload.tech_stack,
        readme_markdown=payload.readme_markdown,
        priority=payload.priority,
        progress_strategy=payload.progress_strategy,
        start_date=payload.start_date,
        target_date=payload.target_date,
        custom_field_values=payload.custom_field_values,
        created_by=current_user.id
    )
    db.add(project)
    await db.flush()

    # Automatically grant Maintainer role to creator
    grant = ResourceAccessGrant(
        workspace_id=workspace_id,
        user_id=current_user.id,
        resource_type="project",
        resource_id=project.id,
        role="maintainer",
        is_inherited=False,
        granted_by=current_user.id
    )
    db.add(grant)
    await db.flush()

    return ResponseEnvelope(data=ProjectResponse.model_validate(project))


@router.get("/{project_id}", response_model=ResponseEnvelope[ProjectResponse])
async def get_project(
    project_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)]
):
    """Get project details. Requires 'project.read'."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="project.read",
        resource_type="project",
        resource_id=project_id
    )

    project = await db.get(Project, project_id)
    if not project or project.is_deleted or project.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    ws_role = await authz_service.get_workspace_role(current_user.id, workspace_id)
    if ws_role in ("owner", "co_owner", "admin"):
        my_role = ws_role
    else:
        g_stmt = select(ResourceAccessGrant.role).where(
            ResourceAccessGrant.user_id == current_user.id,
            ResourceAccessGrant.resource_type == "project",
            ResourceAccessGrant.resource_id == project_id,
        )
        my_role = (await db.execute(g_stmt)).scalar_one_or_none() or "viewer"

    resp = ProjectResponse.model_validate(project)
    resp.my_role = my_role
    return ResponseEnvelope(data=resp)


@router.patch("/{project_id}", response_model=ResponseEnvelope[ProjectResponse])
async def update_project(
    project_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    payload: ProjectUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Update project details. Requires 'project.update'."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="project.update",
        resource_type="project",
        resource_id=project_id,
    )

    project = await db.get(Project, project_id)
    if not project or project.is_deleted or project.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(project, field, value)
    await db.flush()
    return ResponseEnvelope(data=ProjectResponse.model_validate(project))


@router.delete("/{project_id}", response_model=ResponseEnvelope[dict])
async def delete_project(
    project_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Soft-delete a project. Requires 'project.delete'."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="project.delete",
        resource_type="project",
        resource_id=project_id,
    )

    project = await db.get(Project, project_id)
    if not project or project.is_deleted or project.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    project.is_deleted = True
    await db.flush()
    return ResponseEnvelope(data={"deleted": True, "id": str(project_id)})


@router.get("/{project_id}/progress", response_model=ResponseEnvelope[ProjectProgressResponse])
async def get_project_progress(
    project_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Calculate real-time project progress using the project's configured strategy."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="project.read",
        resource_type="project",
        resource_id=project_id,
    )

    project = await db.get(Project, project_id)
    if not project or project.is_deleted or project.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    progress = await TaskService(db).calculate_project_progress(project)
    return ResponseEnvelope(data=progress)


@router.get("/{project_id}/members", response_model=ResponseEnvelope[List[ResourceMemberResponse]])
async def list_project_members(
    project_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """List all members with explicit or inherited access to this project."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="project.read",
        resource_type="project",
        resource_id=project_id,
    )

    stmt = (
        select(ResourceAccessGrant, User)
        .join(User, User.id == ResourceAccessGrant.user_id)
        .where(
            ResourceAccessGrant.workspace_id == workspace_id,
            ResourceAccessGrant.resource_type == "project",
            ResourceAccessGrant.resource_id == project_id,
        )
    )
    res = await db.execute(stmt)
    members = [
        ResourceMemberResponse(
            grant_id=g.id,
            user_id=u.id,
            display_name=u.display_name,
            email=u.email,
            is_private_member=u.is_private_member,
            role=g.role,
            is_inherited=g.is_inherited,
        )
        for g, u in res.all()
    ]
    return ResponseEnvelope(data=members)


@router.post("/{project_id}/members", response_model=ResponseEnvelope[dict])
async def grant_project_member(
    project_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    payload: ProjectMemberGrantRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Manually grant a workspace member viewer/editor/maintainer access to a project."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="project.manage_members",
        resource_type="project",
        resource_id=project_id,
    )
    project = await db.get(Project, project_id)
    if not project or project.is_deleted or project.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    grant = await authz_service.grant_project_access(
        workspace_id=workspace_id,
        project_id=project_id,
        target_user_id=payload.user_id,
        role=payload.role,
        granted_by=current_user.id,
    )
    return ResponseEnvelope(data={"granted": True, "grant_id": str(grant.id), "role": grant.role})


@router.delete("/{project_id}/members/{user_id}", response_model=ResponseEnvelope[dict])
async def revoke_project_member(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    workspace_id: Annotated[uuid.UUID, Query(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
):
    """Revoke a member's direct access to a project."""
    await authz_service.assert_capability(
        user=current_user,
        workspace_id=workspace_id,
        required_capability="project.manage_members",
        resource_type="project",
        resource_id=project_id,
    )
    await authz_service.revoke_project_access(project_id=project_id, target_user_id=user_id)
    return ResponseEnvelope(data={"revoked": True})
