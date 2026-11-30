"""Regression test for the investigation block fill (M1, M2, M3 / Phase 2.5c).

Locks in:
- investigation.miappeVersion == "1.1" (M1)
- investigation.associatedPublication carries the study DOI (M2)
- investigation.investigationTitle is non-null (existing behavior)
- investigation.investigationDescription is non-null (existing behavior)

Tests skip when the followup output dir is absent — runs cleanly on
fresh clones where outputs/ is empty.
"""
import json
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
FOLLOWUP_CC = REPO_ROOT / "outputs" / "phase2_5_followup_cc_260525"

STUDIES = ["evans-2014", "geraldes-2015", "guerra-2019", "suarez-gonzalez-2016"]


def _load_skeleton(study: str) -> dict:
    p = FOLLOWUP_CC / study / f"{study}_skeleton.json"
    if not p.exists():
        pytest.skip(f"{p} not present — run scripts/phase2_harness_batch.py first")
    return json.loads(p.read_text())


@pytest.mark.parametrize("study", STUDIES)
def test_investigation_miappeVersion(study):
    """M1 regression — miappeVersion must be hardcoded '1.1' in investigation block."""
    d = _load_skeleton(study)
    assert d["investigation"]["miappeVersion"] == "1.1", \
        f"{study}: M1 regression — investigation.miappeVersion={d['investigation']['miappeVersion']!r}"


@pytest.mark.parametrize("study", STUDIES)
def test_investigation_associatedPublication(study):
    """M2 regression — investigation.associatedPublication must mirror study_metadata's DOI."""
    d = _load_skeleton(study)
    inv_doi = d["investigation"].get("associatedPublication")
    sm_doi = d["study_metadata"].get("associatedPublication")
    assert inv_doi is not None, \
        f"{study}: M2 regression — investigation.associatedPublication is null"
    assert inv_doi == sm_doi, \
        f"{study}: M2 regression — investigation.associatedPublication={inv_doi!r} != study_metadata.associatedPublication={sm_doi!r}"


@pytest.mark.parametrize("study", STUDIES)
def test_investigation_title_and_description(study):
    """Existing behavior — title + description must remain non-null."""
    d = _load_skeleton(study)
    assert d["investigation"]["investigationTitle"], f"{study}: investigationTitle is null"
    assert d["investigation"]["investigationDescription"], f"{study}: investigationDescription is null"
