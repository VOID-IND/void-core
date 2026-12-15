"""Creator-only live previews for code apps, used by `void dev --live`.

A dev session runs an unreviewed bundle in one workspace for the developer who created it. It never becomes an
installation: nothing appears in Market, My Apps, Lattice, Intelligence, tools or other members' views. The bundle
passes the same package verification as a release, the developer approves its scopes in the normal consent screen,
and every record call rechecks surface CapBAC, consent and the declared collection schema.
"""
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.api.deps import get_current_access_user, read_bounded_body, require_private_app_registry
from src.api.v1.app_registry import PLATFORM_API_VERSION
from src.core.config import settings
from src.core.database import get_db
from src.models.dev_session import AppDevRecord, AppDevSession
from src.models.user import User
from src.schemas.common import ResponseEnvelope
from src.schemas.extension_manifest import ExtensionManifest, Scope, Slug, validate_extension_manifest
from src.schemas.extension_storage import StorageRecordPage, StorageRecordResponse
from src.services.app_artifact import MAX_UPLOAD_BYTES, load_collection_schemas, verify_package
from src.services.app_registry_service import AppRegistryService
from src.services.declarative_host import DeclarativeHost
from src.services.extension_storage_schema import MAX_RECORD_BYTES, validate_record

SESSION_TTL = timedelta(hours=24)
MAX_ACTIVE_SESSIONS = 3
MAX_UPLOADS_PER_HOUR = 120
MAX_RECORDS_PER_SESSION = 1000


def require_dev_sessions(response: Response) -> None:
    if not settings.dev_sessions_available:
        raise HTTPException(status_code=404, detail="Not Found")
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/dev-sessions", tags=["Dev Sessions"],
    dependencies=[Depends(require_private_app_registry), Depends(require_dev_sessions)],
)
Actor = Annotated[User, Depends(get_current_access_user)]
DB = Annotated[AsyncSession, Depends(get_db)]
Limit = Annotated[int, Query(ge=1, le=50)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DevSessionCreate(StrictModel):
    workspace_id: UUID
    manifest: dict


class DevSessionConsent(StrictModel):
    approved_scopes: Annotated[list[Scope], Field(max_length=8)]


class DevSessionCreated(BaseModel):
    id: UUID
    revision: int
    path: str


class DevModule(BaseModel):
    id: str
    type: Literal["workspace.page", "project.tab"]
    title: str


class DevSessionView(BaseModel):
    id: UUID
    workspace_id: UUID
    app_id: str
    name: str
    version: str
    revision: int
    artifact_digest: str | None
    requested_scopes: list[str]
    approved_scopes: list[str]
    needs_consent: bool
    modules: list[DevModule]
    elements: list[dict]
    expires_at: datetime
    path: str


class BundleResult(BaseModel):
    revision: int
    artifact_digest: str


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _path(session_id: UUID) -> str:
    return f"/dashboard/apps/dev/{session_id}"


def _require_developer(actor: User) -> None:
    if actor.is_private_member or not actor.is_email_verified:
        raise HTTPException(status_code=403, detail="A verified standard account is required for live sessions.")
    if settings.CENTRAL_MARKETPLACE_ENABLED and not actor.developer_enabled:
        raise HTTPException(status_code=403, detail="Enable developer access in Settings & CapBAC.")


def _manifest(document: dict) -> ExtensionManifest:
    try:
        manifest = validate_extension_manifest(document, platform_api_version=PLATFORM_API_VERSION)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid manifest: {exc}") from exc
    if not manifest.is_sandbox:
        raise HTTPException(status_code=422, detail='Live sessions run code apps. Use "runtime": {"type": "sandbox"}.')
    return manifest


def _view(session: AppDevSession) -> DevSessionView:
    manifest = ExtensionManifest.model_validate(session.manifest)
    requested = list(manifest.permissions.scopes)
    return DevSessionView(
        id=session.id, workspace_id=session.workspace_id, app_id=manifest.id, name=manifest.name,
        version=manifest.version, revision=session.revision, artifact_digest=session.artifact_digest,
        requested_scopes=requested, approved_scopes=list(session.approved_scopes),
        needs_consent=not set(requested) <= set(session.approved_scopes),
        modules=[DevModule(id=m.id, type=m.type, title=m.title) for m in manifest.modules],
        elements=[element.model_dump(mode="json") for element in manifest.elements],
        expires_at=session.expires_at, path=_path(session.id),
    )


async def _own(db: AsyncSession, actor: User, session_id: UUID, *, lock: bool = False) -> AppDevSession:
    query = select(AppDevSession).where(
        AppDevSession.id == session_id, AppDevSession.user_id == actor.id, AppDevSession.expires_at > _now(),
    )
    session = await db.scalar(query.with_for_update() if lock else query)
    if session is None:
        # Other users' sessions are indistinguishable from missing ones.
        raise HTTPException(status_code=404, detail="Dev session not found or expired.")
    return session


@router.post("", response_model=ResponseEnvelope[DevSessionCreated], status_code=201)
async def create_dev_session(payload: DevSessionCreate, actor: Actor, db: DB):
    _require_developer(actor)
    await AppRegistryService(db).require_workspace_manager(actor, payload.workspace_id)
    manifest = _manifest(payload.manifest)
    now = _now()
    await db.execute(delete(AppDevSession).where(AppDevSession.expires_at <= now))
    existing = await db.scalar(select(AppDevSession).where(
        AppDevSession.user_id == actor.id, AppDevSession.workspace_id == payload.workspace_id,
        AppDevSession.app_key == manifest.id,
    ).with_for_update())
    if existing is None:
        active = await db.scalar(select(func.count()).select_from(AppDevSession).where(AppDevSession.user_id == actor.id))
        if active >= MAX_ACTIVE_SESSIONS:
            raise HTTPException(status_code=429, detail=f"At most {MAX_ACTIVE_SESSIONS} live sessions. Stop one with Ctrl+C or wait for it to expire.")
        existing = AppDevSession(
            user_id=actor.id, workspace_id=payload.workspace_id, app_key=manifest.id, approved_scopes=[],
            revision=0, uploads_in_window=0,
        )
        db.add(existing)
    existing.manifest = manifest.canonical_document()
    existing.updated_at = now
    existing.expires_at = now + SESSION_TTL
    await db.flush()
    return ResponseEnvelope(data=DevSessionCreated(id=existing.id, revision=existing.revision, path=_path(existing.id)))


@router.get("", response_model=ResponseEnvelope[list[DevSessionView]])
async def list_dev_sessions(actor: Actor, db: DB, workspace_id: UUID | None = None):
    query = select(AppDevSession).where(AppDevSession.user_id == actor.id, AppDevSession.expires_at > _now())
    if workspace_id is not None:
        query = query.where(AppDevSession.workspace_id == workspace_id)
    sessions = (await db.scalars(query.order_by(AppDevSession.updated_at.desc()))).all()
    return ResponseEnvelope(data=[_view(session) for session in sessions])


@router.get("/{session_id}", response_model=ResponseEnvelope[DevSessionView])
async def get_dev_session(session_id: UUID, actor: Actor, db: DB):
    return ResponseEnvelope(data=_view(await _own(db, actor, session_id)))


@router.put("/{session_id}/bundle", response_model=ResponseEnvelope[BundleResult])
async def upload_dev_bundle(
    session_id: UUID, request: Request, actor: Actor, db: DB,
    digest: Annotated[str, Header(alias="X-Artifact-SHA256", pattern="^[0-9a-f]{64}$")],
):
    raw = await read_bounded_body(request, "application/zip", MAX_UPLOAD_BYTES)
    _require_developer(actor)
    session = await _own(db, actor, session_id, lock=True)
    now = _now()
    if session.upload_window_start is None or now - session.upload_window_start >= timedelta(hours=1):
        session.upload_window_start, session.uploads_in_window = now, 0
    if session.uploads_in_window >= MAX_UPLOADS_PER_HOUR:
        retry = int((session.upload_window_start + timedelta(hours=1) - now).total_seconds()) + 1
        raise HTTPException(status_code=429, detail="Too many live uploads this hour.", headers={"Retry-After": str(retry)})
    try:
        manifest, verified = await run_in_threadpool(
            verify_package, raw, digest, None, PLATFORM_API_VERSION, allow_app=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if manifest.id != session.app_key:
        raise HTTPException(status_code=422, detail="The package app id differs from this live session.")
    if not manifest.is_sandbox:
        raise HTTPException(status_code=422, detail="Live sessions run code apps only.")
    session.manifest = manifest.canonical_document()
    session.artifact = raw
    session.artifact_digest = verified.digest
    session.revision += 1
    session.uploads_in_window += 1
    session.updated_at = now
    session.expires_at = now + SESSION_TTL
    await db.flush()
    return ResponseEnvelope(data=BundleResult(revision=session.revision, artifact_digest=verified.digest))


@router.post("/{session_id}/consent", response_model=ResponseEnvelope[DevSessionView])
async def approve_dev_session(session_id: UUID, payload: DevSessionConsent, actor: Actor, db: DB):
    session = await _own(db, actor, session_id, lock=True)
    requested = set(ExtensionManifest.model_validate(session.manifest).permissions.scopes)
    if set(payload.approved_scopes) != requested:
        raise HTTPException(status_code=409, detail="Approve exactly the scopes the current build requests.")
    session.approved_scopes = sorted(requested)
    await db.flush()
    return ResponseEnvelope(data=_view(session))


@router.delete("/{session_id}", status_code=204)
async def delete_dev_session(session_id: UUID, actor: Actor, db: DB):
    await db.execute(delete(AppDevSession).where(AppDevSession.id == session_id, AppDevSession.user_id == actor.id))
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/{session_id}/package")
async def dev_package(session_id: UUID, actor: Actor, db: DB):
    session = await _own(db, actor, session_id)
    if session.artifact is None:
        raise HTTPException(status_code=409, detail="No build has been uploaded yet.")
    return Response(content=session.artifact, media_type="application/zip", headers={
        "Cache-Control": "no-store", "X-Artifact-SHA256": session.artifact_digest or "",
        "X-Dev-Revision": str(session.revision),
    })


class DevRecordAccess:
    def __init__(
        self, session_id: UUID, module_id: Slug, collection: Slug, actor: Actor, db: DB, project_id: UUID | None = None,
    ):
        self.session_id, self.module_id, self.collection = session_id, module_id, collection
        self.project_id, self.actor, self.db = project_id, actor, db

    async def resolve(self, *, write: bool = False) -> tuple[AppDevSession, str, bytes, int]:
        session = await _own(self.db, self.actor, self.session_id)
        manifest = ExtensionManifest.model_validate(session.manifest)
        if session.artifact is None or not set(manifest.permissions.scopes) <= set(session.approved_scopes):
            raise HTTPException(status_code=403, detail="Approve this build's permissions first.")
        surface = await DeclarativeHost(self.db).surface(self.actor, session.workspace_id, self.project_id)
        module = next((m for m in manifest.modules if m.id == self.module_id and m.type == surface.kind), None)
        if module is None:
            raise HTTPException(status_code=404, detail="Module not found on this surface.")
        needed = {"storage:read", *(["storage:write"] if write else []), *(["projects:read"] if self.project_id else [])}
        if not needed <= set(session.approved_scopes):
            raise HTTPException(status_code=403, detail="Required module scopes are not granted.")
        if write and not surface.can_write:
            raise HTTPException(status_code=403, detail="Project edit capability is required.")
        declaration = next((c for c in manifest.storage.collections if c.name == self.collection), None)
        if declaration is None:
            raise HTTPException(status_code=404, detail="Collection is not declared by this app.")
        schema = (await run_in_threadpool(load_collection_schemas, session.artifact, {declaration.schemaPath}))[declaration.schemaPath]
        return session, surface.context_key, schema, declaration.schemaVersion

    def query(self, session: AppDevSession, context_key: str):
        return select(AppDevRecord).where(
            AppDevRecord.session_id == session.id, AppDevRecord.collection == self.collection,
            AppDevRecord.context_key == context_key,
        )

    async def save(self, request: Request, record_id: UUID | None = None):
        raw = await read_bounded_body(request, "application/json", MAX_RECORD_BYTES)
        session, context_key, schema, version = await self.resolve(write=True)
        try:
            data, size = validate_record(raw, schema)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        now = _now()
        if record_id is None:
            count = await self.db.scalar(select(func.count()).select_from(AppDevRecord).where(AppDevRecord.session_id == session.id))
            if count >= MAX_RECORDS_PER_SESSION:
                raise HTTPException(status_code=413, detail=f"Live sessions hold at most {MAX_RECORDS_PER_SESSION} records.")
            record = AppDevRecord(
                session_id=session.id, collection=self.collection, context_key=context_key, schema_version=version,
                data=data, size_bytes=size, created_at=now, updated_at=now,
            )
            self.db.add(record)
        else:
            record = await self.db.scalar(self.query(session, context_key).where(AppDevRecord.id == record_id).with_for_update())
            if record is None:
                raise HTTPException(status_code=404, detail="Record not found.")
            record.data, record.size_bytes, record.schema_version, record.updated_at = data, size, version, now
        await self.db.flush()
        return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


RecordAccess = Annotated[DevRecordAccess, Depends()]
RECORDS = "/{session_id}/modules/{module_id}/collections/{collection}/records"


@router.get(RECORDS, response_model=ResponseEnvelope[StorageRecordPage])
async def list_dev_records(access: RecordAccess, after: UUID | None = None, limit: Limit = 50):
    session, context_key, _, _ = await access.resolve()
    query = access.query(session, context_key)
    if after is not None:
        query = query.where(AppDevRecord.id > after)
    rows = (await access.db.scalars(query.order_by(AppDevRecord.id).limit(limit + 1))).all()
    cursor = rows[limit - 1].id if len(rows) > limit else None
    return ResponseEnvelope(data=StorageRecordPage(
        items=[StorageRecordResponse.model_validate(row) for row in rows[:limit]], next_cursor=cursor,
    ))


@router.get(f"{RECORDS}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def get_dev_record(record_id: UUID, access: RecordAccess):
    session, context_key, _, _ = await access.resolve()
    record = await access.db.scalar(access.query(session, context_key).where(AppDevRecord.id == record_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found.")
    return ResponseEnvelope(data=StorageRecordResponse.model_validate(record))


@router.post(RECORDS, response_model=ResponseEnvelope[StorageRecordResponse], status_code=201)
async def create_dev_record(access: RecordAccess, request: Request):
    return await access.save(request)


@router.put(f"{RECORDS}/{{record_id}}", response_model=ResponseEnvelope[StorageRecordResponse])
async def replace_dev_record(record_id: UUID, access: RecordAccess, request: Request):
    return await access.save(request, record_id)


@router.delete(f"{RECORDS}/{{record_id}}", status_code=204)
async def delete_dev_record(record_id: UUID, access: RecordAccess):
    session, context_key, _, _ = await access.resolve(write=True)
    result = await access.db.execute(delete(AppDevRecord).where(
        AppDevRecord.id == record_id, AppDevRecord.session_id == session.id,
        AppDevRecord.collection == access.collection, AppDevRecord.context_key == context_key,
    ))
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Record not found.")
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
