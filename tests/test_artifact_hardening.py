"""Unit tests for artifact.py Phase-2-hardening helpers (P12, P13 Change A)."""

import pytest

from harness.pipeline.artifact import (
    _looks_like_data_row,
    _strip_footer_rows,
    build_file_evidence_compact,
)


class TestLooksLikeDataRow:
    @pytest.mark.parametrize("cell", [
        "BESC-100",
        "GW-12",
        "YALE-1-2",
        "Potri.001G003400",
        "chr7_1234567",
        "42",
        "3.14",
        "",
        None,
        "AB123",
        "ABCD1_DNA2",
    ])
    def test_accepts_likely_id_rows(self, cell):
        assert _looks_like_data_row(cell) is True

    @pytest.mark.parametrize("cell", [
        "These data were collected at the field site and represent biological replicates only.",
        "Note: missing values indicate genotype could not be amplified for this individual marker.",
        "Source location climate covariates are summarized in Suppl. Table 2 of the main manuscript.",
    ])
    def test_rejects_long_prose(self, cell):
        assert _looks_like_data_row(cell) is False

    def test_short_word_kept(self):
        # Short alphanumeric like "MAT" must NOT be flagged as a footnote.
        assert _looks_like_data_row("MAT") is True


class TestStripFooterRows:
    def test_strips_trailing_prose_only(self):
        rows = [
            ["BESC-1", "1.2"],
            ["BESC-2", "1.4"],
            ["Note: data were generated under controlled glasshouse conditions"],
        ]
        out = _strip_footer_rows(rows)
        assert out == [["BESC-1", "1.2"], ["BESC-2", "1.4"]]

    def test_no_footer_returns_input_unchanged(self):
        rows = [["BESC-1", "1.2"], ["BESC-2", "1.4"]]
        out = _strip_footer_rows(rows)
        assert out == rows

    def test_handles_empty_input(self):
        assert _strip_footer_rows([]) == []

    def test_handles_empty_first_cell(self):
        rows = [["BESC-1", "1.2"], ["", "footnote spillover into col B that is quite long here"]]
        out = _strip_footer_rows(rows)
        # Empty first cell => kept (full-row data is valid)
        assert len(out) == 2


class TestBuildFileEvidenceCompact:
    def test_truncates_preview_rows_per_sheet(self):
        full = {
            "supplemental_tables": [
                {
                    "file_name": "wb.xlsx",
                    "sheet_summaries": [
                        {
                            "sheet_name": "S1",
                            "headers": ["id", "val"],
                            "preview_rows": [
                                {"id": f"x{i}", "val": str(i)} for i in range(8)
                            ],
                        }
                    ],
                }
            ],
            "supplemental_documents": [],
            "skipped_files": [],
            "summary": {"table_file_count": 1, "document_file_count": 0, "skipped_file_count": 0},
        }
        out = build_file_evidence_compact(full, max_preview_rows=3)
        sheet = out["supplemental_tables"][0]["sheet_summaries"][0]
        assert len(sheet["preview_rows"]) == 3
        # Original must be unchanged.
        assert len(full["supplemental_tables"][0]["sheet_summaries"][0]["preview_rows"]) == 8

    def test_preserves_top_level_summary_and_inventory(self):
        full = {
            "supplemental_tables": [],
            "supplemental_documents": [],
            "skipped_files": [{"local_path": "x", "reason": "y"}],
            "summary": {"table_file_count": 0, "document_file_count": 0, "skipped_file_count": 1},
        }
        out = build_file_evidence_compact(full)
        assert out["summary"]["skipped_file_count"] == 1
        assert out["skipped_files"][0]["local_path"] == "x"

    def test_handles_missing_keys_gracefully(self):
        out = build_file_evidence_compact({})
        assert isinstance(out, dict)
