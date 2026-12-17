"""One interpreter for authorized host, credential and tool commands. Never executes app code."""
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError, model_validator
from sqlalchemy import delete, func, select, tuple_

from src.models.extension_storage import ExtensionCollection, ExtensionRecord as Record, receipts
from src.schemas.extension_manifest import Slug
from src.schemas.extension_storage import StorageRecordResponse
from src.services.extension_storage_schema import canonical_json, json_object


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Mutation(Strict):
    op: Literal["create", "replace", "remove"]
    collection: Slug
    id: UUID | None = None
    revision: int | None = Field(None, strict=True, ge=1, le=2**53-1)
    data: dict[str, JsonValue] | None = None

    @model_validator(mode="after")
    def valid(self):
        if (self.id is None) != (self.op == "create") or (self.revision is None) != (self.op == "create"):
            raise ValueError("Replace and remove require a record id and revision")
        if (self.data is None) != (self.op == "remove"):
            raise ValueError("Create and replace require record data")
        return self


class Batch(Strict):
    op: Literal["batch"]
    key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,96}$")
    changes: list[Mutation] = Field(min_length=1, max_length=32)
    dryRun: bool = Field(False, strict=True)


class Query(Strict):
    op: Literal["query"]
    collection: Slug
    where: dict[str, str | int | bool] = Field(default_factory=dict, max_length=4)
    sort: Literal["updated", "-updated", "id", "-id"] = "id"
    after: UUID | None = None
    limit: int = Field(20, ge=1, le=50, strict=True)


class Get(Strict):
    op: Literal["get"]
    collection: Slug
    id: UUID


class Quota(Strict):
    op: Literal["quota"]


def parse_command(raw):
    try:
        if len(raw) > 262144:
            raise HTTPException(413, "Command exceeds 256 KiB")
        value = json_object(raw)
        canonical_json(value)  # reject non-finite numbers before reaching SQL
        cls = {"batch": Batch, "query": Query, "quota": Quota, "get": Get}.get(value.get("op"))
        if cls:
            return cls.model_validate(value)
    except (ValueError, TypeError, ValidationError):
        pass
    raise HTTPException(422, "Invalid storage command")


def serialize(record):
    return StorageRecordResponse.model_validate(record).model_dump(mode="json")


async def query_page(service, ctx, cmd):
    declared = service._declaration(ctx, cmd.collection)
    if not set(cmd.where) <= set(declared.indexes or []):
        raise HTTPException(422, "Filter requires declared indexes")
    collection = await service._collection(ctx, cmd.collection)
    if not collection:
        return {"items": [], "next_cursor": None}
    q = service._record_query(ctx).where(Record.collection_id == collection.id)
    if cmd.where:
        q = q.where(Record.data.contains(cmd.where))
    reverse = cmd.sort.startswith("-")
    fields = [Record.updated_at, Record.id] if cmd.sort.endswith("updated") else [Record.id]
    if cmd.after:
        anchor = await service.db.scalar(q.where(Record.id == cmd.after))
        if not anchor:
            raise HTTPException(409, "Cursor unavailable")
        key = tuple_(*fields)
        values = tuple_(*(getattr(anchor, f.key) for f in fields))
        q = q.where(key < values if reverse else key > values)
    q = q.order_by(*(f.desc() if reverse else f.asc() for f in fields)).limit(cmd.limit + 1)
    rows = (await service.db.scalars(q)).all()
    return {"items": [serialize(r) for r in rows[:cmd.limit]],
            "next_cursor": str(rows[cmd.limit-1].id) if len(rows) > cmd.limit else None}


async def remove_many(service, ctx, changes):
    """Verify every target under lock before deleting any. Caller holds the installation lock."""
    db = service.db
    ids = [c.id for c in changes]
    for change in changes:
        service._declaration(ctx, change.collection)
    collection = ExtensionCollection
    rows = await db.execute(service._record_query(ctx)
        .with_only_columns(Record.id, Record.revision, Record.collection_id, collection.name)
        .join(collection, collection.id == Record.collection_id)
        .where(Record.id.in_(ids), collection.workspace_id == ctx.workspace_id,
               collection.installation_id == ctx.installation_id)
        .order_by(Record.id).with_for_update(of=Record))
    targets = {row.id: row for row in rows}
    for change in changes:
        row = targets.get(change.id)
        if not row or row.name != change.collection:
            raise HTTPException(404, "Record not found")
        if row.revision != change.revision:
            raise HTTPException(409, "Record revision conflict")
    await db.execute(delete(Record).where(
        Record.workspace_id == ctx.workspace_id, Record.installation_id == ctx.installation_id,
        Record.context_key == ctx.context_key, Record.id.in_(ids)))
    # Collections can be shared by multiple project partitions.
    await db.execute(delete(collection).where(
        collection.workspace_id == ctx.workspace_id, collection.installation_id == ctx.installation_id,
        collection.id.in_({r.collection_id for r in targets.values()}),
        ~select(Record.id).where(Record.collection_id == collection.id).exists()
    ).execution_options(synchronize_session=False))
    return [{"id": str(i), "removed": True} for i in ids]


async def execute(service, ctx, cmd, principal, *, planner=None):
    """Caller resolves consent first, holding the installation write lock for batches."""
    if isinstance(cmd, Quota):
        return await service.usage(ctx)
    if isinstance(cmd, Query):
        return await query_page(service, ctx, cmd)
    if isinstance(cmd, Get):
        return serialize(await service.get(ctx, cmd.collection, cmd.id))
    db = service.db
    scope = receipts.c.installation_id == ctx.installation_id
    key = sha256(canonical_json([str(ctx.workspace_id), str(ctx.artifact_id), ctx.context_key, principal, cmd.key])).hexdigest()
    digest = sha256(canonical_json(cmd.model_dump(mode="json"))).hexdigest()
    now = await db.scalar(select(func.clock_timestamp()))
    if not cmd.dryRun:
        await db.execute(delete(receipts).where(scope, receipts.c.expires_at <= now))
        prior = (await db.execute(select(receipts).where(scope, receipts.c.key_hash == key))).first()
        if prior:
            if prior.fingerprint != digest:
                raise HTTPException(409, "Idempotency key already used for a different command")
            return prior.result
        if await db.scalar(select(func.count()).select_from(receipts).where(scope)) >= 4096:
            raise HTTPException(429, "Retry ledger full")
    async with db.begin_nested() as sp:
        results = []
        if planner:
            changes, reserved, output = await planner()
        else:
            changes = cmd.changes
        if not planner and len(changes) > 1 and all(c.op == "create" and c.collection == changes[0].collection for c in changes):
            rows = await service.create_many(ctx, changes[0].collection, [canonical_json(c.data) for c in changes])
            results = [{"id": str(row.id), "revision": row.revision} for row in rows]
            changes = []
        elif len(changes) > 1 and all(c.op == "remove" for c in changes) and len({c.id for c in changes}) == len(changes):
            results = await remove_many(service, ctx, changes)
            changes = []
        for change in changes:
            if change.id:
                # Re-fetch under a row lock even if an earlier read is in the identity map.
                row = await db.scalar(service._record_query(ctx).where(Record.id == change.id)
                                      .with_for_update().execution_options(populate_existing=True))
                if not row:
                    raise HTTPException(404, "Record not found")
                await service.get(ctx, change.collection, change.id)
                if row.revision != change.revision:
                    raise HTTPException(409, "Record revision conflict")
            if change.op == "remove":
                await service.remove(ctx, change.collection, change.id)
                results.append({"id": str(change.id), "removed": True})
            else:
                allocated = reserved[len(results)] if planner and change.op == "create" else None
                saved = await service.save(ctx, change.collection, canonical_json(change.data), change.id,
                                           reserved_id=allocated)
                results.append({"id": str(saved.id), "revision": saved.revision})
        result = {"changes": results, "dryRun": cmd.dryRun}
        if planner:
            result["output"] = output
        if cmd.dryRun:
            await sp.rollback()
        else:
            await db.execute(receipts.insert().values(installation_id=ctx.installation_id, key_hash=key,
                fingerprint=digest, result=result, expires_at=now + timedelta(hours=24)))
        return result


async def module_command(access, cmd, channel="frame"):
    write = isinstance(cmd, Batch)
    first = cmd.changes[0].collection if write else getattr(cmd, "collection", None)
    module = await access.resolve(collection=first, write=write)
    if "storage:read" not in module.manifest.permissions.scopes:
        raise HTTPException(403, "Storage read permission required")
    ctx = replace(module.storage, collections={c.name:c for c in module.manifest.storage.collections})
    return await execute(access.storage, ctx, cmd, [channel, str(access.actor.id), access.module_id, access.revision])
