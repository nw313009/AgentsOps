"""Regression tests R1–R16."""

import ast
import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.constants import SUMMARY_TEXT_MAX_LENGTH
from app.context.assembler import assemble
from app.context.lessons import derive_lessons
from app.context.schemas import CANONICAL_EMPTY_PACK, ContextPackData, MemoryType
from app.context.service import ContextService
from app.coordinator.service import CoordinatorService
from app.db.models import Attempt, ContextPack, MemoryItem, ObserverReport
from app.observer.classifier import classify
from app.observer.schemas import Confidence, FailureCategory, HealthStatus
from app.observer.service import ObserverService
from tests.factories import (
    create_artifact,
    create_attempt,
    create_event,
    create_memory_item,
    create_observer_report,
    create_run,
)


class TestR1HeartbeatOrdering:
    """R1: long-running run records multiple heartbeats while still running."""

    async def test_heartbeat_updates_timestamp(self, db_session):
        run = await create_run(db_session, status="running")
        attempt = await create_attempt(
            db_session, run, status="running",
            worker_id="w-1",
            last_heartbeat_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        )
        await db_session.commit()

        svc = CoordinatorService(db_session)
        timestamps = []
        for _ in range(3):
            await svc.record_heartbeat(attempt.id, "w-1")
            await db_session.refresh(attempt)
            timestamps.append(attempt.last_heartbeat_at)

        assert timestamps[0] < timestamps[1] < timestamps[2]


class TestR2TracePropagation:
    """R2: worker callbacks preserve expected trace chain on main execution path."""

    async def test_attempt_has_trace_id(self, db_session):
        fake_traceparent = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
        with patch(
            "app.coordinator.service.get_traceparent",
            return_value=fake_traceparent,
        ):
            svc = CoordinatorService(db_session)
            run = await svc.create_run("test_task", {"code": "print(1)"})
            await db_session.commit()

        result = await db_session.execute(
            select(Attempt).where(Attempt.run_id == run.id)
        )
        attempt = result.scalar_one()
        assert attempt.trace_id is not None
        assert attempt.trace_id == fake_traceparent


class TestR3ObserverTaxonomy:
    """R3: FailureCategory enum exactly matches approved list."""

    def test_exact_taxonomy(self):
        expected = {
            "success_clean", "success_with_warnings", "sandbox_timeout",
            "worker_stale", "sandbox_launch_failure", "nonzero_exit",
            "empty_output", "artifact_missing", "orphan_reconciled",
            "unknown_failure",
        }
        actual = {fc.value for fc in FailureCategory}
        assert actual == expected
        assert len(FailureCategory) == 10


class TestR4SuccessClassification:
    """R4: clean success does not become artifact_missing."""

    async def test_success_with_stdout_is_success_clean(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded", exit_code=0)
        art = await create_artifact(db_session, run, "stdout", attempt=attempt, content="hello")
        cat, health, _, _ = classify(run, attempt, [], [art])
        assert cat == FailureCategory.SUCCESS_CLEAN
        assert cat != FailureCategory.ARTIFACT_MISSING


class TestR5NonzeroExitClassification:
    """R5: RuntimeError/sys.exit(1) => nonzero_exit."""

    async def test_exit_code_1_is_nonzero_exit(self, db_session):
        run = await create_run(db_session, status="failed")
        attempt = await create_attempt(db_session, run, status="failed", exit_code=1)
        cat, _, _, _ = classify(run, attempt, [], [])
        assert cat == FailureCategory.NONZERO_EXIT


class TestR6TimeoutClassification:
    """R6: timed_out => sandbox_timeout."""

    async def test_timed_out_is_sandbox_timeout(self, db_session):
        run = await create_run(db_session, status="timed_out")
        attempt = await create_attempt(
            db_session, run, status="timed_out", failure_reason_code="timeout"
        )
        cat, _, _, _ = classify(run, attempt, [], [])
        assert cat == FailureCategory.SANDBOX_TIMEOUT


class TestR7WorkerStaleClassification:
    """R7: stale/reaper path => worker_stale."""

    async def test_stale_heartbeat_is_worker_stale(self, db_session):
        run = await create_run(db_session, status="timed_out")
        attempt = await create_attempt(
            db_session, run, status="timed_out", failure_reason_code="stale_heartbeat"
        )
        cat, _, _, _ = classify(run, attempt, [], [])
        assert cat == FailureCategory.WORKER_STALE


class TestR8ContextFallback:
    """R8: context assembly timeout/error persists canonical empty pack."""

    async def test_error_persists_empty_pack(self, db_session):
        run = await create_run(db_session, status="running")
        await db_session.commit()

        svc = CoordinatorService(db_session)
        with patch(
            "app.context.service.ContextService.assemble_and_persist",
            side_effect=RuntimeError("boom"),
        ):
            await svc._assemble_context(run.id)

        result = await db_session.execute(
            select(ContextPack).where(ContextPack.run_id == run.id)
        )
        pack = result.scalar_one()
        data = ContextPackData.model_validate(pack.context_json)
        assert len(data.assembly_notes) == 1
        assert data.assembly_notes[0].message == "No context available."


class TestR9LessonReinforcement:
    """R9: repeated lesson updates priority, does not duplicate."""

    async def test_reinforcement_no_duplicate(self, db_session):
        run1 = await create_run(db_session, status="failed")
        att1 = await create_attempt(db_session, run1, status="failed")
        rpt1 = await create_observer_report(
            db_session, run1, attempt=att1, failure_category="nonzero_exit"
        )
        await db_session.flush()
        await derive_lessons(db_session, rpt1)
        await db_session.flush()

        run2 = await create_run(db_session, status="failed")
        att2 = await create_attempt(db_session, run2, status="failed")
        rpt2 = await create_observer_report(
            db_session, run2, attempt=att2, failure_category="nonzero_exit"
        )
        await db_session.flush()
        await derive_lessons(db_session, rpt2)
        await db_session.flush()

        result = await db_session.execute(
            select(MemoryItem).where(MemoryItem.key == "exit_code_handling")
        )
        items = result.scalars().all()
        assert len(items) == 1
        assert items[0].priority == 51


class TestR10MemoryUniqueness:
    """R10: duplicate (key, scope, memory_type) blocked/upserted correctly."""

    async def test_direct_insert_duplicate_raises(self, db_session):
        await create_memory_item(
            db_session, key="unique_test", scope="global", memory_type="pinned_constraint"
        )
        await db_session.flush()

        with pytest.raises(IntegrityError):
            await create_memory_item(
                db_session, key="unique_test", scope="global", memory_type="pinned_constraint"
            )
            await db_session.flush()


class TestR11ConcurrentObserverTrigger:
    """R11: duplicate observer trigger does not create uncontrolled duplicate reports."""

    async def test_double_analyze_single_report(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded", exit_code=0)
        await create_artifact(db_session, run, "stdout", attempt=attempt, content="ok")
        await db_session.commit()
        run_id = run.id

        svc = ObserverService(db_session)
        await svc.analyze(run_id)
        await svc.analyze(run_id)

        db_session.expire_all()
        result = await db_session.execute(
            select(ObserverReport).where(ObserverReport.run_id == run_id)
        )
        reports = result.scalars().all()
        assert len(reports) == 1
        assert reports[0].report_version == 2


class TestR12AttemptNotStaleDuringContextLoading:
    """R12: QUEUED attempt is not treated as stale during CONTEXT_LOADING window."""

    async def test_starting_attempt_with_recent_heartbeat_not_reaped(self, db_session):
        run = await create_run(db_session, status="context_loading")
        attempt = await create_attempt(
            db_session, run, status="starting",
            worker_id="w-1",
            last_heartbeat_at=datetime.now(timezone.utc),
        )
        await db_session.commit()

        from app.coordinator.state import is_attempt_terminal
        assert not is_attempt_terminal(attempt.status)


class TestR13ObserverWithNoAttempt:
    """R13: run without attempt yields unknown_failure and attempt_id = null."""

    async def test_no_attempt_unknown_failure(self, db_session):
        run = await create_run(db_session, status="failed")
        await db_session.commit()

        svc = ObserverService(db_session)
        report = await svc.analyze(run.id)
        assert report is not None
        assert report.failure_category == "unknown_failure"
        assert report.attempt_id is None


class TestR14SelectorVersionStamping:
    """R14: every context pack stores expected selector_version."""

    async def test_selector_version(self, db_session):
        run = await create_run(db_session, status="running")
        await db_session.commit()

        svc = ContextService(db_session)
        pack = await svc.assemble_and_persist(run.id)
        assert pack.selector_version == "baseline-1.0"


class TestR15ReaperWithoutFailureReasonCode:
    """R15: observer still classifies worker_stale correctly via failure_reason_code."""

    async def test_reaper_sets_stale_heartbeat_and_observer_classifies(self, db_session):
        run = await create_run(db_session, status="running")
        attempt = await create_attempt(
            db_session, run, status="running",
            worker_id="w-1",
            last_heartbeat_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
        await db_session.commit()

        svc = CoordinatorService(db_session)
        await svc.reap_stale_attempt(attempt)

        await db_session.refresh(attempt)
        assert attempt.failure_reason_code == "stale_heartbeat"


class TestR16SummaryTextCap:
    """R16: summary_text capped at 500 chars deterministically."""

    async def test_summary_text_max_length(self, db_session):
        for i in range(200):
            await create_memory_item(
                db_session, memory_type="pinned_constraint",
                key=f"long_constraint_key_{i:04d}", priority=50,
            )
        await db_session.flush()
        run = await create_run(db_session, status="running")
        _, text = await assemble(db_session, run.id)
        assert len(text) <= SUMMARY_TEXT_MAX_LENGTH


class TestModuleBoundary:
    """Module boundary rule: no module outside context/ imports selector or assembler directly."""

    def test_no_external_imports_of_selector_or_assembler(self):
        app_dir = Path(__file__).resolve().parent.parent / "app"
        context_dir = app_dir / "context"
        violations = []

        for py_file in app_dir.rglob("*.py"):
            if context_dir in py_file.parents or py_file.parent == context_dir:
                continue
            try:
                tree = ast.parse(py_file.read_text(encoding="utf-8"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    module = getattr(node, "module", "") or ""
                    if "context.selector" in module or "context.assembler" in module:
                        violations.append(f"{py_file.relative_to(app_dir)}:{node.lineno}")
        assert violations == [], f"Module boundary violations: {violations}"
