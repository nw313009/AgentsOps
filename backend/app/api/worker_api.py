"""
Worker-facing API endpoints.

The worker service is a separate process that never writes to Postgres.
It communicates with the coordinator exclusively through these endpoints.
"""

import uuid

import structlog
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.coordinator.service import CoordinatorService
from app.db.session import get_session
from app.schemas.attempt import AttemptRead, AttemptResultSubmit, HeartbeatPayload
from app.schemas.event import EventCreate, EventRead

router = APIRouter(tags=["worker-api"])
log = structlog.get_logger()


@router.post("/attempts/claim", response_model=AttemptRead | None)
async def claim_attempt(
    worker_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Worker polls this to claim the next queued attempt."""
    coordinator = CoordinatorService(session)
    attempt = await coordinator.get_queued_attempt()
    if attempt is None:
        raise HTTPException(status_code=204, detail="No queued attempts")

    claimed = await coordinator.claim_attempt(attempt.id, worker_id)
    if claimed is None:
        raise HTTPException(status_code=409, detail="Attempt already claimed")
    log.info(
        "worker_api.attempt_claimed",
        attempt_id=str(claimed.id),
        worker_id=worker_id,
    )
    return claimed


@router.post("/attempts/{attempt_id}/sandbox-started", response_model=AttemptRead)
async def report_sandbox_started(
    attempt_id: uuid.UUID,
    sandbox_container_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Worker reports that the sandbox container is up and running."""
    coordinator = CoordinatorService(session)
    attempt = await coordinator.mark_attempt_running(attempt_id, sandbox_container_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    log.info(
        "worker_api.sandbox_started",
        attempt_id=str(attempt_id),
        container_id=sandbox_container_id,
    )
    return attempt


@router.post("/attempts/{attempt_id}/heartbeat")
async def heartbeat(
    attempt_id: uuid.UUID,
    payload: HeartbeatPayload,
    session: AsyncSession = Depends(get_session),
):
    coordinator = CoordinatorService(session)
    ok = await coordinator.record_heartbeat(
        attempt_id, payload.worker_id, payload.sandbox_container_id
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Attempt not found or already terminal")
    return {"status": "ok"}


@router.post("/attempts/{attempt_id}/result", response_model=AttemptRead)
async def submit_result(
    attempt_id: uuid.UUID,
    payload: AttemptResultSubmit,
    session: AsyncSession = Depends(get_session),
):
    coordinator = CoordinatorService(session)
    attempt = await coordinator.submit_attempt_result(
        attempt_id=attempt_id,
        status=payload.status,
        exit_code=payload.exit_code,
        failure_reason_code=payload.failure_reason_code,
        failure_summary=payload.failure_summary,
        stdout=payload.stdout,
        stderr=payload.stderr,
    )
    if attempt is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    log.info(
        "worker_api.result_submitted",
        attempt_id=str(attempt_id),
        status=payload.status,
    )
    return attempt


@router.post("/events", response_model=EventRead, status_code=201)
async def ingest_event(
    payload: EventCreate,
    session: AsyncSession = Depends(get_session),
):
    """Worker emits custom events through this endpoint."""
    from app.db.models import RunEvent

    event = RunEvent(
        run_id=payload.run_id,
        attempt_id=payload.attempt_id,
        event_type=payload.event_type,
        event_source=payload.event_source,
        severity=payload.severity,
        payload_json=payload.payload_json,
        trace_id=payload.trace_id,
        span_id=payload.span_id,
    )
    session.add(event)
    await session.commit()
    await session.refresh(event)
    return event
