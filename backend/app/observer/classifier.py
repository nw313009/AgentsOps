"""
Observer classifier — approved 10-rule precedence chain.

Precedence (first match wins category):
  1. sandbox_timeout
  2. worker_stale
  3. sandbox_launch_failure
  4. nonzero_exit
  5. artifact_missing
  6. empty_output
  7. orphan_reconciled
  8. success_with_warnings
  9. success_clean
 10. unknown_failure

All rules always run so that orphan-related evidence (and other lower-priority
evidence) is preserved in evidence_json even when a higher-priority rule wins.
"""

from __future__ import annotations

from app.db.models import Artifact, Attempt, Run, RunEvent
from app.observer.schemas import (
    Confidence,
    EvidenceItem,
    FailureCategory,
    HealthStatus,
)

SANDBOX_FAILURE_EVENTS = frozenset({
    "sandbox_launch_failed",
    "sandbox_pull_failed",
    "sandbox_create_failed",
    "sandbox_start_failed",
})

EXPECTED_ARTIFACT_TYPES = frozenset({"stdout"})

type ClassifyResult = tuple[FailureCategory, HealthStatus, Confidence, list[EvidenceItem]]


def classify(
    run: Run,
    attempt: Attempt | None,
    events: list[RunEvent],
    artifacts: list[Artifact],
) -> ClassifyResult:
    evidence: list[EvidenceItem] = []
    category: FailureCategory | None = None
    health: HealthStatus | None = None
    confidence: Confidence | None = None

    def _set(cat: FailureCategory, h: HealthStatus, c: Confidence) -> None:
        nonlocal category, health, confidence
        if category is None:
            category = cat
            health = h
            confidence = c

    # ── Rule 1: sandbox_timeout ───────────────────────────────────────────
    if (
        attempt
        and attempt.status == "timed_out"
        and attempt.failure_reason_code != "stale_heartbeat"
    ):
        evidence.append(EvidenceItem(
            kind="field",
            ref=f"attempt.status={attempt.status}",
            note=f"Attempt timed out after {attempt.timeout_seconds}s",
        ))
        _set(FailureCategory.SANDBOX_TIMEOUT, HealthStatus.FAILED, Confidence.HIGH)

    # ── Rule 2: worker_stale ─────────────────────────────────────────────
    if attempt and attempt.failure_reason_code == "stale_heartbeat":
        evidence.append(EvidenceItem(
            kind="field",
            ref="attempt.failure_reason_code=stale_heartbeat",
            note="Worker heartbeat lapsed; attempt reaped by coordinator",
        ))
        _set(FailureCategory.WORKER_STALE, HealthStatus.FAILED, Confidence.HIGH)

    # ── Rule 3: sandbox_launch_failure ───────────────────────────────────
    sandbox_fail_events = [e for e in events if e.event_type in SANDBOX_FAILURE_EVENTS]
    if sandbox_fail_events:
        for e in sandbox_fail_events:
            evidence.append(EvidenceItem(
                kind="event",
                ref=f"event_type={e.event_type}",
                note=f"Sandbox launch failure event at {e.created_at.isoformat()}",
            ))
        _set(FailureCategory.SANDBOX_LAUNCH_FAILURE, HealthStatus.FAILED, Confidence.HIGH)

    # ── Rule 4: nonzero_exit ─────────────────────────────────────────────
    if (
        run.status == "failed"
        and attempt
        and attempt.exit_code is not None
        and attempt.exit_code != 0
    ):
        evidence.append(EvidenceItem(
            kind="field",
            ref=f"attempt.exit_code={attempt.exit_code}",
            note=f"Process exited with code {attempt.exit_code}",
        ))
        _set(FailureCategory.NONZERO_EXIT, HealthStatus.FAILED, Confidence.HIGH)

    # ── Rule 5: artifact_missing ─────────────────────────────────────────
    if attempt and run.status in ("succeeded", "failed"):
        present_types = {a.artifact_type for a in artifacts}
        missing = EXPECTED_ARTIFACT_TYPES - present_types
        if missing:
            evidence.append(EvidenceItem(
                kind="artifact",
                ref=f"missing_types={','.join(sorted(missing))}",
                note=f"Expected artifact(s) not found: {', '.join(sorted(missing))}",
            ))
            _set(FailureCategory.ARTIFACT_MISSING, HealthStatus.DEGRADED, Confidence.MEDIUM)

    # ── Rule 6: empty_output ─────────────────────────────────────────────
    # Only flag when stdout is empty. Empty stderr is normal on success.
    if attempt and run.status in ("succeeded", "failed"):
        for a in artifacts:
            if a.artifact_type == "stdout":
                content = (a.metadata_json or {}).get("content", "")
                if isinstance(content, str) and content.strip() == "":
                    evidence.append(EvidenceItem(
                        kind="artifact",
                        ref=f"artifact_type={a.artifact_type}",
                        note=f"{a.artifact_type} artifact exists but is empty",
                    ))
                    _set(FailureCategory.EMPTY_OUTPUT, HealthStatus.WARNING, Confidence.MEDIUM)

    # ── Rule 7: orphan_reconciled ────────────────────────────────────────
    # Orphan evidence is ALWAYS collected regardless of which rule wins,
    # ensuring it is preserved in evidence_json per spec requirement.
    orphan_events = [
        e for e in events
        if e.event_type in ("orphan_container_detected", "orphan_container_killed")
    ]
    if orphan_events:
        for e in orphan_events:
            evidence.append(EvidenceItem(
                kind="event",
                ref=f"event_type={e.event_type}",
                note=f"Orphan container event at {e.created_at.isoformat()}",
            ))
        _set(FailureCategory.ORPHAN_RECONCILED, HealthStatus.DEGRADED, Confidence.MEDIUM)

    # ── Rule 8: success_with_warnings ────────────────────────────────────
    warning_events = [e for e in events if e.severity == "warning"]
    if run.status == "succeeded" and warning_events:
        for e in warning_events[:5]:
            evidence.append(EvidenceItem(
                kind="event",
                ref=f"event_type={e.event_type}",
                note=f"Warning-severity event: {e.event_type}",
            ))
        _set(FailureCategory.SUCCESS_WITH_WARNINGS, HealthStatus.WARNING, Confidence.MEDIUM)

    # ── Rule 9: success_clean ────────────────────────────────────────────
    if run.status == "succeeded":
        evidence.append(EvidenceItem(
            kind="field",
            ref="run.status=succeeded",
            note="Run completed successfully with no warnings",
        ))
        if attempt and attempt.exit_code == 0:
            evidence.append(EvidenceItem(
                kind="field",
                ref="attempt.exit_code=0",
                note="Process exited cleanly",
            ))
        _set(FailureCategory.SUCCESS_CLEAN, HealthStatus.HEALTHY, Confidence.HIGH)

    # ── Rule 10: unknown_failure (fallback) ──────────────────────────────
    if category is None:
        evidence.append(EvidenceItem(
            kind="field",
            ref=f"run.status={run.status}",
            note="No specific failure pattern matched",
        ))
        if attempt:
            evidence.append(EvidenceItem(
                kind="field",
                ref=f"attempt.status={attempt.status}",
                note=f"Attempt ended in {attempt.status}",
            ))
        category = FailureCategory.UNKNOWN_FAILURE
        health = HealthStatus.FAILED
        confidence = Confidence.LOW

    return category, health, confidence, evidence  # type: ignore[return-value]
