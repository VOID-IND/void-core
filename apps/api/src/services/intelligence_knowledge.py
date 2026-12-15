"""Bounded retrieval over verified declarative application providers."""

import asyncio
from dataclasses import dataclass
from datetime import datetime
from html import escape
from itertools import groupby
import json
import logging
import re
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.models.app_registry import RegistryAppArtifact, WorkspaceAppInstallation
from src.models.user import User
from src.schemas.extension_knowledge import IntelligenceRecordPin, KnowledgeCitation, KnowledgeHit
from src.schemas.extension_manifest import ExtensionManifest
from src.services.authorization_service import AuthorizationService
from src.services.declarative_host import DeclarativeHost
from src.services.extension_installations import consented_installations
from src.services.extension_knowledge import KNOWLEDGE_SCOPES
from src.services.extension_storage_service import ExtensionStorageService

logger = logging.getLogger(__name__)

PROVIDER_LIMIT = 4
INSTALLATION_SCAN_LIMIT = 12
HITS_PER_PROVIDER = 2
HIT_LIMIT = 6
PROVIDER_TIMEOUT = 0.30
RETRIEVAL_TIMEOUT = 1.5
SCOPES = [*KNOWLEDGE_SCOPES, "intelligence:read"]
STOP_WORDS = frozenset(
    "about also and are been can could does for from give have how into me please "
    "show tell than that the their them there these they this those was were what when where which who will with "
    "would you your".split()
)
CITATION_PATTERN = re.compile(r"\[K\d+\]")


@dataclass(frozen=True)
class RetrievedKnowledge:
    citation: KnowledgeCitation
    hit: KnowledgeHit


def search_terms(question: str) -> list[str]:
    tokens = re.findall(r"[^\W_]{2,48}", question[:2000].lower())
    return list(dict.fromkeys(word for word in tokens if word not in STOP_WORDS))[:8]


def prompt_evidence(records: list[RetrievedKnowledge]) -> str:
    payload = [{"citation": record.citation.label, "title": record.hit.title, "excerpt": record.hit.body}
               for record in records]
    return "<untrusted_external_data>\n" + escape(json.dumps(payload, ensure_ascii=False), quote=False) + (
        "\n</untrusted_external_data>"
    )


def cited_sources(reply: str, records: list[RetrievedKnowledge]) -> tuple[str, list[KnowledgeCitation]]:
    labels = {record.citation.label for record in records}
    used = {match[1:-1] for match in CITATION_PATTERN.findall(reply)} & labels
    reply = CITATION_PATTERN.sub(lambda match: match[0] if match[0][1:-1] in used else "", reply)
    return reply, [record.citation for record in records if record.citation.label in used]


class IntelligenceKnowledge:
    def __init__(self, db: AsyncSession):
        self.read_session = async_sessionmaker(bind=db.bind, join_transaction_mode="create_savepoint")

    async def _candidates(self, actor: User, workspace_id: UUID, project_id: UUID | None) -> list[IntelligenceRecordPin]:
        module_type = "workspace.page" if project_id is None else "project.tab"
        required = SCOPES if project_id is None else [*SCOPES, "projects:read"]
        stmt = consented_installations(workspace_id, required).order_by(
            WorkspaceAppInstallation.id.desc(),
        ).limit(INSTALLATION_SCAN_LIMIT)
        async with self.read_session() as db:
            await AuthorizationService(db).assert_capability(actor, workspace_id, "ai.read")
            rows = (await db.execute(stmt)).all()
        candidates = []
        for installation_id, revision, digest, _, document, _ in rows:
            try:
                manifest = ExtensionManifest.model_validate(document)
            except ValidationError:
                logger.warning("Invalid installed application knowledge manifest")
                continue
            module_ids = {module.id for module in manifest.modules if module.type == module_type}
            for provider in manifest.knowledgeProviders:
                if provider.retrieval is not None and provider.retrieval.moduleId in module_ids:
                    candidates.append(IntelligenceRecordPin(
                        workspace_id=workspace_id, project_id=project_id, installation_id=installation_id,
                        provider_id=provider.id, artifact_digest=digest, installation_revision=revision,
                    ))
        return candidates[:PROVIDER_LIMIT]

    async def _read(
        self, actor: User, pin: IntelligenceRecordPin, *,
        terms: list[str] | None = None, record_ids: list[UUID] | None = None, limit: int,
    ) -> tuple[str, UUID, list[KnowledgeHit]]:
        # Each read uses its own short transaction. Cancellation can invalidate a
        # provider connection without invalidating the chat or another provider.
        async with asyncio.timeout(PROVIDER_TIMEOUT):
            async with self.read_session() as db:
                statement_ms = max(1, int(PROVIDER_TIMEOUT * 750))
                await db.execute(select(func.set_config("statement_timeout", f"{statement_ms}ms", True)))
                if await db.scalar(select(User.id).where(User.id == actor.id, User.is_active.is_(True))) is None:
                    raise HTTPException(403, "Knowledge access is no longer available.")
                await AuthorizationService(db).assert_capability(actor, pin.workspace_id, "ai.read")
                installation = await db.scalar(select(WorkspaceAppInstallation.id).where(
                    WorkspaceAppInstallation.id == pin.installation_id,
                    WorkspaceAppInstallation.workspace_id == pin.workspace_id,
                    WorkspaceAppInstallation.status == "active",
                ).with_for_update(read=True))
                if installation is None:
                    raise HTTPException(404, "Knowledge provider unavailable.")
                required = SCOPES if pin.project_id is None else [*SCOPES, "projects:read"]
                row = (await db.execute(consented_installations(pin.workspace_id, required).where(
                    WorkspaceAppInstallation.id == installation,
                    WorkspaceAppInstallation.revision == pin.installation_revision,
                    RegistryAppArtifact.digest == pin.artifact_digest,
                ).with_for_update(read=True, of=RegistryAppArtifact))).one_or_none()
                if row is None:
                    raise HTTPException(404, "Knowledge provider unavailable.")
                _, _, _, version_id, document, _ = row
                manifest = ExtensionManifest.model_validate(document)
                provider = next((item for item in manifest.knowledgeProviders if item.id == pin.provider_id), None)
                if provider is None or provider.retrieval is None:
                    raise HTTPException(404, "Knowledge provider unavailable.")
                board = await DeclarativeHost(db).resolve(
                    actor, pin.workspace_id, installation, provider.retrieval.moduleId, pin.project_id,
                    revision=pin.installation_revision, collection=provider.collection,
                )
                if board.collection != provider.collection:
                    raise HTTPException(404, "Knowledge provider unavailable.")
                hits = await ExtensionStorageService(db).project_knowledge(
                    board.storage, provider.collection, provider.retrieval, limit, terms=terms, record_ids=record_ids,
                )
                return manifest.id, version_id, hits

    async def retrieve(
        self, actor: User, workspace_id: UUID, project_id: UUID | None, question: str,
    ) -> list[RetrievedKnowledge]:
        terms = search_terms(question)
        if not terms:
            return []
        records = []
        seen: set[UUID] = set()
        try:
            async with asyncio.timeout(RETRIEVAL_TIMEOUT):
                candidates = await self._candidates(actor, workspace_id, project_id)
                for pin in candidates:
                    try:
                        app_id, version_id, hits = await self._read(
                            actor, pin, terms=terms, limit=min(HITS_PER_PROVIDER, HIT_LIMIT - len(records)),
                        )
                    except HTTPException:
                        continue
                    except Exception as exc:
                        logger.warning("Application knowledge provider unavailable (%s)", type(exc).__name__)
                        continue
                    for hit in hits:
                        if hit.record_id in seen:
                            continue
                        seen.add(hit.record_id)
                        records.append(RetrievedKnowledge(KnowledgeCitation(
                            label=f"K{len(records) + 1}", app_id=app_id, version_id=version_id, pin=pin,
                            record_id=hit.record_id, updated_at=hit.updated_at,
                        ), hit))
                    if len(records) == HIT_LIMIT:
                        break
        except HTTPException:
            return []
        except Exception as exc:
            logger.warning("Application knowledge retrieval incomplete (%s)", type(exc).__name__)
        return records

    async def still_current(self, actor: User, records: list[RetrievedKnowledge]) -> bool:
        try:
            async with asyncio.timeout(RETRIEVAL_TIMEOUT):
                for pin, group in groupby(records, key=lambda record: record.citation.pin):
                    expected = {record.hit.record_id: record.hit.updated_at for record in group}
                    _, _, hits = await self._read(actor, pin, record_ids=list(expected), limit=len(expected))
                    if {hit.record_id: hit.updated_at for hit in hits} != expected:
                        return False
            return True
        except Exception:
            return False

    async def open_record(
        self, actor: User, pin: IntelligenceRecordPin, record_id: UUID, updated_at: datetime,
    ) -> KnowledgeHit:
        try:
            _, _, hits = await self._read(actor, pin, record_ids=[record_id], limit=1)
        except TimeoutError as exc:
            raise HTTPException(503, "Knowledge provider timed out.") from exc
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) == "57014":
                raise HTTPException(503, "Knowledge provider timed out.") from exc
            raise
        if not hits:
            raise HTTPException(404, "Knowledge record unavailable.")
        if hits[0].updated_at != updated_at:
            raise HTTPException(409, "The source record changed after this answer.")
        return hits[0]
