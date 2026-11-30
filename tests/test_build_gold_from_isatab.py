import json
from pathlib import Path
from unittest.mock import patch

import pytest

from harness.analysis.build_gold_from_isatab import build_gold_for_study, main


FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "isa_minimal"


def _setup_variant_a(tmp_path: Path) -> Path:
    study = tmp_path / "test_2026"
    isa = study / "isa_tab"
    isa.mkdir(parents=True)
    for f in ("i_investigation.txt", "s_test_study.txt", "a_test_phenotyping.txt"):
        (isa / f).write_bytes((FIXTURE_ROOT / f).read_bytes())
    return study


class _Result:
    def __init__(self, stdout: str, returncode: int = 0):
        self.stdout = stdout
        self.stderr = ""
        self.returncode = returncode


def test_build_gold_for_study_produces_skeleton_shaped_json(tmp_path):
    study = _setup_variant_a(tmp_path)
    out = study / "test_2026_gold.json"

    gold = build_gold_for_study(study, out, review=False)

    assert out.exists()
    data = json.loads(out.read_text())
    assert data["document_id"] == "test_2026"
    assert data["annotator"] == "isa_tab_derived"
    # Skeleton-shaped field names
    assert data["investigation"]["investigationTitle"] == "Test investigation title"
    assert data["persons"][0]["personName"] == "Jane Doe"
    assert data["observation_units"][0]["observationUnitId"] == "S1"
    assert data["study_metadata"]["ncbiTaxonomyId"] == "3702"


def test_main_returns_zero_with_no_review(tmp_path):
    root = tmp_path / "gold"
    study = _setup_variant_a(root)

    rc = main(["--gold-root", str(root), "--studies", "test_2026", "--no-review"])

    assert rc == 0
    assert (study / "test_2026_gold.json").exists()


def test_main_skips_existing_unless_force(tmp_path):
    root = tmp_path / "gold"
    study = _setup_variant_a(root)
    main(["--gold-root", str(root), "--studies", "test_2026", "--no-review"])
    out = study / "test_2026_gold.json"
    mtime1 = out.stat().st_mtime
    main(["--gold-root", str(root), "--studies", "test_2026", "--no-review"])
    assert out.stat().st_mtime == mtime1


def test_build_gold_calls_review_when_enabled(tmp_path):
    study = _setup_variant_a(tmp_path)
    out = study / "test_2026_gold.json"

    mock_output = json.dumps({"status": "approved", "notes": "ok"})
    with patch("subprocess.run", return_value=_Result(mock_output)):
        gold = build_gold_for_study(study, out, review=True)

    assert out.exists()
    assert "investigation" in gold


def test_build_gold_uses_corrected_when_review_returns_correction(tmp_path):
    study = _setup_variant_a(tmp_path)
    out = study / "test_2026_gold.json"

    corrected = {"document_id": "test_2026", "investigation": {"investigationTitle": "Corrected by LLM"}}
    mock_output = json.dumps({"status": "corrected", "notes": "fixed", "gold": corrected})
    with patch("subprocess.run", return_value=_Result(mock_output)):
        gold = build_gold_for_study(study, out, review=True)

    assert gold["investigation"]["investigationTitle"] == "Corrected by LLM"
    on_disk = json.loads(out.read_text())
    assert on_disk["investigation"]["investigationTitle"] == "Corrected by LLM"
