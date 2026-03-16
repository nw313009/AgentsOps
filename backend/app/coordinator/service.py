"""
Coordinator Service — single source of truth for run + attempt lifecycle.

All Postgres writes for domain state go through this service.
The worker never writes to Postgres directly; it calls Coordinator HTTP endpoints.
"""

import asyncio
import uuid
from datetime import datetime, timezone

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.coordinator.state import (
    AttemptStatus,
    RunStatus,
    assert_attempt_transition,
    assert_run_transition,
    is_attempt_terminal,
    is_run_terminal,
)
from app.db.models import Artifact, Attempt, Run, RunEvent
from app.db.session import get_session
from app.telemetry import current_span_id, current_trace_id, get_traceparent, get_tracer

log = structlog.get_logger()
tracer = get_tracer()


class CoordinatorService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    # ── Run lifecycle ─────────────────────────────────────────────────────

    async def create_run(
        self,
        task_type: str,
        user_input: dict | None = None,
        max_attempts: int = 3,
        timeout_seconds: int = 300,
    ) -> Run:
        with tracer.start_as_current_span("coordinator.create_run"):
            run = Run(
                id=uuid.uuid4(),
                task_type=task_type,
                user_input=user_input,
                status=RunStatus.PENDING,
                max_attempts=max_attempts,
            )
            self._s.add(run)
            await self._s.flush()

            await self._emit(run.id, None, "run_created", "coordinator", payload_json={
                "task_type": task_type,
                "user_input": user_input,
                "max_attempts": max_attempts,
            })
            log.info("coordinator.run_created", run_id=str(run.id))

            # Immediately transition to QUEUED and create first attempt
            await self._transition_run(run, RunStatus.QUEUED)
            await self._emit(run.id, None, "run_queued", "coordinator")

            attempt = await self._create_attempt(run, timeout_seconds)

            await self._s.commit()
            await self._s.refresh(run)
            return run

    async def _create_attempt(self, run: Run, timeout_seconds: int) -> Attempt:
        # Determine attempt_number
        count_result = await self._s.execute(
            select(func.count()).select_from(Attempt).where(Attempt.run_id == run.id)
        )
        attempt_number = count_result.scalar_one() + 1

        attempt = Attempt(
            id=uuid.uuid4(),
            run_id=run.id,
            attempt_number=attempt_number,
            status=AttemptStatus.PENDING,
            timeout_seconds=timeout_seconds,
            # Stores full W3C traceparent so the worker can continue the trace chain.
            # TODO: Phase 2 — dedicated `traceparent` column; keep trace_id as plain hex.
            trace_id=get_traceparent(),
        )
        self._s.add(attempt)
        await self._s.flush()

        run.current_attempt_id = attempt.id
        self._s.add(run)
        await self._s.flush()

        await self._emit(run.id, attempt.id, "attempt_created", "coordinator", payload_json={
            "attempt_number": attempt_number,
            "timeout_seconds": timeout_seconds,
        })

        # Transition attempt PENDING → QUEUED
        await self._transition_attempt(attempt, AttemptStatus.QUEUED)
        await self._emit(run.id, attempt.id, "attempt_queued", "coordinator")

        log.info(
            "coordinator.attempt_created",
            run_id=str(run.id),
            attempt_id=str(attempt.id),
            attempt_number=attempt_number,
        )
        return attempt

    async def get_queued_attempt(self) -> Attempt | None:
        """Return the oldest queued attempt for the worker to claim."""
        result = await self._s.execute(
            select(Attempt)
            .where(Attempt.status == AttemptStatus.QUEUED)
            .order_by(Attempt.created_at.asc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def claim_attempt(self, attempt_id: uuid.UUID, worker_id: str) -> Attempt | None:
        """Worker claims an attempt: QUEUED → STARTING."""
        result = await self._s.execute(select(Attempt).where(Attempt.id == attempt_id))
        attempt = result.scalar_one_or_none()
        if attempt is None or is_attempt_terminal(attempt.status):
            return None

        if attempt.status != AttemptStatus.QUEUED:
            return None

        await self._transition_attempt(attempt, AttemptStatus.STARTING)
        attempt.worker_id = worker_id
        attempt.last_heartbeat_at = datetime.now(timezone.utc)
        self._s.add(attempt)

        # Transition run → CONTEXT_LOADING
        run = await self._get_run(attempt.run_id)
        if run and run.status == RunStatus.QUEUED:
            await self._transition_run(run, RunStatus.CONTEXT_LOADING)
            await self._emit(run.id, attempt.id, "context_loading_started", "coordinator")

        await self._assemble_context(attempt.run_id)

        await self._emit(
            attempt.run_id, attempt.id, "worker_claimed_attempt", "worker",
            payload_json={"worker_id": worker_id},
        )

        await self._s.commit()
        await self._s.refresh(attempt)
        return attempt

    async def mark_attempt_running(
        self, attempt_id: uuid.UUID, sandbox_container_id: str
    ) -> Attempt | None:
        """Worker signals sandbox is up: STARTING → RUNNING."""
        result = await self._s.execute(select(Attempt).where(Attempt.id == attempt_id))
        attempt = result.scalar_one_or_none()
        if attempt is None:
            return None

        await self._transition_attempt(attempt, AttemptStatus.RUNNING)
        attempt.sandbox_container_id = sandbox_container_id
        attempt.started_at = datetime.now(timezone.utc)
        attempt.last_heartbeat_at = datetime.now(timezone.utc)
        self._s.add(attempt)

        await self._emit(
            attempt.run_id, attempt.id, "sandbox_started", "worker",
            payload_json={"sandbox_container_id": sandbox_container_id},
        )

        # Transition run → RUNNING
        run = await self._get_run(attempt.run_id)
        if run and run.status == RunStatus.CONTEXT_LOADING:
            await self._transition_run(run, RunStatus.RUNNING)

        await self._s.commit()
        await self._s.refresh(attempt)
        return attempt

    async def record_heartbeat(
        self, attempt_id: uuid.UUID, worker_id: str, sandbox_container_id: str | None = None
    ) -> bool:
        result = await self._s.execute(select(Attempt).where(Attempt.id == attempt_id))
        attempt = result.scalar_one_or_none()
        if attempt is None or is_attempt_terminal(attempt.status):
            return False

        attempt.last_heartbeat_at = datetime.now(timezone.utc)
        if sandbox_container_id:
            attempt.sandbox_container_id = sandbox_container_id
        self._s.add(attempt)

        await self._emit(
            attempt.run_id, attempt.id, "heartbeat_received", "coordinator",
            payload_json={"worker_id": worker_id},
        )
        await self._s.commit()
        return True

    async def submit_attempt_result(
        self,
        attempt_id: uuid.UUID,
        status: str,
        exit_code: int | None = None,
        failure_reason_code: str | None = None,
        failure_summary: str | None = None,
        stdout: str | None = None,
        stderr: str | None = None,
    ) -> Attempt | None:
        """Worker reports final result of an attempt."""
        result = await self._s.execute(select(Attempt).where(Attempt.id == attempt_id))
        attempt = result.scalar_one_or_none()
        if attempt is None:
            return None

        target = AttemptStatus(status)
        await self._transition_attempt(attempt, target)
        attempt.finished_at = datetime.now(timezone.utc)
        attempt.exit_code = exit_code
        attempt.failure_reason_code = failure_reason_code
        attempt.failure_summary = failure_summary
        self._s.add(attempt)

        event_type = {
            AttemptStatus.SUCCEEDED: "attempt_finished",
            AttemptStatus.FAILED: "attempt_failed",
            AttemptStatus.TIMED_OUT: "attempt_timed_out",
        }.get(target, "attempt_failed")

        await self._emit(
            attempt.run_id, attempt.id, event_type, "worker",
            payload_json={
                "exit_code": exit_code,
                "failure_reason_code": failure_reason_code,
            },
        )

        # Store stdout/stderr as artifacts
        if stdout is not None:
            await self._create_artifact(
                attempt.run_id, attempt.id, "stdout", f"memory://stdout/{attempt.id}",
                {"content": stdout[:50_000]},
            )
        if stderr is not None:
            await self._create_artifact(
                attempt.run_id, attempt.id, "stderr", f"memory://stderr/{attempt.id}",
                {"content": stderr[:50_000]},
            )

        # Propagate to run
        run = await self._get_run(attempt.run_id)
        if run and not is_run_terminal(run.status):
            if target == AttemptStatus.SUCCEEDED:
                await self._transition_run(run, RunStatus.SUCCEEDED)
                run.final_result_summary = {
                    "exit_code": exit_code,
                    "attempt_number": attempt.attempt_number,
                }
                self._s.add(run)
                await self._emit(run.id, attempt.id, "run_succeeded", "coordinator")
            elif target in (AttemptStatus.FAILED, AttemptStatus.TIMED_OUT):
                run_target = (
                    RunStatus.TIMED_OUT if target == AttemptStatus.TIMED_OUT else RunStatus.FAILED
                )
                await self._transition_run(run, run_target)
                run.final_result_summary = {
                    "failure_reason_code": failure_reason_code,
                    "failure_summary": failure_summary,
                }
                self._s.add(run)
                event = "run_timed_out" if target == AttemptStatus.TIMED_OUT else "run_failed"
                await self._emit(run.id, attempt.id, event, "coordinator")

        await self._s.commit()

        if run and is_run_terminal(run.status):
            await self._maybe_run_observer(run.id)

        await self._s.refresh(attempt)
        return attempt

    async def request_cancellation(self, run_id: uuid.UUID) -> Run | None:
        run = await self._get_run(run_id)
        if run is None or is_run_terminal(run.status):
            return run

        run.cancellation_requested_at = datetime.now(timezone.utc)

        if run.status not in (RunStatus.CANCELLED, RunStatus.CANCELLATION_REQUESTED):
            await self._transition_run(run, RunStatus.CANCELLATION_REQUESTED)

        await self._emit(run.id, run.current_attempt_id, "cancellation_requested", "coordinator")

        # Also mark current attempt for cancellation
        if run.current_attempt_id:
            att_result = await self._s.execute(
                select(Attempt).where(Attempt.id == run.current_attempt_id)
            )
            att = att_result.scalar_one_or_none()
            if att and not is_attempt_terminal(att.status):
                await self._transition_attempt(att, AttemptStatus.CANCELLATION_REQUESTED)

        await self._s.commit()
        await self._s.refresh(run)
        return run

    # ── Reaper operations ─────────────────────────────────────────────────

    async def reap_stale_attempt(self, attempt: Attempt) -> None:
        """Called by the reaper for an attempt whose heartbeat has lapsed."""
        if is_attempt_terminal(attempt.status):
            return

        await self._transition_attempt(attempt, AttemptStatus.TIMED_OUT)
        attempt.finished_at = datetime.now(timezone.utc)
        attempt.failure_reason_code = "stale_heartbeat"
        attempt.failure_summary = "No heartbeat received within threshold"
        self._s.add(attempt)

        await self._emit(
            attempt.run_id, attempt.id, "stale_attempt_reaped", "coordinator_reaper",
            severity="warning",
        )
        log.warning(
            "reaper.stale_attempt",
            attempt_id=str(attempt.id),
            run_id=str(attempt.run_id),
        )

        # Propagate to run
        run = await self._get_run(attempt.run_id)
        if run and not is_run_terminal(run.status):
            await self._transition_run(run, RunStatus.TIMED_OUT)
            await self._emit(run.id, attempt.id, "run_timed_out", "coordinator_reaper")

        await self._s.commit()

        if run and is_run_terminal(run.status):
            await self._maybe_run_observer(run.id)

    # ── Reconciliation ────────────────────────────────────────────────────

    async def emit_orphan_detected(
        self, attempt_id: uuid.UUID, container_id: str
    ) -> None:
        """Record that an orphan container was found on startup."""
        result = await self._s.execute(select(Attempt).where(Attempt.id == attempt_id))
        attempt = result.scalar_one_or_none()
        run_id = attempt.run_id if attempt else None
        if run_id:
            await self._emit(
                run_id, attempt_id, "orphan_container_detected", "coordinator_startup",
                severity="warning",
                payload_json={"container_id": container_id},
            )

    async def emit_orphan_killed(
        self, attempt_id: uuid.UUID, container_id: str
    ) -> None:
        result = await self._s.execute(select(Attempt).where(Attempt.id == attempt_id))
        attempt = result.scalar_one_or_none()
        run_id = attempt.run_id if attempt else None
        if run_id:
            await self._emit(
                run_id, attempt_id, "orphan_container_killed", "coordinator_startup",
                severity="warning",
                payload_json={"container_id": container_id},
            )

    # ── Context Assembly ──────────────────────────────────────────────────

    async def _assemble_context(self, run_id: uuid.UUID) -> None:
        """Assemble context pack with timeout. Never raises — failures are swallowed."""
        from app.config import settings

        try:
            from app.context.service import ContextService
            await asyncio.wait_for(
                ContextService(self._s).assemble_and_persist(run_id),
                timeout=settings.context_assembly_timeout_seconds,
            )
        except asyncio.TimeoutError:
            log.warning("coordinator.context_assembly_timeout", run_id=str(run_id))
            await self._emit(
                run_id, None, "context_assembly_failed", "coordinator",
                payload_json={"reason": "timeout"},
            )
            await self._persist_empty_context_pack(run_id)
        except Exception:
            log.exception("coordinator.context_assembly_failed", run_id=str(run_id))
            await self._emit(
                run_id, None, "context_assembly_failed", "coordinator",
                payload_json={"reason": "error"},
            )
            await self._persist_empty_context_pack(run_id)

    async def _persist_empty_context_pack(self, run_id: uuid.UUID) -> None:
        from app.context.schemas import CANONICAL_EMPTY_PACK
        from app.db.models import ContextPack
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy import func as sa_func

        empty_dict = CANONICAL_EMPTY_PACK.model_dump(mode="json")
        stmt = pg_insert(ContextPack).values(
            id=uuid.uuid4(),
            run_id=run_id,
            pack_version=1,
            selector_version="baseline-1.0",
            summary_text="No context available.",
            context_json=empty_dict,
        ).on_conflict_do_update(
            constraint="uq_context_packs_run_id",
            set_={
                "pack_version": ContextPack.pack_version + 1,
                "selector_version": "baseline-1.0",
                "summary_text": "No context available.",
                "context_json": empty_dict,
                "updated_at": sa_func.now(),
            },
        )
        await self._s.execute(stmt)

    # ── Observer ──────────────────────────────────────────────────────────

    async def _maybe_run_observer(self, run_id: uuid.UUID) -> None:
        """Run observer analysis in a fresh session so it never pollutes the caller."""
        try:
            from app.observer.service import ObserverService

            async for session in get_session():
                await ObserverService(session).analyze(run_id)
        except Exception:
            log.exception("coordinator.observer_failed", run_id=str(run_id))

    # ── Internals ─────────────────────────────────────────────────────────

    async def _get_run(self, run_id: uuid.UUID) -> Run | None:
        result = await self._s.execute(select(Run).where(Run.id == run_id))
        return result.scalar_one_or_none()

    async def _transition_run(self, run: Run, target: RunStatus) -> None:
        assert_run_transition(run.status, target)
        prev = run.status
        run.status = target
        self._s.add(run)
        await self._s.flush()
        log.info("coordinator.run_transition", run_id=str(run.id), from_s=prev, to_s=target)

    async def _transition_attempt(self, attempt: Attempt, target: AttemptStatus) -> None:
        assert_attempt_transition(attempt.status, target)
        prev = attempt.status
        attempt.status = target
        self._s.add(attempt)
        await self._s.flush()
        log.info(
            "coordinator.attempt_transition",
            attempt_id=str(attempt.id),
            from_s=prev,
            to_s=target,
        )

    async def _emit(
        self,
        run_id: uuid.UUID,
        attempt_id: uuid.UUID | None,
        event_type: str,
        event_source: str,
        severity: str = "info",
        payload_json: dict | None = None,
    ) -> None:
        event = RunEvent(
            run_id=run_id,
            attempt_id=attempt_id,
            event_type=event_type,
            event_source=event_source,
            severity=severity,
            payload_json=payload_json,
            trace_id=current_trace_id(),
            span_id=current_span_id(),
        )
        self._s.add(event)
        await self._s.flush()

    async def _create_artifact(
        self,
        run_id: uuid.UUID,
        attempt_id: uuid.UUID | None,
        artifact_type: str,
        uri: str,
        metadata: dict | None = None,
    ) -> Artifact:
        artifact = Artifact(
            run_id=run_id,
            attempt_id=attempt_id,
            artifact_type=artifact_type,
            uri_or_path=uri,
            metadata_json=metadata,
        )
        self._s.add(artifact)
        await self._s.flush()
        await self._emit(
            run_id, attempt_id, "artifact_created", "coordinator",
            payload_json={"artifact_type": artifact_type, "uri": uri},
        )
        return artifact
