import uuid
from typing import List, Literal, Optional
from pydantic import BaseModel, Field

from src.schemas.extension_knowledge import KnowledgeCitation


class GeminiModelInfo(BaseModel):
    id: str
    label: str
    description: str


class ContextProjectOption(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    linked_competition_ids: List[uuid.UUID] = Field(default_factory=list)


class ContextCompetitionOption(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    linked_project_ids: List[uuid.UUID] = Field(default_factory=list)


class ContextTaskOption(BaseModel):
    id: uuid.UUID
    title: str
    status: str
    priority: str
    project_id: Optional[uuid.UUID] = None
    competition_id: Optional[uuid.UUID] = None


class AiContextOptionsResponse(BaseModel):
    projects: List[ContextProjectOption] = Field(default_factory=list)
    competitions: List[ContextCompetitionOption] = Field(default_factory=list)
    tasks: List[ContextTaskOption] = Field(default_factory=list)


class ChatMessageInput(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20000)


class AiChatContextSelection(BaseModel):
    lattice_id: Optional[uuid.UUID] = None
    project_id: Optional[uuid.UUID] = None
    competition_id: Optional[uuid.UUID] = None
    task_id: Optional[uuid.UUID] = None


class AiChatRequest(BaseModel):
    model: str = "gemini-2.5-flash"
    mode: Literal["rag", "free"] = "rag"
    messages: List[ChatMessageInput] = Field(min_length=1, max_length=50)
    context: Optional[AiChatContextSelection] = None


class LatticeSource(BaseModel):
    id: uuid.UUID
    title: str
    type: str


class LatticeCitation(BaseModel):
    label: str
    relation: str
    source: LatticeSource
    target: LatticeSource


class AiChatResponse(BaseModel):
    lattice_citations: list[LatticeCitation] = Field(default_factory=list)
    used_lattice: bool = False
    reply: str
    model: str
    used_rag: bool
    context_summary: Optional[str] = None
    used_app_knowledge: bool = False
    citations: list[KnowledgeCitation] = Field(default_factory=list)
