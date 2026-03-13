import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class EventCreate(BaseModel):
    """Payload the worker POSTs to /v1/events."""
    run_id: uuid.UUID
    attempt_id: uuid.UUID | None = None
    event_type: str
    event_source: str = "worker"
    severity: str = "info"
    payload_json: dict | None = None
    trace_id: str | None = None
    span_id: str | None = None


class EventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: uuid.UUID
    attempt_id: uuid.UUID | None
    event_type: str
    event_source: str
    severity: str
    payload_json: dict | None
    created_at: datetime
    trace_id: str | None
    span_id: str | None


class EventList(BaseModel):
    items: list[EventRead]
    total: int
