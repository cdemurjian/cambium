"""M20 — verify build_file_evidence_compact dynamically targets <200 KB."""
import json
from pathlib import Path

import pytest

from harness.pipeline.artifact import build_file_evidence_compact


def _make_fat_evidence(num_sheets: int, rows_per_sheet: int, cells_per_row: int) -> dict:
    """Synthetic file_evidence dict big enough to exceed 200 KB."""
    return {
        "document_id": "test-doc",
        "supplemental_tables": [
            {
                "file_name": f"sheet_{i}.xlsx",
                "sheets": [
                    {
                        "sheet_name": f"Sheet{i}",
                        "headers_full": [f"col_{c}" for c in range(cells_per_row)],
                        "sample_rows": [
                            [f"val_{i}_{r}_{c}" for c in range(cells_per_row)]
                            for r in range(rows_per_sheet)
                        ],
                        "data_dictionary_lines": [f"long verbose dictionary line {n}" * 5 for n in range(20)],
                    }
                ],
            }
            for i in range(num_sheets)
        ],
        "supplemental_documents": [],
        "skipped_files": [],
    }


def test_compact_under_200kb_target():
    """For a synthetic evans-shaped evidence, compact must stay under 200 KB."""
    fat = _make_fat_evidence(num_sheets=15, rows_per_sheet=10, cells_per_row=50)
    compact = build_file_evidence_compact(fat, target_bytes=200_000)
    size = len(json.dumps(compact, ensure_ascii=False).encode("utf-8"))
    assert size <= 200_000, f"compact is {size} bytes, exceeds 200 KB target"


def test_compact_preserves_at_least_one_preview_row_if_possible():
    """At most-aggressive truncation, preserve at least 1 preview row per sheet
    when that fits under the target."""
    moderate = _make_fat_evidence(num_sheets=5, rows_per_sheet=3, cells_per_row=10)
    compact = build_file_evidence_compact(moderate, target_bytes=200_000)
    for table in compact["supplemental_tables"]:
        for sheet in table["sheets"]:
            assert len(sheet["sample_rows"]) >= 1, "should preserve at least 1 preview row"


def test_compact_drops_data_dictionary_lines():
    """data_dictionary_lines should be dropped at all density levels."""
    fat = _make_fat_evidence(num_sheets=15, rows_per_sheet=10, cells_per_row=50)
    compact = build_file_evidence_compact(fat, target_bytes=200_000)
    for table in compact["supplemental_tables"]:
        for sheet in table["sheets"]:
            assert "data_dictionary_lines" not in sheet, "data_dictionary_lines must be dropped"


def test_compact_under_default_threshold_for_small_evidence():
    """Small evidence should still get processed (no crash) and stay tiny."""
    small = _make_fat_evidence(num_sheets=2, rows_per_sheet=3, cells_per_row=5)
    compact = build_file_evidence_compact(small)
    size = len(json.dumps(compact, ensure_ascii=False).encode("utf-8"))
    assert size < 50_000


@pytest.mark.parametrize("writer_module", [
    "harness.pipeline.helpers",        # artifact.process_document path
    "harness.pipeline.llm_harness",    # ensure_file_evidence (harness) path
])
def test_compact_write_unindented_honors_256kb_cap(tmp_path, writer_module):
    """F-art: BOTH compact write paths must emit the file UNINDENTED so on-disk size
    matches the unindented budget — indent=2 ~doubles it past the 256 KB Read cap that
    truncates the harness subagent's Read (evans landed at 276 KB). Indent-heavy shape
    (lists-of-lists of short scalars) makes indent=2 cross 256 KB while unindented stays
    well under it."""
    import importlib

    write_json = importlib.import_module(writer_module).write_json
    data = {
        "document_id": "d",
        "supplemental_tables": [
            {
                "file_name": f"s{i}.xlsx",
                "sheets": [{
                    "sheet_name": f"S{i}",
                    "sample_rows": [[f"v{r}c{c}" for c in range(40)] for r in range(32)],
                }],
            }
            for i in range(18)
        ],
    }
    unindented = len(json.dumps(data, ensure_ascii=False).encode("utf-8"))
    indented = len(json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"))
    assert unindented <= 256 * 1024 < indented, (
        f"fixture not in the demonstrative regime: unindented={unindented}, indented={indented}"
    )

    path = tmp_path / "doc_file_evidence_compact.json"
    write_json(path, data, indent=None)  # the production compact-write call (F-art)
    on_disk = path.stat().st_size
    assert on_disk <= 256 * 1024, f"compact file is {on_disk} bytes on disk, over the 256 KB cap"
    assert on_disk == unindented, "on-disk size must equal the unindented budget measurement"
    # CONTENT-INSPECTION: only whitespace changed — every value preserved.
    assert json.loads(path.read_text(encoding="utf-8")) == data


def test_write_json_default_stays_pretty_printed(tmp_path):
    """F-art must NOT change the default: non-compact pipeline files stay indent=2."""
    from harness.pipeline.helpers import write_json
    path = tmp_path / "x.json"
    write_json(path, {"a": 1, "b": [1, 2]})
    assert "\n  " in path.read_text(encoding="utf-8"), "default write must remain pretty-printed"
