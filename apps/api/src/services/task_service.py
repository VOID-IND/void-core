import uuid
from collections import deque
from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, true
from fastapi import HTTPException, status
from src.models.task import Task, TaskDependency, TaskAssignee
from src.models.user import User
from src.models.project import Project
from src.models.competition import Competition
from src.schemas.task import TaskCreate, TaskUpdate, TaskResponse, ProjectProgressResponse


def detect_dependency_cycle(
    edges: list[tuple[uuid.UUID, uuid.UUID]],
    dependent_id: uuid.UUID,
    prerequisite_id: uuid.UUID,
) -> bool:
    """
    Check if adding (dependent_id -> prerequisite_id) creates a cycle.
    Uses BFS starting from prerequisite_id following existing prerequisite links.
    """
    if dependent_id == prerequisite_id:
        return True

    adj: dict[uuid.UUID, list[uuid.UUID]] = {}
    for dep, prereq in edges:
        adj.setdefault(dep, []).append(prereq)

    visited: set[uuid.UUID] = set()
    queue = deque([prerequisite_id])

    while queue:
        current = queue.popleft()
        if current == dependent_id:
            return True
        if current in visited:
            continue
        visited.add(current)
        for nxt in adj.get(current, []):
            if nxt not in visited:
                queue.append(nxt)

    return False


class TaskService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_tasks(
        self,
        workspace_id: uuid.UUID,
        project_id: Optional[uuid.UUID] = None,
        competition_id: Optional[uuid.UUID] = None,
        status_filter: Optional[str] = None,
    ) -> List[Task]:
        stmt = select(Task).where(Task.workspace_id == workspace_id)
        if project_id:
            stmt = stmt.where(Task.project_id == project_id)
        if competition_id:
            stmt = stmt.where(Task.competition_id == competition_id)
        if status_filter:
            stmt = stmt.where(Task.status == status_filter)
        stmt = stmt.order_by(Task.created_at.desc())
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def create_task(self, payload: TaskCreate, created_by: uuid.UUID) -> Task:
        task = Task(
            workspace_id=payload.workspace_id,
            project_id=payload.project_id,
            competition_id=payload.competition_id,
            parent_task_id=payload.parent_task_id,
            title=payload.title,
            description=payload.description,
            status=payload.status or "not_started",
            priority=payload.priority,
            estimated_minutes=payload.estimated_minutes,
            due_date=payload.due_date,
            created_by=created_by,
        )
        if payload.status == "done":
            task.completed_at = datetime.now(timezone.utc)
        self.db.add(task)
        await self.db.flush()

        if payload.assignee_id:
            self.db.add(TaskAssignee(task_id=task.id, user_id=payload.assignee_id))
            await self.db.flush()

        return task

    async def update_task(self, task: Task, payload: TaskUpdate) -> Task:
        data = payload.model_dump(exclude_unset=True)
        assignee_id = data.pop("assignee_id", None) if "assignee_id" in data else ...
        for field, value in data.items():
            setattr(task, field, value)

        if "status" in data:
            if data["status"] == "done" and not task.completed_at:
                task.completed_at = datetime.now(timezone.utc)
            elif data["status"] != "done":
                task.completed_at = None

        if assignee_id is not ...:
            existing = (await self.db.execute(select(TaskAssignee).where(TaskAssignee.task_id == task.id))).scalars().all()
            for ex in existing:
                await self.db.delete(ex)
            if assignee_id is not None:
                self.db.add(TaskAssignee(task_id=task.id, user_id=assignee_id))

        await self.db.flush()
        return task

    async def to_responses(self, tasks: List[Task]) -> List[TaskResponse]:
        if not tasks:
            return []
        task_ids = [t.id for t in tasks]
        stmt = (
            select(TaskAssignee.task_id, User.id, User.display_name)
            .join(User, User.id == TaskAssignee.user_id)
            .where(TaskAssignee.task_id.in_(task_ids))
        )
        rows = (await self.db.execute(stmt)).all()
        assignee_map: dict[uuid.UUID, tuple[uuid.UUID, str]] = {
            r[0]: (r[1], r[2]) for r in rows
        }

        proj_ids = list({t.project_id for t in tasks if t.project_id})
        proj_map: dict[uuid.UUID, str] = {}
        if proj_ids:
            p_rows = (
                await self.db.execute(
                    select(Project.id, Project.name).where(Project.id.in_(proj_ids))
                )
            ).all()
            proj_map = {r[0]: r[1] for r in p_rows}

        comp_ids = list({t.competition_id for t in tasks if t.competition_id})
        comp_map: dict[uuid.UUID, str] = {}
        if comp_ids:
            c_rows = (
                await self.db.execute(
                    select(Competition.id, Competition.name).where(Competition.id.in_(comp_ids))
                )
            ).all()
            comp_map = {r[0]: r[1] for r in c_rows}

        out: List[TaskResponse] = []
        for t in tasks:
            resp = TaskResponse.model_validate(t)
            if t.id in assignee_map:
                resp.assignee_id, resp.assignee_name = assignee_map[t.id]
            if t.project_id and t.project_id in proj_map:
                resp.project_name = proj_map[t.project_id]
            if t.competition_id and t.competition_id in comp_map:
                resp.competition_name = comp_map[t.competition_id]
            out.append(resp)
        return out

    async def add_dependency(
        self,
        dependent_task: Task,
        prerequisite_task: Task,
        dependency_type: str = "blocks",
    ) -> TaskDependency:
        if dependent_task.workspace_id != prerequisite_task.workspace_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot link tasks across different workspaces",
            )

        # Serialize cycle checks with other graph writers in the same workspace.
        from src.models.workspace import Workspace
        await self.db.execute(select(Workspace.id).where(
            Workspace.id == dependent_task.workspace_id).with_for_update())
        # Follow only the proposed prerequisite's ancestors. UNION deduplicates
        # shared ancestors and terminates even if old imports contain cycles.
        reachable = select(Task.id.label("id")).where(
            Task.id == prerequisite_task.id, Task.workspace_id == dependent_task.workspace_id
        ).cte("reachable", recursive=True)
        # Keep each lookup correlated to its frontier ID. This prevents a
        # full task/dependency join for every hop on a long narrow chain.
        parents = (select(Task.id)
                   .select_from(TaskDependency)
                   .join(Task, Task.id == TaskDependency.prerequisite_task_id)
                   .where(TaskDependency.dependent_task_id == reachable.c.id,
                          Task.workspace_id == dependent_task.workspace_id)
                   .correlate(reachable).offset(0).lateral())
        reachable = reachable.union(select(parents.c.id).select_from(reachable).join(parents, true()))
        if await self.db.scalar(select(reachable.c.id).where(reachable.c.id == dependent_task.id).limit(1)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Circular task dependency detected",
            )

        dep = TaskDependency(
            dependent_task_id=dependent_task.id,
            prerequisite_task_id=prerequisite_task.id,
            dependency_type=dependency_type,
        )
        self.db.add(dep)
        await self.db.flush()
        return dep

    async def calculate_project_progress(self, project: Project) -> ProjectProgressResponse:
        res = await self.db.execute(select(Task).where(Task.project_id == project.id))
        tasks = list(res.scalars().all())
        total = len(tasks)
        completed = sum(1 for t in tasks if t.status == "done")

        if project.progress_strategy == "manual":
            pct = project.manual_progress_percent or 0
        elif project.progress_strategy == "weighted_effort":
            total_effort = sum((t.estimated_minutes or 60) for t in tasks)
            done_effort = sum((t.estimated_minutes or 60) for t in tasks if t.status == "done")
            pct = round((done_effort / total_effort) * 100) if total_effort > 0 else 0
        else:
            # Default: task_ratio
            pct = round((completed / total) * 100) if total > 0 else 0

        return ProjectProgressResponse(
            project_id=project.id,
            strategy=project.progress_strategy,
            progress_percent=pct,
            total_tasks=total,
            completed_tasks=completed,
        )
