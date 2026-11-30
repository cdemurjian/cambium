import pytest
from harness.pipeline.runner import (
    Stage, build_stage_plan, Opts, confirm_checkpoint, compute_review,
    write_status, build_file_manifest, stage_output_exists, format_review,
)


def _names(plan):
    return [s.name for s in plan]


def test_harness_plan_full_order_with_reorder_and_two_checkpoints():
    plan = build_stage_plan(Opts(backend="claude-code", use_staged_files=False))
    assert _names(plan) == [
        "ingest", "merge", "artifact", "study", "obsunits",
        "harness", "ner", "skeleton", "ner-dep", "skeleton2",
    ]
    cp = {s.name: s.checkpoint_before for s in plan}
    assert cp["study"] == "C1"
    assert cp["harness"] == "C2"
    assert cp["obsunits"] is None and cp["ner"] is None


def test_openai_plan_has_no_harness_and_no_c2():
    plan = build_stage_plan(Opts(backend=None, use_staged_files=False))
    names = _names(plan)
    assert "harness" not in names
    assert _names(plan) == [
        "ingest", "merge", "artifact", "study", "obsunits",
        "ner", "skeleton", "ner-dep", "skeleton2",
    ]
    assert all(s.checkpoint_before != "C2" for s in plan)
    assert next(s for s in plan if s.name == "study").checkpoint_before == "C1"


def test_staged_mode_drops_the_merge_pseudo_stage():
    plan = build_stage_plan(Opts(backend="claude-code", use_staged_files=True))
    assert "merge" not in _names(plan)
    assert _names(plan)[0] == "ingest"


def test_only_runs_exactly_one_stage_no_checkpoints():
    plan = build_stage_plan(Opts(backend="claude-code", only="study"))
    assert _names(plan) == ["study"]
    assert plan[0].checkpoint_before is None


def test_from_starts_mid_chain():
    plan = build_stage_plan(Opts(backend="claude-code", use_staged_files=True, start_from="obsunits"))
    assert _names(plan) == ["obsunits", "harness", "ner", "skeleton", "ner-dep", "skeleton2"]


def test_from_a_removed_stage_raises():
    with pytest.raises(ValueError):
        build_stage_plan(Opts(backend=None, start_from="harness"))  # harness removed in OpenAI mode


def test_only_merge_sets_kind_merge():
    plan = build_stage_plan(Opts(backend="claude-code", only="merge"))
    assert plan[0].name == "merge" and plan[0].kind == "merge"


def test_yolo_skips_prompt():
    called = []
    confirm_checkpoint("C1", "manifest", yolo=True, isatty=lambda: False,
                       reader=lambda: called.append("read") or "n")
    assert called == []          # never prompted


def test_non_tty_without_yolo_raises():
    with pytest.raises(SystemExit):
        confirm_checkpoint("C1", "manifest", yolo=False, isatty=lambda: False,
                           reader=lambda: "y")


def test_tty_yes_proceeds_and_no_aborts():
    confirm_checkpoint("C2", "info", yolo=False, isatty=lambda: True, reader=lambda: "y")
    with pytest.raises(SystemExit):
        confirm_checkpoint("C2", "info", yolo=False, isatty=lambda: True, reader=lambda: "")


def test_compute_review_counts_and_sanity():
    skeleton = {
        "study_metadata": {"associatedPublication": "10.1/x"},
        "observation_units": [
            {"observationUnitType": "accession"},
            {"observationUnitType": None},
        ],
        "observed_variables": [{"traitEntityAccessionNumber": "PO:0030104"}, {}],
        "observations": [1, 2, 3],
        "biological_materials": [{"materialSourceDoi": "10.1/x"}, {"materialSourceDoi": None}],
        "samples": [1],
        "analytical_summaries": [],
        "data_files": [{"dataFileLink": "u"}, {"dataFileLink": None}],
    }
    r = compute_review(skeleton)
    assert r["counts"]["observation_units"] == 2
    assert r["ou_type_populated"] == "1/2"
    assert r["sanity"]["f9_invalid_po"] == 1
    assert r["sanity"]["f10_selfref"] == 1
    assert r["sanity"]["data_files_with_link"] == 1


def test_compute_review_empty_skeleton_is_safe():
    r = compute_review({})
    assert r["counts"]["observations"] == 0
    assert r["ou_type_populated"] == "0/0"


def test_write_status_appends_line(tmp_path):
    write_status(tmp_path, "ingest", 0, 12.5)
    write_status(tmp_path, "study", 1, 3.0)
    text = (tmp_path / "_pipeline_status.log").read_text()
    assert "ingest | rc=0 | 12.5s" in text
    assert "study | rc=1 | 3.0s" in text


def test_stage_output_exists_true_only_when_glob_matches(tmp_path):
    (tmp_path / "x_ingest.json").write_text("{}")
    assert stage_output_exists(tmp_path, Stage("ingest", "*_ingest.json")) is True
    assert stage_output_exists(tmp_path, Stage("study", "*_llm_study.json")) is False
    assert stage_output_exists(tmp_path, Stage("ner-dep", None)) is False


def test_build_file_manifest_lists_files_with_sizes(tmp_path):
    files = tmp_path / "files" / "data"
    files.mkdir(parents=True)
    (files / "snps.csv").write_text("a,b\n1,2\n")
    manifest = build_file_manifest(tmp_path)
    assert "snps.csv" in manifest
    assert "data" in manifest


# --- --until: bound the end of the chain -------------------------------------
# Without this, a non-TTY caller has only --yolo, which skips BOTH checkpoints,
# so a scripted/background run cannot stop at C2 before the paid harness stage.

def test_until_truncates_the_chain_inclusively():
    plan = build_stage_plan(Opts(backend="claude-code", use_staged_files=True, until="artifact"))
    assert _names(plan) == ["ingest", "artifact"]


def test_until_pairs_with_from_to_bound_both_ends():
    plan = build_stage_plan(Opts(backend="claude-code", use_staged_files=True,
                                 start_from="study", until="obsunits"))
    assert _names(plan) == ["study", "obsunits"]


def test_until_is_relative_to_the_already_sliced_chain():
    """--until must be looked up in the post---from chain, not _BASE_CHAIN.

    Indexing into _BASE_CHAIN would silently produce a wrong-length plan here.
    """
    plan = build_stage_plan(Opts(backend="claude-code", use_staged_files=True,
                                 start_from="ner", until="skeleton"))
    assert _names(plan) == ["ner", "skeleton"]


def test_until_last_stage_is_a_no_op():
    full = build_stage_plan(Opts(backend="claude-code", use_staged_files=True))
    bounded = build_stage_plan(Opts(backend="claude-code", use_staged_files=True,
                                    until="skeleton2"))
    assert _names(bounded) == _names(full)


def test_until_a_removed_stage_raises():
    # harness is removed in OpenAI-only mode, so --until harness is not satisfiable.
    with pytest.raises(ValueError):
        build_stage_plan(Opts(backend=None, until="harness"))


def test_until_unknown_stage_raises():
    with pytest.raises(ValueError):
        build_stage_plan(Opts(backend="claude-code", until="nonsense"))


def test_until_before_from_raises_instead_of_empty_plan():
    """The dangerous case: slicing would yield [] and the run would silently no-op."""
    with pytest.raises(ValueError):
        build_stage_plan(Opts(backend="claude-code", use_staged_files=True,
                              start_from="skeleton", until="artifact"))


def test_until_preserves_checkpoints_within_the_bound():
    plan = build_stage_plan(Opts(backend="claude-code", use_staged_files=True, until="study"))
    assert _names(plan) == ["ingest", "artifact", "study"]
    assert next(s for s in plan if s.name == "study").checkpoint_before == "C1"


def test_only_still_wins_over_until():
    plan = build_stage_plan(Opts(backend="claude-code", only="study", until="ner"))
    assert _names(plan) == ["study"]


# --- REVIEW must not report a capped section as a complete count -------------
# The file-enrichment "too-large escape clause" (harness/skills/file_enrichment.md)
# enumerates at most 10,000 rows for one object family and records the real total
# in linkage_notes. That IS honest — but a reader of the REVIEW counts sees only
# "biological_materials 9999" and would take it for the study's real size.

def test_review_flags_sections_that_hit_the_enumeration_cap():
    skel = {
        "biological_materials": [{"biologicalMaterialId": f"BM_{i}"} for i in range(9999)],
        "linkage_notes": [
            {"source_file": "dataset_accessions.csv",
             "note": "too-large escape clause applied: contains 43,300 biological "
                     "material rows. 10,000 rows enumerated."}
        ],
    }
    r = compute_review(skel)
    assert r["truncated_sections"], "a capped section must be surfaced in REVIEW"
    assert "biological_materials" in r["truncated_sections"]


def test_review_does_not_flag_an_uncapped_study():
    skel = {
        "biological_materials": [{"biologicalMaterialId": f"BM_{i}"} for i in range(461)],
        "linkage_notes": [{"note": "linked samples to observation units by accession"}],
    }
    assert compute_review(skel)["truncated_sections"] == []


def test_review_text_marks_the_capped_count():
    skel = {
        "biological_materials": [{} for _ in range(9999)],
        "linkage_notes": [{"note": "too-large escape clause applied: 43,300 rows total"}],
    }
    text = format_review("le-floch-2026", skel)
    assert "9999" in text
    assert "TRUNCATED" in text.upper(), "the count must carry a visible marker"


def test_review_truncation_check_survives_missing_linkage_notes():
    assert compute_review({"biological_materials": [{}]})["truncated_sections"] == []
