"""Human-session boundary for code apps (`runtime.type: "sandbox"`) built with @void-platform/sdk.

The browser frame never receives a VOID credential. Core's dashboard calls these routes on the app's behalf and
every call rechecks CapBAC, the active installation, consented scopes, the pinned unrevoked artifact, the
installation revision and that the collection is declared. See void-sdk/docs/HOST_SPEC.md.
"""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from src.services import lattice
from src.services.extension_installations import consented_installations
from src.models.app_registry import WorkspaceAppInstallation
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_current_access_user, read_bounded_body, require_private_app_registry
from src.core.config import settings
from src.core.database import get_db
from src.models.app_registry import RegistryAppArtifact
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.schemas.extension_manifest import Slug
from src.schemas.extension_storage import StorageRecordPage, StorageRecordResponse
from src.services.declarative_host import DeclarativeHost, ResolvedBoard
from src.services.extension_storage_schema import MAX_RECORD_BYTES
from src.services.extension_storage_service import ExtensionStorageService


def require_app_runtime(response: Response) -> None:
    if not settings.app_runtime_available:
        raise HTTPException(status_code=404, detail="Not Found")
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/extension-host", tags=["App Runtime"],
    dependencies=[Depends(require_private_app_registry), Depends(require_app_runtime)],
)

Actor = Annotated[User, Depends(get_current_access_user)]
DB = Annotated[AsyncSession, Depends(get_db)]
Revision = Annotated[int, Query(ge=1, le=2_147_483_647)]
Limit = Annotated[int, Query(ge=1, le=50)]
MODULE = "/workspaces/{workspace_id}/modules/{installation_id}/{module_id}/app"
RECORDS = f"{MODULE}/collections/{{collection}}/records"


class AppAccess:
    def __init__(
        self, workspace_id: UUID, installation_id: UUID, module_id: Slug, revision: Revision, actor: Actor, db: DB,
        project_id: UUID | None = None,
    ):
        self.workspace_id = workspace_id
        self.installation_id = installation_id
        self.module_id = module_id
        self.revision = revision
        self.project_id = project_id
        self.actor = actor
        self.db = db
        self.storage = ExtensionStorageService(db)

    async def resolve(self, *, collection: str | None = None, write: bool = False) -> ResolvedBoard:
        module = await DeclarativeHost(self.db).resolve(
            self.actor, self.workspace_id, self.installation_id, self.module_id, self.project_id,
            write=write, revision=self.revision, collection=collection,
        )
        if module.view.type != "app":
            raise HTTPException(status_code=404, detail="This module is not a code app.")
        return module

    async def save(self, collection: str, request: Request, record_id: UUID | None = None):
        raw = await read_bounded_body(request, "application/json", MAX_RECORD_BYTES)
        module = await self.resolve(collection=collection, write=True)
        record = await self.storage.save(module.storage, collection, raw, record_id)
        return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


Access = Annotated[AppAccess, Depends()]


@router.get(f"{MODULE}/package")
async def app_package(access: Access, request: Request):
    """Returns the exact reviewed package. The browser checks its SHA-256 before running anything."""
    module = await access.resolve()
    digest = module.view.artifact_digest
    etag = f'"{digest}"'
    headers = {"Cache-Control": "private, no-cache", "ETag": etag, "X-Artifact-SHA256": digest or ""}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    payload = await access.db.scalar(select(RegistryAppArtifact.payload).where(
        RegistryAppArtifact.id == module.storage.artifact_id, RegistryAppArtifact.revoked_at.is_(None),
    ))
    if payload is None:
        raise HTTPException(status_code=404, detail="Active module artifact not found.")
    return Response(content=payload, media_type="application/zip", headers=headers)


@router.head(MODULE, status_code=204)
async def check_app(access: Access):
    """Cheap liveness probe: 404 or 409 tells the frame to unmount after revocation or an update."""
    await access.resolve()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get(RECORDS, response_model=ResponseEnvelope[StorageRecordPage])
async def list_app_records(collection: Slug, access: Access, after: UUID | None = None, limit: Limit = 50):
    module = await access.resolve(collection=collection)
    records, cursor = await access.storage.page(module.storage, collection, after, limit)
    return ResponseEnvelope(data=StorageRecordPage(
        items=[StorageRecordResponse.model_validate(record) for record in records], next_cursor=cursor,
    ))


@router.get(f"{RECORDS}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def get_app_record(collection: Slug, record_id: UUID, access: Access):
    module = await access.resolve(collection=collection)
    record = await access.storage.get(module.storage, collection, record_id)
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@router.post(RECORDS, response_model=ResponseEnvelope[StorageRecordResponse], status_code=201)
async def create_app_record(collection: Slug, access: Access, request: Request):
    return await access.save(collection, request)


@router.put(f"{RECORDS}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def replace_app_record(collection: Slug, record_id: UUID, access: Access, request: Request):
    return await access.save(collection, request, record_id)


@router.delete(f"{RECORDS}/{{record_id}}", status_code=204)
async def delete_app_record(collection: Slug, record_id: UUID, access: Access):
    module = await access.resolve(collection=collection, write=True)
    await access.storage.remove(module.storage, collection, record_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post(f"{MODULE}/commands")
async def app_command(request: Request, access: Access):
    from src.services.storage_commands import module_command, parse_command
    raw = await read_bounded_body(request, "application/json", 262144)
    return ResponseEnvelope(data=await module_command(access, parse_command(raw)))


class GraphRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: Literal["search","inspect","change","navigate","open"]
    id: UUID | None = None
    element: UUID | None = None
    query: str = Field("", max_length=100)
    after: UUID | None = None
    change: lattice.Change | None = None


@router.post(f"{MODULE}/graph")
async def app_graph(access: Access, body: GraphRequest):
    db, actor, ws = access.db, access.actor, access.workspace_id
    writing = body.op == "change"
    role = await lattice.authorize(db, actor, ws, write=writing)
    module = await access.resolve(write=writing)
    required = ["lattice:read"]
    if body.op != "open":
        required.append("lattice:inspect")
    if writing:
        required.append("lattice:write")
    if not set(required) <= set(module.manifest.permissions.scopes) or not await db.scalar(
        consented_installations(ws, required).where(WorkspaceAppInstallation.id == access.installation_id)
    ):
        raise HTTPException(403, "Missing graph consent")
    graph = lattice.projection(db, actor, ws, role)
    if body.op == "search":
        query = select(graph.c.id,graph.c.kind,graph.c.title,graph.c.meta.op("->>")("type").label("type")).where(
            graph.c.title.icontains(body.query,autoescape=True),graph.c.kind != "source")
        if body.after:
            query = query.where(graph.c.id > body.after)
        rows = (await db.execute(query.order_by(graph.c.id).limit(21))).mappings().all()
        return ResponseEnvelope(data=dict(items=[dict(r) for r in rows[:20]],after=rows[19].id if len(rows)>20 else None))
    if writing and not body.change:
        raise HTTPException(422, "Missing relationship change")
    rid = body.change.source if writing else (body.element if body.op=="open" and body.element else body.id)
    if not rid:
        raise HTTPException(422, "An element id is required")
    node = (await db.execute(select(graph).where(graph.c.id == rid))).first()
    if not node:
        raise HTTPException(404, "Unavailable element")
    meta = node.meta
    if body.op == "navigate":
        if node.kind == "record":
            return ResponseEnvelope(data=dict(kind="record", id=node.id, installation=meta["installation"],
                module=meta["module"],project=meta["project"],parent=meta.get("parent")))
        if node.kind not in lattice.CORE:
            raise HTTPException(422, "Unsupported navigation target")
        return ResponseEnvelope(data=dict(kind=node.kind,id=node.id))
    if (meta.get("installation"),meta.get("module"),meta.get("project")) != (
        str(access.installation_id),access.module_id,str(access.project_id) if access.project_id else None
    ):
        raise HTTPException(404, "Not an owned element")
    if body.op == "open":
        if body.element and not meta.get("parent"):
            raise HTTPException(404, "Not a child element")
        if str(body.id) != (meta.get("parent") or str(node.id)):
            raise HTTPException(404, "Document does not own this element")
        return ResponseEnvelope(data={"record":body.id, "element":body.element})
    if writing:
        if not body.change or not body.change.port.startswith("references_"):
            raise HTTPException(422,"Expected a record relationship")
        await lattice.mutate(db,actor,ws,body.change)
        return ResponseEnvelope(data={"changed":True})
    page = await lattice.project_graph(db,actor,ws,focus=rid,after=body.after,limit=20)
    return ResponseEnvelope(data=dict(nodes=[{k:n[k] for k in ("id","kind","type","title")} for n in page["nodes"]],
        edges=page["edges"],after=page["next_cursor"],ports=["references_project","references_research",*(meta.get("ports") or [])]))


class PrivateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: Literal["context", "get", "set", "clear"]
    slot: Literal["preferences", "recovery"] = "preferences"
    value: dict | None = None


@router.post(f"{MODULE}/preferences")
async def preferences(access: Access, request: Request):
    from datetime import datetime, timedelta, timezone
    from src.services.extension_storage_schema import json_object, canonical_json
    from sqlalchemy.dialects.postgresql import insert
    from src.models.extension_storage import private_slots as slots
    raw = await read_bounded_body(request, "application/json", 132096)
    try:
        body = PrivateRequest.model_validate(json_object(raw))
        encoded = canonical_json(body.value)
    except (ValueError, RecursionError):
        raise HTTPException(422, "Invalid private state")
    if body.op in ("set", "clear"):
        await access.db.scalar(select(WorkspaceAppInstallation.id).where(
            WorkspaceAppInstallation.id == access.installation_id,
            WorkspaceAppInstallation.workspace_id == access.workspace_id).with_for_update())
    module = await access.resolve()
    if body.op == "context":
        result = {"capabilitiesVersion": 2}
        if "user:read" in module.manifest.permissions.scopes and await access.db.scalar(
            consented_installations(access.workspace_id, ["user:read"]).where(
                WorkspaceAppInstallation.id == access.installation_id)
        ):
            result["user"] = dict(id=access.actor.id, displayName=access.actor.display_name)
        return ResponseEnvelope(data=result)
    key = dict(installation_id=access.installation_id, user_id=access.actor.id,
               module_id=access.module_id, partition=str(access.project_id or ""), slot=body.slot)
    now = datetime.now(timezone.utc)
    where = [slots.c[k] == v for k,v in key.items()]
    recovery = body.slot == "recovery"
    if body.op == "get":
        value = await access.db.scalar(select(slots.c.value).where(*where,
            slots.c.expires_at > now if recovery else slots.c.expires_at.is_(None)))
        return ResponseEnvelope(data={"value":value})
    await access.db.execute(slots.delete().where(slots.c.installation_id == access.installation_id,
        slots.c.expires_at <= now))
    if body.op == "set":
        from sqlalchemy import func
        # Bound aggregate private data even when a user can create many project partitions.
        count = await access.db.scalar(select(func.count()).select_from(slots).where(
            slots.c.user_id == access.actor.id, slots.c.installation_id == access.installation_id))
        if count >= 64 and not await access.db.scalar(select(slots.c.slot).where(*where)):
            raise HTTPException(409, "Private state limit reached")
        if body.value is None or len(encoded) > (131072 if recovery else 16384):
            raise HTTPException(422, "Invalid private slot size")
        values = dict(value=body.value, expires_at=now+timedelta(hours=24) if recovery else None)
        await access.db.execute(insert(slots).values(**key, **values).on_conflict_do_update(
            index_elements=list(key), set_=values))
    else:
        await access.db.execute(slots.delete().where(*where))
    return ResponseEnvelope(data={"value":body.value if body.op=="set" else None})
