"""
ObserverService — analyses terminal runs and persists observer reports.

Called inline by the coordinator after a run reaches a terminal state.
Failures are caught and logged; they never propagate to the caller.
"""

from __future__ import annotations

import uuid

import structlog
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.coordinator.state import is_run_terminal
from app.db.models import Artifact, Attempt, ObserverReport, Run, RunEvent
from app.observer.classifier import classify
from app.observer.schemas import EvidenceItem
from app.observer.summarizer import summarize

from app.constants import CLASSIFIER_VERSION

log = structlog.get_logger()


class ObserverService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def analyze(self, run_id: uuid.UUID) -> ObserverReport | None:
        try:
            return await self._analyze_inner(run_id)
        except Exception:
            log.exception("observer.analyze_failed", run_id=str(run_id))
            await self._emit_event(
                run_id, None, "observer_analysis_failed", "observer", severity="error"
            )
            try:
                await self._s.commit()
            except Exception:
                pass
            return None

    async def _analyze_inner(self, run_id: uuid.UUID) -> ObserverReport | None:
        run = await self._load_run(run_id)
        if run is None or not is_run_terminal(run.status):
            return None

        attempt = await self._latest_attempt(run_id)
        events = await self._ordered_events(run_id)
        artifacts = await self._attempt_artifacts(run_id, attempt)

        category, health, confidence, evidence = classify(run, attempt, events, artifacts)
        root_cause, recommended_action = summarize(
            category, health, confidence, evidence, run, attempt
        )

        validated = [EvidenceItem.model_validate(e.model_dump()) for e in evidence]
        evidence_dicts = [e.model_dump() for e in validated]

        stmt = pg_insert(ObserverReport).values(
            id=uuid.uuid4(),
            run_id=run_id,
            attempt_id=attempt.id if attempt else None,
            report_version=1,
            classifier_version=CLASSIFIER_VERSION,
            terminal_run_status=run.status,
            terminal_attempt_status=attempt.status if attempt else None,
            health_status=health,
            failure_category=category,
            root_cause_summary=root_cause,
            recommended_action=recommended_action,
            confidence=confidence,
            evidence_json=evidence_dicts,
        ).on_conflict_do_update(
            constraint="uq_observer_reports_run_id",
            set_={
                "attempt_id": attempt.id if attempt else None,
                "report_version": ObserverReport.report_version + 1,
                "classifier_version": CLASSIFIER_VERSION,
                "terminal_run_status": run.status,
                "terminal_attempt_status": attempt.status if attempt else None,
                "health_status": health,
                "failure_category": category,
                "root_cause_summary": root_cause,
                "recommended_action": recommended_action,
                "confidence": confidence,
                "evidence_json": evidence_dicts,
                "updated_at": func.now(),
            },
        ).returning(ObserverReport)

        result = await self._s.execute(stmt)
        report = result.scalar_one()

        await self._emit_event(
            run_id,
            attempt.id if attempt else None,
            "observer_report_created",
            "observer",
            payload_json={
                "health_status": str(health),
                "failure_category": str(category),
                "confidence": str(confidence),
            },
        )
        await self._s.commit()

        log.info(
            "observer.report_created",
            run_id=str(run_id),
            health=str(health),
            category=str(category),
        )

        try:
            from app.context.lessons import derive_lessons
            await derive_lessons(self._s, report)
            await self._s.commit()
        except Exception:
            log.exception("observer.derive_lessons_failed", run_id=str(run_id))

        return report

    # ── Data loaders ──────────────────────────────────────────────────────

    async def _load_run(self, run_id: uuid.UUID) -> Run | None:
        result = await self._s.execute(select(Run).where(Run.id == run_id))
        return result.scalar_one_or_none()

    async def _latest_attempt(self, run_id: uuid.UUID) -> Attempt | None:
        result = await self._s.execute(
            select(Attempt)
            .where(Attempt.run_id == run_id)
            .order_by(Attempt.attempt_number.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _ordered_events(self, run_id: uuid.UUID) -> list[RunEvent]:
        result = await self._s.execute(
            select(RunEvent)
            .where(RunEvent.run_id == run_id)
            .order_by(RunEvent.created_at.asc())
        )
        return list(result.scalars().all())

    async def _attempt_artifacts(
        self, run_id: uuid.UUID, attempt: Attempt | None
    ) -> list[Artifact]:
        q = select(Artifact).where(Artifact.run_id == run_id)
        if attempt:
            q = q.where(Artifact.attempt_id == attempt.id)
        result = await self._s.execute(q)
        return list(result.scalars().all())

    async def _emit_event(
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
        )
        self._s.add(event)
        await self._s.flush()
