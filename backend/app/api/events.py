import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Run, RunEvent
from app.db.session import get_session
from app.schemas.event import EventList

router = APIRouter(tags=["events"])


@router.get("/runs/{run_id}/events", response_model=EventList)
async def list_events(
    run_id: uuid.UUID,
    event_type: str | None = Query(None),
    session: AsyncSession = Depends(get_session),
):
    run_result = await session.execute(select(Run).where(Run.id == run_id))
    if run_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Run not found")

    q = select(RunEvent).where(RunEvent.run_id == run_id)
    count_q = select(func.count()).select_from(RunEvent).where(RunEvent.run_id == run_id)

    if event_type:
        q = q.where(RunEvent.event_type == event_type)
        count_q = count_q.where(RunEvent.event_type == event_type)

    total_result = await session.execute(count_q)
    total = total_result.scalar_one()

    result = await session.execute(q.order_by(RunEvent.created_at.asc()))
    events = result.scalars().all()
    return EventList(items=list(events), total=total)
