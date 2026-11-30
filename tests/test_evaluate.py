import json
from pathlib import Path

from harness.analysis.evaluate import (
    FieldResult, SectionScore, StudyResult,
    compare_study, render_study_diff, render_corpus_rollup, main,
    _compare_list_section, _compare_scalar_section,
)


GOLD = {
    "document_id": "test_2026",
    "investigation": {"investigationTitle": "Test"},
    "study_metadata": {
        "studyTitle": "Test study",
        "organism": "Arabidopsis thaliana",
        "ncbiTaxonomyId": "3702",
        "locationCountry": ["Germany"],
    },
    "persons": [{"personName": "Jane Doe", "personEmail": "j@x.org"}],
    "biological_materials": [{"biologicalMaterialId": "arabidopsis_thaliana", "genus": "Arabidopsis", "species": "thaliana"}],
    "observation_units": [{"observationUnitId": "OU1", "observationUnitType": "plant"}],
    "samples": [{"sampleId": "leaf", "anatomicalEntity": "leaf"}],
    "observed_variables": [{"variableId": "plant_height", "variableName": "Plant height"}],
}


def test_perfect_match_all_sections_f1_one():
    result = compare_study(GOLD, json.loads(json.dumps(GOLD)))
    for sec, score in result.section_scores.items():
        assert score.f1 == 1.0, f"section {sec} f1={score.f1}"


def test_extra_pred_field_lowers_precision():
    pred = json.loads(json.dumps(GOLD))
    pred["study_metadata"]["extraField"] = "Extra"
    result = compare_study(GOLD, pred)
    sm = result.section_scores["study_metadata"]
    assert sm.recall == 1.0
    assert sm.precision < 1.0


def test_missing_pred_field_lowers_recall():
    pred = json.loads(json.dumps(GOLD))
    pred["study_metadata"].pop("organism")
    result = compare_study(GOLD, pred)
    sm = result.section_scores["study_metadata"]
    assert sm.recall < 1.0


def test_render_study_diff_emits_one_table_per_section():
    result = compare_study(GOLD, GOLD)
    md = render_study_diff(result)
    assert "# Compare — test_2026" in md
    assert "## investigation" in md
    assert "## study_metadata" in md


def test_render_corpus_rollup_tsv_and_json():
    r = compare_study(GOLD, GOLD)
    tsv, rollup = render_corpus_rollup([r])
    assert tsv.split("\n")[0].startswith("study\tinvestigation_recall")
    assert rollup["studies"][0]["study_id"] == "test_2026"


def test_list_section_aligns_on_content_not_synthetic_id():
    # Same biological material, different ID conventions (gold slug vs minted serial).
    # The audit (F11) showed evaluate.py joined rows by exact *Id, so a skeleton's
    # synthetic "knoch-2024_BM_0001" never matched gold's semantic slug -> recall 0.
    gold = [{"biologicalMaterialId": "brassica_napus_poll_027",
             "genus": "Brassica", "species": "napus", "infraspecificName": "Poll-027"}]
    pred = [{"biologicalMaterialId": "knoch-2024_BM_0001",
             "genus": "Brassica", "species": "napus", "infraspecificName": "Poll-027"}]
    score, _ = _compare_list_section("biological_materials", gold, pred)
    # Content matches on genus/species/infraspecificName -> recall must be > 0,
    # even though the *Id fields differ.
    assert score.recall > 0.0, "content-identical rows must align despite differing synthetic IDs"


def test_scalar_section_normalizes_snake_camel():
    # Audit F11: experimental_design scored 0.00 because gold uses camelCase
    # (obsUnitLevelHierarchy) and skeleton uses snake_case
    # (obs_unit_level_hierarchy) -> zero shared keys -> never compared.
    gold = {"obsUnitLevelHierarchy": "block > carrier > plant"}
    pred = {"obs_unit_level_hierarchy": "block > carrier > plant"}
    score, _ = _compare_scalar_section("experimental_design", gold, pred)
    assert score.recall > 0.0, "camelCase gold key must match snake_case pred key"


def test_list_section_unrelated_rows_do_not_align():
    # Two genuinely different materials must NOT be force-matched.
    gold = [{"biologicalMaterialId": "g1", "genus": "Brassica", "species": "napus",
             "infraspecificName": "Poll-027"}]
    pred = [{"biologicalMaterialId": "p1", "genus": "Populus", "species": "trichocarpa",
             "infraspecificName": "BESC-15"}]
    score, _ = _compare_list_section("biological_materials", gold, pred)
    assert score.recall == 0.0, "dissimilar rows must not be aligned"


def test_bm_same_taxon_different_cultivar_does_not_match():
    # Audit F11 over-credit guard: genus/species are study-level constants, so two
    # DIFFERENT cultivars of the same species must NOT align on taxonomy alone.
    # (knoch: gold "Poll 027" vs skeleton synthetic "spring-type breeding line" —
    # 481 rows were fake-matching on Brassica/napus.)
    gold = [{"biologicalMaterialId": "g", "genus": "Brassica", "species": "napus",
             "infraspecificName": "Poll 027"}]
    pred = [{"biologicalMaterialId": "p", "genus": "Brassica", "species": "napus",
             "infraspecificName": "spring-type breeding line"}]
    score, _ = _compare_list_section("biological_materials", gold, pred)
    assert score.recall == 0.0, "same-taxon/different-cultivar must not align on genus+species"


def test_main_writes_artifacts(tmp_path):
    gold_root = tmp_path / "gold"
    pred_root = tmp_path / "out"
    gold_root.mkdir(); pred_root.mkdir()
    (gold_root / "test_2026").mkdir()
    (gold_root / "test_2026" / "test_2026_gold.json").write_text(json.dumps(GOLD))
    (pred_root / "test_2026").mkdir()
    (pred_root / "test_2026" / "test_2026_skeleton.json").write_text(json.dumps(GOLD))
    rc = main(["--gold", str(gold_root), "--predictions", str(pred_root)])
    assert rc == 0
    assert (pred_root / "test_2026" / "test_2026_compare.md").exists()
    assert (pred_root / "_gold_corpus_rollup.tsv").exists()
