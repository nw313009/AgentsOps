"""
Observer summarizer — deterministic template-based summaries.

Each FailureCategory maps to a fixed summary + recommended-action template,
parameterised with evidence values (exit codes, timestamps, etc.).
"""

from __future__ import annotations

from app.db.models import Attempt, Run
from app.observer.schemas import (
    Confidence,
    EvidenceItem,
    FailureCategory,
    HealthStatus,
)

type SummarizeResult = tuple[str, str]

_TEMPLATES: dict[FailureCategory, tuple[str, str]] = {
    FailureCategory.SUCCESS_CLEAN: (
        "Run completed successfully. The task executed without errors or warnings.",
        "No action required.",
    ),
    FailureCategory.SUCCESS_WITH_WARNINGS: (
        "Run completed successfully but produced {warning_count} warning(s) during execution.",
        "Review warning events in the event log to determine if they indicate a latent issue.",
    ),
    FailureCategory.SANDBOX_TIMEOUT: (
        "The sandbox exceeded its {timeout}s time limit and was terminated.",
        "Increase the timeout or optimise the task to complete within the limit.",
    ),
    FailureCategory.WORKER_STALE: (
        "The worker stopped sending heartbeats and the attempt was reaped after the staleness threshold.",
        "Investigate worker health. Check for OOM kills, network partitions, or worker crashes in infrastructure logs.",
    ),
    FailureCategory.SANDBOX_LAUNCH_FAILURE: (
        "The sandbox container failed to launch. The task never started executing.",
        "Verify the sandbox image exists and Docker is healthy. Check coordinator logs for container errors.",
    ),
    FailureCategory.NONZERO_EXIT: (
        "The sandbox process exited with code {exit_code}. The task did not complete successfully.",
        "Check stderr output for error details. Fix the task script and re-submit the run.",
    ),
    FailureCategory.EMPTY_OUTPUT: (
        "The task produced empty stdout/stderr output despite reaching a terminal state.",
        "Verify the task script writes to stdout/stderr. Check if the sandbox was killed before output was flushed.",
    ),
    FailureCategory.ARTIFACT_MISSING: (
        "Expected artifact(s) ({missing_artifacts}) were not produced by the task.",
        "Confirm the task script generates the required output artifacts. Review sandbox logs for write errors.",
    ),
    FailureCategory.ORPHAN_RECONCILED: (
        "Orphan container(s) from a previous coordinator crash were detected and cleaned up during reconciliation.",
        "Monitor infrastructure stability. Orphan cleanup ran automatically on startup.",
    ),
    FailureCategory.UNKNOWN_FAILURE: (
        "The run ended in a terminal state ({run_status}) but no specific failure pattern was identified.",
        "Inspect the full event log and attempt details manually. Consider filing a bug if this recurs.",
    ),
}


def summarize(
    category: FailureCategory,
    health: HealthStatus,
    confidence: Confidence,
    evidence: list[EvidenceItem],
    run: Run,
    attempt: Attempt | None,
) -> SummarizeResult:
    summary_tpl, action_tpl = _TEMPLATES[category]

    warning_count = sum(
        1 for e in evidence if e.kind == "event" and "Warning-severity" in e.note
    )
    exit_code = attempt.exit_code if attempt else None
    timeout = attempt.timeout_seconds if attempt else "unknown"

    missing_artifacts = ", ".join(
        e.ref.split("=", 1)[1]
        for e in evidence
        if e.kind == "artifact" and e.ref.startswith("missing_types=")
    ) or "unknown"

    fmt = {
        "warning_count": warning_count,
        "exit_code": exit_code,
        "timeout": timeout,
        "run_status": run.status,
        "missing_artifacts": missing_artifacts,
    }

    root_cause = summary_tpl.format(**fmt)
    recommended_action = action_tpl.format(**fmt)
    return root_cause, recommended_action
