"""Verify that ensure_file_evidence always emits the compact companion (F1).

Locks in the wiring fix that connects build_file_evidence_compact (in
artifact.py) with the harness path (llm_harness.py). Before F1, the compact
file existed only when the standalone `process_document` step ran — the
harness batch path never invoked it.
"""

import json
from pathlib import Path

import pytest

from harness.pipeline.llm_harness import ensure_file_evidence


def _write_minimal_ingest(p: Path) -> None:
    ingest = {
        "document_id": "test-doc",
        "source_path": str(p),
        "files": {"downloaded_files": []},
    }
    p.write_text(json.dumps(ingest))


def test_ensure_file_evidence_writes_compact(tmp_path):
    """Both files exist after a fresh call; return value is the compact path."""
    ingest = tmp_path / "test-doc_ingest.json"
    _write_minimal_ingest(ingest)
    out = ensure_file_evidence(tmp_path, ingest, "test-doc")
    full = tmp_path / "test-doc_file_evidence.json"
    compact = tmp_path / "test-doc_file_evidence_compact.json"
    assert full.exists(), "full evidence must be written"
    assert compact.exists(), "compact companion must be written"
    assert out == compact, "ensure_file_evidence must return the compact path"


def test_ensure_file_evidence_idempotent(tmp_path):
    """Running twice does not rebuild or duplicate either file."""
    ingest = tmp_path / "test-doc_ingest.json"
    _write_minimal_ingest(ingest)
    out1 = ensure_file_evidence(tmp_path, ingest, "test-doc")
    full = tmp_path / "test-doc_file_evidence.json"
    full_mtime_1 = full.stat().st_mtime_ns
    compact_mtime_1 = out1.stat().st_mtime_ns
    out2 = ensure_file_evidence(tmp_path, ingest, "test-doc")
    full_mtime_2 = full.stat().st_mtime_ns
    compact_mtime_2 = out2.stat().st_mtime_ns
    assert full_mtime_1 == full_mtime_2, "full evidence must not be rebuilt on 2nd call"
    assert compact_mtime_1 == compact_mtime_2, "compact must not be rebuilt on 2nd call"
    assert out1 == out2


def test_ensure_file_evidence_builds_compact_when_only_full_present(tmp_path):
    """If a run dir has the full file but no compact (older runs), build it."""
    from harness.pipeline.artifact import build_file_evidence
    ingest = tmp_path / "test-doc_ingest.json"
    _write_minimal_ingest(ingest)
    parsed = json.loads(ingest.read_text())
    full = tmp_path / "test-doc_file_evidence.json"
    full.write_text(json.dumps(build_file_evidence(parsed)))
    # Pre-condition: compact does not exist.
    assert not (tmp_path / "test-doc_file_evidence_compact.json").exists()
    out = ensure_file_evidence(tmp_path, ingest, "test-doc")
    assert (tmp_path / "test-doc_file_evidence_compact.json").exists()
    assert out == tmp_path / "test-doc_file_evidence_compact.json"
