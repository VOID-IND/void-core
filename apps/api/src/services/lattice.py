"""Bounded VEP v1 projection. Edges are always derived from their owning store."""
from uuid import UUID
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text, literal, func, union_all, column, cast, String, case, and_, or_, true
from sqlalchemy.dialects.postgresql import JSONB, ARRAY, UUID as PG_UUID
from sqlalchemy import any_, bindparam
from src.models.lattice import references
from src.models.task import TaskAssignee
from src.models.access_grant import ResourceAccessGrant as Grant
from src.services.authorization_service import AuthorizationService, ROLE_CAPABILITIES, RESOURCE_ROLE_CAPABILITIES
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.core.config import settings
from src.models.app_registry import RegistryAppArtifact, WorkspaceAppInstallation
from src.models.competition import Competition, ProjectCompetitionRelation
from src.models.extension_storage import ExtensionRecord, ExtensionCollection
from src.models.project import Project
from src.models.research import Research
from src.models.task import Task, TaskDependency
from src.models.workspace import Workspace
from src.models.scheduling import CalendarEvent
from src.models.ingestion import SourceRecord
from src.services.extension_installations import consented_installations
from src.services.task_service import TaskService

CORE = {
    "project": (Project, Project.name, "project"),
    "research": (Research, Research.title, "document"),
    "competition": (Competition, Competition.name, "event"),
    "calendar": (CalendarEvent, CalendarEvent.title, "event"),
    "task": (Task, Task.title, "task"),
}
# Source, destination, owner of the relationship.
PORTS = {
    "research_project": ("research", "project", "project_id"),
    "research_event": ("research", "competition", "competition_id"),
    "depends_on": ("task", "task", "dependency"),
    **{"references_"+kind: ("record",kind,"reference") for kind in ("task","competition","calendar","record")},
    "references_project": ("record", "project", "reference"),
    "references_research": ("record", "research", "reference"),
}


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: UUID
    port: Literal["research_project", "research_event", "depends_on", "references_project", "references_research", "references_task", "references_calendar", "references_competition", "references_record"]
    previous: UUID | None
    target: UUID | None


async def authorize(db, actor, workspace_id, write=False):
    auth = AuthorizationService(db)
    await auth.assert_capability(actor, workspace_id, "workspace.read")
    if write:
        await db.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    role = await auth.get_workspace_role(actor.id, workspace_id)
    if not role:
        raise HTTPException(403, "Workspace unavailable")
    return role


def projection(db, actor, workspace, role, core_only=False):
    """Filter before pagination. Both sides of every edge join this same permission set."""
    auth = AuthorizationService(db)
    manager = role in ("owner", "admin", "co_owner")

    def readable(kind, column):
        return auth.resource_read_filter(actor.id, workspace, role, kind, column)

    def writable(kind, column, capability):
        if capability in ROLE_CAPABILITIES.get(role, set()):
            return literal(True)
        roles = [r for r, permissions in RESOURCE_ROLE_CAPABILITIES.items() if capability in permissions]
        return select(Grant.id).where(
            Grant.workspace_id == workspace, Grant.user_id == actor.id, Grant.resource_type == kind,
            Grant.resource_id == column, Grant.role.in_(roles)).exists()

    parts = []
    for kind, (model, title, primitive) in CORE.items():
        conditions = [model.workspace_id == workspace]
        edit = literal(False)
        if model == Task:
            conditions.append(or_(Task.created_by == actor.id,
                                  Task.id.in_(select(TaskAssignee.task_id).where(TaskAssignee.user_id == actor.id)),
                                  readable("project", Task.project_id), readable("competition", Task.competition_id)))
            edit = writable("project", Task.project_id, "task.update")
        elif model != CalendarEvent:
            conditions.extend([model.is_deleted.is_(False), readable(kind, model.id)])
            if model == Research:
                edit = writable(kind, model.id, "research.update")
        parts.append(select(model.id.label("id"), literal(kind).label("kind"), title.label("title"),
                            model.updated_at.label("updated"), edit.label("editable"),
                            func.jsonb_build_object(literal("primitive"), literal(primitive),
                                                    literal("type"), literal("void."+kind)).label("meta"))
                     .where(*conditions))
    parts.append(select(SourceRecord.id, literal("source"), func.coalesce(SourceRecord.source_title, "Competition source"),
                        SourceRecord.retrieved_at, literal(False),
                        func.jsonb_build_object(literal("primitive"), literal("document"),
                                                literal("type"), literal("void.source")))
                 .join(Competition, Competition.id == SourceRecord.competition_id)
                 .where(SourceRecord.workspace_id == workspace, SourceRecord.status == "applied",
                        Competition.workspace_id == workspace, Competition.is_deleted.is_(False),
                        readable("competition", Competition.id)))
    if settings.PRIVATE_APP_REGISTRY_ENABLED and not core_only:
        releases = consented_installations(workspace, ["storage:read", "lattice:read"]).subquery()
        manifest = releases.c.manifest
        mapping = func.jsonb_array_elements(manifest["elements"]).table_valued(column("value", JSONB)).lateral()
        module = func.jsonb_array_elements(manifest["modules"]).table_valued(column("value", JSONB)).lateral()
        spec = mapping.c.value
        record = ExtensionRecord
        parent = aliased(ExtensionRecord)
        # Reversible trash is a projection filter. Preserve identities and references until purge.
        def in_trash(row):
            return and_(row.data.contains({"state": "trashed"}),
                        func.jsonb_typeof(row.data["trashedAt"]) == "string").is_(True)

        title = record.data.op("->>", return_type=String)(spec["titleField"].astext)
        project = module.c.value["type"].astext == "project.tab"
        can_manage = manager and not actor.is_private_member
        parts.append(select(record.id, literal("record"), func.left(title, 160), record.updated_at,
                            case((project, writable("project", Project.id, "project.update")), else_=can_manage),
                            func.jsonb_build_object(
                                literal("primitive"), spec["primitive"].astext,
                                literal("type"), manifest["id"].astext + "." + spec["type"].astext,
                                literal("ports"), spec["ports"], literal("parent"), record.parent_id,
                                literal("installation"), releases.c.id, literal("module"), spec["moduleId"].astext,
                                literal("project"), Project.id, literal("digest"), releases.c.digest,
                                literal("revision"), releases.c.revision))
                     .select_from(releases).join(mapping, true()).join(module, module.c.value["id"].astext == spec["moduleId"].astext)
                     .join(ExtensionCollection, and_(ExtensionCollection.installation_id == releases.c.id,
                                                    ExtensionCollection.name == spec["collection"].astext,
                                                    ExtensionCollection.workspace_id == workspace))
                     .join(record, and_(record.collection_id == ExtensionCollection.id,
                                        record.workspace_id == workspace, record.installation_id == releases.c.id))
                     .outerjoin(parent, and_(parent.id == record.parent_id,
                                              parent.workspace_id == workspace,
                                              parent.installation_id == record.installation_id,
                                              parent.context_key == record.context_key))
                     .outerjoin(Project, and_(record.context_key == literal("project:") + cast(Project.id, String),
                                              Project.workspace_id == workspace, Project.is_deleted.is_(False)))
                     .where(or_(and_(project, Project.id.is_not(None), readable("project", Project.id)),
                                and_(module.c.value["type"].astext == "workspace.page",
                                     record.context_key == "workspace", can_manage)),
                            ~in_trash(record),
                            or_(record.parent_id.is_(None), and_(parent.id.is_not(None), ~in_trash(parent))),
                            func.jsonb_typeof(record.data.op("->")(spec["titleField"].astext)) == "string",
                            or_(spec["publishedField"].astext.is_(None),
                                record.data.op("->")(spec["publishedField"].astext) == func.to_jsonb(literal(True))),
                            spec["parentCollection"].astext.is_not(None) == record.parent_id.is_not(None),
                            func.length(func.trim(title)) > 0))
    return union_all(*parts).cte("visible_elements")


def relationships(workspace, core_only):
    def edge(source, target, port):
        return select(source.label("source"), target.label("target"), literal(port).label("port"))

    links = []
    for model, prefix in ((Research, "research"), (Task, "task")):
        for field, suffix in ((model.project_id, "project"), (model.competition_id, "event")):
            links.append(edge(model.id, field, prefix+"_"+suffix).where(model.workspace_id == workspace))
    links.extend([
        edge(Task.id, Task.parent_task_id, "task_parent").where(Task.workspace_id == workspace),
        edge(TaskDependency.dependent_task_id, TaskDependency.prerequisite_task_id, "depends_on"),
        edge(ProjectCompetitionRelation.project_id, ProjectCompetitionRelation.competition_id, "project_event"),
        edge(SourceRecord.id, SourceRecord.competition_id, "evidence_for").where(SourceRecord.workspace_id == workspace),
    ])
    if not core_only:
        links.append(select(references.c.record_id, references.c.target_id, literal("references_")+references.c.target_kind)
                     .where(references.c.workspace_id == workspace))
        links.append(edge(ExtensionRecord.id, ExtensionRecord.parent_id, "child_of").where(
            ExtensionRecord.workspace_id == workspace, ExtensionRecord.parent_id.is_not(None)))
        links.append(edge(ExtensionRecord.id, Project.id, "hosted_in").join(
            Project, ExtensionRecord.context_key == literal("project:")+cast(Project.id, String)
        ).where(ExtensionRecord.workspace_id == workspace, Project.workspace_id == workspace))
    return union_all(*links).subquery()


async def project_graph(db: AsyncSession, actor, workspace_id, *, core_only=False, focus=None,
                        after=None, limit=160, search="", kind=None):
    role = await authorize(db, actor, workspace_id)
    nodes = projection(db, actor, workspace_id, role, core_only)
    links = relationships(workspace_id, core_only)
    criteria = []
    if focus:
        neighbors = union_all(select(links.c.target).where(links.c.source == focus),
                              select(links.c.source).where(links.c.target == focus))
        criteria.extend([nodes.c.id.in_(neighbors), nodes.c.id != focus])
    if after:
        criteria.append(nodes.c.id > after)
    if search:
        criteria.append(nodes.c.title.icontains(search, autoescape=True))
    if kind:
        criteria.append(nodes.c.kind == kind)
    page = select(nodes).where(*criteria).order_by(nodes.c.id).limit(limit+1)
    if focus:
        page = union_all(select(nodes).where(nodes.c.id == focus), page)
    rows = (await db.execute(page)).mappings().all()
    if focus and not any(row.id == focus for row in rows):
        raise HTTPException(404, "Element unavailable")
    ordered = sorted((row for row in rows if row.id != focus), key=lambda row: row.id)
    cursor = ordered[limit-1].id if len(ordered)>limit else None
    selected = ordered[:limit] + [row for row in rows if row.id == focus]
    ids = {row.id for row in selected}
    if len(ids) != len(selected):
        raise HTTPException(409, "Ambiguous element identity")
    # One typed array keeps the SQL and parameter count stable across page sizes.
    page_ids = any_(bindparam("page_ids", list(ids), type_=ARRAY(PG_UUID)))
    query = select(links).where(links.c.source == page_ids, links.c.target == page_ids)
    if focus:
        query = query.where(or_(links.c.source == focus, links.c.target == focus))
    edges = (await db.execute(query.order_by(links.c.source, links.c.target, links.c.port).limit(1001))).mappings().all()
    # Keep single-valued ports editable when their other endpoint is on a different page.
    current = {}
    if not core_only and ids:
        singles = [key for key, (_, _, field) in PORTS.items() if field != "dependency"]
        targets = (select(links.c.source, links.c.port, nodes.c.id, nodes.c.title)
                   .join(nodes, nodes.c.id == links.c.target)
                   .where(links.c.source == page_ids, links.c.port.in_(singles)))
        for source, port, target, title in await db.execute(targets):
            current.setdefault(source, {})[port] = {"id": target, "title": title}
    return dict(version=1, workspace=workspace_id, next_cursor=cursor, edges_truncated=len(edges)>1000,
                nodes=[dict(id=row.id, title=row.title, kind=row.kind, updated=row.updated,
                            editable=row.editable, current=current.get(row.id, {}), **row.meta) for row in selected],
                ports={key: value[:2] for key,value in PORTS.items()}, edges=[dict(e) for e in edges[:1000]])


async def resource(db, workspace_id, kind, rid):
    model = CORE[kind][0]
    query = select(model).where(model.id == rid, model.workspace_id == workspace_id)
    if model not in (Task, CalendarEvent):
        query = query.where(model.is_deleted.is_(False))
    row = await db.scalar(query.with_for_update())
    if row is None:
        raise HTTPException(404, "Element unavailable")
    return row


async def mutate(db, actor, workspace_id, change: Change):
    role = await authorize(db, actor, workspace_id, write=True)
    source, old, new = change.source, change.previous, change.target
    if old == new or source in (old, new):
        raise HTTPException(422, "Choose a different endpoint")
    origin, destination, field = PORTS[change.port]
    if origin == "record":
        lock = consented_installations(workspace_id, ["storage:read", "lattice:read"]).where(
            WorkspaceAppInstallation.id == select(ExtensionRecord.installation_id).where(
                ExtensionRecord.id == source, ExtensionRecord.workspace_id == workspace_id
            ).scalar_subquery()).with_for_update(read=True, of=[WorkspaceAppInstallation, RegistryAppArtifact])
        if not await db.scalar(lock):
            raise HTTPException(404, "Record unavailable")
        if destination == "record":
            for target in (old, new):
                if target and not await db.scalar(consented_installations(workspace_id, ["storage:read","lattice:read"]).where(
                    WorkspaceAppInstallation.id == select(ExtensionRecord.installation_id).where(
                        ExtensionRecord.id == target, ExtensionRecord.workspace_id == workspace_id).scalar_subquery()
                ).with_for_update(read=True, of=[WorkspaceAppInstallation, RegistryAppArtifact])):
                    raise HTTPException(404, "Target unavailable")
        lock_ids = [source, old, new] if destination == "record" else [source]
        await db.execute(select(ExtensionRecord.id).where(ExtensionRecord.workspace_id == workspace_id,
            ExtensionRecord.id.in_(lock_ids)).order_by(ExtensionRecord.id).with_for_update())
    visible = projection(db, actor, workspace_id, role)
    allowed = {(row.id, row.kind): row.editable for row in await db.execute(
        select(visible).where(visible.c.id.in_([source, old, new])))}
    if (source, origin) not in allowed:
        raise HTTPException(404, "Element unavailable")
    if not allowed[source, origin]:
        raise HTTPException(403, "Read-only element")
    for endpoint in (old, new):
        if endpoint:
            if (endpoint, destination) not in allowed:
                raise HTTPException(404, "Element unavailable")
            if destination != "record":
                await resource(db, workspace_id, destination, endpoint)
    conflict = HTTPException(409, "Relationship changed. Refresh the graph.")
    if origin == "record":
        if new and destination not in ("project", "research"):
            meta = await db.scalar(select(visible.c.meta).where(visible.c.id == source))
            if change.port not in (meta.get("ports") or []):
                raise HTTPException(403, "Unregistered relationship")
        params = dict(ws=workspace_id, src=source, kind=destination, dst=new)
        where = "workspace_id=:ws AND record_id=:src AND target_kind=:kind"
        current = await db.scalar(text("SELECT target_id FROM lattice_references WHERE "+where), params)
        if current and old is None and destination in ("project","research","competition"):
            model = CORE[destination][0]
            existing = await db.scalar(select(model.id).where(
                model.workspace_id == workspace_id, model.id == current, model.is_deleted.is_(False)))
            if existing is None:
                current = None
        if current != old:
            raise conflict
        await db.execute(text("DELETE FROM lattice_references WHERE "+where), params)
        if new:
            await db.execute(text("INSERT INTO lattice_references VALUES (:ws,:src,:kind,:dst)"), params)
    elif field == "dependency":
        task = await resource(db, workspace_id, origin, source)
        for target in (old, new):
            if not target:
                continue
            dep = await db.scalar(select(TaskDependency).where(
                TaskDependency.dependent_task_id == source, TaskDependency.prerequisite_task_id == target))
            if target == old and dep:
                await db.delete(dep)
                await db.flush()
            elif target == new and not dep:
                await TaskService(db).add_dependency(task, await resource(db, workspace_id, origin, new))
            else:
                raise conflict
    else:
        paper = await resource(db, workspace_id, origin, source)
        if getattr(paper, field) != old:
            raise conflict
        setattr(paper, field, new)
    await db.execute(text("""INSERT INTO lattice_events(workspace_id,actor_id,change)
        VALUES (:ws,:actor,CAST(:change AS jsonb))"""),
        dict(ws=workspace_id, actor=actor.id, change=change.model_dump_json()))
    await db.flush()


async def relationship_evidence(db, actor, workspace, focus):
    """Opt-in graph evidence includes Core titles only. App knowledge has separate consent."""
    await AuthorizationService(db).assert_capability(actor, workspace, "ai.read")
    graph = await project_graph(db, actor, workspace, focus=focus, limit=12, core_only=True)
    nodes = {node["id"]: node for node in graph["nodes"]}
    return [
        {"label": f"L{i}", "relation": edge["port"],
         "source": nodes[edge["source"]], "target": nodes[edge["target"]]}
        for i, edge in enumerate(graph["edges"][:12], 1)
    ]


async def find_path(db, actor, workspace_id, start, end, direction, depth):
    """Each frontier is filtered before expansion. Stop at a fixed work budget."""
    role = await authorize(db, actor, workspace_id)
    visible = projection(db, actor, workspace_id, role)
    links = relationships(workspace_id, False)
    endpoints = set(await db.scalars(select(visible.c.id).where(visible.c.id.in_([start, end]))))
    if endpoints != {start, end}:
        raise HTTPException(404, "Element unavailable")
    parents = {start: None}
    frontier = {start}
    remaining = 1500
    for _ in range(depth):
        if not frontier or end in parents:
            break
        steps = []
        for left, right, mode in ((links.c.source, links.c.target, "outgoing"),
                                  (links.c.target, links.c.source, "incoming")):
            if direction in (mode, "either"):
                steps.append(select(left.label("origin"), right.label("dest"), links.c.port)
                             .where(left.in_(frontier), right.not_in(list(parents))))
        candidates = union_all(*steps).subquery()
        rows = await db.execute(select(candidates).join(visible, visible.c.id == candidates.c.dest)
                                .order_by(candidates.c.dest, candidates.c.origin, candidates.c.port)
                                .limit(remaining+1))
        frontier = set()
        for origin, dest, port in rows:
            if remaining == 0:
                return dict(nodes=[], truncated=True)
            remaining -= 1
            if dest not in parents:
                parents[dest] = (origin, port)
                frontier.add(dest)
            if dest == end:
                break
    if end not in parents:
        return dict(nodes=[], truncated=False)
    chain = [end]
    while chain[-1] != start:
        chain.append(parents[chain[-1]][0])
    rows = await db.execute(select(visible).where(visible.c.id.in_(chain)))
    titles = {row.id: row.title for row in rows}
    if set(titles) != set(chain):
        raise HTTPException(404, "Element unavailable")
    return dict(nodes=[dict(id=rid, title=titles[rid], via=parents[rid][1] if parents[rid] else None)
                       for rid in reversed(chain)], truncated=False)
