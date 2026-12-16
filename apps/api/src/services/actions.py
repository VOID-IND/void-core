"""Only reviewed action definitions enter this interpreter. No executable app bytes."""
from dataclasses import replace
from typing import Protocol
from sqlalchemy import select
from fastapi import HTTPException

from src.models.app_registry import WorkspaceAppInstallation
from src.schemas.extension_manifest import ActionDefinition
from src.services.declarative_host import DeclarativeHost
from src.services.extension_installations import consented_installations
from src.services.extension_storage_schema import canonical_json
from src.services.extension_storage_service import ExtensionStorageService
from src.services.storage_commands import Batch, Get, Query, execute, parse_command


class IsolatedPlanner(Protocol):
    """Future out-of-process adapter. Returned proposals must still pass run_action."""
    async def propose(self, digest: str, inputs: bytes) -> Batch: ...


async def run_action(db, actor, request, operation: ActionDefinition, context):
    if not request.command:
        raise HTTPException(422, "A typed action command is required")
    command = parse_command(canonical_json(request.command.model_dump(mode="json")))
    writing = isinstance(command, Batch)
    steps = command.changes if writing else [command]
    if any(step.op not in operation.allow or step.collection not in operation.collections for step in steps):
        raise HTTPException(403, "Operation outside the reviewed action")
    if isinstance(command, Query) and command.limit > 20:
        raise HTTPException(422, "Tool results are limited to 20 records")
    required = ["actions:invoke","storage:read"] + (["storage:write"] if writing else [])
    if not await db.scalar(consented_installations(request.workspace_id, required).where(
            WorkspaceAppInstallation.id == request.installation_id)):
        raise HTTPException(403, "Missing action consent")
    module = await DeclarativeHost(db).resolve(actor, request.workspace_id, request.installation_id,
        operation.moduleId, request.project_id, write=writing, revision=request.installation_revision,
        collection=steps[0].collection)
    ctx = replace(context, context_key=module.storage.context_key)
    return await execute(ExtensionStorageService(db), ctx, command,
        ["action", str(actor.id), request.tool_id, request.installation_revision])
