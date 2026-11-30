import json
from pathlib import Path
from unittest.mock import patch

import pytest

from harness.analysis.isatab_gold_review import run_review_task


class _Result:
    def __init__(self, stdout: str = "", returncode: int = 0):
        self.stdout = stdout
        self.stderr = ""
        self.returncode = returncode


def _setup_study(tmp_path):
    study_dir = tmp_path / "study"
    (study_dir / "isa_tab").mkdir(parents=True)
    gold_path = tmp_path / "gold.json"
    gold_path.write_text(json.dumps({"document_id": "x"}))
    return study_dir, gold_path


def test_run_review_task_approved_reads_result_file(tmp_path):
    study_dir, gold_path = _setup_study(tmp_path)

    # Simulate the LLM writing the result file during the subprocess call
    def fake_subprocess(*args, **kwargs):
        (study_dir / "_gold_review_result.json").write_text(
            json.dumps({"status": "approved", "notes": "looks fine"})
        )
        return _Result(stdout='{"type":"system","subtype":"init"}\n', returncode=0)

    with patch("subprocess.run", side_effect=fake_subprocess):
        status, payload = run_review_task(study_dir, gold_path)

    assert status == "approved"
    assert payload is None


def test_run_review_task_corrected_returns_new_gold(tmp_path):
    study_dir, gold_path = _setup_study(tmp_path)
    corrected = {"document_id": "x", "investigation": {"investigationTitle": "Corrected"}}

    def fake_subprocess(*args, **kwargs):
        (study_dir / "_gold_review_result.json").write_text(
            json.dumps({"status": "corrected", "notes": "fixed", "gold": corrected})
        )
        return _Result(stdout="", returncode=0)

    with patch("subprocess.run", side_effect=fake_subprocess):
        status, payload = run_review_task(study_dir, gold_path)

    assert status == "corrected"
    assert payload == corrected


def test_run_review_task_no_result_file_returns_error(tmp_path):
    study_dir, gold_path = _setup_study(tmp_path)

    with patch("subprocess.run", return_value=_Result(stdout="", returncode=0)):
        status, payload = run_review_task(study_dir, gold_path)

    assert status == "error"
    assert payload is None


def test_run_review_task_subprocess_failure_returns_error(tmp_path):
    study_dir, gold_path = _setup_study(tmp_path)

    with patch("subprocess.run", return_value=_Result(stdout="", returncode=1)):
        status, payload = run_review_task(study_dir, gold_path)

    assert status == "error"
    assert payload is None
