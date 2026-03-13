from enum import StrEnum
from typing import Literal

from pydantic import BaseModel


class HealthStatus(StrEnum):
    HEALTHY = "healthy"
    WARNING = "warning"
    DEGRADED = "degraded"
    FAILED = "failed"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class FailureCategory(StrEnum):
    SUCCESS_CLEAN = "success_clean"
    SUCCESS_WITH_WARNINGS = "success_with_warnings"
    SANDBOX_TIMEOUT = "sandbox_timeout"
    WORKER_STALE = "worker_stale"
    SANDBOX_LAUNCH_FAILURE = "sandbox_launch_failure"
    NONZERO_EXIT = "nonzero_exit"
    EMPTY_OUTPUT = "empty_output"
    ARTIFACT_MISSING = "artifact_missing"
    ORPHAN_RECONCILED = "orphan_reconciled"
    UNKNOWN_FAILURE = "unknown_failure"


class EvidenceItem(BaseModel):
    kind: Literal["event", "artifact", "field", "timing"]
    ref: str
    note: str


class ObserverReportData(BaseModel):
    health_status: HealthStatus
    failure_category: FailureCategory
    confidence: Confidence
    root_cause_summary: str
    recommended_action: str
    evidence: list[EvidenceItem]
