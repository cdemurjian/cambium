"""F5-counts: guard fabricated totalObservationUnits + reconcile enumerated OUs.

TDD tests — all must FAIL before implementation, PASS after.
"""
import pytest

from harness.pipeline.llm import is_grounded_count, guard_total_observation_units
from harness.pipeline.skeleton import reconcile_observation_unit_counts


# ---------------------------------------------------------------------------
# Part (a): grounding guard helpers in llm.py
# ---------------------------------------------------------------------------


class TestIsGroundedCount:
    """is_grounded_count(count, *texts) -> bool"""

    def test_ungrounded_count_is_false(self):
        # 41796 not present in any text → not grounded
        design_evidence = "RCBD design with 4 blocks across 3 sites."
        article_text = "We planted trees across multiple sites in Oregon."
        assert is_grounded_count(41796, design_evidence, article_text) is False

    def test_grounded_by_plain_number_in_evidence(self):
        # "498" appears literally in evidence_text
        evidence = "We measured 498 trees across the plantation."
        assert is_grounded_count(498, evidence) is True

    def test_grounded_by_comma_formatted_number_in_article(self):
        # 41796 grounded by "41,796 plots" in source
        article = "The trial included 41,796 plots distributed across six regions."
        assert is_grounded_count(41796, article) is True

    def test_comma_formatted_count_recognized(self):
        # Explicit test named in spec
        article = "A total of 41,796 plots were established."
        assert is_grounded_count(41796, article) is True

    def test_none_count_is_grounded(self):
        # None count → trivially grounded (no guard needed)
        assert is_grounded_count(None, "some text") is True

    def test_zero_count_is_grounded_when_present(self):
        # "0" is trivially in most text, but 0 is also a legitimate value
        assert is_grounded_count(0, "0 replicates") is True

    def test_grounded_as_product_of_replication_factors(self):
        # genotypes=83 × sites=6 = 498; count=498 → grounded IF "498" literal appears
        # Product derivation from text alone is not in scope for is_grounded_count;
        # the literal "498" must appear in source text.
        assert is_grounded_count(498, "A total of 498 trees were measured.") is True

    def test_empty_texts_yields_ungrounded(self):
        # No source texts provided at all → not grounded
        assert is_grounded_count(41796) is False

    def test_grounded_as_string_count(self):
        # count may come in as a string from the JSON
        assert is_grounded_count("498", "498 observation units") is True


class TestGuardTotalObservationUnits:
    """guard_total_observation_units(design_dict, *source_texts) -> None

    Mutates design_dict in-place: sets totalObservationUnits to None when
    the value is not grounded.
    """

    def test_ungrounded_count_is_nulled(self):
        design = {
            "totalObservationUnits": 41796,
            "evidence_text": "RCBD with 4 blocks.",
        }
        article = "We planted trees in Oregon."
        guard_total_observation_units(design, design.get("evidence_text", ""), article)
        assert design["totalObservationUnits"] is None

    def test_grounded_count_passes_through(self):
        design = {
            "totalObservationUnits": 498,
            "evidence_text": "498 trees were phenotyped across the common garden.",
        }
        article = "We measured 498 trees."
        guard_total_observation_units(design, design.get("evidence_text", ""), article)
        assert design["totalObservationUnits"] == 498

    def test_comma_formatted_count_recognized(self):
        design = {
            "totalObservationUnits": 41796,
            "evidence_text": "A total of 41,796 plots were established.",
        }
        guard_total_observation_units(design, design.get("evidence_text", ""))
        assert design["totalObservationUnits"] == 41796

    def test_none_value_untouched(self):
        design = {"totalObservationUnits": None, "evidence_text": "anything"}
        guard_total_observation_units(design, "anything")
        assert design["totalObservationUnits"] is None

    def test_missing_key_does_not_crash(self):
        design = {"evidence_text": "No count here."}
        guard_total_observation_units(design, "No count here.")
        # Key absent → nothing to guard; should not crash
        assert "totalObservationUnits" not in design or design.get("totalObservationUnits") is None


# ---------------------------------------------------------------------------
# Part (b): skeleton reconciliation
# ---------------------------------------------------------------------------


class TestReconcileObservationUnitCounts:
    """reconcile_observation_unit_counts(experimental_design, observation_units, linkage_notes)

    Appends one linkage_notes entry when experimental_design.total_observation_units
    and the enumerated observation_units list are both available.
    """

    def test_reconciliation_note_appended(self):
        ed = {"total_observation_units": 498}
        ous = [{"observationUnitId": f"OU_{i}"} for i in range(434)]
        notes: list = []
        reconcile_observation_unit_counts(ed, ous, notes)
        assert len(notes) == 1
        note = notes[0]
        assert note["scope"] == "observation_units"
        assert "F5-counts" in note["note"]
        assert "498" in note["note"]
        assert "434" in note["note"]
        assert "64" in note["note"]  # gap = 498 - 434

    def test_note_uses_expected_enumerated_gap_labels(self):
        ed = {"total_observation_units": 498}
        ous = [{"observationUnitId": f"OU_{i}"} for i in range(434)]
        notes: list = []
        reconcile_observation_unit_counts(ed, ous, notes)
        note_text = notes[0]["note"]
        assert "expected" in note_text.lower()
        assert "enumerated" in note_text.lower()
        assert "gap" in note_text.lower()

    def test_no_note_when_no_expected(self):
        # experimental_design has no total_observation_units
        ed = {"design_type": "RCBD"}
        ous = [{"observationUnitId": "OU_1"}]
        notes: list = []
        reconcile_observation_unit_counts(ed, ous, notes)
        assert notes == []

    def test_no_note_when_no_ous(self):
        # observation_units is empty → cannot enumerate
        ed = {"total_observation_units": 100}
        notes: list = []
        reconcile_observation_unit_counts(ed, [], notes)
        assert notes == []

    def test_no_note_when_design_is_none(self):
        notes: list = []
        reconcile_observation_unit_counts(None, [{"observationUnitId": "OU_1"}], notes)
        assert notes == []

    def test_exact_match_still_appends_note(self):
        # Even when expected == enumerated, append the note (useful for coverage audit)
        ed = {"total_observation_units": 3}
        ous = [{"observationUnitId": f"OU_{i}"} for i in range(3)]
        notes: list = []
        reconcile_observation_unit_counts(ed, ous, notes)
        assert len(notes) == 1
        assert "0" in notes[0]["note"]  # gap=0

    def test_note_has_confidence_field(self):
        ed = {"total_observation_units": 50}
        ous = [{"observationUnitId": f"OU_{i}"} for i in range(40)]
        notes: list = []
        reconcile_observation_unit_counts(ed, ous, notes)
        assert "confidence" in notes[0]
