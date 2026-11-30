"""Four defects on the resume path (--only / --from) and in the run->staging merge.

None of these fire on a fresh single-study run, which is why they survived — they
bite the first batch/resume run, which is exactly what Phase 1 is.

(a) cli.main derived the study stem for --only/--from as
    run_dir.name.replace("_cc","").replace("_codex","") — no slugify, no date
    strip. Commit 099fd7d fixed only the FRESH-run branch. So resuming
    outputs/guerra-2019_260603 targeted input_pdfs/files/guerra-2019_260603/
    instead of the curated input_pdfs/files/guerra-2019/.

(b) build_argv passes `backend or "claude-code"` for the harness stage, so
    `--only harness` with no backend flag silently runs the PAID claude -p path.

(c) --from/--only ingest sets run_dir = input_path (the run dir) and hands it to
    ingest, which accepts any .txt in a directory. A real run dir contains three
    (*_ner_text.txt, *_ner_phrases_summary.txt, *_ner_vectors_summary.txt), so
    the NER dump gets re-ingested as if it were the paper.

(d) file_merge.merge_run_files derived the destination category from
    src.parent.name, so an extracted-archive subdir became a pseudo-category.
    The staged loaders only read ("data", "supplemental", "publisher")
    (ingest.py:230), so those files would be silently unreadable afterwards.
"""

import pytest

from harness.pipeline import cli
from harness.pipeline.file_merge import merge_run_files


# --- (a) study stem on the resume path ---------------------------------------

class TestResumeStudyStem:
    @pytest.mark.parametrize(
        "run_dir_name,expected",
        [
            ("guerra-2019_260603", "guerra-2019"),   # date-suffixed run dir
            ("guerra-2019_cc", "guerra-2019"),       # backend-suffixed
            ("guerra-2019_codex", "guerra-2019"),
            ("guerra-2019", "guerra-2019"),          # already clean
            ("Guerra-2019_260603", "guerra-2019"),   # slugify lowercases
            ("nagle-2023-regeneration_260806", "nagle-2023-regeneration"),
        ],
    )
    def test_run_dir_name_maps_to_the_curated_staging_slug(self, run_dir_name, expected):
        assert cli.study_stem_from_run_dir(run_dir_name) == expected

    def test_four_digit_year_is_not_mistaken_for_a_date_suffix(self):
        """_2026 is part of the study name; only a 6-digit _YYMMDD is a run date."""
        assert cli.study_stem_from_run_dir("le_floch_2026") == "le-floch-2026"

    def test_matches_the_fresh_run_branch_for_the_same_study(self):
        """The resume path must resolve to the same slug the fresh path would."""
        from harness.pipeline.helpers import slugify
        assert cli.study_stem_from_run_dir("guerra-2019_260603") == slugify("guerra-2019")


# --- (b) --only harness must not silently pick a paid backend -----------------

class TestHarnessBackendIsExplicit:
    def test_harness_without_a_backend_flag_raises_instead_of_paying(self):
        args = cli.parse_args(["-i", "outputs/run", "--only", "harness"])
        opts = cli.opts_from_args(args)
        stage = next(s for s in cli.build_stage_plan(opts) if s.name == "harness")
        from pathlib import Path
        with pytest.raises(SystemExit):
            cli.build_argv(stage, Path("outputs/run"), Path("outputs/run"), args, opts)

    def test_explicit_backend_still_works(self):
        args = cli.parse_args(["-i", "outputs/run", "--only", "harness", "--claude-code"])
        opts = cli.opts_from_args(args)
        stage = next(s for s in cli.build_stage_plan(opts) if s.name == "harness")
        from pathlib import Path
        argv = cli.build_argv(stage, Path("outputs/run"), Path("outputs/run"), args, opts)
        assert "claude-code" in argv


# --- (c) ingest must not be resumable onto a run dir --------------------------

class TestIngestIsNotResumable:
    @pytest.mark.parametrize("flag", ["--only", "--from"])
    def test_ingest_is_rejected_on_the_resume_path(self, flag):
        """A run dir contains *_ner_text.txt; ingest would parse it as the paper."""
        with pytest.raises(SystemExit):
            cli.parse_args(["-i", "outputs/run", flag, "ingest"])

    def test_other_stages_are_still_allowed(self):
        assert cli.parse_args(["-i", "outputs/run", "--only", "skeleton"]).only == "skeleton"
        assert cli.parse_args(["-i", "outputs/run", "--from", "study"]).start_from == "study"


# --- (d) merge must map into canonical categories ----------------------------

CANONICAL = ("data", "supplemental", "publisher")


class TestMergeCategories:
    def _run_dir(self, tmp_path, rel_paths):
        run = tmp_path / "run"
        for rel in rel_paths:
            p = run / "files" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"content of {rel}", encoding="utf-8")
        return run

    def test_extracted_archive_subdir_does_not_become_a_category(self, tmp_path):
        run = self._run_dir(tmp_path, [
            "data/guerra-2019_3_extracted/inner.pdf",
            "data/plain.csv",
        ])
        files_root = tmp_path / "staged"
        merge_run_files(run, files_root, stem="guerra-2019", dry=False)
        made = {p.name for p in (files_root / "guerra-2019").iterdir() if p.is_dir()}
        assert made <= set(CANONICAL), f"non-canonical category dirs created: {made}"

    def test_nested_file_keeps_its_top_level_category(self, tmp_path):
        run = self._run_dir(tmp_path, ["supplemental/zip_extracted/deep/table.xlsx"])
        files_root = tmp_path / "staged"
        merge_run_files(run, files_root, stem="s", dry=False)
        assert (files_root / "s" / "supplemental" / "table.xlsx").exists()

    def test_file_directly_under_files_still_defaults_to_data(self, tmp_path):
        run = self._run_dir(tmp_path, ["loose.csv"])
        files_root = tmp_path / "staged"
        merge_run_files(run, files_root, stem="s", dry=False)
        assert (files_root / "s" / "data" / "loose.csv").exists()

    def test_unknown_top_level_dir_falls_back_to_data(self, tmp_path):
        run = self._run_dir(tmp_path, ["weird_dir/thing.txt"])
        files_root = tmp_path / "staged"
        merge_run_files(run, files_root, stem="s", dry=False)
        assert (files_root / "s" / "data" / "thing.txt").exists()

    def test_canonical_categories_are_preserved(self, tmp_path):
        run = self._run_dir(tmp_path, [
            "data/a.csv", "supplemental/b.xlsx", "publisher/c.pdf",
        ])
        files_root = tmp_path / "staged"
        merge_run_files(run, files_root, stem="s", dry=False)
        for cat, name in (("data", "a.csv"), ("supplemental", "b.xlsx"), ("publisher", "c.pdf")):
            assert (files_root / "s" / cat / name).exists()
