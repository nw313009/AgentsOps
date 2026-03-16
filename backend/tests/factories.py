"""Reusable factory functions for all entities."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Artifact,
    Attempt,
    ContextPack,
    MemoryItem,
    ObserverReport,
    Run,
    RunEvent,
)


async def create_run(
    session: AsyncSession, *, status: str = "pending", **overrides
) -> Run:
    defaults = dict(
        id=uuid.uuid4(),
        task_type="test_task",
        user_input={"code": "print('hello')"},
        status=status,
        max_attempts=3,
    )
    defaults.update(overrides)
    run = Run(**defaults)
    session.add(run)
    await session.flush()
    return run


async def create_attempt(
    session: AsyncSession, run: Run, *, status: str = "pending", **overrides
) -> Attempt:
    defaults = dict(
        id=uuid.uuid4(),
        run_id=run.id,
        attempt_number=overrides.pop("attempt_number", 1),
        status=status,
        timeout_seconds=300,
    )
    defaults.update(overrides)
    attempt = Attempt(**defaults)
    session.add(attempt)
    await session.flush()
    run.current_attempt_id = attempt.id
    session.add(run)
    await session.flush()
    return attempt


async def create_event(
    session: AsyncSession,
    run: Run,
    event_type: str,
    *,
    attempt: Attempt | None = None,
    severity: str = "info",
    event_source: str = "test",
    payload_json: dict | None = None,
) -> RunEvent:
    event = RunEvent(
        run_id=run.id,
        attempt_id=attempt.id if attempt else None,
        event_type=event_type,
        event_source=event_source,
        severity=severity,
        payload_json=payload_json,
    )
    session.add(event)
    await session.flush()
    return event


async def create_artifact(
    session: AsyncSession,
    run: Run,
    artifact_type: str = "stdout",
    *,
    attempt: Attempt | None = None,
    content: str = "hello world",
) -> Artifact:
    artifact = Artifact(
        id=uuid.uuid4(),
        run_id=run.id,
        attempt_id=attempt.id if attempt else None,
        artifact_type=artifact_type,
        uri_or_path=f"memory://{artifact_type}/{uuid.uuid4()}",
        metadata_json={"content": content},
    )
    session.add(artifact)
    await session.flush()
    return artifact


async def create_observer_report(
    session: AsyncSession,
    run: Run,
    *,
    attempt: Attempt | None = None,
    failure_category: str = "success_clean",
    health_status: str = "healthy",
    confidence: str = "high",
    **overrides,
) -> ObserverReport:
    defaults = dict(
        id=uuid.uuid4(),
        run_id=run.id,
        attempt_id=attempt.id if attempt else None,
        report_version=1,
        classifier_version="baseline-1.0",
        terminal_run_status=run.status,
        terminal_attempt_status=attempt.status if attempt else None,
        health_status=health_status,
        failure_category=failure_category,
        root_cause_summary="Test root cause",
        recommended_action="Test action",
        confidence=confidence,
        evidence_json=[],
    )
    defaults.update(overrides)
    report = ObserverReport(**defaults)
    session.add(report)
    await session.flush()
    return report


async def create_context_pack(
    session: AsyncSession,
    run: Run,
    *,
    context_json: dict | None = None,
    summary_text: str = "Test summary",
    **overrides,
) -> ContextPack:
    defaults = dict(
        id=uuid.uuid4(),
        run_id=run.id,
        pack_version=1,
        selector_version="baseline-1.0",
        summary_text=summary_text,
        context_json=context_json or {
            "pinned_constraints": [],
            "relevant_project_facts": [],
            "relevant_operational_lessons": [],
            "prior_run_refs": [],
            "observer_refs": [],
            "assembly_notes": [],
        },
    )
    defaults.update(overrides)
    pack = ContextPack(**defaults)
    session.add(pack)
    await session.flush()
    return pack


async def create_memory_item(
    session: AsyncSession,
    *,
    memory_type: str = "pinned_constraint",
    scope: str = "global",
    key: str | None = None,
    value_json: dict | None = None,
    priority: int = 50,
    is_pinned: bool = False,
    **overrides,
) -> MemoryItem:
    defaults = dict(
        id=uuid.uuid4(),
        memory_type=memory_type,
        scope=scope,
        key=key or f"test_key_{uuid.uuid4().hex[:8]}",
        value_json=value_json or {"text": "test value"},
        priority=priority,
        is_pinned=is_pinned,
    )
    defaults.update(overrides)
    item = MemoryItem(**defaults)
    session.add(item)
    await session.flush()
    return item
