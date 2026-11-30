"""Verify that narrative_variableId round-trips through skeleton OV-merge (F2).

Locks in the fix that adds narrative_variableId as a top-level field on the
emitted skeleton OV entries. Before F2, the field lived only inside
`sources.supplemental` (preserved) but downstream consumers look at the top
level — and saw null for every OV even when P5/P16 had set it correctly at
the LLM stage.

These tests pin behavior on the public `align_observed_variables` boundary
plus the end-to-end `build_miappe_skeleton` shape. The internal
`_ov_aligned_entry` / `_ov_solo_entry` helpers are module-level
(previously nested inside `build_miappe_skeleton`).
"""

import json
from pathlib import Path

import pytest

from harness.pipeline.skeleton import (
    align_observed_variables,
    build_miappe_skeleton,
)


def test_alignment_carries_narrative_variableId_on_supplemental_side():
    """align_observed_variables preserves narrative_variableId on supplemental OVs.

    This is the input invariant the skeleton merge consumes; if the aligner
    drops the field, the merge has nothing to propagate.
    """
    narrative = [{"variableId": "V_height", "variableName": "Height"}]
    supplemental = [{
        "variableId": "height_sup",
        "variableName": "Height",
        "narrative_variableId": "V_height",
    }]
    matches, un_nar, un_sup = align_observed_variables(narrative, supplemental)
    assert len(matches) == 1
    nar_ov, sup_ov, method = matches[0]
    assert sup_ov.get("narrative_variableId") == "V_height"


def test_supplemental_only_preserves_narrative_variableId():
    """A supplemental OV with narrative_variableId set but no matching narrative
    OV should still carry the field through the unmatched-supplemental path."""
    narrative = []
    supplemental = [{
        "variableId": "trait_X",
        "narrative_variableId": "V_orphan_anchor",
    }]
    matches, un_nar, un_sup = align_observed_variables(narrative, supplemental)
    assert len(un_sup) == 1
    assert un_sup[0]["narrative_variableId"] == "V_orphan_anchor"


def _write_minimal_study_inputs(tmp_path: Path) -> tuple[Path, Path]:
    """Write the minimal LLM-stage inputs build_miappe_skeleton needs.

    Stage2 uses the new MIAPPE schema: `study_metadata` triggers the new-schema
    branch of load_stage2(), which also passes through a top-level
    `observed_variables` block (the structured narrative OV list).
    """
    study = {
        "study_metadata": {
            "studyTitle": {"value": "test"},
            "organism": {"value": "Populus trichocarpa"},
        },
        "observed_variables": [
            {"variableId": "V_height", "variableName": "Height"},
            {"variableId": "V_unmatched_narrative", "variableName": "Orphan"},
        ],
    }
    file_enrichment = {
        "biological_materials": [],
        "observation_units": [],
        "samples": [],
        "observed_variables": [
            {
                "variableId": "height_sup",
                "variableName": "Height",
                "narrative_variableId": "V_height",
            },
            {
                "variableId": "supplemental_only_X",
                "variableName": "X",
                "narrative_variableId": None,
            },
        ],
        "data_files": [],
        "observations": [],
        "analytical_summaries": [],
        "linkage_notes": [],
        "unresolved_questions": [],
    }
    stage2 = tmp_path / "study_llm_study.json"
    fe = tmp_path / "study_llm_file_enrichment.json"
    stage2.write_text(json.dumps(study))
    fe.write_text(json.dumps(file_enrichment))
    return stage2, fe


def test_build_miappe_skeleton_carries_narrative_variableId_to_top_level(tmp_path):
    """End-to-end: the emitted skeleton OV entries have narrative_variableId
    set as a top-level field (not only inside sources.supplemental)."""
    stage2, fe = _write_minimal_study_inputs(tmp_path)
    sk = build_miappe_skeleton(
        stage2,
        None,  # pm_path
        None,  # vec_path
        None,  # entities_path
        None,  # obs_path
        None,  # obsunit_path
        None,  # ingest_path
        fe,    # file_enrichment_path
    )
    ovs = sk.get("observed_variables") or []
    # Find the aligned entry (V_height ↔ height_sup)
    aligned = [ov for ov in ovs if ov.get("alignment_method") == "exact_match"]
    assert len(aligned) >= 1, "expected at least one exact_match OV"
    assert aligned[0].get("narrative_variableId") == "V_height", \
        f"narrative_variableId missing on aligned OV: {aligned[0]!r}"

    # narrative_only entries should self-anchor.
    nar_only = [ov for ov in ovs if ov.get("alignment_method") == "narrative_only"]
    for ov in nar_only:
        assert ov.get("narrative_variableId") == ov.get("variableId"), \
            f"narrative-only OV should self-anchor: {ov!r}"

    # supplemental_only entries with narrative_variableId set must keep it;
    # those without it stay None.
    sup_only = [ov for ov in ovs if ov.get("alignment_method") == "supplemental_only"]
    for ov in sup_only:
        # Pass-through: whatever was on the source supplemental OV survives.
        # In this fixture, supplemental_only_X had narrative_variableId=None.
        if ov.get("variableId") == "supplemental_only_X":
            assert ov.get("narrative_variableId") is None
