"""A saved view stores placement and filters. Resolve all resource access afresh."""
from secrets import randbits
from typing import Annotated
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select

from src.models.lattice import views
from src.services.lattice import authorize

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00-\x1f]+$")]


class Point(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    x: float = Field(ge=0, le=100000)
    y: float = Field(ge=0, le=100000)


class Layout(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    layout: dict[UUID, Point] = Field(max_length=500)
    zoom: float = Field(ge=0.2, le=1.8)
    kind: str = Field(max_length=128, pattern=r"^[a-z0-9.-]*$")
    search: str = Field(max_length=120, pattern=r"^[^\x00]*$")
    anchor: UUID | None = None
    after: UUID | None = None
    scroll: Point


class SaveView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    revision: int = Field(ge=0)
    settings: Layout


async def private_views(db, user, workspace_id, change=None):
    await authorize(db, user, workspace_id, write=change is not None)
    owner = (views.c.user_id == user.id, views.c.workspace_id == workspace_id)
    query = select(views.c.name, views.c.revision, views.c.settings).where(*owner).order_by(views.c.name)
    rows = (await db.execute(query)).mappings().all()
    if change is None:
        return [dict(row) for row in rows]
    current = next((row for row in rows if row.name == change.name), None)
    if change.revision != (current.revision if current else 0):
        raise HTTPException(409, "The saved view changed. Reload before saving.")
    values = dict(revision=randbits(52) + 1, settings=change.settings.model_dump(mode="json"))
    if current:
        await db.execute(views.update().where(*owner, views.c.name == change.name).values(**values))
    else:
        if len(rows) >= 12:
            raise HTTPException(409, "A workspace supports 12 personal views per user.")
        await db.execute(views.insert().values(user_id=user.id, workspace_id=workspace_id,
                                               name=change.name, **values))
    return [dict(row) for row in (await db.execute(query)).mappings()]
