"""Failure injection tests — observer fallthrough, context timeout, stale worker, etc."""

from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.context.lessons import derive_lessons
from app.context.schemas import ContextPackData
from app.coordinator.service import CoordinatorService
from app.db.models import ContextPack, MemoryItem, ObserverReport, RunEvent
from app.observer.classifier import classify
from app.observer.schemas import FailureCategory
from app.observer.service import ObserverService
from tests.factories import (
    create_artifact,
    create_attempt,
    create_observer_report,
    create_run,
)


class TestObserverAnalysisFallthrough:
    """Observer analysis exception => unknown_failure event emitted, no crash."""

    async def test_observer_exception_emits_event(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded", exit_code=0)
        await db_session.commit()

        svc = ObserverService(db_session)
        with patch.object(svc, "_analyze_inner", side_effect=RuntimeError("injected")):
            result = await svc.analyze(run.id)

        assert result is None

        events = await db_session.execute(
            select(RunEvent).where(
                RunEvent.run_id == run.id,
                RunEvent.event_type == "observer_analysis_failed",
            )
        )
        assert events.scalars().first() is not None


class TestContextAssemblyTimeout:
    """Context assembly timeout => canonical empty pack persisted."""

    async def test_timeout_persists_empty_pack(self, db_session):
        run = await create_run(db_session, status="running")
        await db_session.commit()

        svc = CoordinatorService(db_session)

        with patch(
            "app.context.service.ContextService.assemble_and_persist",
            side_effect=RuntimeError("simulated error"),
        ):
            await svc._assemble_context(run.id)

        result = await db_session.execute(
            select(ContextPack).where(ContextPack.run_id == run.id)
        )
        pack = result.scalar_one()
        data = ContextPackData.model_validate(pack.context_json)
        assert data.assembly_notes[0].message == "No context available."


class TestStaleWorker:
    """Stale worker (missing heartbeat) => reaper resolves."""

    async def test_stale_worker_resolved(self, db_session):
        run = await create_run(db_session, status="running")
        attempt = await create_attempt(
            db_session, run, status="running",
            worker_id="w-dead",
            last_heartbeat_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
        await db_session.commit()

        svc = CoordinatorService(db_session)
        await svc.reap_stale_attempt(attempt)

        await db_session.refresh(attempt)
        assert attempt.status == "timed_out"
        assert attempt.failure_reason_code == "stale_heartbeat"


class TestMissingArtifacts:
    """Missing artifacts => artifact_missing classification."""

    async def test_missing_stdout_artifact(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded", exit_code=0)
        cat, _, _, evidence = classify(run, attempt, [], [])
        assert cat == FailureCategory.ARTIFACT_MISSING
        assert any("stdout" in e.ref for e in evidence)


class TestRepeatedLessonDerivation:
    """Repeated lesson derivation => reinforcement, no duplicates."""

    async def test_repeated_lessons_reinforce(self, db_session):
        for i in range(5):
            run = await create_run(db_session, status="failed")
            att = await create_attempt(db_session, run, status="failed")
            rpt = await create_observer_report(
                db_session, run, attempt=att, failure_category="sandbox_timeout"
            )
            await db_session.flush()
            await derive_lessons(db_session, rpt)
            await db_session.flush()

        result = await db_session.execute(
            select(MemoryItem).where(MemoryItem.key == "timeout_sizing")
        )
        items = result.scalars().all()
        assert len(items) == 1
        assert items[0].priority == 54
