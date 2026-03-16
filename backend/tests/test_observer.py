"""Observer service tests — classifier, summarizer, service, API."""

import uuid

import pytest
from sqlalchemy import select

from app.db.models import ObserverReport
from app.observer.classifier import classify
from app.observer.schemas import Confidence, FailureCategory, HealthStatus
from app.observer.service import ObserverService
from app.observer.summarizer import summarize
from tests.factories import (
    create_artifact,
    create_attempt,
    create_event,
    create_run,
)


# ── Classifier precedence tests ──────────────────────────────────────────────


class TestClassifierPrecedence:
    async def test_success_clean(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded", exit_code=0)
        art = await create_artifact(db_session, run, "stdout", attempt=attempt, content="output")
        cat, health, conf, _ = classify(run, attempt, [], [art])
        assert cat == FailureCategory.SUCCESS_CLEAN
        assert health == HealthStatus.HEALTHY
        assert conf == Confidence.HIGH

    async def test_sandbox_timeout(self, db_session):
        run = await create_run(db_session, status="timed_out")
        attempt = await create_attempt(
            db_session, run, status="timed_out", failure_reason_code="timeout"
        )
        cat, health, conf, evidence = classify(run, attempt, [], [])
        assert cat == FailureCategory.SANDBOX_TIMEOUT
        assert health == HealthStatus.FAILED
        assert conf == Confidence.HIGH

    async def test_worker_stale(self, db_session):
        run = await create_run(db_session, status="timed_out")
        attempt = await create_attempt(
            db_session, run, status="timed_out", failure_reason_code="stale_heartbeat"
        )
        cat, health, conf, _ = classify(run, attempt, [], [])
        assert cat == FailureCategory.WORKER_STALE
        assert health == HealthStatus.FAILED

    async def test_sandbox_launch_failure(self, db_session):
        run = await create_run(db_session, status="failed")
        attempt = await create_attempt(db_session, run, status="failed")
        event = await create_event(
            db_session, run, "sandbox_launch_failed", attempt=attempt
        )
        cat, _, _, _ = classify(run, attempt, [event], [])
        assert cat == FailureCategory.SANDBOX_LAUNCH_FAILURE

    async def test_nonzero_exit(self, db_session):
        run = await create_run(db_session, status="failed")
        attempt = await create_attempt(db_session, run, status="failed", exit_code=1)
        cat, health, conf, _ = classify(run, attempt, [], [])
        assert cat == FailureCategory.NONZERO_EXIT
        assert conf == Confidence.HIGH

    async def test_artifact_missing(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded", exit_code=0)
        cat, _, conf, _ = classify(run, attempt, [], [])
        assert cat == FailureCategory.ARTIFACT_MISSING
        assert conf == Confidence.MEDIUM

    async def test_empty_output(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded", exit_code=0)
        art = await create_artifact(db_session, run, "stdout", attempt=attempt, content="")
        cat, _, _, _ = classify(run, attempt, [], [art])
        assert cat == FailureCategory.EMPTY_OUTPUT

    async def test_orphan_reconciled(self, db_session):
        run = await create_run(db_session, status="cancelled")
        attempt = await create_attempt(db_session, run, status="cancelled")
        ev = await create_event(
            db_session, run, "orphan_container_detected",
            attempt=attempt, severity="warning"
        )
        cat, _, _, _ = classify(run, attempt, [ev], [])
        assert cat == FailureCategory.ORPHAN_RECONCILED

    async def test_success_with_warnings(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded", exit_code=0)
        art = await create_artifact(db_session, run, "stdout", attempt=attempt, content="out")
        ev = await create_event(
            db_session, run, "some_warning", attempt=attempt, severity="warning"
        )
        cat, health, _, _ = classify(run, attempt, [ev], [art])
        assert cat == FailureCategory.SUCCESS_WITH_WARNINGS
        assert health == HealthStatus.WARNING

    async def test_unknown_failure_fallthrough(self, db_session):
        run = await create_run(db_session, status="failed")
        attempt = await create_attempt(db_session, run, status="failed", exit_code=0)
        art = await create_artifact(db_session, run, "stdout", attempt=attempt, content="ok")
        cat, health, conf, _ = classify(run, attempt, [], [art])
        assert cat == FailureCategory.UNKNOWN_FAILURE
        assert health == HealthStatus.FAILED
        assert conf == Confidence.LOW


# ── Summarizer tests ─────────────────────────────────────────────────────────


class TestSummarizer:
    async def test_success_clean_summary(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded", exit_code=0)
        root, action = summarize(
            FailureCategory.SUCCESS_CLEAN, HealthStatus.HEALTHY, Confidence.HIGH,
            [], run, attempt,
        )
        assert "successfully" in root
        assert "No action required" in action

    async def test_nonzero_exit_summary_includes_exit_code(self, db_session):
        run = await create_run(db_session, status="failed")
        attempt = await create_attempt(db_session, run, status="failed", exit_code=42)
        root, _ = summarize(
            FailureCategory.NONZERO_EXIT, HealthStatus.FAILED, Confidence.HIGH,
            [], run, attempt,
        )
        assert "42" in root

    async def test_timeout_summary_includes_seconds(self, db_session):
        run = await create_run(db_session, status="timed_out")
        attempt = await create_attempt(
            db_session, run, status="timed_out", timeout_seconds=120
        )
        root, _ = summarize(
            FailureCategory.SANDBOX_TIMEOUT, HealthStatus.FAILED, Confidence.HIGH,
            [], run, attempt,
        )
        assert "120" in root


# ── Observer service tests ───────────────────────────────────────────────────


class TestObserverService:
    async def test_analyze_creates_report(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded", exit_code=0)
        await create_artifact(db_session, run, "stdout", attempt=attempt, content="ok")
        await db_session.commit()

        svc = ObserverService(db_session)
        report = await svc.analyze(run.id)
        assert report is not None
        assert report.failure_category == "success_clean"
        assert report.health_status == "healthy"

    async def test_upsert_increments_version(self, db_session):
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
            select(ObserverReport.report_version).where(ObserverReport.run_id == run_id)
        )
        version = result.scalar_one()
        assert version == 2

        count_result = await db_session.execute(
            select(ObserverReport).where(ObserverReport.run_id == run_id)
        )
        assert len(count_result.scalars().all()) == 1

    async def test_returns_none_for_non_terminal(self, db_session):
        run = await create_run(db_session, status="running")
        await db_session.commit()
        svc = ObserverService(db_session)
        assert await svc.analyze(run.id) is None

    async def test_unknown_failure_with_no_attempt(self, db_session):
        run = await create_run(db_session, status="failed")
        await db_session.commit()
        svc = ObserverService(db_session)
        report = await svc.analyze(run.id)
        assert report is not None
        assert report.failure_category == "unknown_failure"
        assert report.attempt_id is None


# ── Observer API tests ───────────────────────────────────────────────────────


class TestObserverAPI:
    async def test_get_report_404(self, client):
        resp = await client.get(f"/v1/runs/{uuid.uuid4()}/observer-report")
        assert resp.status_code == 404

    async def test_rebuild_forbidden_when_disabled(self, client):
        resp = await client.post(f"/v1/runs/{uuid.uuid4()}/observer-report/rebuild")
        assert resp.status_code == 403
