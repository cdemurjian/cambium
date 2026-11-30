"""The NER term harvest must be deduped and bounded — and must say when it truncates.

run_vector_similarity is O(sentences x candidate_spans x terms) with no result cap,
and it rebuilds every term vector on every chunk. The term count is the driver:

  knoch_2024          51,272 terms  -> NER has never completed (rc=1 both runs)
  le_floch_2026       10,221 terms  -> vector stage killed, ~10.5 GB RSS
  guerra-2019 260603     447 terms  -> 117,090 candidates / 46 MB ner_vectors.json
  guerra-2019 FINAL       70 terms  ->     376 candidates / 151 KB
  mckown-2013            368 terms  -> healthy

Two defects, fixed here:

1. load_file_enrichment_terms appends four TRAIT sources (variableName, traitName,
   traitCharacteristic, methodName) plus analytical_summaries with .extend() and
   never dedupes, so overlapping sources multiply the cross-product for free.
   Deduping is lossless — do it before considering any cap.

2. There is no upper bound at all. A cap is lossy, so it must be REPORTED rather
   than applied silently: this pipeline's whole discipline is that a truncated
   result must never be presentable as a complete one.
"""

import json

import pytest

from harness.pipeline.ner import (
    NER_MAX_TERMS_PER_LABEL,
    load_file_enrichment_terms,
)


def _write(tmp_path, payload):
    p = tmp_path / "fe.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


class TestDedupe:
    def test_duplicate_terms_across_sources_are_collapsed(self, tmp_path):
        # variableName and traitName carry the same trait — one term, not two.
        payload = {
            "observed_variables": [
                {"variableName": "plant height", "traitName": "plant height"},
                {"variableName": "plant height", "traitName": "PLANT HEIGHT"},
            ]
        }
        terms = load_file_enrichment_terms(_write(tmp_path, payload))
        assert terms["TRAIT"].count("plant height") == 1

    def test_dedupe_is_case_insensitive_but_keeps_first_spelling(self, tmp_path):
        payload = {
            "observed_variables": [
                {"variableName": "Plant Height"},
                {"variableName": "plant height"},
            ]
        }
        terms = load_file_enrichment_terms(_write(tmp_path, payload))
        assert terms["TRAIT"] == ["Plant Height"]

    def test_distinct_terms_all_survive(self, tmp_path):
        payload = {
            "observed_variables": [
                {"variableName": "plant height"},
                {"variableName": "leaf area"},
                {"variableName": "stem diameter"},
            ]
        }
        terms = load_file_enrichment_terms(_write(tmp_path, payload))
        assert set(terms["TRAIT"]) == {"plant height", "leaf area", "stem diameter"}


class TestCap:
    def test_normal_study_is_not_capped(self, tmp_path):
        """A few hundred terms is healthy — the cap must not touch real studies."""
        payload = {
            "analytical_summaries": [
                {"variableName": f"trait_{i}"} for i in range(400)
            ]
        }
        terms = load_file_enrichment_terms(_write(tmp_path, payload))
        assert len(terms["TRAIT"]) == 400

    def test_pathological_study_is_capped_per_label(self, tmp_path):
        """knoch-class input: 51k distinct variableNames from analytical_summaries."""
        payload = {
            "analytical_summaries": [
                {"variableName": f"trait_{i}"} for i in range(NER_MAX_TERMS_PER_LABEL + 5000)
            ]
        }
        terms = load_file_enrichment_terms(_write(tmp_path, payload))
        assert len(terms["TRAIT"]) == NER_MAX_TERMS_PER_LABEL

    def test_cap_is_reported_not_silent(self, tmp_path, capsys):
        payload = {
            "analytical_summaries": [
                {"variableName": f"trait_{i}"} for i in range(NER_MAX_TERMS_PER_LABEL + 5000)
            ]
        }
        load_file_enrichment_terms(_write(tmp_path, payload))
        out = capsys.readouterr().out
        assert "CAPPED" in out.upper(), "a lossy truncation must be announced"
        assert str(NER_MAX_TERMS_PER_LABEL) in out
        assert str(NER_MAX_TERMS_PER_LABEL + 5000) in out, "must report the pre-cap total"

    def test_cap_is_per_label_not_global(self, tmp_path):
        payload = {
            "analytical_summaries": [
                {"variableName": f"trait_{i}"} for i in range(NER_MAX_TERMS_PER_LABEL + 100)
            ],
            "biological_materials": [
                {"materialSourceInstName": f"site_{i}"} for i in range(50)
            ],
        }
        terms = load_file_enrichment_terms(_write(tmp_path, payload))
        assert len(terms["TRAIT"]) == NER_MAX_TERMS_PER_LABEL
        assert len(terms["GEO"]) == 50, "a small label must not be penalised by a big one"

    def test_cap_constant_is_bounded_and_above_real_studies(self):
        # Must sit above the largest healthy study observed (guerra-260603 = 447)
        # and well below the pathological ones (le_floch 10,221; knoch 51,272).
        assert 1000 <= NER_MAX_TERMS_PER_LABEL <= 10000


class TestEmptyAndMissing:
    def test_missing_file_returns_empty(self, tmp_path):
        assert load_file_enrichment_terms(tmp_path / "nope.json") == {}

    def test_empty_payload_returns_empty(self, tmp_path):
        assert load_file_enrichment_terms(_write(tmp_path, {})) == {}


class TestNoneIsNotATerm:
    """Regression: str(None) == "None" is truthy, so a missing field was harvested
    as the literal term "None" — one per row, before dedupe existed."""

    def test_missing_optional_fields_do_not_become_a_none_term(self, tmp_path):
        payload = {
            "observed_variables": [
                # traitName / traitCharacteristic / methodName all absent
                {"variableName": "plant height"},
                {"variableName": "leaf area"},
            ]
        }
        terms = load_file_enrichment_terms(_write(tmp_path, payload))
        assert "None" not in terms["TRAIT"]
        assert set(terms["TRAIT"]) == {"plant height", "leaf area"}

    def test_explicit_null_in_json_does_not_become_a_term(self, tmp_path):
        payload = {"observed_variables": [{"variableName": "plant height", "traitName": None}]}
        terms = load_file_enrichment_terms(_write(tmp_path, payload))
        assert terms["TRAIT"] == ["plant height"]

    def test_none_rows_do_not_inflate_the_count_before_the_cap(self, tmp_path):
        """1000 rows with only variableName must yield 1000 terms, not 4000."""
        payload = {
            "observed_variables": [{"variableName": f"trait_{i}"} for i in range(1000)]
        }
        terms = load_file_enrichment_terms(_write(tmp_path, payload))
        assert len(terms["TRAIT"]) == 1000
