import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ObserverReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    attempt_id: uuid.UUID | None
    report_version: int
    classifier_version: str
    terminal_run_status: str
    terminal_attempt_status: str | None
    health_status: str
    failure_category: str
    root_cause_summary: str
    recommended_action: str
    confidence: str
    evidence_json: list[dict]
    created_at: datetime
    updated_at: datetime
