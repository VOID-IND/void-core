"""Committed workspace invalidations. The client sees only a fresh authorized graph."""
import asyncio
import hashlib
import logging

import asyncpg
from weakref import WeakValueDictionary

from sqlalchemy import event
from sqlalchemy.orm import Session

from src.core.config import settings

_channels = WeakValueDictionary()
_TABLES = {
    "projects", "researches", "competitions", "calendar_events", "tasks",
    "task_assignees", "task_dependencies", "resource_access_grants", "workspace_memberships",
    "workspace_app_installations", "registry_app_artifacts", "extension_records",
    "project_competition_relations", "source_records",
}


logger = logging.getLogger(__name__)
CHANNEL = "void_lattice_v1"


def wake(payload):
    for workspace in list(_channels):
        # Opaque routing key only. A notification never grants access.
        if payload == "*" or hashlib.md5(str(workspace).encode(), usedforsecurity=False).hexdigest() == payload:
            signal = _channels.pop(workspace, None)
            if signal:
                signal.set()


async def listen():
    """One dedicated session per worker. A resubscription closes gaps by rereading."""
    delay = 0.5
    while True:
        connection = None
        try:
            disconnected = asyncio.Event()
            connection = await asyncpg.connect(
                settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://", 1),
                timeout=5, server_settings={"application_name": "void_lattice_listener"},
            )
            connection.add_termination_listener(lambda _: disconnected.set())
            await connection.add_listener(CHANNEL, lambda *args: wake(args[-1]))
            wake("*")
            delay = 0.5
            logger.info("Lattice listener connected")
            while not disconnected.is_set():
                try:
                    await asyncio.wait_for(disconnected.wait(), 30)
                except TimeoutError:
                    await connection.execute("SELECT 1", timeout=5)
        except Exception as exc:
            logger.warning("Lattice listener unavailable (%s), retrying", type(exc).__name__)
        finally:
            if connection is not None:
                connection.terminate()
        await asyncio.sleep(delay)
        delay = min(15, delay * 2)


def subscribe(workspace):
    return _channels.setdefault(workspace, asyncio.Event())


def mark_changed(session, workspace):
    if settings.local_extension_platform:
        session.info.setdefault("lattice_changes", set()).add(workspace)


@event.listens_for(Session, "after_flush")
def collect(session, context):
    if not settings.local_extension_platform:
        return
    for group in (session.new, session.dirty, session.deleted):
        for row in group:
            if getattr(row, "__tablename__", "") in _TABLES:
                mark_changed(session, vars(row).get("workspace_id"))


@event.listens_for(Session, "after_commit")
def publish(session):
    if session.in_nested_transaction():
        return
    changed = session.info.pop("lattice_changes", set())
    # Some join tables have no workspace key. Wake readers internally only.
    for workspace in list(_channels) if None in changed else changed:
        signal = _channels.pop(workspace, None)
        if signal:
            signal.set()


@event.listens_for(Session, "after_rollback")
def discard(session):
    if not session.in_nested_transaction():
        session.info.pop("lattice_changes", None)
