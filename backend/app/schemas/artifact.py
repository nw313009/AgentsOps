import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    attempt_id: uuid.UUID | None
    artifact_type: str
    uri_or_path: str
    metadata_json: dict | None
    created_at: datetime


class ArtifactList(BaseModel):
    items: list[ArtifactRead]
    total: int
