import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class RunCreate(BaseModel):
    task_type: str = "execute_code"
    user_input: dict | None = None
    max_attempts: int = 3
    timeout_seconds: int = 300


class RunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_type: str
    user_input: dict | None
    status: str
    max_attempts: int
    current_attempt_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    cancellation_requested_at: datetime | None
    final_result_summary: dict | None


class RunList(BaseModel):
    items: list[RunRead]
    total: int
