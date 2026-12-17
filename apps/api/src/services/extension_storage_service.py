"""Authorization and transactional quotas for installation-scoped storage."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Select, case, cast, delete, func, literal, or_, select
from sqlalchemy.dialects.postgresql import JSONPATH, aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement
from starlette.concurrency import run_in_threadpool

from src.core.security import generate_secure_token, hash_token_sha256
from src.models.app_registry import RegistryAppArtifact, RegistryAppVersion, WorkspaceAppInstallation
from src.models.extension_storage import ExtensionCollection, ExtensionRecord, ExtensionStorageCredential
from src.models.user import User
from src.schemas.extension_knowledge import KnowledgeHit
from src.schemas.extension_manifest import Collection, CollectionKnowledgeV1, ExtensionManifest
from src.schemas.extension_storage import StorageScope
from src.services.app_artifact import load_collection_schemas
from src.services.app_registry_service import AppRegistryService
from src.services.extension_storage_schema import validate_record

TOKEN_TTL = timedelta(minutes=5)
TOKEN_PREFIX = "void_store_"
TOKEN_PATTERN = re.compile(r"void_store_[A-Za-z0-9_-]{43}")
MAX_CREDENTIALS_PER_WINDOW = 16
MAX_INSTALLATION_RECORDS = 1000
MAX_INSTALLATION_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class StorageContext:
    workspace_id: UUID
    installation_id: UUID
    artifact_id: UUID
    collections: dict[str, Collection]
    context_key: str = ""
    principal: str = ""


def _invalid_credential() -> HTTPException:
    return HTTPException(status_code=401, detail="Invalid or expired storage credential.", headers={"WWW-Authenticate": "Bearer"})


class ExtensionStorageService:
    def __init__(self, db: AsyncSession):
        self.db = db

    @staticmethod
    def _installation_query(workspace_id: UUID, installation_id: UUID) -> Select[tuple[WorkspaceAppInstallation]]:
        return select(WorkspaceAppInstallation).where(
            WorkspaceAppInstallation.workspace_id == workspace_id,
            WorkspaceAppInstallation.id == installation_id,
        )

    async def _managed_installation(
        self, actor: User, workspace_id: UUID, installation_id: UUID
    ) -> WorkspaceAppInstallation:
        await AppRegistryService(self.db).require_workspace_manager(actor, workspace_id)
        installation = await self.db.scalar(
            self._installation_query(workspace_id, installation_id).with_for_update()
        )
        if installation is None:
            raise HTTPException(status_code=404, detail="Installation not found.")
        return installation

    async def _active_artifact(self, installation: WorkspaceAppInstallation) -> RegistryAppArtifact | None:
        if installation.status != "active" or installation.artifact_digest is None:
            return None
        artifact = await self.db.scalar(
            select(RegistryAppArtifact).where(
                RegistryAppArtifact.version_id == installation.version_id,
                RegistryAppArtifact.digest == installation.artifact_digest,
            ).with_for_update(read=True)
        )
        return artifact if artifact is not None and artifact.revoked_at is None else None

    async def _collections(self, version_id: UUID) -> dict[str, Collection]:
        manifest = await self.db.scalar(
            select(RegistryAppVersion.manifest).where(RegistryAppVersion.id == version_id)
        )
        return {
            collection.name: collection
            for collection in ExtensionManifest.model_validate(manifest).storage.collections
        }

    async def _schemas(self, artifact_id: UUID, paths: set[str]) -> dict[str, bytes]:
        payload = await self.db.scalar(
            select(RegistryAppArtifact.payload).where(RegistryAppArtifact.id == artifact_id)
        )
        try:
            if payload is None:
                raise ValueError("Pinned artifact is unavailable.")
            return await run_in_threadpool(load_collection_schemas, payload, paths)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail="The pinned artifact has an unsupported storage schema.") from exc

    @staticmethod
    def _credential_scope(workspace_id: UUID, installation_id: UUID) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
        return (
            ExtensionStorageCredential.workspace_id == workspace_id,
            ExtensionStorageCredential.installation_id == installation_id,
        )

    async def issue(
        self, actor: User, workspace_id: UUID, installation_id: UUID, scopes: list[StorageScope]
    ) -> tuple[ExtensionStorageCredential, str]:
        installation = await self._managed_installation(actor, workspace_id, installation_id)
        artifact = await self._active_artifact(installation)
        if artifact is None:
            raise HTTPException(status_code=409, detail="An active installation with an unrevoked artifact is required.")
        if not set(scopes) <= set(installation.approved_scopes):
            raise HTTPException(status_code=403, detail="Requested storage scopes exceed installation consent.")
        collections = await self._collections(installation.version_id)
        await self._schemas(artifact.id, {collection.schemaPath for collection in collections.values()})

        now = datetime.now(timezone.utc)
        scope = self._credential_scope(workspace_id, installation_id)
        await self.db.execute(delete(ExtensionStorageCredential).where(*scope, ExtensionStorageCredential.expires_at <= now))
        count = await self.db.scalar(select(func.count(ExtensionStorageCredential.id)).where(*scope))
        if count >= MAX_CREDENTIALS_PER_WINDOW:
            raise HTTPException(status_code=429, detail="Storage credential issuance limit reached.")

        token = f"{TOKEN_PREFIX}{generate_secure_token(32)}"
        credential = ExtensionStorageCredential(
            workspace_id=workspace_id, installation_id=installation_id,
            token_hash=hash_token_sha256(token), revision=installation.revision, scopes=sorted(scopes),
            issued_by=actor.id, expires_at=now + TOKEN_TTL,
        )
        self.db.add(credential)
        await self.db.flush()
        return credential, token

    async def revoke(
        self, actor: User, workspace_id: UUID, installation_id: UUID, credential_id: UUID
    ) -> None:
        await self._managed_installation(actor, workspace_id, installation_id)
        credential = await self.db.scalar(select(ExtensionStorageCredential).where(
            *self._credential_scope(workspace_id, installation_id), ExtensionStorageCredential.id == credential_id
        ))
        if credential is None:
            raise HTTPException(status_code=404, detail="Storage credential not found.")
        if credential.revoked_at is None:
            credential.revoked_at = datetime.now(timezone.utc)

    async def authorize(self, token: str, scope: StorageScope) -> StorageContext:
        if TOKEN_PATTERN.fullmatch(token) is None:
            raise _invalid_credential()
        locator = (
            await self.db.execute(
                select(
                    ExtensionStorageCredential.id,
                    ExtensionStorageCredential.workspace_id,
                    ExtensionStorageCredential.installation_id,
                ).where(ExtensionStorageCredential.token_hash == hash_token_sha256(token))
            )
        ).one_or_none()
        if locator is None:
            raise _invalid_credential()
        credential_id, workspace_id, installation_id = locator
        # Lifecycle, credential revocation and quota-changing writes serialize on this row.
        installation = await self.db.scalar(
            self._installation_query(workspace_id, installation_id).with_for_update(read=scope == "storage:read")
        )
        if installation is None:
            raise _invalid_credential()
        artifact = await self._active_artifact(installation)
        credential = await self.db.scalar(select(ExtensionStorageCredential).where(
            *self._credential_scope(workspace_id, installation_id),
            ExtensionStorageCredential.id == credential_id,
        ))
        if (
            artifact is None or credential is None
            or credential.revoked_at is not None or credential.expires_at <= datetime.now(timezone.utc)
            or credential.revision != installation.revision
        ):
            raise _invalid_credential()
        if scope not in credential.scopes or scope not in installation.approved_scopes:
            raise HTTPException(status_code=403, detail="Storage scope is not granted.")
        return StorageContext(workspace_id, installation_id, artifact.id, await self._collections(installation.version_id),
                              principal=f"issuer:{credential.issued_by or credential.id}:{credential.revision}")

    @staticmethod
    def _declaration(context: StorageContext, name: str) -> Collection:
        declaration = context.collections.get(name)
        if declaration is None:
            raise HTTPException(status_code=404, detail="Collection not found.")
        return declaration

    async def _collection(self, context: StorageContext, name: str) -> ExtensionCollection | None:
        self._declaration(context, name)
        return await self.db.scalar(select(ExtensionCollection).where(
            ExtensionCollection.workspace_id == context.workspace_id,
            ExtensionCollection.installation_id == context.installation_id,
            ExtensionCollection.name == name,
        ))

    @staticmethod
    def _record_query(context: StorageContext) -> Select[tuple[ExtensionRecord]]:
        return select(ExtensionRecord).where(
            ExtensionRecord.workspace_id == context.workspace_id,
            ExtensionRecord.installation_id == context.installation_id,
            ExtensionRecord.context_key == context.context_key,
        )

    async def get(self, context: StorageContext, name: str, record_id: UUID) -> ExtensionRecord:
        collection = await self._collection(context, name)
        if collection is not None:
            record = await self.db.scalar(self._record_query(context).where(
                ExtensionRecord.collection_id == collection.id, ExtensionRecord.id == record_id
            ))
            if record is not None:
                return record
        raise HTTPException(status_code=404, detail="Record not found.")

    async def page(
        self, context: StorageContext, name: str, after: UUID | None, limit: int
    ) -> tuple[list[ExtensionRecord], UUID | None]:
        collection = await self._collection(context, name)
        if collection is None:
            return [], None
        query = self._record_query(context).where(ExtensionRecord.collection_id == collection.id)
        if after is not None:
            query = query.where(ExtensionRecord.id > after)
        rows = list(await self.db.scalars(query.order_by(ExtensionRecord.id).limit(limit + 1)))
        cursor = rows[limit - 1].id if len(rows) > limit else None
        return rows[:limit], cursor

    async def count(self, context: StorageContext, name: str) -> int:
        collection = await self._collection(context, name)
        if collection is None:
            return 0
        return await self.db.scalar(
            self._record_query(context).with_only_columns(func.count(ExtensionRecord.id))
            .where(ExtensionRecord.collection_id == collection.id)
        ) or 0

    async def search_knowledge(self, context: StorageContext, name: str, query: str, after: UUID | None, limit: int):
        collection = await self._collection(context, name)
        if collection is None:
            return [], None
        title = func.left(ExtensionRecord.data["title"].astext, 160)
        body = func.left(ExtensionRecord.data["body"].astext, 2000)
        literal = func.lower(query)
        stmt = self._record_query(context).with_only_columns(ExtensionRecord.id, ExtensionRecord.updated_at, title, body).where(
            ExtensionRecord.collection_id == collection.id,
            func.jsonb_typeof(ExtensionRecord.data["title"]) == "string",
            func.jsonb_typeof(ExtensionRecord.data["body"]) == "string",
            or_(func.strpos(func.lower(title), literal) > 0, func.strpos(func.lower(body), literal) > 0),
        )
        if after is not None:
            stmt = stmt.where(ExtensionRecord.id > after)
        rows = (await self.db.execute(stmt.order_by(ExtensionRecord.id).limit(limit + 1))).all()
        return rows[:limit], rows[limit - 1][0] if len(rows) > limit else None

    async def project_knowledge(
        self, context: StorageContext, name: str, projection: CollectionKnowledgeV1, limit: int,
        *, terms: list[str] | None = None, record_ids: list[UUID] | None = None,
    ) -> list[KnowledgeHit]:
        if not terms and not record_ids:
            return []
        collection = await self._collection(context, name)
        if collection is None:
            return []

        title_field = ExtensionRecord.data[projection.titleField]
        text_field = ExtensionRecord.data[projection.textField]
        title = func.left(title_field.astext, 160)
        if projection.listItemField is None:
            text = case((func.jsonb_typeof(text_field) == "string", text_field.astext), else_="")
        else:
            # Field names are validated identifiers. The path is passed as a SQL parameter.
            path = f'lax $[*]."{projection.listItemField}" ? (@.type() == "string")'
            matches = func.jsonb_path_query_array(text_field, cast(path, JSONPATH))
            texts = (
                func.jsonb_array_elements_text(matches)
                .table_valued("value", with_ordinality="position")
                .render_derived()
            )
            joined = select(func.string_agg(
                texts.c.value, aggregate_order_by(literal("\n"), texts.c.position),
            )).where(func.btrim(texts.c.value) != "").scalar_subquery()
            text = case((func.jsonb_typeof(text_field) == "array", func.coalesce(joined, "")), else_="")
        excerpt = func.left(text, 750)
        query = self._record_query(context).with_only_columns(
            ExtensionRecord.id, ExtensionRecord.updated_at, title, excerpt,
        ).where(
            ExtensionRecord.collection_id == collection.id,
            func.jsonb_typeof(title_field) == "string",
        )
        if projection.eligibleField is not None:
            query = query.where(ExtensionRecord.data[projection.eligibleField] == func.to_jsonb(literal(True)))
        if terms:
            score = literal(0)
            for term in terms:
                score += case((func.strpos(func.lower(title), term) > 0, 3), else_=0)
                score += case((func.strpos(func.lower(excerpt), term) > 0, 1), else_=0)
            query = query.where(score > 0).order_by(score.desc())
        if record_ids is not None:
            query = query.where(ExtensionRecord.id.in_(record_ids))
        rows = (await self.db.execute(query.order_by(ExtensionRecord.id).limit(limit))).all()
        return [KnowledgeHit(record_id=id_, updated_at=updated, title=title, body=body)
                for id_, updated, title, body in rows]

    async def usage(self, context: StorageContext, document=None):
        document = document or await self.db.scalar(select(RegistryAppVersion.manifest).join(
            RegistryAppArtifact, RegistryAppArtifact.version_id == RegistryAppVersion.id
        ).where(RegistryAppArtifact.id == context.artifact_id))
        limits = document["storage"].get("quota") or {"records": MAX_INSTALLATION_RECORDS, "bytes": MAX_INSTALLATION_BYTES}
        count, used = (await self.db.execute(select(func.count(), func.coalesce(func.sum(ExtensionRecord.size_bytes), 0))
            .where(ExtensionRecord.workspace_id == context.workspace_id, ExtensionRecord.installation_id == context.installation_id))).one()
        return {"limits": limits, "used": {"records": count, "bytes": used}}

    async def create_many(self, context: StorageContext, name: str, payloads: list[bytes]):
        """Create a homogeneous batch under the caller's installation lock.

        Child mappings require per-record parent checks and use the regular save path.
        """
        declaration = self._declaration(context, name)
        document = await self.db.scalar(select(RegistryAppVersion.manifest).join(
            RegistryAppArtifact, RegistryAppArtifact.version_id == RegistryAppVersion.id
        ).where(RegistryAppArtifact.id == context.artifact_id))
        if any(m["collection"] == name and m.get("parentCollection") for m in document.get("elements", [])):
            return [await self.save(context, name, raw) for raw in payloads]
        schema = (await self._schemas(context.artifact_id, {declaration.schemaPath}))[declaration.schemaPath]
        try:
            validated = await run_in_threadpool(lambda: [validate_record(raw, schema) for raw in payloads])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        usage = await self.usage(context, document)
        used, limits = usage["used"], usage["limits"]
        if (used["records"] + len(validated) > limits["records"]
                or used["bytes"] + sum(size for _, size in validated) > limits["bytes"]):
            raise HTTPException(409, "Installation storage quota exceeded.")
        collection = await self._collection(context, name)
        if collection is None:
            collection = ExtensionCollection(workspace_id=context.workspace_id,
                                             installation_id=context.installation_id, name=name)
            self.db.add(collection)
            await self.db.flush()
        records = [ExtensionRecord(
            workspace_id=context.workspace_id, installation_id=context.installation_id,
            collection_id=collection.id, context_key=context.context_key, schema_version=declaration.schemaVersion,
            data=data, size_bytes=size, updated_at=datetime.now(timezone.utc),
        ) for data, size in validated]
        self.db.add_all(records)
        await self.db.flush()
        return records

    async def save(
        self, context: StorageContext, name: str, raw: bytes, record_id: UUID | None = None, *, reserved_id: UUID | None = None
    ) -> ExtensionRecord:
        declaration = self._declaration(context, name)
        record = await self.get(context, name, record_id) if record_id is not None else None
        schema = (await self._schemas(context.artifact_id, {declaration.schemaPath}))[declaration.schemaPath]
        try:
            data, size = await run_in_threadpool(validate_record, raw, schema)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        parent_id = None
        document = await self.db.scalar(select(RegistryAppVersion.manifest).join(
            RegistryAppArtifact, RegistryAppArtifact.version_id == RegistryAppVersion.id
        ).where(RegistryAppArtifact.id == context.artifact_id))
        if context.context_key == "workspace" or context.context_key.startswith("project:"):
            kind = "workspace.page" if context.context_key == "workspace" else "project.tab"
            modules = {m["id"] for m in document["modules"] if m["type"] == kind}
            for mapping in document.get("elements", []):
                if mapping["collection"] != name or mapping["moduleId"] not in modules:
                    continue
                flag = mapping.get("publishedField")
                if flag and record and record.data.get(flag) is True and data.get(flag) is not True:
                    from src.models.lattice import references
                    await self.db.execute(references.delete().where(
                        references.c.workspace_id == context.workspace_id,
                        or_(references.c.record_id == record.id,
                            (references.c.target_kind == "record") & (references.c.target_id == record.id)),
                    ))
                if not mapping.get("parentCollection"):
                    continue
                try:
                    parent_id = UUID(str(data.get("parentId")))
                except ValueError as exc:
                    raise HTTPException(422, "A child needs a parentId UUID") from exc
                parent = await self.db.scalar(self._record_query(context).join(ExtensionCollection,
                    ExtensionCollection.id == ExtensionRecord.collection_id).where(
                        ExtensionCollection.name == mapping["parentCollection"], ExtensionRecord.id == parent_id,
                        ExtensionRecord.parent_id.is_(None)).with_for_update(of=ExtensionRecord))
                if parent is None or (record and record.parent_id != parent_id):
                    raise HTTPException(409, "Invalid or changed parent")
        if record and record.parent_id != parent_id:
            raise HTTPException(409, "Changing entity ownership is not supported")
        report = await self.usage(context, document)
        limits, used = report["limits"], report["used"]
        if (record is None and used["records"] >= limits["records"]) or (
            used["bytes"] - (record.size_bytes if record is not None else 0) + size > limits["bytes"]
        ):
            raise HTTPException(status_code=409, detail="Installation storage quota exceeded.")

        now = datetime.now(timezone.utc)
        if record is None:
            collection = await self._collection(context, name)
            if collection is None:
                collection = ExtensionCollection(
                    workspace_id=context.workspace_id, installation_id=context.installation_id, name=name
                )
                self.db.add(collection)
                await self.db.flush()
            record = ExtensionRecord(
                workspace_id=context.workspace_id, installation_id=context.installation_id,
                parent_id=parent_id, collection_id=collection.id, context_key=context.context_key, schema_version=declaration.schemaVersion,
                data=data, size_bytes=size, updated_at=now,
            )
            if reserved_id is not None:
                record.id = reserved_id
            self.db.add(record)
        else:
            record.revision += 1
            record.data = data
            record.size_bytes = size
            record.updated_at = now
        await self.db.flush()
        return record

    async def remove(self, context: StorageContext, name: str, record_id: UUID) -> None:
        record = await self.get(context, name, record_id)
        await self.db.delete(record)
        await self.db.flush()
        populated = await self.db.scalar(select(
            select(ExtensionRecord.id).where(
                ExtensionRecord.workspace_id == context.workspace_id,
                ExtensionRecord.installation_id == context.installation_id,
                ExtensionRecord.collection_id == record.collection_id,
            ).exists()
        ))
        if not populated:
            await self.db.execute(delete(ExtensionCollection).where(
                ExtensionCollection.workspace_id == context.workspace_id,
                ExtensionCollection.installation_id == context.installation_id,
                ExtensionCollection.id == record.collection_id,
            ))
