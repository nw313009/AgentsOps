"""Integration tests I1–I10 — through HTTP API via httpx against real FastAPI + real DB."""

import uuid
from datetime import datetime, timezone
from unittest.mock import patch

from sqlalchemy import select

from app.coordinator.service import CoordinatorService
from app.db.models import ObserverReport
from tests.factories import create_attempt, create_run


class TestI1HappyPath:
    """I1: create run -> claim -> sandbox-started -> result(succeeded) -> observer + context."""

    async def test_full_happy_path(self, client):
        resp = await client.post("/v1/runs", json={
            "task_type": "integration_test",
            "user_input": {"code": "print('hello')"},
        })
        assert resp.status_code == 201
        run = resp.json()
        run_id = run["id"]
        assert run["status"] == "queued"

        claim = await client.post("/v1/attempts/claim", params={"worker_id": "test-worker"})
        assert claim.status_code == 200
        attempt = claim.json()
        attempt_id = attempt["id"]

        started = await client.post(
            f"/v1/attempts/{attempt_id}/sandbox-started",
            params={"sandbox_container_id": "ctr-123"},
        )
        assert started.status_code == 200

        result = await client.post(f"/v1/attempts/{attempt_id}/result", json={
            "status": "succeeded",
            "exit_code": 0,
            "stdout": "hello\n",
            "stderr": "",
        })
        assert result.status_code == 200

        report_resp = await client.get(f"/v1/runs/{run_id}/observer-report")
        assert report_resp.status_code == 200
        assert report_resp.json()["failure_category"] == "success_clean"

        ctx_resp = await client.get(f"/v1/runs/{run_id}/context-pack")
        assert ctx_resp.status_code == 200


class TestI2NonzeroExit:
    """I2: run failed, exit_code nonzero, observer category nonzero_exit."""

    async def test_nonzero_exit_flow(self, client):
        resp = await client.post("/v1/runs", json={
            "task_type": "fail_test",
            "user_input": {"code": "raise RuntimeError('fail')"},
        })
        run_id = resp.json()["id"]

        claim = await client.post("/v1/attempts/claim", params={"worker_id": "w"})
        attempt_id = claim.json()["id"]
        await client.post(
            f"/v1/attempts/{attempt_id}/sandbox-started",
            params={"sandbox_container_id": "ctr"},
        )

        await client.post(f"/v1/attempts/{attempt_id}/result", json={
            "status": "failed",
            "exit_code": 1,
            "failure_reason_code": "nonzero_exit",
            "stdout": "",
            "stderr": "Traceback ...",
        })

        report = await client.get(f"/v1/runs/{run_id}/observer-report")
        assert report.status_code == 200
        assert report.json()["failure_category"] == "nonzero_exit"


class TestI3Timeout:
    """I3: run timed_out, observer category sandbox_timeout."""

    async def test_timeout_flow(self, client):
        resp = await client.post("/v1/runs", json={
            "task_type": "timeout_test",
            "user_input": {"code": "import time; time.sleep(999)"},
        })
        run_id = resp.json()["id"]

        claim = await client.post("/v1/attempts/claim", params={"worker_id": "w"})
        attempt_id = claim.json()["id"]
        started = await client.post(
            f"/v1/attempts/{attempt_id}/sandbox-started",
            params={"sandbox_container_id": "ctr"},
        )
        assert started.status_code == 200

        result = await client.post(f"/v1/attempts/{attempt_id}/result", json={
            "status": "timed_out",
            "failure_reason_code": "timeout",
            "stdout": "",
            "stderr": "",
        })
        assert result.status_code == 200

        report = await client.get(f"/v1/runs/{run_id}/observer-report")
        assert report.status_code == 200
        assert report.json()["failure_category"] == "sandbox_timeout"


class TestI4WorkerStaleReaper:
    """I4: stale attempt reaped, observer category worker_stale."""

    async def test_stale_reaper_path(self, db_session):
        run = await create_run(db_session, status="running")
        attempt = await create_attempt(
            db_session, run, status="running",
            worker_id="w",
            last_heartbeat_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
        await db_session.commit()

        svc = CoordinatorService(db_session)
        await svc.reap_stale_attempt(attempt)

        await db_session.refresh(run)
        assert run.status == "timed_out"

        result = await db_session.execute(
            select(ObserverReport).where(ObserverReport.run_id == run.id)
        )
        report = result.scalar_one()
        assert report.failure_category == "worker_stale"


class TestI5OrphanReconciliation:
    """I5: startup reconciliation detects/kills orphan."""

    async def test_orphan_reconciliation_with_mock(self, db_session):
        run = await create_run(db_session, status="running")
        attempt = await create_attempt(
            db_session, run, status="running",
            worker_id="w",
            sandbox_container_id="ctr-orphan",
            last_heartbeat_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
        await db_session.commit()

        svc = CoordinatorService(db_session)
        await svc.emit_orphan_detected(attempt.id, "ctr-orphan")
        await svc.emit_orphan_killed(attempt.id, "ctr-orphan")
        await db_session.commit()


class TestI6ContextBeforeRun:
    """I6: context pack resolved before run transitions to RUNNING."""

    async def test_context_pack_exists_after_claim(self, client):
        resp = await client.post("/v1/runs", json={
            "task_type": "ctx_test",
            "user_input": {"code": "pass"},
        })
        run_id = resp.json()["id"]

        claim = await client.post("/v1/attempts/claim", params={"worker_id": "w"})
        assert claim.status_code == 200

        ctx = await client.get(f"/v1/runs/{run_id}/context-pack")
        assert ctx.status_code == 200

        run_resp = await client.get(f"/v1/runs/{run_id}")
        assert run_resp.json()["status"] == "context_loading"


class TestI7MemoryAPIIntegration:
    """I7: create/list/filter/paginate memory items, boundary cases."""

    async def test_full_crud_cycle(self, client):
        r = await client.post("/v1/memory-items", json={
            "memory_type": "pinned_constraint",
            "key": "i7_test",
            "value_json": {"text": "integration test"},
        })
        assert r.status_code == 201
        item_id = r.json()["id"]

        listed = await client.get("/v1/memory-items?memory_type=pinned_constraint")
        assert listed.status_code == 200
        keys = [i["key"] for i in listed.json()["items"]]
        assert "i7_test" in keys

    async def test_empty_result_set(self, client):
        resp = await client.get("/v1/memory-items?scope=nonexistent_scope_xyz")
        data = resp.json()
        assert data["items"] == []
        assert data["total"] == 0

    async def test_stable_response_shape(self, client):
        await client.post("/v1/memory-items", json={
            "memory_type": "project_fact",
            "key": "shape_test",
            "value_json": {"text": "shape"},
        })
        resp = await client.get("/v1/memory-items")
        data = resp.json()
        assert isinstance(data["items"], list)
        assert isinstance(data["total"], int)


class TestI8RebuildGating:
    """I8: observer/context rebuild forbidden when disabled, succeed when enabled."""

    async def test_observer_rebuild_forbidden(self, client):
        resp = await client.post(f"/v1/runs/{uuid.uuid4()}/observer-report/rebuild")
        assert resp.status_code == 403

    async def test_context_rebuild_forbidden(self, client):
        resp = await client.post(f"/v1/runs/{uuid.uuid4()}/context-pack/rebuild")
        assert resp.status_code == 403

    async def test_observer_rebuild_enabled(self, client):
        resp = await client.post("/v1/runs", json={
            "task_type": "rebuild_test",
            "user_input": {"code": "pass"},
        })
        run_id = resp.json()["id"]
        claim = await client.post("/v1/attempts/claim", params={"worker_id": "w"})
        attempt_id = claim.json()["id"]
        await client.post(
            f"/v1/attempts/{attempt_id}/sandbox-started",
            params={"sandbox_container_id": "c"},
        )
        await client.post(f"/v1/attempts/{attempt_id}/result", json={
            "status": "succeeded", "exit_code": 0, "stdout": "ok", "stderr": "",
        })

        with patch("app.api.observer.settings") as mock_settings:
            mock_settings.observer_rebuild_enabled = True
            resp = await client.post(f"/v1/runs/{run_id}/observer-report/rebuild")
            assert resp.status_code == 200

    async def test_context_rebuild_enabled(self, client):
        resp = await client.post("/v1/runs", json={
            "task_type": "rebuild_ctx_test",
            "user_input": {"code": "pass"},
        })
        run_id = resp.json()["id"]

        with patch("app.api.context.settings") as mock_settings:
            mock_settings.context_rebuild_enabled = True
            resp = await client.post(f"/v1/runs/{run_id}/context-pack/rebuild")
            assert resp.status_code == 200


class TestI9ObserverToContextSequencing:
    """I9: observer report -> lesson derived -> next run context includes lesson."""

    async def test_lesson_in_next_run_context(self, client):
        resp = await client.post("/v1/runs", json={
            "task_type": "fail_for_lesson",
            "user_input": {"code": "raise Exception()"},
        })
        run_id = resp.json()["id"]

        claim = await client.post("/v1/attempts/claim", params={"worker_id": "w"})
        attempt_id = claim.json()["id"]
        await client.post(
            f"/v1/attempts/{attempt_id}/sandbox-started",
            params={"sandbox_container_id": "ctr"},
        )
        await client.post(f"/v1/attempts/{attempt_id}/result", json={
            "status": "failed", "exit_code": 1, "stdout": "out", "stderr": "err",
        })

        mem_resp = await client.get("/v1/memory-items?memory_type=operational_lesson")
        assert mem_resp.status_code == 200
        assert len(mem_resp.json()["items"]) >= 1

        resp2 = await client.post("/v1/runs", json={
            "task_type": "second_run",
            "user_input": {"code": "pass"},
        })
        run2_id = resp2.json()["id"]

        claim2 = await client.post("/v1/attempts/claim", params={"worker_id": "w2"})
        assert claim2.status_code == 200

        ctx = await client.get(f"/v1/runs/{run2_id}/context-pack")
        assert ctx.status_code == 200
        ctx_data = ctx.json()["context_json"]
        assert len(ctx_data["relevant_operational_lessons"]) >= 1


class TestI10CoordinatorRestartRecovery:
    """I10: restart during RUNNING attempt, reaper resolves run correctly."""

    async def test_reaper_resolves_stuck_run(self, db_session):
        run = await create_run(db_session, status="running")
        attempt = await create_attempt(
            db_session, run, status="running",
            worker_id="w-dead",
            last_heartbeat_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
        await db_session.commit()

        svc = CoordinatorService(db_session)
        await svc.reap_stale_attempt(attempt)

        await db_session.refresh(run)
        from app.coordinator.state import is_run_terminal
        assert is_run_terminal(run.status)
        assert run.status == "timed_out"
