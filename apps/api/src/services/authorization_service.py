import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import or_, select, func, true
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.elements import ColumnElement
from fastapi import HTTPException, status
from src.models.user import User
from src.models.workspace import Workspace, WorkspaceMembership
from src.models.access_grant import ResourceAccessGrant, PermissionInheritanceSource
from src.models.competition import ProjectCompetitionRelation


# Role to Capability Mapping Dictionary
ROLE_CAPABILITIES: dict[str, set[str]] = {
    "owner": {
        "workspace.read", "workspace.manage_members", "workspace.settings", "workspace.delete",
        "project.read", "project.create", "project.update", "project.delete", "project.manage_members",
        "competition.read", "competition.create", "competition.update", "competition.delete", "competition.manage_members",
        "research.read", "research.create", "research.update", "research.delete", "research.manage_members",
        "task.read", "task.create", "task.update", "task.delete", "task.complete",
        "branch.create", "branch.update", "branch.review", "branch.merge",
        "ai.read", "ai.propose_changes", "ai.apply_changes"
    },
    "co_owner": {
        "workspace.read", "workspace.manage_members", "workspace.settings",
        "project.read", "project.create", "project.update", "project.delete", "project.manage_members",
        "competition.read", "competition.create", "competition.update", "competition.delete", "competition.manage_members",
        "research.read", "research.create", "research.update", "research.delete", "research.manage_members",
        "task.read", "task.create", "task.update", "task.delete", "task.complete",
        "branch.create", "branch.update", "branch.review", "branch.merge",
        "ai.read", "ai.propose_changes", "ai.apply_changes"
    },
    "admin": {
        "workspace.read", "workspace.manage_members", "workspace.settings",
        "project.read", "project.create", "project.update", "project.delete",
        "competition.read", "competition.create", "competition.update", "competition.delete", "competition.manage_members",
        "research.read", "research.create", "research.update", "research.delete", "research.manage_members",
        "task.read", "task.create", "task.update", "task.complete",
        "branch.create", "branch.update", "branch.review", "branch.merge",
        "ai.read", "ai.propose_changes", "ai.apply_changes"
    },
    "member": {
        "workspace.read",
        "ai.read"
    },
    "guest": {
        "workspace.read"
    }
}

RESOURCE_ROLE_CAPABILITIES: dict[str, set[str]] = {
    "maintainer": {
        "project.read", "project.update", "project.delete", "project.manage_members",
        "competition.read", "competition.update", "competition.delete", "competition.manage_members",
        "research.read", "research.update", "research.delete", "research.manage_members",
        "task.read", "task.create", "task.update", "task.complete", "task.delete",
        "branch.create", "branch.update", "branch.review", "branch.merge",
        "ai.read", "ai.propose_changes", "ai.apply_changes"
    },
    "editor": {
        "project.read", "project.update",
        "competition.read", "competition.update",
        "research.read", "research.update",
        "task.read", "task.create", "task.update", "task.complete",
        "branch.create", "branch.update", "branch.review",
        "ai.read", "ai.propose_changes", "ai.apply_changes"
    },
    "contributor": {
        "project.read",
        "competition.read",
        "research.read", "research.update",
        "task.read", "task.create", "task.update", "task.complete",
        "branch.create", "branch.update",
        "ai.read", "ai.propose_changes"
    },
    "reviewer": {
        "project.read", "competition.read", "research.read", "task.read",
        "branch.review",
        "ai.read"
    },
    "viewer": {
        "project.read", "competition.read", "research.read", "task.read", "ai.read"
    }
}


class AuthorizationService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_workspace_role(self, user_id: uuid.UUID, workspace_id: uuid.UUID) -> str | None:
        """Get user's role in the given workspace (with owner_id fallback)."""
        valid_scope = or_(
            User.is_private_member.is_(False),
            User.scoped_workspace_id == workspace_id,
        )
        stmt = (
            select(WorkspaceMembership.role)
            .join(User, User.id == WorkspaceMembership.user_id)
            .where(WorkspaceMembership.workspace_id == workspace_id, User.id == user_id, valid_scope)
        )
        res = await self.db.execute(stmt)
        role = res.scalar_one_or_none()
        if role:
            return role

        ws_owner = (
            await self.db.execute(
                select(Workspace.owner_id)
                .join(User, User.id == Workspace.owner_id)
                .where(Workspace.id == workspace_id, User.id == user_id, valid_scope)
            )
        ).scalar_one_or_none()
        if ws_owner == user_id:
            return "owner"
        return None

    def resource_read_filter(
        self,
        user_id: uuid.UUID,
        workspace_id: uuid.UUID,
        workspace_role: str,
        resource_type: str,
        resource_id: InstrumentedAttribute[uuid.UUID],
    ) -> ColumnElement[bool]:
        """Build a read filter after the caller verifies workspace access."""
        capability = f"{resource_type}.read"
        if capability in ROLE_CAPABILITIES.get(workspace_role, set()):
            return true()
        readable_roles = [
            role for role, capabilities in RESOURCE_ROLE_CAPABILITIES.items() if capability in capabilities
        ]
        return (
            select(ResourceAccessGrant.id)
            .where(
                ResourceAccessGrant.workspace_id == workspace_id,
                ResourceAccessGrant.user_id == user_id,
                ResourceAccessGrant.resource_type == resource_type,
                ResourceAccessGrant.resource_id == resource_id,
                ResourceAccessGrant.role.in_(readable_roles),
            )
            .exists()
        )

    async def check_capability(
        self,
        user: User,
        workspace_id: uuid.UUID,
        required_capability: str,
        resource_type: str | None = None,
        resource_id: uuid.UUID | None = None
    ) -> bool:
        """
        Evaluate CapBAC capability resolution across Workspace Roles,
        Direct Resource Grants, and Inherited DAG grants.
        """
        if user.is_private_member and user.scoped_workspace_id != workspace_id:
            return False

        ws_role = await self.get_workspace_role(user.id, workspace_id)
        if not ws_role:
            return False

        ws_caps = ROLE_CAPABILITIES.get(ws_role, set())
        if required_capability in ws_caps:
            return True

        if resource_type and resource_id:
            stmt = select(ResourceAccessGrant.role).where(
                ResourceAccessGrant.workspace_id == workspace_id,
                ResourceAccessGrant.user_id == user.id,
                ResourceAccessGrant.resource_type == resource_type,
                ResourceAccessGrant.resource_id == resource_id
            )
            res = await self.db.execute(stmt)
            res_role = res.scalar_one_or_none()
            if res_role:
                res_caps = RESOURCE_ROLE_CAPABILITIES.get(res_role, set())
                if required_capability in res_caps:
                    return True

        return False

    async def assert_capability(
        self,
        user: User,
        workspace_id: uuid.UUID,
        required_capability: str,
        resource_type: str | None = None,
        resource_id: uuid.UUID | None = None
    ):
        """Enforces capability or raises HTTP 403 Forbidden."""
        allowed = await self.check_capability(
            user, workspace_id, required_capability, resource_type, resource_id
        )
        if not allowed:
            ws_role = await self.get_workspace_role(user.id, workspace_id)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"User lacks required capability: '{required_capability}' (workspace role: '{ws_role or 'none'}')"
            )

    async def _upsert_inherited_project_grant(
        self,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        role: str,
        source_competition_id: uuid.UUID,
        granted_by: uuid.UUID,
    ) -> None:
        """Create or attach lineage for an inherited project grant without overwriting direct grants."""
        stmt = select(ResourceAccessGrant).where(
            ResourceAccessGrant.user_id == user_id,
            ResourceAccessGrant.resource_type == "project",
            ResourceAccessGrant.resource_id == project_id,
        )
        res = await self.db.execute(stmt)
        existing = res.scalar_one_or_none()

        if existing:
            if not existing.is_inherited:
                # User has an independent direct grant; preserve it untouched
                return
            grant = existing
        else:
            grant = ResourceAccessGrant(
                workspace_id=workspace_id,
                user_id=user_id,
                resource_type="project",
                resource_id=project_id,
                role=role,
                is_inherited=True,
                granted_by=granted_by,
            )
            self.db.add(grant)
            await self.db.flush()

        # Ensure lineage record exists
        lin_stmt = select(PermissionInheritanceSource).where(
            PermissionInheritanceSource.grant_id == grant.id,
            PermissionInheritanceSource.source_resource_type == "competition",
            PermissionInheritanceSource.source_resource_id == source_competition_id,
        )
        lin_res = await self.db.execute(lin_stmt)
        if not lin_res.scalar_one_or_none():
            self.db.add(
                PermissionInheritanceSource(
                    grant_id=grant.id,
                    source_resource_type="competition",
                    source_resource_id=source_competition_id,
                )
            )
            await self.db.flush()

    async def grant_competition_access(
        self,
        workspace_id: uuid.UUID,
        competition_id: uuid.UUID,
        target_user_id: uuid.UUID,
        role: str,
        granted_by: uuid.UUID,
    ) -> ResourceAccessGrant:
        """Grant access to a competition and propagate inherited access to linked projects."""
        stmt = select(ResourceAccessGrant).where(
            ResourceAccessGrant.user_id == target_user_id,
            ResourceAccessGrant.resource_type == "competition",
            ResourceAccessGrant.resource_id == competition_id,
        )
        res = await self.db.execute(stmt)
        grant = res.scalar_one_or_none()

        if grant:
            grant.role = role
        else:
            grant = ResourceAccessGrant(
                workspace_id=workspace_id,
                user_id=target_user_id,
                resource_type="competition",
                resource_id=competition_id,
                role=role,
                is_inherited=False,
                granted_by=granted_by,
            )
            self.db.add(grant)
        await self.db.flush()

        # Propagate to linked projects with inherit_permissions = True
        links_stmt = select(ProjectCompetitionRelation).where(
            ProjectCompetitionRelation.competition_id == competition_id,
            ProjectCompetitionRelation.inherit_permissions.is_(True),
        )
        links_res = await self.db.execute(links_stmt)
        for link in links_res.scalars().all():
            await self._upsert_inherited_project_grant(
                workspace_id=workspace_id,
                user_id=target_user_id,
                project_id=link.project_id,
                role=role,
                source_competition_id=competition_id,
                granted_by=granted_by,
            )

        return grant

    async def propagate_link_inheritance(
        self,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        competition_id: uuid.UUID,
        actor_id: uuid.UUID,
    ) -> None:
        """Propagate all existing competition member grants to a newly linked project."""
        comp_grants_stmt = select(ResourceAccessGrant).where(
            ResourceAccessGrant.workspace_id == workspace_id,
            ResourceAccessGrant.resource_type == "competition",
            ResourceAccessGrant.resource_id == competition_id,
        )
        res = await self.db.execute(comp_grants_stmt)
        for comp_grant in res.scalars().all():
            await self._upsert_inherited_project_grant(
                workspace_id=workspace_id,
                user_id=comp_grant.user_id,
                project_id=project_id,
                role=comp_grant.role,
                source_competition_id=competition_id,
                granted_by=actor_id,
            )

    async def _cleanup_orphan_inherited_grant(self, grant: ResourceAccessGrant) -> None:
        """Delete an inherited grant if it has zero remaining lineage sources."""
        if not grant.is_inherited:
            return
        cnt_stmt = select(func.count(PermissionInheritanceSource.id)).where(
            PermissionInheritanceSource.grant_id == grant.id
        )
        cnt = (await self.db.execute(cnt_stmt)).scalar() or 0
        if cnt == 0:
            await self.db.delete(grant)
            await self.db.flush()

    async def revoke_link_inheritance(self, project_id: uuid.UUID, competition_id: uuid.UUID) -> None:
        """Sever inherited project permissions originating from a specific competition link."""
        stmt = (
            select(PermissionInheritanceSource, ResourceAccessGrant)
            .join(ResourceAccessGrant, ResourceAccessGrant.id == PermissionInheritanceSource.grant_id)
            .where(
                PermissionInheritanceSource.source_resource_type == "competition",
                PermissionInheritanceSource.source_resource_id == competition_id,
                ResourceAccessGrant.resource_type == "project",
                ResourceAccessGrant.resource_id == project_id,
            )
        )
        res = await self.db.execute(stmt)
        for source, grant in res.all():
            await self.db.delete(source)
            await self.db.flush()
            await self._cleanup_orphan_inherited_grant(grant)

    async def grant_project_access(
        self,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        target_user_id: uuid.UUID,
        role: str,
        granted_by: uuid.UUID,
    ) -> ResourceAccessGrant:
        """Manually grant or update a workspace member's direct access role on a project."""
        if role not in RESOURCE_ROLE_CAPABILITIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid resource role '{role}'. Must be one of: {', '.join(RESOURCE_ROLE_CAPABILITIES.keys())}",
            )

        ws_role = await self.get_workspace_role(target_user_id, workspace_id)
        if not ws_role:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Target user is not a member of this workspace",
            )

        stmt = select(ResourceAccessGrant).where(
            ResourceAccessGrant.user_id == target_user_id,
            ResourceAccessGrant.resource_type == "project",
            ResourceAccessGrant.resource_id == project_id,
        )
        grant = (await self.db.execute(stmt)).scalar_one_or_none()
        if grant:
            grant.role = role
            grant.is_inherited = False
            grant.granted_by = granted_by
        else:
            grant = ResourceAccessGrant(
                workspace_id=workspace_id,
                user_id=target_user_id,
                resource_type="project",
                resource_id=project_id,
                role=role,
                is_inherited=False,
                granted_by=granted_by,
            )
            self.db.add(grant)
        await self.db.flush()
        return grant

    async def revoke_project_access(self, project_id: uuid.UUID, target_user_id: uuid.UUID) -> None:
        """Revoke a user's direct access grant on a project."""
        stmt = select(ResourceAccessGrant).where(
            ResourceAccessGrant.user_id == target_user_id,
            ResourceAccessGrant.resource_type == "project",
            ResourceAccessGrant.resource_id == project_id,
        )
        grant = (await self.db.execute(stmt)).scalar_one_or_none()
        if grant:
            await self.db.delete(grant)
            await self.db.flush()

    async def revoke_competition_access(self, competition_id: uuid.UUID, target_user_id: uuid.UUID) -> None:
        """Revoke user's competition grant and cascade-revoke exclusively inherited project grants."""
        comp_stmt = select(ResourceAccessGrant).where(
            ResourceAccessGrant.user_id == target_user_id,
            ResourceAccessGrant.resource_type == "competition",
            ResourceAccessGrant.resource_id == competition_id,
        )
        comp_grant = (await self.db.execute(comp_stmt)).scalar_one_or_none()
        if comp_grant:
            await self.db.delete(comp_grant)
            await self.db.flush()

        inh_stmt = (
            select(PermissionInheritanceSource, ResourceAccessGrant)
            .join(ResourceAccessGrant, ResourceAccessGrant.id == PermissionInheritanceSource.grant_id)
            .where(
                PermissionInheritanceSource.source_resource_type == "competition",
                PermissionInheritanceSource.source_resource_id == competition_id,
                ResourceAccessGrant.user_id == target_user_id,
            )
        )
        res = await self.db.execute(inh_stmt)
        for source, grant in res.all():
            await self.db.delete(source)
            await self.db.flush()
            await self._cleanup_orphan_inherited_grant(grant)

    async def grant_project_access(
        self,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        target_user_id: uuid.UUID,
        role: str,
        granted_by: uuid.UUID,
    ) -> ResourceAccessGrant:
        """Manually grant or update a workspace member's direct access role on a project."""
        if role not in RESOURCE_ROLE_CAPABILITIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid resource role '{role}'. Must be one of: {', '.join(RESOURCE_ROLE_CAPABILITIES.keys())}",
            )

        ws_role = await self.get_workspace_role(target_user_id, workspace_id)
        if not ws_role:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Target user is not a member of this workspace",
            )

        stmt = select(ResourceAccessGrant).where(
            ResourceAccessGrant.user_id == target_user_id,
            ResourceAccessGrant.resource_type == "project",
            ResourceAccessGrant.resource_id == project_id,
        )
        grant = (await self.db.execute(stmt)).scalar_one_or_none()
        if grant:
            grant.role = role
            grant.is_inherited = False
            grant.granted_by = granted_by
        else:
            grant = ResourceAccessGrant(
                workspace_id=workspace_id,
                user_id=target_user_id,
                resource_type="project",
                resource_id=project_id,
                role=role,
                is_inherited=False,
                granted_by=granted_by,
            )
            self.db.add(grant)
        await self.db.flush()
        return grant

    async def revoke_project_access(self, project_id: uuid.UUID, target_user_id: uuid.UUID) -> None:
        """Revoke a user's direct access grant on a project."""
        stmt = select(ResourceAccessGrant).where(
            ResourceAccessGrant.user_id == target_user_id,
            ResourceAccessGrant.resource_type == "project",
            ResourceAccessGrant.resource_id == project_id,
        )
        grant = (await self.db.execute(stmt)).scalar_one_or_none()
        if grant:
            await self.db.delete(grant)
            await self.db.flush()
