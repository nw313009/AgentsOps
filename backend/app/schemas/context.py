import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class MemoryItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    memory_type: str
    scope: str
    key: str
    value_json: dict
    priority: int
    source_run_id: uuid.UUID | None
    source_observer_report_id: uuid.UUID | None
    is_pinned: bool
    created_at: datetime
    updated_at: datetime


class MemoryItemList(BaseModel):
    items: list[MemoryItemRead]
    total: int


class ContextPackRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    pack_version: int
    selector_version: str
    summary_text: str | None
    context_json: dict
    created_at: datetime
    updated_at: datetime
