"""Reviewed planners use local QuickJS or a disposable hosted microVM."""
import asyncio
import os
import shutil
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

from fastapi import HTTPException
from sqlalchemy import select

from src.core.config import settings
from src.models.app_registry import RegistryAppArtifact, WorkspaceAppInstallation
from src.services.declarative_host import DeclarativeHost
from src.services.extension_installations import consented_installations
from src.services.extension_storage_schema import canonical_json, json_object, validate_record
from src.services.extension_storage_service import ExtensionStorageService
from src.services.oauth_service import enforce_rate_limit
from src.services.storage_commands import Batch, Get, Query, execute

RUNNER = Path(__file__).resolve().parents[4] / "tools/isolated-runtime/run.mjs"
slots = asyncio.Semaphore(4)


def hosted():
    return (settings.hosted_extension_platform and os.getenv("VERCEL") == "1"
            and os.getenv("VERCEL_ENV") == "production")


def enabled():
    return (settings.ISOLATED_TOOLS_ENABLED and settings.app_runtime_available
            and (settings.local_extension_platform or hosted()))


async def evaluate(source, request):
    node = shutil.which("node")
    if not node or not RUNNER.is_file():
        raise HTTPException(503, "Local isolated runner unavailable")
    if len(canonical_json(request)) > 262144:
        raise HTTPException(413, "Planner read budget exceeded")
    if slots.locked():
        raise HTTPException(429, "Isolated runner busy")
    async with slots:
        child = await asyncio.create_subprocess_exec(
            node, "--permission", f"--allow-fs-read={RUNNER.parent}", "--max-old-space-size=96", str(RUNNER), cwd=RUNNER.parent, env={},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            stdout, _ = await asyncio.wait_for(child.communicate(
                canonical_json({"source": source, "request": request})), 2.5)
        except TimeoutError as exc:
            raise HTTPException(504, "Planner timed out") from exc
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()
        if child.returncode or len(stdout) > 262144:
            raise HTTPException(422, "Planner failed or exceeded its budget")
        return json_object(stdout)


async def run_planner(db, actor, request, op, context):
    if not enabled():
        raise HTTPException(404, "Isolated tools disabled")
    cmd = request.command
    if getattr(cmd, "op", None) != "plan":
        raise HTTPException(422, "Expected a plan command")
    # Include failed VM attempts in addition to the shared successful-call ledger.
    enforce_rate_limit(f"planner:{context.installation_id}:{actor.id}", limit=20)
    writing = bool(set(op.allow) - {"get", "query"})
    required = ["tools:execute", "actions:invoke", "storage:read"] + (["storage:write"] if writing else [])
    if not await db.scalar(consented_installations(request.workspace_id, required).where(
            RegistryAppArtifact.id == context.artifact_id,
            # An artifact can be shared between multiple installations.
            WorkspaceAppInstallation.id == context.installation_id)):
        raise HTTPException(403, "Missing isolated tool consent")
    module = await DeclarativeHost(db).resolve(actor, request.workspace_id, request.installation_id,
        op.moduleId, request.project_id, write=writing, revision=request.installation_revision, collection=op.collections[0])
    ctx = replace(context, context_key=module.storage.context_key,
                  collections={k: context.collections[k] for k in op.collections})
    payload = await db.scalar(select(RegistryAppArtifact.payload).where(
        RegistryAppArtifact.id == ctx.artifact_id, RegistryAppArtifact.revoked_at.is_(None)))
    if not payload or sha256(payload).hexdigest() != request.artifact_digest:
        raise HTTPException(409, "Artifact changed")
    with ZipFile(BytesIO(payload)) as archive:
        source = archive.read("app/tools.js").decode()
    validate_record(canonical_json(cmd.input), canonical_json(op.inputSchema))
    service = ExtensionStorageService(db)
    principal = ["planner.v1", str(actor.id), request.tool_id, request.installation_revision]

    async def propose():
        if hosted():
            from src.services.hosted_planner import hosted_runner
            async with hosted_runner(db) as run:
                return await rounds(run)
        if not settings.local_extension_platform:
            raise HTTPException(503, "Isolated execution unavailable")
        return await rounds(evaluate)

    async def rounds(run):
        reserved = [uuid4() for _ in range(32)]
        inputs = dict(tool=request.tool_id, input=cmd.input, now=datetime.now(timezone.utc).isoformat(),
                      workspaceId=str(ctx.workspace_id), ids=list(map(str, reserved)), reads=[])
        seen = {}
        for turn in range(3):
            proposal = await run(source, inputs)
            if set(proposal) == {"reads"} and turn < 2:
                reads = proposal["reads"]
                if not isinstance(reads, list) or not 1 <= len(reads) <= 16:
                    raise ValueError("Read limit")
                for raw in reads:
                    read = Query.model_validate(raw) if isinstance(raw, dict) and raw.get("op") == "query" else Get.model_validate(raw)
                    if read.collection not in op.collections or read.op not in op.allow:
                        raise HTTPException(403, "Undeclared planner read")
                    if isinstance(read, Query) and read.limit > 20:
                        raise HTTPException(422, "Planner query limit exceeded")
                    result = await execute(service, ctx, read, principal)
                    batch = result["items"] if isinstance(read, Query) else [result]
                    for item in batch:
                        seen[read.collection, str(item["id"])] = item["revision"]
                    inputs["reads"].append(result)
                    if len(canonical_json(inputs)) > 262144:
                        raise HTTPException(413, "Planner read limit exceeded")
                continue
            if set(proposal) == {"conflict"}:
                raise HTTPException(409, "Document changed. Read the latest revision before retrying.")
            if set(proposal) != {"output", "changes"}:
                raise ValueError("Invalid proposal")
            output, _ = validate_record(canonical_json(proposal["output"]), canonical_json(op.outputSchema))
            changes = proposal["changes"]
            if changes != []:
                changes = Batch.model_validate(dict(op="batch", key=cmd.key, changes=changes)).changes
                for change in changes:
                    if change.collection not in op.collections or change.op not in op.allow:
                        raise HTTPException(403, "Undeclared planner write")
                    if change.id and seen.get((change.collection, str(change.id))) != change.revision:
                        raise HTTPException(409, "Write requires a matching read and revision")
            if len(canonical_json(proposal)) > 262144:
                raise HTTPException(413, "Planner output exceeds the canonical size budget")
            return changes, reserved, output
        raise ValueError("Too many rounds")

    try:
        async with asyncio.timeout(25 if hosted() else 10):
            if not writing:
                _, _, output = await propose()
                return {"changes": [], "dryRun": cmd.dryRun, "output": output}
            return await execute(service, ctx, cmd, principal, planner=propose)
    except TimeoutError as exc:
        raise HTTPException(504, "Tool budget exhausted") from exc
