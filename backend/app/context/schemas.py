from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MemoryType(StrEnum):
    PINNED_CONSTRAINT = "pinned_constraint"
    PROJECT_FACT = "project_fact"
    OPERATIONAL_LESSON = "operational_lesson"


# ── Value schemas per memory_type ─────────────────────────────────────────────

class MemoryValuePinnedConstraint(BaseModel):
    text: str


class MemoryValueProjectFact(BaseModel):
    text: str


class MemoryValueOperationalLesson(BaseModel):
    text: str
    source_category: str | None = None


# ── Context pack sections ─────────────────────────────────────────────────────

class ContextRef(BaseModel):
    kind: str
    ref: str
    note: str


class AssemblyNote(BaseModel):
    kind: Literal["info", "warning", "error"]
    message: str


class ContextPackData(BaseModel):
    pinned_constraints: list[dict] = Field(default_factory=list)
    relevant_project_facts: list[dict] = Field(default_factory=list)
    relevant_operational_lessons: list[dict] = Field(default_factory=list)
    prior_run_refs: list[ContextRef] = Field(default_factory=list)
    observer_refs: list[ContextRef] = Field(default_factory=list)
    assembly_notes: list[AssemblyNote] = Field(default_factory=list)


CANONICAL_EMPTY_PACK = ContextPackData(
    assembly_notes=[AssemblyNote(kind="info", message="No context available.")]
)


# ── API request/response models ───────────────────────────────────────────────

class MemoryItemCreate(BaseModel):
    memory_type: MemoryType
    scope: str = "global"
    key: str = Field(min_length=1)
    value_json: dict
    priority: int = Field(default=50, ge=1, le=100)
    is_pinned: bool = False


class MemoryItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    memory_type: str
    scope: str
    key: str
    value_json: dict
    priority: int
    source_run_id: str | None
    source_observer_report_id: str | None
    is_pinned: bool
    created_at: str
    updated_at: str


class MemoryItemList(BaseModel):
    items: list[MemoryItemRead]
    total: int


class ContextPackRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    pack_version: int
    selector_version: str
    summary_text: str | None
    context_json: dict
    created_at: str
    updated_at: str
