"""
ContextService — assembles, persists and retrieves context packs.
"""

from __future__ import annotations

import uuid

import structlog
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.assembler import assemble
from app.context.schemas import CANONICAL_EMPTY_PACK, ContextPackData
from app.db.models import ContextPack, RunEvent

from app.constants import SELECTOR_VERSION

log = structlog.get_logger()


class ContextService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def assemble_and_persist(self, run_id: uuid.UUID) -> ContextPack:
        pack_data, summary_text = await assemble(self._s, run_id)

        ContextPackData.model_validate(pack_data.model_dump())

        context_dict = pack_data.model_dump(mode="json")

        stmt = pg_insert(ContextPack).values(
            id=uuid.uuid4(),
            run_id=run_id,
            pack_version=1,
            selector_version=SELECTOR_VERSION,
            summary_text=summary_text,
            context_json=context_dict,
        ).on_conflict_do_update(
            constraint="uq_context_packs_run_id",
            set_={
                "pack_version": ContextPack.pack_version + 1,
                "selector_version": SELECTOR_VERSION,
                "summary_text": summary_text,
                "context_json": context_dict,
                "updated_at": func.now(),
            },
        ).returning(ContextPack)

        result = await self._s.execute(stmt)
        row = result.scalar_one()

        await self._emit_event(
            run_id,
            "context_pack_created",
            "context",
            payload_json={
                "summary": summary_text,
                "selector_version": SELECTOR_VERSION,
            },
        )
        await self._s.commit()

        log.info(
            "context.pack_created",
            run_id=str(run_id),
            summary=summary_text,
        )
        return row

    async def get_pack(self, run_id: uuid.UUID) -> ContextPack | None:
        result = await self._s.execute(
            select(ContextPack).where(ContextPack.run_id == run_id)
        )
        pack = result.scalar_one_or_none()
        if pack is not None:
            ContextPackData.model_validate(pack.context_json)
        return pack

    async def _emit_event(
        self,
        run_id: uuid.UUID,
        event_type: str,
        event_source: str,
        severity: str = "info",
        payload_json: dict | None = None,
    ) -> None:
        event = RunEvent(
            run_id=run_id,
            attempt_id=None,
            event_type=event_type,
            event_source=event_source,
            severity=severity,
            payload_json=payload_json,
        )
        self._s.add(event)
        await self._s.flush()
