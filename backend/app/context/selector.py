"""
Deterministic context selector — fetches and ranks memory items and
recent run/observer data for assembly into a context pack.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.schemas import ContextRef, MemoryType
from app.coordinator.state import is_run_terminal
from app.db.models import MemoryItem, ObserverReport, Run

FACT_CAP = 10
LESSON_CAP = 10
PRIOR_RUN_CAP = 5
OBSERVER_REF_CAP = 5

FAILURE_WARNING_CATEGORIES = frozenset({
    "sandbox_timeout",
    "worker_stale",
    "sandbox_launch_failure",
    "nonzero_exit",
    "empty_output",
    "artifact_missing",
    "orphan_reconciled",
    "unknown_failure",
    "success_with_warnings",
})


async def select_pinned_constraints(session: AsyncSession) -> list[MemoryItem]:
    result = await session.execute(
        select(MemoryItem)
        .where(MemoryItem.memory_type == MemoryType.PINNED_CONSTRAINT)
        .order_by(MemoryItem.priority.desc(), MemoryItem.created_at.asc())
    )
    return list(result.scalars().all())


async def select_project_facts(session: AsyncSession) -> list[MemoryItem]:
    result = await session.execute(
        select(MemoryItem)
        .where(MemoryItem.memory_type == MemoryType.PROJECT_FACT)
        .order_by(MemoryItem.priority.desc(), MemoryItem.created_at.asc())
        .limit(FACT_CAP)
    )
    return list(result.scalars().all())


async def select_operational_lessons(session: AsyncSession) -> list[MemoryItem]:
    """Top lessons by priority DESC, updated_at DESC. Prefer failure/warning categories."""
    result = await session.execute(
        select(MemoryItem)
        .where(MemoryItem.memory_type == MemoryType.OPERATIONAL_LESSON)
        .order_by(MemoryItem.priority.desc(), MemoryItem.updated_at.desc())
        .limit(LESSON_CAP)
    )
    return list(result.scalars().all())


async def select_prior_run_refs(session: AsyncSession) -> list[ContextRef]:
    result = await session.execute(
        select(Run)
        .where(Run.status.in_(
            ["succeeded", "failed", "timed_out", "cancelled"]
        ))
        .order_by(Run.created_at.desc())
        .limit(PRIOR_RUN_CAP)
    )
    runs = result.scalars().all()
    return [
        ContextRef(
            kind="prior_run",
            ref=str(r.id),
            note=f"status={r.status}, task_type={r.task_type}",
        )
        for r in runs
    ]


async def select_observer_refs(session: AsyncSession) -> list[ContextRef]:
    result = await session.execute(
        select(ObserverReport)
        .order_by(ObserverReport.created_at.desc())
        .limit(OBSERVER_REF_CAP)
    )
    reports = result.scalars().all()
    return [
        ContextRef(
            kind="observer_report",
            ref=str(rpt.id),
            note=f"run_id={rpt.run_id}, category={rpt.failure_category}, health={rpt.health_status}",
        )
        for rpt in reports
    ]
