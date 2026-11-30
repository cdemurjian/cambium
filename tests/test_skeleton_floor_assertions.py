"""Per-study floor / ceiling regression assertions for the 4 trial studies.

Locks in the Phase 2.5b followup wins (post-F1–F12) so any future skill /
model / code change cannot silently regress them. Each test reads the
most-recent followup-cc_opus skeleton for a study and asserts the bound
the meta-analysis named.

Tests are SKIPPED (not FAILED) when the expected output dir doesn't
exist on disk — runs cleanly on fresh clones where outputs/ is empty.
"""
import json
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
FOLLOWUP_CC = REPO_ROOT / "outputs" / "phase2_5_followup_cc_260525"


def _load_skeleton(study: str) -> dict:
    p = FOLLOWUP_CC / study / f"{study}_skeleton.json"
    if not p.exists():
        pytest.skip(f"{p} not present — run scripts/phase2_harness_batch.py first")
    return json.loads(p.read_text())


def test_evans_2014_floor_BMs():
    d = _load_skeleton("evans-2014")
    assert len(d.get("biological_materials") or []) >= 500, \
        "evans regression: BM floor was 544 (F3 partial-preview parse)"


def test_evans_2014_floor_OUs():
    d = _load_skeleton("evans-2014")
    assert len(d.get("observation_units") or []) >= 500


def test_evans_2014_floor_samples():
    d = _load_skeleton("evans-2014")
    assert len(d.get("samples") or []) >= 500


def test_geraldes_2015_floor_BMs():
    d = _load_skeleton("geraldes-2015")
    bms = len(d.get("biological_materials") or [])
    assert 120 <= bms <= 200, \
        f"geraldes regression: BM floor is [120, 200] (86 PED + 67 Sanger comparator after dedupe). got {bms}"


def test_geraldes_2015_floor_OUs():
    d = _load_skeleton("geraldes-2015")
    assert len(d.get("observation_units") or []) >= 86


def test_geraldes_2015_floor_samples():
    d = _load_skeleton("geraldes-2015")
    assert len(d.get("samples") or []) >= 86


def test_geraldes_2015_floor_analytical_summaries():
    d = _load_skeleton("geraldes-2015")
    assert len(d.get("analytical_summaries") or []) >= 6, \
        "geraldes regression: analytical_summaries floor was 6 (P6 ungating)"


# Path A (§5a analysis, 2026-05-29): guerra-2019's staged supplements contain ONLY
# GWAS summary tables — no per-individual roster. The prior 1383/1844 "floor" was
# SYNTHETIC placeholder rows (guerra-2019_BM_0001…, guerra-2019_OU_…), not real
# extractions; verified across hardened/followup/Phase-3 runs. Asserting a high floor
# would force fabrication, so the honest floor is ≥1 (skeleton backfill). The real
# per-individual data is not present in the downloaded files for this study.
def test_guerra_2019_floor_samples():
    d = _load_skeleton("guerra-2019")
    assert len(d.get("samples") or []) >= 1, \
        "guerra: per-individual samples are not enumerable from the staged supplements (Path A)"


def test_guerra_2019_floor_OUs():
    d = _load_skeleton("guerra-2019")
    assert len(d.get("observation_units") or []) >= 1, \
        "guerra: per-individual OUs are not enumerable from the staged supplements (Path A); " \
        "prior 1383/1844 were synthetic, not real"


def test_guerra_2019_floor_analytical_summaries():
    d = _load_skeleton("guerra-2019")
    assert len(d.get("analytical_summaries") or []) >= 320, \
        "guerra regression: analytical_summaries floor was 325 (P7 2-D per-cell axis)"


def test_suarez_ceiling_snp_ovs():
    d = _load_skeleton("suarez-gonzalez-2016")
    snp_ovs = [
        ov for ov in (d.get("observed_variables") or [])
        if any(token in str(ov.get("variableId", "")).lower()
               for token in ["snp", "marker", "genotype"])
    ]
    assert len(snp_ovs) <= 2, \
        f"suarez regression: SNP-related OV count was {len(snp_ovs)}; P4 collapse target is ≤2"


def test_suarez_ceiling_BMs():
    d = _load_skeleton("suarez-gonzalez-2016")
    bms = len(d.get("biological_materials") or [])
    assert bms <= 200, \
        f"suarez regression: BM count was {bms}; canonical PLINK-only ceiling is ≤200 (M9/M21 F4+F15 dedupe)"


def test_suarez_narrative_variableId_count():
    d = _load_skeleton("suarez-gonzalez-2016")
    ovs = d.get("observed_variables") or []
    nvar_set = sum(1 for ov in ovs if ov.get("narrative_variableId"))
    assert nvar_set >= 5, \
        f"suarez regression: ≥5 OVs should have narrative_variableId set (F2 propagation); got {nvar_set}"


@pytest.mark.parametrize("study", ["evans-2014", "geraldes-2015", "guerra-2019", "suarez-gonzalez-2016"])
def test_narrative_variableId_nonzero(study):
    """Every study should emit ≥1 non-null narrative_variableId on its skeleton OVs (F2)."""
    d = _load_skeleton(study)
    ovs = d.get("observed_variables") or []
    nvar_set = sum(1 for ov in ovs if ov.get("narrative_variableId"))
    assert nvar_set >= 1, \
        f"{study}: F2 regression — no OVs have narrative_variableId set"
