import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Attempt, Run
from app.db.session import get_session
from app.schemas.attempt import AttemptList, AttemptRead

router = APIRouter(tags=["attempts"])


@router.get("/runs/{run_id}/attempts", response_model=AttemptList)
async def list_attempts(
    run_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
):
    run_result = await session.execute(select(Run).where(Run.id == run_id))
    if run_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Run not found")

    total_result = await session.execute(
        select(func.count()).select_from(Attempt).where(Attempt.run_id == run_id)
    )
    total = total_result.scalar_one()

    result = await session.execute(
        select(Attempt)
        .where(Attempt.run_id == run_id)
        .order_by(Attempt.attempt_number.asc())
    )
    attempts = result.scalars().all()
    return AttemptList(items=list(attempts), total=total)


@router.get("/attempts/{attempt_id}", response_model=AttemptRead)
async def get_attempt(
    attempt_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(select(Attempt).where(Attempt.id == attempt_id))
    attempt = result.scalar_one_or_none()
    if attempt is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    return attempt
