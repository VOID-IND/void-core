from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Identity, Index, Table, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from src.models.base import Base

references = Table(
    "lattice_references", Base.metadata,
    Column("workspace_id", UUID, ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True),
    Column("record_id", UUID, ForeignKey("extension_records.id", ondelete="CASCADE"), primary_key=True),
    Column("target_kind", Text, primary_key=True),
    Column("target_id", UUID, nullable=False),
)
Index("lattice_target_lookup", references.c.workspace_id, references.c.target_id)

events = Table(
    "lattice_events", Base.metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("workspace_id", UUID, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("actor_id", UUID, ForeignKey("users.id", ondelete="SET NULL")),
    Column("occurred_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    Column("change", JSONB, nullable=False),
)
Index("lattice_history", events.c.workspace_id, events.c.id.desc())

views = Table(
    "lattice_views", Base.metadata,
    Column("workspace_id", UUID, ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", UUID, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("name", Text, primary_key=True),
    Column("revision", BigInteger, nullable=False),
    Column("settings", JSONB, nullable=False),
)
