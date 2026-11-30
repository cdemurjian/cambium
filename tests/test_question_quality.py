"""Deterministic question-quality checks.

Fixtures are verbatim from the 2026-08-14 audit, not invented, so a passing test
means the check fires on the real defect it was written for.
"""

import pytest

# Verbatim from resende-2017 — a declarative statement filed as a question.
RESENDE_DECLARATIVE = (
    "The tissue from which DNA was extracted is not stated in the paper or the "
    "deposited files, so DNA samples carry a null anatomicalEntity."
)

# Verbatim shape from suarez-gonzalez-2016 Q3 — describes acquisition state.
SUAREZ_PIPELINE_STATE = (
    "Only 21 of the 204 RASPberry output files were retrieved in this run; "
    "which ancestry blocks do the remaining files describe?"
)

# Verbatim from jordan-2017 — a real question about the study.
JORDAN_GENUINE = (
    "The paper reports 26 populations, but the deposited VCF carries 28 distinct "
    "sample prefixes across 27 workbook site rows. Which prefixes were pooled or "
    "dropped to reach the manuscript's 26 populations?"
)


class TestIsInterrogative:
    def test_question_with_mark_is_interrogative(self):
        from harness.pipeline.question_quality import is_interrogative
        assert is_interrogative(JORDAN_GENUINE) is True

    def test_declarative_statement_is_not(self):
        from harness.pipeline.question_quality import is_interrogative
        assert is_interrogative(RESENDE_DECLARATIVE) is False

    def test_leading_interrogative_without_mark_counts(self):
        from harness.pipeline.question_quality import is_interrogative
        assert is_interrogative("Which 10 rows are the extras") is True

    @pytest.mark.parametrize("text", ["", None, "   "])
    def test_empty_is_not_interrogative(self, text):
        from harness.pipeline.question_quality import is_interrogative
        assert is_interrogative(text) is False

    def test_wh_initial_declarative_with_period_is_not_interrogative(self):
        """Wh-word-initial declaratives (topic-fronting) end with period, not question mark.
        Audit finding: declaratives like 'Why the samples were pooled this way remains unknown.'
        and 'How the technical replicates were handled is unclear from the methods section.'
        were incorrectly flagged as interrogative.
        """
        from harness.pipeline.question_quality import is_interrogative
        assert is_interrogative("Why the samples were pooled this way remains unknown.") is False
        assert is_interrogative("How the technical replicates were handled is unclear from the methods section.") is False


class TestPipelineStateMatch:
    def test_retrieved_in_this_run_matches(self):
        from harness.pipeline.question_quality import pipeline_state_match
        assert pipeline_state_match(SUAREZ_PIPELINE_STATE) is not None

    @pytest.mark.parametrize("phrase", [
        "Table S3 was not fetched, so what does it contain?",
        "The deposit was not downloaded; which accessions does it hold?",
        "These files were not retrieved during acquisition. What is in them?",
    ])
    def test_acquisition_state_phrases_match(self, phrase):
        from harness.pipeline.question_quality import pipeline_state_match
        assert pipeline_state_match(phrase) is not None

    def test_genuine_source_gap_does_not_match(self):
        from harness.pipeline.question_quality import pipeline_state_match
        assert pipeline_state_match(JORDAN_GENUINE) is None

    def test_returns_the_matched_phrase_for_the_reason_string(self):
        from harness.pipeline.question_quality import pipeline_state_match
        m = pipeline_state_match("Table S3 was not fetched, so what does it contain?")
        assert "not fetched" in m

    def test_botanical_staging_not_flagged_as_acquisition_state(self):
        """'Not staged' should only match file/data staging, not biological staging.
        Audit finding: 'Leaf samples were not staged by phenological growth phase...'
        was incorrectly flagged as acquisition state.
        """
        from harness.pipeline.question_quality import pipeline_state_match
        assert pipeline_state_match("Leaf samples were not staged by phenological growth phase, so which BBCH stage?") is None

    def test_experimental_run_not_flagged_as_acquisition_run(self):
        """'In this run' should only match acquisition runs, not experimental runs.
        Audit finding: '...in this run of the field trial... which blocks were excluded?'
        was incorrectly flagged as acquisition state.
        """
        from harness.pipeline.question_quality import pipeline_state_match
        assert pipeline_state_match("In this run of the field trial, we tested which blocks were excluded?") is None

    def test_physical_retrieval_not_flagged_as_data_acquisition(self):
        """'Not retrieved' should only match data acquisition, not physical/biological retrieval.
        Audit finding (Round 2): 'Soil cores were not retrieved from the north plot; which plot was skipped?'
        and 'Pollen traps were not retrieved before the frost; which traps failed?' were incorrectly
        flagged as acquisition state due to self-satisfying gate (pattern contains "retriev" keyword).
        """
        from harness.pipeline.question_quality import pipeline_state_match
        assert pipeline_state_match("Soil cores were not retrieved from the north plot; which plot was skipped?") is None
        assert pipeline_state_match("Pollen traps were not retrieved before the frost; which traps failed?") is None


# Verbatim shape from bezemer-2016 Q6 and its own linkage_notes.
BEZEMER_Q = (
    "Easting/Northing coordinates are given without a stated datum; which datum "
    "and zone were used for the sampling site coordinates?"
)
BEZEMER_NOTES = [
    {"note": "Figure 3 and Figure 5 captions print 'GDA 94, Zone 50' and 'Zone 50H'; "
             "site coordinates were interpreted in that datum and zone.",
     "confidence": "High", "scope": "observation_units"},
    {"note": "Adult and juvenile blocks were deduplicated on genet identity.",
     "confidence": "High", "scope": "biological_materials"},
]


class TestAnsweredElsewhereCandidate:
    def test_flags_a_question_its_own_notes_answer(self):
        from harness.pipeline.question_quality import answered_elsewhere_candidate
        hit = answered_elsewhere_candidate(BEZEMER_Q, BEZEMER_NOTES)
        assert hit is not None
        assert "GDA 94" in hit["note"]

    def test_returns_none_when_no_note_is_related(self):
        from harness.pipeline.question_quality import answered_elsewhere_candidate
        assert answered_elsewhere_candidate(JORDAN_GENUINE, BEZEMER_NOTES) is None

    def test_returns_none_for_empty_notes(self):
        from harness.pipeline.question_quality import answered_elsewhere_candidate
        assert answered_elsewhere_candidate(BEZEMER_Q, []) is None

    def test_returns_none_for_a_question_with_too_few_content_tokens(self):
        """Short questions cannot be matched reliably; refuse rather than guess."""
        from harness.pipeline.question_quality import answered_elsewhere_candidate
        assert answered_elsewhere_candidate("Which one?", BEZEMER_NOTES) is None

    def test_picks_the_best_overlapping_note(self):
        from harness.pipeline.question_quality import answered_elsewhere_candidate
        hit = answered_elsewhere_candidate(BEZEMER_Q, BEZEMER_NOTES)
        assert hit["overlap"] >= 0.34


class TestAnnotateQuestionQuality:
    def _skeleton(self):
        return {
            "unresolved_questions": [
                {"question": JORDAN_GENUINE, "confidence": "Medium"},
                {"question": RESENDE_DECLARATIVE, "confidence": "High"},
                {"question": SUAREZ_PIPELINE_STATE, "confidence": "Medium"},
                {"question": BEZEMER_Q, "confidence": "High"},
            ],
            "linkage_notes": BEZEMER_NOTES,
        }

    def test_genuine_question_is_not_flagged(self):
        from harness.pipeline.question_quality import annotate_question_quality
        out = annotate_question_quality(self._skeleton())
        assert out["unresolved_questions"][0]["quality"] is None

    def test_declarative_is_flagged(self):
        from harness.pipeline.question_quality import annotate_question_quality
        out = annotate_question_quality(self._skeleton())
        assert out["unresolved_questions"][1]["quality"] == "not_interrogative"

    def test_pipeline_state_takes_precedence_over_other_checks(self):
        from harness.pipeline.question_quality import annotate_question_quality
        out = annotate_question_quality(self._skeleton())
        assert out["unresolved_questions"][2]["quality"] == "pipeline_state"

    def test_answered_elsewhere_is_flagged_and_quotes_the_note(self):
        from harness.pipeline.question_quality import annotate_question_quality
        out = annotate_question_quality(self._skeleton())
        row = out["unresolved_questions"][3]
        assert row["quality"] == "possibly_answered_elsewhere"
        assert "GDA 94" in row["quality_reason"]

    def test_nothing_is_dropped(self):
        from harness.pipeline.question_quality import annotate_question_quality
        out = annotate_question_quality(self._skeleton())
        assert len(out["unresolved_questions"]) == 4

    def test_every_row_carries_the_check_version(self):
        from harness.pipeline.question_quality import (
            QUALITY_CHECK_VERSION, annotate_question_quality,
        )
        out = annotate_question_quality(self._skeleton())
        assert all(r["quality_check_version"] == QUALITY_CHECK_VERSION
                   for r in out["unresolved_questions"])

    def test_is_idempotent(self):
        from harness.pipeline.question_quality import annotate_question_quality
        once = annotate_question_quality(self._skeleton())
        twice = annotate_question_quality(once)
        assert once == twice

    def test_handles_a_skeleton_with_no_questions(self):
        from harness.pipeline.question_quality import annotate_question_quality
        assert annotate_question_quality({})["unresolved_questions"] == []


class TestSkeletonWiring:
    def test_skeleton_module_calls_the_annotator(self):
        """A unit test of the function cannot catch a call site that never runs.

        This repo has already shipped a taxonomy fix whose tests passed while the
        call site read the wrong key, so the contract is asserted here directly.
        """
        import inspect

        from harness.pipeline import skeleton as sk
        src = inspect.getsource(sk)
        assert "annotate_question_quality(" in src


# --- Round-1 fix regression fixtures -----------------------------------------
#
# A full read of all 25 pipeline_state hits across the 44-study corpus found
# only 1 (the RASPberry.zip row below) matched the design's actual motivating
# scenario ("files already fetched, sitting on disk, just not parsed"). The
# other ~24 were genuinely unfetched EXTERNAL deposits (SRA accessions, Wiley
# Supporting Information, Dryad reviewer links) — real curator-actionable
# gaps that were being told "files already on disk", which was false for
# them. These fixtures are pulled verbatim from that corpus read.

# Verbatim from outputs/flores-renteria-2021_260806/flores-renteria-2021_skeleton.json.
# A Dryad pre-publication "stash/share" reviewer link never fetched by the
# ingest stage — a genuine external gap, not an archive already in hand.
FLORES_UNFETCHED_EXTERNAL = (
    "Data Availability Statement: 'All data used in this article are deposited "
    "in Dryad and are available via the following link "
    "https://datadryad.org/stash/share/C-4HdHrE8KgrGGYXK-NYZEOn2uBPuMq2xIQFF8ek2iQ.' "
    "This is a Dryad pre-publication 'stash/share' reviewer link, not a "
    "resolvable public dataset DOI, and it was not fetched by the ingest stage "
    "(named_data_deposits is empty in file_context.json). This deposit likely "
    "contains the per-individual morphometric measurements (leaf_ratio, "
    "petiole_length, stem_diameter, height for the 253-sample cohort), the raw "
    "microsatellite allele-call matrix, and/or the chloroplast psbA-trnH "
    "sequence/haplotype data referenced but not enumerable from the retrieved "
    "files."
)

# Verbatim from outputs/zhang-2019_260806/zhang-2019_skeleton.json. Raw
# exome-capture reads deposited at NCBI SRA accession SRP055524, never
# fetched by the ingest stage — a genuine external gap, not an archive
# already in hand.
ZHANG2019_UNFETCHED_EXTERNAL = (
    "The narrative reports 451 phenotyped/genotyped P. trichocarpa clones (285 "
    "latitudinal + 166 altitudinal genotypes) and 1804 planted ramets (451 "
    "genotypes x 4 clonal replicates), quoting \"We used exome capture to "
    "genotype 451 Populus trichocarpa genotypes ... and four replicates of "
    "each genotype were subsequently randomized to one of four blocks and "
    "planted in 2012 at two common gardens located at Critz, VA (36.63 N, "
    "80.15 W) and Campbell River, British Columbia, Canada (50.06 N, 125.32 "
    "W).\" No per-genotype accession/provenance roster or per-ramet phenotype "
    "matrix was present in the retrieved supplemental files (only the 12 "
    "gene/GO-term/climate-level analytical summary tables in "
    "supplemental_tables_R1.docx and the figure-only "
    "supplemental_figures_R1.pdf were downloaded). Raw exome-capture "
    "sequencing reads are deposited at NCBI SRA accession SRP055524, but this "
    "deposit was not fetched by the ingest stage (fetched=false) and, even if "
    "fetched, would not itself contain a per-individual phenotype/provenance "
    "table. Per the no-fabrication rule, 0 biological_materials / "
    "observation_units / samples rows are emitted at the supplemental layer."
)

# Verbatim from outputs/suarez-gonzalez-2016_260806_o5/suarez-gonzalez-2016_skeleton.json.
# The real corpus row behind the SUAREZ_PIPELINE_STATE fixture above (that one
# is a paraphrase used in Tasks 7-8) — an archive (RASPberry.zip) already
# fetched and expanded, only partially. This IS the design's motivating
# scenario and must still be flagged after the round-1 narrowing.
RASPBERRY_ARCHIVE_IN_HAND = (
    "Only the 21 chromosome-6 RASPberry output files under 'balsa ind' were "
    "expanded from RASPberry.zip. The workbook references three output files "
    "per accession (chr6, chr12, chr15) for all 68 admixed accessions, i.e. "
    "204 files. The remaining 183 were not retrieved, so local-ancestry "
    "observations cover 21 of 68 individuals and chromosome 6 only."
)


class TestPipelineStateCorpusRegression:
    """Round-1 fix: pipeline_state_match alone over-flagged the corpus.

    24 of 25 real pipeline_state hits were genuinely unfetched external
    deposits, not archives already on disk. annotate_question_quality now
    additionally requires _archive_in_hand_signal before it will emit the
    pipeline_state verdict; these tests pin that behavior against real,
    previously-mis-flagged corpus rows.
    """

    def _skeleton(self, question):
        return {"unresolved_questions": [{"question": question}], "linkage_notes": []}

    def test_flores_renteria_unfetched_dryad_link_is_not_pipeline_state(self):
        from harness.pipeline.question_quality import annotate_question_quality
        out = annotate_question_quality(self._skeleton(FLORES_UNFETCHED_EXTERNAL))
        assert out["unresolved_questions"][0]["quality"] != "pipeline_state"

    def test_zhang2019_unfetched_sra_accession_is_not_pipeline_state(self):
        from harness.pipeline.question_quality import annotate_question_quality
        out = annotate_question_quality(self._skeleton(ZHANG2019_UNFETCHED_EXTERNAL))
        assert out["unresolved_questions"][0]["quality"] != "pipeline_state"

    def test_raspberry_archive_already_expanded_is_still_pipeline_state(self):
        from harness.pipeline.question_quality import annotate_question_quality
        out = annotate_question_quality(self._skeleton(RASPBERRY_ARCHIVE_IN_HAND))
        assert out["unresolved_questions"][0]["quality"] == "pipeline_state"

    def test_archive_in_hand_signal_helper_matches_only_the_raspberry_row(self):
        from harness.pipeline.question_quality import _archive_in_hand_signal
        assert _archive_in_hand_signal(RASPBERRY_ARCHIVE_IN_HAND) is True
        assert _archive_in_hand_signal(FLORES_UNFETCHED_EXTERNAL) is False
        assert _archive_in_hand_signal(ZHANG2019_UNFETCHED_EXTERNAL) is False


class TestAnnotateQuestionQualityMissingQuestion:
    """Round-1 fix: a row with no question text must not get a false verdict."""

    def _skeleton(self, question):
        return {"unresolved_questions": [{"question": question}], "linkage_notes": []}

    def test_none_question_is_not_flagged_not_interrogative(self):
        from harness.pipeline.question_quality import annotate_question_quality
        out = annotate_question_quality(self._skeleton(None))
        row = out["unresolved_questions"][0]
        assert row["quality"] is None
        assert row["quality_reason"] is None

    def test_missing_question_key_is_not_flagged_not_interrogative(self):
        from harness.pipeline.question_quality import annotate_question_quality
        out = annotate_question_quality(
            {"unresolved_questions": [{"confidence": "Low"}], "linkage_notes": []}
        )
        row = out["unresolved_questions"][0]
        assert row["quality"] is None
        assert row["quality_reason"] is None

    def test_none_question_still_carries_the_check_version(self):
        from harness.pipeline.question_quality import (
            QUALITY_CHECK_VERSION, annotate_question_quality,
        )
        out = annotate_question_quality(self._skeleton(None))
        assert out["unresolved_questions"][0]["quality_check_version"] == QUALITY_CHECK_VERSION
