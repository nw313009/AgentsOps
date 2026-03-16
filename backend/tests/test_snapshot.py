"""Canonical empty pack snapshot test.

This fixture must remain stable unless intentionally versioned.
If this test breaks, the CANONICAL_EMPTY_PACK shape has changed.
"""

import json

from app.context.schemas import CANONICAL_EMPTY_PACK

EXPECTED_SNAPSHOT = {
    "pinned_constraints": [],
    "relevant_project_facts": [],
    "relevant_operational_lessons": [],
    "prior_run_refs": [],
    "observer_refs": [],
    "assembly_notes": [
        {
            "kind": "info",
            "message": "No context available.",
        }
    ],
}


class TestCanonicalEmptyPackSnapshot:
    def test_exact_shape(self):
        actual = CANONICAL_EMPTY_PACK.model_dump(mode="json")
        assert actual == EXPECTED_SNAPSHOT

    def test_json_serialization_stable(self):
        serialized = json.dumps(CANONICAL_EMPTY_PACK.model_dump(mode="json"), sort_keys=True)
        expected = json.dumps(EXPECTED_SNAPSHOT, sort_keys=True)
        assert serialized == expected

    def test_assembly_notes_count(self):
        assert len(CANONICAL_EMPTY_PACK.assembly_notes) == 1

    def test_assembly_note_kind_is_info(self):
        assert CANONICAL_EMPTY_PACK.assembly_notes[0].kind == "info"

    def test_all_sections_empty_except_notes(self):
        assert CANONICAL_EMPTY_PACK.pinned_constraints == []
        assert CANONICAL_EMPTY_PACK.relevant_project_facts == []
        assert CANONICAL_EMPTY_PACK.relevant_operational_lessons == []
        assert CANONICAL_EMPTY_PACK.prior_run_refs == []
        assert CANONICAL_EMPTY_PACK.observer_refs == []
