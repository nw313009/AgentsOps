import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import ObserverReport
from app.db.session import get_session
from app.observer.service import ObserverService
from app.schemas.observer import ObserverReportRead

router = APIRouter(tags=["observer"])


@router.get("/runs/{run_id}/observer-report", response_model=ObserverReportRead)
async def get_observer_report(
    run_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        select(ObserverReport).where(ObserverReport.run_id == run_id)
    )
    report = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=404, detail="Observer report not found")
    return report


@router.post("/runs/{run_id}/observer-report/rebuild", response_model=ObserverReportRead)
async def rebuild_observer_report(
    run_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
):
    if not settings.observer_rebuild_enabled:
        raise HTTPException(status_code=403, detail="Observer rebuild is disabled")

    svc = ObserverService(session)
    report = await svc.analyze(run_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Run not found or not in terminal state")
    return report
