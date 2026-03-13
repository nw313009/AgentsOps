import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Artifact, Run
from app.db.session import get_session
from app.schemas.artifact import ArtifactList, ArtifactRead

router = APIRouter(tags=["artifacts"])


@router.get("/runs/{run_id}/artifacts", response_model=ArtifactList)
async def list_artifacts(
    run_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
):
    run_result = await session.execute(select(Run).where(Run.id == run_id))
    if run_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Run not found")

    total_result = await session.execute(
        select(func.count()).select_from(Artifact).where(Artifact.run_id == run_id)
    )
    total = total_result.scalar_one()

    result = await session.execute(
        select(Artifact).where(Artifact.run_id == run_id).order_by(Artifact.created_at.asc())
    )
    artifacts = result.scalars().all()
    return ArtifactList(items=list(artifacts), total=total)


@router.get("/artifacts/{artifact_id}", response_model=ArtifactRead)
async def get_artifact(
    artifact_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(select(Artifact).where(Artifact.id == artifact_id))
    artifact = result.scalar_one_or_none()
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return artifact
