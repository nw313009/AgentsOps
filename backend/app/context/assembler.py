"""
Assembler — builds a ContextPackData from selector output.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.context.schemas import (
    AssemblyNote,
    ContextPackData,
    CANONICAL_EMPTY_PACK,
)
from app.context.selector import (
    select_observer_refs,
    select_operational_lessons,
    select_pinned_constraints,
    select_prior_run_refs,
    select_project_facts,
)


async def assemble(session: AsyncSession, run_id: uuid.UUID) -> tuple[ContextPackData, str]:
    """
    Build a ContextPackData for the given run.
    Returns (pack_data, summary_text).
    """
    pinned = await select_pinned_constraints(session)
    facts = await select_project_facts(session)
    lessons = await select_operational_lessons(session)
    prior_runs = await select_prior_run_refs(session)
    observer_refs = await select_observer_refs(session)

    has_content = any([pinned, facts, lessons, prior_runs, observer_refs])
    if not has_content:
        return CANONICAL_EMPTY_PACK, "No context available."

    notes: list[AssemblyNote] = []

    pack = ContextPackData(
        pinned_constraints=[
            {"key": m.key, "scope": m.scope, **m.value_json} for m in pinned
        ],
        relevant_project_facts=[
            {"key": m.key, "scope": m.scope, **m.value_json} for m in facts
        ],
        relevant_operational_lessons=[
            {"key": m.key, "scope": m.scope, **m.value_json} for m in lessons
        ],
        prior_run_refs=prior_runs,
        observer_refs=observer_refs,
        assembly_notes=notes,
    )

    parts: list[str] = []
    if pinned:
        parts.append(f"{len(pinned)} pinned constraint(s)")
    if facts:
        parts.append(f"{len(facts)} project fact(s)")
    if lessons:
        parts.append(f"{len(lessons)} operational lesson(s)")
    if prior_runs:
        parts.append(f"{len(prior_runs)} prior run ref(s)")
    if observer_refs:
        parts.append(f"{len(observer_refs)} observer ref(s)")

    from app.constants import SUMMARY_TEXT_MAX_LENGTH

    summary_text = "Context includes: " + ", ".join(parts) + "."
    if len(summary_text) > SUMMARY_TEXT_MAX_LENGTH:
        summary_text = summary_text[:SUMMARY_TEXT_MAX_LENGTH]
    return pack, summary_text
