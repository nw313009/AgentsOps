import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AttemptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    attempt_number: int
    status: str
    worker_id: str | None
    sandbox_container_id: str | None
    started_at: datetime | None
    finished_at: datetime | None
    last_heartbeat_at: datetime | None
    timeout_seconds: int
    exit_code: int | None
    failure_reason_code: str | None
    failure_summary: str | None
    trace_id: str | None


class AttemptList(BaseModel):
    items: list[AttemptRead]
    total: int


class AttemptResultSubmit(BaseModel):
    """Payload the worker POSTs to /v1/attempts/{id}/result."""
    status: str  # succeeded | failed | timed_out
    exit_code: int | None = None
    failure_reason_code: str | None = None
    failure_summary: str | None = None
    stdout: str | None = None
    stderr: str | None = None


class HeartbeatPayload(BaseModel):
    worker_id: str
    sandbox_container_id: str | None = None
