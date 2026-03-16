import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from pydantic import ValidationError

from app.config import settings
from app.context.schemas import (
    MemoryItemCreate,
    MemoryType,
    MemoryValuePinnedConstraint,
    MemoryValueProjectFact,
)
from app.context.service import ContextService

_VALUE_SCHEMA_MAP = {
    MemoryType.PINNED_CONSTRAINT: MemoryValuePinnedConstraint,
    MemoryType.PROJECT_FACT: MemoryValueProjectFact,
}
from app.db.models import ContextPack, MemoryItem
from app.db.session import get_session
from app.schemas.context import ContextPackRead, MemoryItemList, MemoryItemRead

router = APIRouter(tags=["context"])


@router.get("/runs/{run_id}/context-pack", response_model=ContextPackRead)
async def get_context_pack(
    run_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        select(ContextPack).where(ContextPack.run_id == run_id)
    )
    pack = result.scalar_one_or_none()
    if pack is None:
        raise HTTPException(status_code=404, detail="Context pack not found")
    return pack


@router.get("/memory-items", response_model=MemoryItemList)
async def list_memory_items(
    memory_type: str | None = Query(None),
    is_pinned: bool | None = Query(None),
    scope: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
):
    q = select(MemoryItem)
    count_q = select(func.count()).select_from(MemoryItem)

    if memory_type is not None:
        q = q.where(MemoryItem.memory_type == memory_type)
        count_q = count_q.where(MemoryItem.memory_type == memory_type)
    if is_pinned is not None:
        q = q.where(MemoryItem.is_pinned == is_pinned)
        count_q = count_q.where(MemoryItem.is_pinned == is_pinned)
    if scope is not None:
        q = q.where(MemoryItem.scope == scope)
        count_q = count_q.where(MemoryItem.scope == scope)

    total_result = await session.execute(count_q)
    total = total_result.scalar_one()

    q = q.order_by(MemoryItem.priority.desc(), MemoryItem.created_at.desc())
    q = q.offset(offset).limit(limit)

    result = await session.execute(q)
    items = list(result.scalars().all())

    return MemoryItemList(
        items=[MemoryItemRead.model_validate(item) for item in items],
        total=total,
    )


@router.post("/memory-items", response_model=MemoryItemRead, status_code=201)
async def create_memory_item(
    body: MemoryItemCreate,
    session: AsyncSession = Depends(get_session),
):
    if body.memory_type == MemoryType.OPERATIONAL_LESSON:
        raise HTTPException(
            status_code=400,
            detail="Operational lessons are derived automatically by the observer.",
        )

    value_schema = _VALUE_SCHEMA_MAP.get(body.memory_type)
    if value_schema:
        try:
            value_schema.model_validate(body.value_json)
        except ValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid value_json for {body.memory_type}: {exc.errors()}",
            )

    item = MemoryItem(
        id=uuid.uuid4(),
        memory_type=body.memory_type,
        scope=body.scope,
        key=body.key,
        value_json=body.value_json,
        priority=body.priority,
        is_pinned=body.is_pinned,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


@router.post("/runs/{run_id}/context-pack/rebuild", response_model=ContextPackRead)
async def rebuild_context_pack(
    run_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
):
    if not settings.context_rebuild_enabled:
        raise HTTPException(status_code=403, detail="Context rebuild is disabled")

    svc = ContextService(session)
    pack = await svc.assemble_and_persist(run_id)
    if pack is None:
        raise HTTPException(status_code=404, detail="Failed to build context pack")
    return pack
