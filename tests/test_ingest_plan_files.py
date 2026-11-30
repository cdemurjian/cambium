import json
from pathlib import Path

import pytest

from harness.pipeline.ingest import _load_staged_files_flat


def test_load_staged_files_flat_detects_flat_layout(tmp_path):
    root = tmp_path / "files"
    (root / "data").mkdir(parents=True)
    (root / "supplemental").mkdir()
    (root / "publisher").mkdir()
    f = root / "supplemental" / "table_s1.xlsx"
    f.write_bytes(b"binary xlsx content")

    recs = _load_staged_files_flat("any_slug", tmp_path / "_doc_out", root)

    assert any(r["local_path"].endswith("table_s1.xlsx") for r in recs)
    cats = [r["category"] for r in recs]
    assert "supplemental" in cats


def test_load_staged_files_flat_returns_empty_when_no_category_dirs(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    (root / "some_random.txt").write_text("hi")

    recs = _load_staged_files_flat("slug", tmp_path / "_doc_out", root)

    assert recs == []


def test_load_staged_files_flat_handles_missing_root(tmp_path):
    recs = _load_staged_files_flat("slug", tmp_path / "_doc_out", tmp_path / "nope")
    assert recs == []


import subprocess
import sys


def test_plan_files_and_use_staged_files_are_mutually_exclusive():
    proc = subprocess.run(
        [sys.executable, "harness/pipeline/ingest.py", "--plan-files", "--use-staged-files", "-i", "/tmp/dummy.pdf"],
        capture_output=True, text=True,
    )
    assert proc.returncode != 0
    assert "mutually exclusive" in proc.stderr


from harness.pipeline.ingest import _build_files_manifest, _write_files_manifest


def test_build_files_manifest_categorizes_into_three_buckets():
    discovered = [
        {"url": "https://a/1", "kind": "supplemental_candidate", "category": "supplemental", "source": "crossref"},
        {"url": "https://b/2", "kind": "data", "category": "data", "source": "data_availability"},
        {"url": "https://c/3", "kind": "publisher", "category": "publisher", "source": "unpaywall"},
    ]
    downloaded = [
        {"source_url": "https://a/1", "local_path": "/tmp/files/supplemental/a1.pdf",
         "category": "supplemental", "sha256": "deadbeef", "size_bytes": 100,
         "content_type": "application/pdf", "artifact_type": "supplemental_file"},
    ]
    failed = [
        {"source_url": "https://b/2", "category": "data", "status_code": 403,
         "manual_pull_required": True, "manual_pull_reason": "login wall",
         "suggested_filename": "b2.zip", "target_subdir": "data",
         "display_label": "B2 dataset", "manual_pull_priority": "high"},
        {"source_url": "https://c/3", "category": "publisher", "status_code": 404,
         "manual_pull_required": False, "error": "404 Not Found"},
    ]

    manifest = _build_files_manifest(
        doc_slug="testdoc",
        discovered_links=discovered,
        downloaded_files=downloaded,
        download_attempts=failed,
    )

    assert manifest["doc_slug"] == "testdoc"
    assert len(manifest["auto_fetched"]) == 1
    assert manifest["auto_fetched"][0]["url"] == "https://a/1"
    assert manifest["auto_fetched"][0]["local_path"].endswith("a1.pdf")
    assert len(manifest["needs_manual_pull"]) == 1
    assert manifest["needs_manual_pull"][0]["reason"] == "login wall"
    assert len(manifest["unfetchable"]) == 1
    assert manifest["unfetchable"][0]["error"] == "404 Not Found"
    assert manifest["summary"]["total_discovered"] == 3


def test_write_files_manifest_creates_json_and_markdown(tmp_path):
    manifest = {
        "doc_slug": "demo",
        "auto_fetched": [
            {"url": "https://a/1", "local_path": "/path/to/file.pdf",
             "category": "supplemental", "sha256": "abc", "size_bytes": 12},
        ],
        "needs_manual_pull": [
            {"url": "https://b/2", "suggested_filename": "table.xlsx",
             "target_subdir": "supplemental", "reason": "captcha",
             "display_label": "Table S1", "priority": "high"},
        ],
        "unfetchable": [{"url": "https://c/3", "error": "DNS failure"}],
        "summary": {"total_discovered": 3, "auto_fetched": 1, "needs_manual_pull": 1, "unfetchable": 1},
    }

    json_path, md_path = _write_files_manifest(manifest, tmp_path, "demo")

    assert json_path.exists()
    assert md_path.exists()
    data = json.loads(json_path.read_text())
    assert data["doc_slug"] == "demo"

    md = md_path.read_text()
    assert "# Files manifest — demo" in md
    assert "## Auto-fetched" in md
    assert "## Needs manual pull" in md
    assert "https://b/2" in md
    assert "supplemental/" in md
