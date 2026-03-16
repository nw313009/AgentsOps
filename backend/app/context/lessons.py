"""
Lesson derivation — maps observer failure categories to operational lessons.

Called after an observer report is persisted. Lessons are upserted into
memory_items with reinforcement (priority bumps on subsequent occurrences).
"""

from __future__ import annotations

import uuid

import structlog
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.schemas import MemoryType
from app.db.models import MemoryItem, ObserverReport, RunEvent

log = structlog.get_logger()

LESSON_MAP: dict[str, tuple[str, str]] = {
    "worker_stale": (
        "heartbeat_failure_path",
        "Worker heartbeat lapsed — possible worker crash or network partition. "
        "Verify heartbeat interval and stale threshold settings.",
    ),
    "sandbox_timeout": (
        "timeout_sizing",
        "Sandbox execution timed out — task may contain blocking code or the "
        "timeout is too short for the workload.",
    ),
    "artifact_missing": (
        "artifact_pipeline_validation",
        "Expected artifacts were not produced — check artifact creation timing "
        "and ensure the sandbox writes output before exit.",
    ),
    "nonzero_exit": (
        "exit_code_handling",
        "Sandbox exited with a non-zero exit code — inspect stderr and exit "
        "code to diagnose the failure.",
    ),
}


async def derive_lessons(
    session: AsyncSession, report: ObserverReport
) -> None:
    category = report.failure_category
    mapping = LESSON_MAP.get(category)
    if mapping is None:
        return

    key, text = mapping

    stmt = pg_insert(MemoryItem).values(
        id=uuid.uuid4(),
        memory_type=MemoryType.OPERATIONAL_LESSON,
        scope="global",
        key=key,
        value_json={"text": text, "source_category": category},
        priority=50,
        source_run_id=report.run_id,
        source_observer_report_id=report.id,
        is_pinned=False,
    ).on_conflict_do_update(
        constraint="uq_memory_items_key_scope_type",
        set_={
            "priority": func.least(MemoryItem.priority + 1, 100),
            "updated_at": func.now(),
            "source_run_id": report.run_id,
            "source_observer_report_id": report.id,
            "value_json": {"text": text, "source_category": category},
        },
    )
    await session.execute(stmt)

    event = RunEvent(
        run_id=report.run_id,
        attempt_id=None,
        event_type="lesson_derived",
        event_source="context",
        severity="info",
        payload_json={
            "lesson_key": key,
            "source_category": category,
        },
    )
    session.add(event)
    await session.flush()

    log.info(
        "context.lesson_derived",
        run_id=str(report.run_id),
        lesson_key=key,
        category=category,
    )
