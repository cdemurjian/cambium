"""F12b: ensure_file_context threads expected counts from *_llm_study.json into
file_context. Tier-0 — no API/LLM calls."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Minimal fixtures
# ---------------------------------------------------------------------------

_MINIMAL_FILE_EVIDENCE = {
    "document_id": "test_doc",
    "supplemental_tables": [],
    "supplemental_documents": [],
    "named_data_deposits": [],
}

_STUDY_WITH_COUNTS = {
    "expectedBiologicalMaterialCount": 1219,
    "expectedObservationUnitCount": 1219,
    "expectedCountQuote": "1,219 phenotyped genotypes were included in the study",
}

_STUDY_WITHOUT_COUNTS: dict = {}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_minimal_doc_dir(tmp_path: Path, study_data: dict) -> tuple[Path, str]:
    """Create a run dir with *_file_evidence.json and *_llm_study.json."""
    doc_id = "test_doc"
    (tmp_path / f"{doc_id}_file_evidence.json").write_text(
        json.dumps({**_MINIMAL_FILE_EVIDENCE, "document_id": doc_id}),
        encoding="utf-8",
    )
    (tmp_path / f"{doc_id}_llm_study.json").write_text(
        json.dumps(study_data),
        encoding="utf-8",
    )
    return tmp_path, doc_id


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_ensure_file_context_includes_expected_counts(tmp_path):
    """When llm_study carries expected counts, they appear in file_context."""
    from harness.pipeline.file_context import ensure_file_context

    doc_dir, doc_id = _write_minimal_doc_dir(tmp_path, _STUDY_WITH_COUNTS)
    ctx_path = ensure_file_context(doc_dir, doc_id)

    ctx = json.loads(ctx_path.read_text(encoding="utf-8"))
    ec = ctx.get("expected_counts")
    assert ec is not None, "expected_counts block missing from file_context"
    assert ec["expectedBiologicalMaterialCount"] == 1219
    assert ec["expectedObservationUnitCount"] == 1219
    assert "1,219" in ec["expectedCountQuote"]


def test_ensure_file_context_no_counts_when_study_missing(tmp_path):
    """When llm_study has no expected-count fields, expected_counts is absent/None — no crash."""
    from harness.pipeline.file_context import ensure_file_context

    doc_dir, doc_id = _write_minimal_doc_dir(tmp_path, _STUDY_WITHOUT_COUNTS)
    ctx_path = ensure_file_context(doc_dir, doc_id)

    ctx = json.loads(ctx_path.read_text(encoding="utf-8"))
    # Acceptable: key absent OR key present with None/null value
    ec = ctx.get("expected_counts")
    assert ec is None or ec == {}, (
        f"expected_counts should be absent or None when study has no counts; got {ec!r}"
    )


def test_ensure_file_context_no_counts_when_study_file_absent(tmp_path):
    """When no *_llm_study.json exists, ensure_file_context still succeeds — no crash."""
    from harness.pipeline.file_context import ensure_file_context

    doc_id = "test_doc"
    (tmp_path / f"{doc_id}_file_evidence.json").write_text(
        json.dumps({**_MINIMAL_FILE_EVIDENCE, "document_id": doc_id}),
        encoding="utf-8",
    )
    # Intentionally do NOT create _llm_study.json

    ctx_path = ensure_file_context(tmp_path, doc_id)
    ctx = json.loads(ctx_path.read_text(encoding="utf-8"))
    ec = ctx.get("expected_counts")
    assert ec is None or ec == {}, (
        f"expected_counts should be absent or None when study file is missing; got {ec!r}"
    )


def test_build_file_context_optional_study_counts():
    """build_file_context with study_expected_counts kwarg includes the counts block."""
    from harness.pipeline.file_context import build_file_context

    counts = {
        "expectedBiologicalMaterialCount": 42,
        "expectedObservationUnitCount": 42,
        "expectedCountQuote": "42 trees",
    }
    ctx = build_file_context(_MINIMAL_FILE_EVIDENCE, study_expected_counts=counts)
    ec = ctx.get("expected_counts")
    assert ec is not None
    assert ec["expectedBiologicalMaterialCount"] == 42


def test_build_file_context_no_kwarg_backward_compat():
    """build_file_context called without the new kwarg is unchanged — backward compat."""
    from harness.pipeline.file_context import build_file_context

    ctx = build_file_context(_MINIMAL_FILE_EVIDENCE)
    # Should not raise; expected_counts absent or None
    ec = ctx.get("expected_counts")
    assert ec is None or ec == {}
