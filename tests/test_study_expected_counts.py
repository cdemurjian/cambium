"""F12a — the study model captures optional expected panel/sample counts as
enumeration HINTS for the downstream harness (a search target + coverage check,
never a fabrication license). They must be optional (None when the paper is silent).
"""
from harness.pipeline.llm import CombinedStudyLLMOutput


def _base() -> dict:
    return {"document_id": "doc", "study_metadata": {}}


def test_expected_counts_default_to_none_when_unstated():
    m = CombinedStudyLLMOutput.model_validate(_base())
    assert m.expectedBiologicalMaterialCount is None
    assert m.expectedObservationUnitCount is None
    assert m.expectedCountQuote is None


def test_expected_counts_accepted_when_present():
    data = {
        **_base(),
        "expectedBiologicalMaterialCount": 1219,
        "expectedObservationUnitCount": 1219,
        "expectedCountQuote": "a panel of 1,219 clones",
    }
    m = CombinedStudyLLMOutput.model_validate(data)
    assert m.expectedBiologicalMaterialCount == 1219
    assert m.expectedObservationUnitCount == 1219
    assert m.expectedCountQuote == "a panel of 1,219 clones"


def test_expected_counts_round_trip_in_model_dump():
    data = {**_base(), "expectedBiologicalMaterialCount": 544}
    dumped = CombinedStudyLLMOutput.model_validate(data).model_dump(mode="json")
    assert dumped["expectedBiologicalMaterialCount"] == 544
    assert dumped["expectedObservationUnitCount"] is None
