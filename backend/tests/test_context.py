"""Context service tests — selector, assembler, service, API."""

import uuid

import pytest
from sqlalchemy import select

from app.constants import SELECTOR_VERSION, SUMMARY_TEXT_MAX_LENGTH
from app.context.assembler import assemble
from app.context.lessons import LESSON_MAP, derive_lessons
from app.context.schemas import CANONICAL_EMPTY_PACK, ContextPackData, MemoryType
from app.context.selector import (
    FACT_CAP,
    LESSON_CAP,
    OBSERVER_REF_CAP,
    PRIOR_RUN_CAP,
    select_operational_lessons,
    select_pinned_constraints,
    select_project_facts,
)
from app.context.service import ContextService
from app.db.models import ContextPack, MemoryItem
from tests.factories import (
    create_attempt,
    create_memory_item,
    create_observer_report,
    create_run,
)


# ── Selector tests ───────────────────────────────────────────────────────────


class TestSelector:
    async def test_pinned_constraints_order_by_priority_desc(self, db_session):
        await create_memory_item(
            db_session, memory_type="pinned_constraint", key="low", priority=10
        )
        await create_memory_item(
            db_session, memory_type="pinned_constraint", key="high", priority=90
        )
        await db_session.flush()
        items = await select_pinned_constraints(db_session)
        assert items[0].key == "high"
        assert items[1].key == "low"

    async def test_project_facts_capped(self, db_session):
        for i in range(FACT_CAP + 5):
            await create_memory_item(
                db_session, memory_type="project_fact", key=f"fact_{i}", priority=50
            )
        await db_session.flush()
        items = await select_project_facts(db_session)
        assert len(items) == FACT_CAP

    async def test_operational_lessons_capped(self, db_session):
        for i in range(LESSON_CAP + 5):
            await create_memory_item(
                db_session, memory_type="operational_lesson", key=f"lesson_{i}", priority=50
            )
        await db_session.flush()
        items = await select_operational_lessons(db_session)
        assert len(items) == LESSON_CAP

    async def test_lessons_ordered_by_priority_then_updated(self, db_session):
        await create_memory_item(
            db_session, memory_type="operational_lesson", key="low_pri", priority=10
        )
        await create_memory_item(
            db_session, memory_type="operational_lesson", key="high_pri", priority=90
        )
        await db_session.flush()
        items = await select_operational_lessons(db_session)
        assert items[0].key == "high_pri"


# ── Assembler tests ──────────────────────────────────────────────────────────


class TestAssembler:
    async def test_empty_db_returns_canonical_empty_pack(self, db_session):
        run = await create_run(db_session, status="running")
        pack, text = await assemble(db_session, run.id)
        assert pack == CANONICAL_EMPTY_PACK
        assert text == "No context available."

    async def test_summary_text_capped_at_500(self, db_session):
        for i in range(100):
            await create_memory_item(
                db_session, memory_type="pinned_constraint",
                key=f"constraint_with_a_very_long_key_name_{i:04d}", priority=50,
            )
        await db_session.flush()
        run = await create_run(db_session, status="running")
        _, text = await assemble(db_session, run.id)
        assert len(text) <= SUMMARY_TEXT_MAX_LENGTH

    async def test_includes_all_sections_when_data_exists(self, db_session):
        await create_memory_item(db_session, memory_type="pinned_constraint", key="pc1")
        await create_memory_item(db_session, memory_type="project_fact", key="pf1")
        await create_memory_item(db_session, memory_type="operational_lesson", key="ol1")
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded")
        await create_observer_report(db_session, run, attempt=attempt)
        await db_session.flush()

        pack_run = await create_run(db_session, status="running")
        pack, text = await assemble(db_session, pack_run.id)
        assert pack.pinned_constraints
        assert pack.relevant_project_facts
        assert pack.relevant_operational_lessons


# ── Lesson derivation tests ──────────────────────────────────────────────────


class TestLessonDerivation:
    @pytest.mark.parametrize("category,expected_key", [
        ("worker_stale", "heartbeat_failure_path"),
        ("sandbox_timeout", "timeout_sizing"),
        ("artifact_missing", "artifact_pipeline_validation"),
        ("nonzero_exit", "exit_code_handling"),
    ])
    async def test_derives_correct_lesson(self, db_session, category, expected_key):
        run = await create_run(db_session, status="failed")
        attempt = await create_attempt(db_session, run, status="failed")
        report = await create_observer_report(
            db_session, run, attempt=attempt, failure_category=category
        )
        await db_session.flush()

        await derive_lessons(db_session, report)
        await db_session.flush()

        result = await db_session.execute(
            select(MemoryItem).where(MemoryItem.key == expected_key)
        )
        item = result.scalar_one()
        assert item.memory_type == MemoryType.OPERATIONAL_LESSON
        assert item.priority == 50

    async def test_skips_success_clean(self, db_session):
        run = await create_run(db_session, status="succeeded")
        attempt = await create_attempt(db_session, run, status="succeeded")
        report = await create_observer_report(
            db_session, run, attempt=attempt, failure_category="success_clean"
        )
        await db_session.flush()

        await derive_lessons(db_session, report)
        await db_session.flush()

        result = await db_session.execute(select(MemoryItem))
        assert result.scalars().all() == []

    async def test_reinforcement_increments_priority(self, db_session):
        run1 = await create_run(db_session, status="failed")
        att1 = await create_attempt(db_session, run1, status="failed")
        rpt1 = await create_observer_report(
            db_session, run1, attempt=att1, failure_category="nonzero_exit"
        )
        await db_session.flush()
        await derive_lessons(db_session, rpt1)
        await db_session.flush()

        run2 = await create_run(db_session, status="failed")
        att2 = await create_attempt(db_session, run2, status="failed")
        rpt2 = await create_observer_report(
            db_session, run2, attempt=att2, failure_category="nonzero_exit"
        )
        await db_session.flush()
        await derive_lessons(db_session, rpt2)
        await db_session.flush()

        result = await db_session.execute(
            select(MemoryItem).where(MemoryItem.key == "exit_code_handling")
        )
        items = result.scalars().all()
        assert len(items) == 1
        assert items[0].priority == 51

    async def test_reinforcement_caps_at_100(self, db_session):
        run = await create_run(db_session, status="failed")
        att = await create_attempt(db_session, run, status="failed")
        rpt = await create_observer_report(
            db_session, run, attempt=att, failure_category="nonzero_exit"
        )

        await create_memory_item(
            db_session,
            memory_type="operational_lesson",
            key="exit_code_handling",
            scope="global",
            priority=100,
            value_json={"text": "old", "source_category": "nonzero_exit"},
        )
        await db_session.flush()

        await derive_lessons(db_session, rpt)
        await db_session.flush()

        result = await db_session.execute(
            select(MemoryItem).where(MemoryItem.key == "exit_code_handling")
        )
        item = result.scalar_one()
        assert item.priority == 100


# ── Context service tests ────────────────────────────────────────────────────


class TestContextService:
    async def test_assemble_and_persist(self, db_session):
        run = await create_run(db_session, status="running")
        await db_session.commit()

        svc = ContextService(db_session)
        pack = await svc.assemble_and_persist(run.id)
        assert pack is not None
        assert pack.selector_version == SELECTOR_VERSION

    async def test_upsert_increments_version(self, db_session):
        run = await create_run(db_session, status="running")
        await db_session.commit()
        run_id = run.id

        svc = ContextService(db_session)
        await svc.assemble_and_persist(run_id)
        await svc.assemble_and_persist(run_id)

        db_session.expire_all()
        result = await db_session.execute(
            select(ContextPack.pack_version).where(ContextPack.run_id == run_id)
        )
        version = result.scalar_one()
        assert version == 2

        count_result = await db_session.execute(
            select(ContextPack).where(ContextPack.run_id == run_id)
        )
        assert len(count_result.scalars().all()) == 1

    async def test_get_pack_returns_none_when_absent(self, db_session):
        svc = ContextService(db_session)
        assert await svc.get_pack(uuid.uuid4()) is None

    async def test_selector_version_stamped(self, db_session):
        run = await create_run(db_session, status="running")
        await db_session.commit()
        svc = ContextService(db_session)
        pack = await svc.assemble_and_persist(run.id)
        assert pack.selector_version == "baseline-1.0"


# ── Context API tests ────────────────────────────────────────────────────────


class TestContextAPI:
    async def test_get_context_pack_404(self, client):
        resp = await client.get(f"/v1/runs/{uuid.uuid4()}/context-pack")
        assert resp.status_code == 404

    async def test_rebuild_forbidden_when_disabled(self, client):
        resp = await client.post(f"/v1/runs/{uuid.uuid4()}/context-pack/rebuild")
        assert resp.status_code == 403
