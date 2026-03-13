import uuid

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.coordinator.service import CoordinatorService
from app.db.models import Run
from app.db.session import get_session
from app.schemas.run import RunCreate, RunList, RunRead

router = APIRouter(tags=["runs"])
log = structlog.get_logger()


@router.post("/runs", response_model=RunRead, status_code=status.HTTP_201_CREATED)
async def create_run(
    payload: RunCreate,
    session: AsyncSession = Depends(get_session),
):
    coordinator = CoordinatorService(session)
    run = await coordinator.create_run(
        task_type=payload.task_type,
        user_input=payload.user_input,
        max_attempts=payload.max_attempts,
        timeout_seconds=payload.timeout_seconds,
    )
    log.info("api.run_created", run_id=str(run.id))
    return run


@router.get("/runs", response_model=RunList)
async def list_runs(
    offset: int = 0,
    limit: int = 50,
    status_filter: str | None = Query(None, alias="status"),
    session: AsyncSession = Depends(get_session),
):
    q = select(Run)
    count_q = select(func.count()).select_from(Run)

    if status_filter:
        q = q.where(Run.status == status_filter)
        count_q = count_q.where(Run.status == status_filter)

    total_result = await session.execute(count_q)
    total = total_result.scalar_one()

    result = await session.execute(
        q.order_by(Run.created_at.desc()).offset(offset).limit(limit)
    )
    runs = result.scalars().all()
    return RunList(items=list(runs), total=total)


@router.get("/runs/{run_id}", response_model=RunRead)
async def get_run(
    run_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(select(Run).where(Run.id == run_id))
    run = result.scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.post("/runs/{run_id}/cancel", response_model=RunRead)
async def cancel_run(
    run_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
):
    coordinator = CoordinatorService(session)
    run = await coordinator.request_cancellation(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run
