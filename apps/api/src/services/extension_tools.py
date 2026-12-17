"""Discover and invoke bounded tools from consented, verified installations."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.app_registry import RegistryAppArtifact, RegistryAppVersion, WorkspaceAppInstallation
from src.models.extension_tools import ExtensionToolInvocation
from src.models.user import User
from src.schemas.extension_manifest import ExtensionManifest
from src.schemas.extension_tools import (
    InstalledTool, InstalledToolPage, ToolDiscoveryRequest, ToolInvocationAuditEntry, ToolInvocationAuditPage,
    ToolInvocationRequest, ToolInvocationResponse,
)
from src.services.app_registry_service import AppRegistryService
from src.services.authorization_service import AuthorizationService
from src.services.extension_installations import consented_installations
from src.services.isolated_tools import enabled, run_planner
from src.services.extension_storage_service import ExtensionStorageService, StorageContext

DISCOVERY_SCOPE = "tools:discover"
INVOCATION_SCOPES = [DISCOVERY_SCOPE, "tools:invoke", "storage:read"]
ACTOR_CALLS_PER_MINUTE = 10
INSTALLATION_CALLS_PER_MINUTE = 60


@dataclass(frozen=True)
class InvocationRejected:
    status_code: int
    reason: str
    message: str
    retry_after: int | None = None


async def _invocation_time(db: AsyncSession) -> datetime:
    return (await db.execute(select(func.clock_timestamp()))).scalar_one()


async def discover_installed_tools(
    db: AsyncSession, actor: User, request: ToolDiscoveryRequest,
) -> InstalledToolPage:
    await AuthorizationService(db).assert_capability(actor, request.workspace_id, "ai.read")
    query = consented_installations(request.workspace_id, [DISCOVERY_SCOPE]).where(RegistryAppVersion.manifest.has_key("tools"))
    if request.before is not None:
        query = query.where(WorkspaceAppInstallation.id < request.before)
    rows = (await db.execute(query.order_by(WorkspaceAppInstallation.id.desc()).limit(request.limit + 1))).all()
    found = []
    for installation_id, revision, digest, version_id, document, _ in rows[:request.limit]:
        manifest = ExtensionManifest.model_validate(document)
        found.extend(
            InstalledTool(
                app_id=manifest.id, installation_id=installation_id, installation_revision=revision,
                version_id=version_id, version=manifest.version, artifact_digest=digest, tool=tool,
            )
            for tool in manifest.tools
            if not tool.operation or tool.operation.type != "planner.v1" or enabled()
        )
    cursor = rows[request.limit - 1][0] if len(rows) > request.limit else None
    return InstalledToolPage(items=found, next_cursor=cursor)


async def invoke_installed_tool(
    db: AsyncSession, actor: User, request: ToolInvocationRequest,
) -> ToolInvocationResponse | InvocationRejected:
    await AuthorizationService(db).assert_capability(actor, request.workspace_id, "ai.read")
    # Serialize calls for this quota bucket and share the lifecycle's lock order.
    installation = await db.scalar(select(WorkspaceAppInstallation).where(
        WorkspaceAppInstallation.workspace_id == request.workspace_id,
        WorkspaceAppInstallation.id == request.installation_id,
    ).with_for_update())
    if installation is None:
        raise HTTPException(status_code=404, detail="Installation not found.")

    now = await _invocation_time(db)
    window = now.replace(second=0, microsecond=0)
    evidence = {
        "workspace_id": request.workspace_id, "installation_id": installation.id,
        "actor_id": actor.id, "version_id": installation.version_id, "installation_revision": installation.revision,
        "artifact_digest": installation.artifact_digest, "tool_id": request.tool_id, "window_start": window,
    }

    async def reject(status_code: int, reason: str, message: str, retry_after: int | None = None):
        # A repeated rejection cannot create more than one audit entry of its kind per actor and minute.
        await db.execute(insert(ExtensionToolInvocation).values(
            **evidence, outcome="limited" if status_code == 429 else "denied", reason=reason,
        ).on_conflict_do_nothing())
        return InvocationRejected(status_code, reason, message, retry_after)

    row = (await db.execute(consented_installations(request.workspace_id, INVOCATION_SCOPES).where(
        WorkspaceAppInstallation.id == installation.id,
    ).with_for_update(read=True, of=RegistryAppArtifact))).one_or_none()
    if row is None:
        return await reject(404, "unavailable", "No active, consented tool invocation is available.")
    installation_id, revision, digest, version_id, document, artifact_id = row
    if revision != request.installation_revision or digest != request.artifact_digest:
        return await reject(409, "stale_target", "The installation changed. Discover its tools again.")
    manifest = ExtensionManifest.model_validate(document)
    tool = next((item for item in manifest.tools if item.id == request.tool_id and item.operation is not None), None)
    if tool is None or tool.operation is None:
        return await reject(404, "not_invokable", "This tool has no supported operation.")

    audit = ExtensionToolInvocation
    used, actor_used = (await db.execute(select(
        func.count(), func.count().filter(audit.actor_id == actor.id),
    ).where(
        audit.workspace_id == request.workspace_id, audit.installation_id == installation_id,
        audit.window_start == window, audit.outcome == "succeeded",
    ))).one()
    if used >= INSTALLATION_CALLS_PER_MINUTE or actor_used >= ACTOR_CALLS_PER_MINUTE:
        retry_after = max(1, ceil((window + timedelta(minutes=1) - now).total_seconds()))
        return await reject(429, "usage_limit", "Tool invocation limit reached.", retry_after)

    context = StorageContext(
        request.workspace_id, installation_id, artifact_id,
        {collection.name: collection for collection in manifest.storage.collections},
    )
    if getattr(request.command, "op", None) == "plan" and tool.operation.type != "planner.v1":
        return await reject(422, "invalid_input", "This tool does not accept a plan.")
    count = result = None
    if tool.operation.type == "storage.count":
        if request.command is not None or request.project_id is not None:
            return await reject(422, "invalid_input", "Count takes no arguments.")
        count = await ExtensionStorageService(db).count(context, tool.operation.collection)
    else:
        from src.services.actions import run_action
        try:
            async with db.begin_nested():
                if tool.operation.type == "planner.v1":
                    result = await run_planner(db, actor, request, tool.operation, context)
                else:
                    result = await run_action(db, actor, request, tool.operation, context)
        except HTTPException as exc:
            return await reject(exc.status_code, "action_rejected", str(exc.detail))
        except (ValueError, TypeError, OverflowError, RecursionError):
            return await reject(422, "invalid_input", "Invalid action input.")
    entry = ExtensionToolInvocation(**evidence, outcome="succeeded")
    db.add(entry)
    await db.flush()
    return ToolInvocationResponse(
        invocation_id=entry.id, installation_id=installation_id, installation_revision=revision,
        version_id=version_id, artifact_digest=digest, tool_id=request.tool_id, count=count, result=result,
    )


async def list_tool_invocations(
    db: AsyncSession, actor: User, workspace_id: UUID, before: UUID | None, limit: int,
) -> ToolInvocationAuditPage:
    await AppRegistryService(db).require_workspace_manager(actor, workspace_id)
    query = select(ExtensionToolInvocation).where(ExtensionToolInvocation.workspace_id == workspace_id)
    if before is not None:
        query = query.where(ExtensionToolInvocation.id < before)
    rows = list(await db.scalars(query.order_by(ExtensionToolInvocation.id.desc()).limit(limit + 1)))
    return ToolInvocationAuditPage(
        items=[ToolInvocationAuditEntry.model_validate(row) for row in rows[:limit]],
        next_cursor=rows[limit - 1].id if len(rows) > limit else None,
    )
