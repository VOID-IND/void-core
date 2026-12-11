import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple
from sqlalchemy import select, or_, and_
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import hash_token_sha256
from src.models.access_grant import ResourceAccessGrant
from src.models.competition import Competition, CompetitionRound
from src.models.scheduling import CalendarEvent, Notification, Reminder, ScheduledJob
from src.services.push_service import PushService
from src.models.task import Task, TaskAssignee
from src.models.user import User
from src.schemas.scheduling import ConflictWarning, ProjectedCalendarItem
from src.services.authorization_service import AuthorizationService


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_reminder_idempotency_key(
    user_id: uuid.UUID,
    resource_type: str,
    resource_id: Optional[uuid.UUID],
    remind_at: datetime,
    channel: str = "in_app",
) -> str:
    """Deterministic SHA-256 idempotency key for a reminder schedule."""
    normalized_dt = _ensure_utc(remind_at).replace(microsecond=0).isoformat()
    raw = f"{user_id}:{resource_type}:{resource_id or 'custom'}:{normalized_dt}:{channel}"
    return f"rem:{hash_token_sha256(raw)[:56]}"


def detect_conflicts_from_items(
    competitions: List[Competition],
    rounds: List[Tuple[CompetitionRound, str]],
    tasks: List[Task],
    now: Optional[datetime] = None,
) -> List[ConflictWarning]:
    """Pure conflict-detection algorithm over already-authorized domain objects."""
    ref_now = _ensure_utc(now or datetime.now(timezone.utc))
    warnings: List[ConflictWarning] = []

    # 1. Overlapping hackathons/competitions
    windowed = [
        c for c in competitions
        if c.competition_start_at is not None and c.competition_end_at is not None
    ]
    windowed.sort(key=lambda c: _ensure_utc(c.competition_start_at))
    for i in range(len(windowed)):
        a = windowed[i]
        a_start = _ensure_utc(a.competition_start_at)
        a_end = _ensure_utc(a.competition_end_at)
        for j in range(i + 1, len(windowed)):
            b = windowed[j]
            b_start = _ensure_utc(b.competition_start_at)
            b_end = _ensure_utc(b.competition_end_at)
            if a_start <= b_end and b_start <= a_end:
                warnings.append(
                    ConflictWarning(
                        kind="overlapping_hackathons",
                        severity="danger",
                        title=f"Overlapping hackathons: {a.name} & {b.name}",
                        description=(
                            f"{a.name} ({a_start.strftime('%b %d')}–{a_end.strftime('%b %d')}) "
                            f"overlaps with {b.name} ({b_start.strftime('%b %d')}–{b_end.strftime('%b %d')})."
                        ),
                    )
                )

    # 2. Overdue tasks
    for task in tasks:
        if task.due_date is None or task.status in ("done", "cancelled"):
            continue
        due = _ensure_utc(task.due_date)
        if due < ref_now:
            overdue_hours = (ref_now - due).total_seconds() / 3600.0
            warnings.append(
                ConflictWarning(
                    kind="overdue_task",
                    severity="danger" if overdue_hours > 24 else "warning",
                    title=f"Overdue task: {task.title}",
                    description=f"Due {due.strftime('%b %d %H:%M UTC')} ({int(overdue_hours)}h ago).",
                )
            )

    # 3. 48-hour deadline spike detection
    horizon_end = ref_now + timedelta(days=30)
    deadlines: List[Tuple[datetime, str]] = []
    for c in competitions:
        if c.submission_deadline:
            dt = _ensure_utc(c.submission_deadline)
            if ref_now <= dt <= horizon_end:
                deadlines.append((dt, f"{c.name} submission"))
        if c.registration_deadline:
            dt = _ensure_utc(c.registration_deadline)
            if ref_now <= dt <= horizon_end:
                deadlines.append((dt, f"{c.name} registration"))
    for rnd, comp_name in rounds:
        if rnd.deadline:
            dt = _ensure_utc(rnd.deadline)
            if ref_now <= dt <= horizon_end:
                deadlines.append((dt, f"{comp_name} · {rnd.name}"))
    for t in tasks:
        if t.due_date and t.status not in ("done", "cancelled") and t.priority in ("high", "urgent"):
            dt = _ensure_utc(t.due_date)
            if ref_now <= dt <= horizon_end:
                deadlines.append((dt, f"Task: {t.title}"))

    deadlines.sort(key=lambda item: item[0])
    if len(deadlines) >= 2:
        i = 0
        while i < len(deadlines):
            cluster = [deadlines[i]]
            j = i + 1
            while j < len(deadlines) and (deadlines[j][0] - deadlines[i][0]) <= timedelta(hours=48):
                cluster.append(deadlines[j])
                j += 1
            if len(cluster) >= 2:
                labels = ", ".join(item[1] for item in cluster[:4])
                if len(cluster) > 4:
                    labels += f" +{len(cluster) - 4} more"
                warnings.append(
                    ConflictWarning(
                        kind="deadline_spike",
                        severity="danger" if len(cluster) >= 3 else "warning",
                        title=f"48h Deadline Spike ({len(cluster)} deadlines)",
                        description=f"Clustered deadlines within 48 hours: {labels}.",
                    )
                )
                i = j
            else:
                i += 1

    return warnings


class SchedulingService:
    """Projects CapBAC-filtered schedules, detects conflicts, and processes transactional reminders."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.authz = AuthorizationService(db)

    async def _get_authorized_competitions(
        self, user: User, workspace_id: uuid.UUID
    ) -> List[Competition]:
        has_ws_comp_read = await self.authz.check_capability(
            user=user, workspace_id=workspace_id, required_capability="competition.read"
        )
        if has_ws_comp_read:
            stmt = select(Competition).where(
                Competition.workspace_id == workspace_id,
                Competition.is_deleted.is_(False),
            )
        else:
            stmt = (
                select(Competition)
                .join(
                    ResourceAccessGrant,
                    (ResourceAccessGrant.resource_id == Competition.id)
                    & (ResourceAccessGrant.resource_type == "competition")
                    & (ResourceAccessGrant.user_id == user.id),
                )
                .where(
                    Competition.workspace_id == workspace_id,
                    Competition.is_deleted.is_(False),
                )
            )
        res = await self.db.execute(stmt)
        return list(res.scalars().unique().all())

    async def _get_authorized_tasks(
        self, user: User, workspace_id: uuid.UUID
    ) -> List[Task]:
        has_ws_task_read = await self.authz.check_capability(
            user=user, workspace_id=workspace_id, required_capability="task.read"
        )
        if has_ws_task_read:
            stmt = select(Task).where(
                Task.workspace_id == workspace_id,
                Task.due_date.is_not(None),
            )
        else:
            granted_projects = select(ResourceAccessGrant.resource_id).where(
                ResourceAccessGrant.workspace_id == workspace_id,
                ResourceAccessGrant.user_id == user.id,
                ResourceAccessGrant.resource_type == "project",
            )
            granted_comps = select(ResourceAccessGrant.resource_id).where(
                ResourceAccessGrant.workspace_id == workspace_id,
                ResourceAccessGrant.user_id == user.id,
                ResourceAccessGrant.resource_type == "competition",
            )
            granted_tasks = select(ResourceAccessGrant.resource_id).where(
                ResourceAccessGrant.workspace_id == workspace_id,
                ResourceAccessGrant.user_id == user.id,
                ResourceAccessGrant.resource_type == "task",
            )
            assigned_tasks = select(TaskAssignee.task_id).where(
                TaskAssignee.user_id == user.id
            )
            stmt = select(Task).where(
                Task.workspace_id == workspace_id,
                Task.due_date.is_not(None),
                or_(
                    Task.created_by == user.id,
                    Task.id.in_(assigned_tasks),
                    Task.id.in_(granted_tasks),
                    Task.project_id.in_(granted_projects),
                    Task.competition_id.in_(granted_comps),
                ),
            )
        res = await self.db.execute(stmt)
        return list(res.scalars().unique().all())

    async def get_projected_calendar(
        self,
        user: User,
        workspace_id: uuid.UUID,
        start_at: datetime,
        end_at: datetime,
    ) -> List[ProjectedCalendarItem]:
        await self.authz.assert_capability(
            user=user, workspace_id=workspace_id, required_capability="workspace.read"
        )
        start_utc = _ensure_utc(start_at)
        end_utc = _ensure_utc(end_at)
        items: List[ProjectedCalendarItem] = []

        # 1. Explicit CalendarEvents
        evt_res = await self.db.execute(
            select(CalendarEvent).where(
                CalendarEvent.workspace_id == workspace_id,
                CalendarEvent.start_at <= end_utc,
                or_(
                    CalendarEvent.end_at >= start_utc,
                    and_(CalendarEvent.end_at.is_(None), CalendarEvent.start_at >= start_utc),
                ),
            )
        )
        for evt in evt_res.scalars().all():
            items.append(
                ProjectedCalendarItem(
                    id=f"event:{evt.id}",
                    source_id=evt.id,
                    source_type="event",
                    title=evt.title,
                    start_at=_ensure_utc(evt.start_at),
                    end_at=_ensure_utc(evt.end_at) if evt.end_at else None,
                    status=evt.event_type,
                    timezone=evt.timezone,
                    url="/dashboard/calendar",
                )
            )

        # 2. Authorized Tasks with due_date in range
        tasks = await self._get_authorized_tasks(user, workspace_id)
        for task in tasks:
            due = _ensure_utc(task.due_date)
            if start_utc <= due <= end_utc:
                link = (
                    f"/dashboard/projects/{task.project_id}"
                    if task.project_id
                    else f"/dashboard/competitions/{task.competition_id}"
                    if task.competition_id
                    else "/dashboard/calendar"
                )
                items.append(
                    ProjectedCalendarItem(
                        id=f"task:{task.id}",
                        source_id=task.id,
                        source_type="task",
                        title=task.title,
                        start_at=due,
                        status=task.status,
                        priority=task.priority,
                        url=link,
                    )
                )

        # 3. Authorized Competitions + Rounds
        competitions = await self._get_authorized_competitions(user, workspace_id)
        comp_map = {c.id: c for c in competitions}
        for comp in competitions:
            link = f"/dashboard/competitions/{comp.id}"
            if comp.registration_deadline:
                reg_dt = _ensure_utc(comp.registration_deadline)
                if start_utc <= reg_dt <= end_utc:
                    items.append(
                        ProjectedCalendarItem(
                            id=f"comp-reg:{comp.id}",
                            source_id=comp.id,
                            source_type="competition_registration",
                            title=f"{comp.name} — Registration",
                            start_at=reg_dt,
                            status=comp.status,
                            timezone=comp.timezone,
                            url=link,
                        )
                    )
            if comp.submission_deadline:
                sub_dt = _ensure_utc(comp.submission_deadline)
                if start_utc <= sub_dt <= end_utc:
                    items.append(
                        ProjectedCalendarItem(
                            id=f"comp-sub:{comp.id}",
                            source_id=comp.id,
                            source_type="competition_deadline",
                            title=f"{comp.name} — Submission",
                            start_at=sub_dt,
                            status=comp.status,
                            priority="high",
                            timezone=comp.timezone,
                            url=link,
                        )
                    )
            if comp.competition_start_at:
                c_start = _ensure_utc(comp.competition_start_at)
                c_end = _ensure_utc(comp.competition_end_at) if comp.competition_end_at else c_start
                if c_start <= end_utc and c_end >= start_utc:
                    items.append(
                        ProjectedCalendarItem(
                            id=f"comp-win:{comp.id}",
                            source_id=comp.id,
                            source_type="competition_deadline",
                            title=f"{comp.name} — Event Window",
                            start_at=c_start,
                            end_at=c_end,
                            status=comp.status,
                            timezone=comp.timezone,
                            url=link,
                        )
                    )

        if comp_map:
            rnd_res = await self.db.execute(
                select(CompetitionRound).where(
                    CompetitionRound.competition_id.in_(list(comp_map.keys())),
                    CompetitionRound.deadline.is_not(None),
                    CompetitionRound.deadline >= start_utc,
                    CompetitionRound.deadline <= end_utc,
                )
            )
            for rnd in rnd_res.scalars().all():
                comp = comp_map[rnd.competition_id]
                items.append(
                    ProjectedCalendarItem(
                        id=f"round:{rnd.id}",
                        source_id=rnd.id,
                        source_type="round",
                        title=f"{comp.name} · {rnd.name}",
                        start_at=_ensure_utc(rnd.deadline),
                        status=rnd.status,
                        timezone=comp.timezone,
                        url=f"/dashboard/competitions/{comp.id}",
                    )
                )

        items.sort(key=lambda item: item.start_at)
        return items

    async def get_competition_deadlines(
        self, user: User, workspace_id: uuid.UUID
    ) -> List[ProjectedCalendarItem]:
        """Return all CapBAC-authorized competition & round deadlines sorted by date."""
        await self.authz.assert_capability(
            user=user, workspace_id=workspace_id, required_capability="workspace.read"
        )
        competitions = await self._get_authorized_competitions(user, workspace_id)
        comp_map = {c.id: c for c in competitions}
        items: List[ProjectedCalendarItem] = []

        for comp in competitions:
            link = f"/dashboard/competitions/{comp.id}"
            if comp.registration_deadline:
                items.append(
                    ProjectedCalendarItem(
                        id=f"comp-reg:{comp.id}",
                        source_id=comp.id,
                        source_type="competition_registration",
                        title=f"{comp.name} — Registration",
                        start_at=_ensure_utc(comp.registration_deadline),
                        status=comp.status,
                        timezone=comp.timezone,
                        url=link,
                    )
                )
            if comp.submission_deadline:
                items.append(
                    ProjectedCalendarItem(
                        id=f"comp-sub:{comp.id}",
                        source_id=comp.id,
                        source_type="competition_deadline",
                        title=f"{comp.name} — Final Submission",
                        start_at=_ensure_utc(comp.submission_deadline),
                        status=comp.status,
                        priority="high",
                        timezone=comp.timezone,
                        url=link,
                    )
                )
            if comp.competition_start_at:
                items.append(
                    ProjectedCalendarItem(
                        id=f"comp-win:{comp.id}",
                        source_id=comp.id,
                        source_type="competition_deadline",
                        title=f"{comp.name} — Event Start",
                        start_at=_ensure_utc(comp.competition_start_at),
                        end_at=_ensure_utc(comp.competition_end_at) if comp.competition_end_at else None,
                        status=comp.status,
                        timezone=comp.timezone,
                        url=link,
                    )
                )

        if comp_map:
            rnd_res = await self.db.execute(
                select(CompetitionRound).where(
                    CompetitionRound.competition_id.in_(list(comp_map.keys())),
                    CompetitionRound.deadline.is_not(None),
                )
            )
            for rnd in rnd_res.scalars().all():
                comp = comp_map[rnd.competition_id]
                items.append(
                    ProjectedCalendarItem(
                        id=f"round:{rnd.id}",
                        source_id=rnd.id,
                        source_type="round",
                        title=f"{comp.name} · {rnd.name}",
                        start_at=_ensure_utc(rnd.deadline),
                        status=rnd.status,
                        timezone=comp.timezone,
                        url=f"/dashboard/competitions/{comp.id}",
                    )
                )

        items.sort(key=lambda item: item.start_at)
        return items

    async def detect_conflicts(
        self, user: User, workspace_id: uuid.UUID
    ) -> List[ConflictWarning]:
        await self.authz.assert_capability(
            user=user, workspace_id=workspace_id, required_capability="workspace.read"
        )
        competitions = await self._get_authorized_competitions(user, workspace_id)
        tasks = await self._get_authorized_tasks(user, workspace_id)
        rounds: List[Tuple[CompetitionRound, str]] = []
        if competitions:
            comp_map = {c.id: c.name for c in competitions}
            rnd_res = await self.db.execute(
                select(CompetitionRound).where(
                    CompetitionRound.competition_id.in_(list(comp_map.keys())),
                    CompetitionRound.deadline.is_not(None),
                )
            )
            for rnd in rnd_res.scalars().all():
                rounds.append((rnd, comp_map[rnd.competition_id]))
        return detect_conflicts_from_items(competitions=competitions, rounds=rounds, tasks=tasks)

    async def create_reminder(
        self,
        user: User,
        workspace_id: uuid.UUID,
        resource_type: str,
        resource_id: Optional[uuid.UUID],
        title: str,
        remind_at: datetime,
        channel: str = "in_app",
    ) -> Reminder:
        await self.authz.assert_capability(
            user=user, workspace_id=workspace_id, required_capability="workspace.read"
        )
        remind_utc = _ensure_utc(remind_at)
        idem_key = build_reminder_idempotency_key(
            user_id=user.id,
            resource_type=resource_type,
            resource_id=resource_id,
            remind_at=remind_utc,
            channel=channel,
        )
        existing_res = await self.db.execute(
            select(Reminder).where(Reminder.idempotency_key == idem_key)
        )
        existing = existing_res.scalar_one_or_none()
        if existing:
            return existing

        reminder = Reminder(
            workspace_id=workspace_id,
            user_id=user.id,
            resource_type=resource_type,
            resource_id=resource_id,
            title=title,
            remind_at=remind_utc,
            channel=channel,
            status="pending",
            idempotency_key=idem_key,
        )
        self.db.add(reminder)
        await self.db.flush()

        job = ScheduledJob(
            queue_name="default",
            job_type="deliver_reminder",
            payload={"reminder_id": str(reminder.id)},
            scheduled_for=remind_utc,
            status="queued",
        )
        self.db.add(job)
        await self.db.commit()
        await self.db.refresh(reminder)
        return reminder

    @staticmethod
    async def process_due_jobs(db: AsyncSession) -> int:
        """Claim and execute queued due jobs atomically with FOR UPDATE SKIP LOCKED."""
        now = datetime.now(timezone.utc)
        stmt = (
            select(ScheduledJob)
            .where(
                ScheduledJob.status == "queued",
                ScheduledJob.scheduled_for <= now,
                ScheduledJob.job_type == "deliver_reminder",
            )
            .order_by(ScheduledJob.scheduled_for.asc())
            .with_for_update(skip_locked=True)
            .limit(25)
        )
        res = await db.execute(stmt)
        jobs = list(res.scalars().all())
        if not jobs:
            return 0

        processed = 0
        for job in jobs:
            job.status = "running"
            job.locked_until = now + timedelta(minutes=2)
            job.attempts += 1
            try:
                if job.job_type == "deliver_reminder":
                    reminder_id_str = (job.payload or {}).get("reminder_id")
                    if reminder_id_str:
                        rem_res = await db.execute(
                            select(Reminder).where(Reminder.id == uuid.UUID(reminder_id_str))
                        )
                        reminder = rem_res.scalar_one_or_none()
                        if reminder and reminder.status == "pending":
                            notif = Notification(
                                workspace_id=reminder.workspace_id,
                                user_id=reminder.user_id,
                                title=reminder.title,
                                body=f"Scheduled reminder ({reminder.resource_type})",
                                resource_type=reminder.resource_type,
                                resource_id=reminder.resource_id,
                                is_read=False,
                            )
                            db.add(notif)
                            reminder.status = "sent"
                            push_url = (
                                f"/dashboard/competitions/{reminder.resource_id}"
                                if reminder.resource_type == "competition" and reminder.resource_id
                                else f"/dashboard/projects/{reminder.resource_id}"
                                if reminder.resource_type == "project" and reminder.resource_id
                                else "/dashboard/calendar"
                            )
                            await PushService(db).send_push_to_user(
                                user_id=reminder.user_id,
                                title=reminder.title,
                                body=f"Scheduled reminder ({reminder.resource_type})",
                                url=push_url,
                                tag=f"reminder-{reminder.id}",
                            )
                job.status = "completed"
                job.locked_until = None
                processed += 1
            except Exception as exc:
                job.last_error = str(exc)[:500]
                if job.attempts >= job.max_attempts:
                    job.status = "failed"
                else:
                    job.scheduled_for = now + timedelta(seconds=60)
                    job.status = "queued"
                job.locked_until = None

        await db.commit()
        return processed
