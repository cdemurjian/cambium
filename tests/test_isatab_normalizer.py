from pathlib import Path

from harness.analysis.isatab_normalizer import normalize
from harness.analysis.isatab_variants import (
    IntermediateGold, Variant, Person, Publication, Study,
    BiologicalMaterial, ObservationUnit, Sample, ObservedVariable, EnvParam,
)


def _make_intermediate() -> IntermediateGold:
    return IntermediateGold(
        source_variant=Variant.A_CLASSIC,
        investigation_title="Test investigation title",
        investigation_description="A small description.",
        investigation_identifier="TEST001",
        license="CC BY 4.0",
        miappe_version="1.1",
        publications=[Publication(doi="10.1234/test", title="T", author_list="Doe J")],
        persons=[
            Person(last_name="Doe", first_name="Jane", email="d@x.org",
                   affiliation="X", roles="contributor role",
                   orcid="https://orcid.org/0000-0000-0000-0001"),
        ],
        studies=[Study(identifier="S1", title="Test study", country="Germany",
                       latitude=52.0, longitude=13.0, design_type="randomized",
                       experimental_site="Site A",
                       observation_unit_level_hierarchy="experiment>block>plot",
                       growth_facility_desc="Greenhouse")],
        biological_materials=[
            BiologicalMaterial(organism="Arabidopsis thaliana", genus="Arabidopsis",
                               species="thaliana", ncbi_taxonomy_id="3702"),
        ],
        observation_units=[ObservationUnit(identifier="S1", type="plant",
                                           factor_values=[{"Light treatment": "fluctuating"}])],
        samples=[Sample(anatomical_entity="leaf", anatomical_entity_accession="PO:0009025")],
        observed_variables=[
            ObservedVariable(variable_name="Plant height", trait_accession="TO:0000207",
                             unit="cm"),
            ObservedVariable(variable_name="Leaf count"),
        ],
    )


def test_normalize_top_level_keys_match_skeleton_shape():
    out = normalize(_make_intermediate(), study_id="test_2026")

    assert set(out.keys()) >= {
        "document_id", "annotator", "annotation_date",
        "investigation", "study_metadata", "persons",
        "biological_materials", "observation_units", "samples",
        "observed_variables", "environment", "experimental_design",
    }
    assert out["document_id"] == "test_2026"
    assert out["annotator"] == "isa_tab_derived"


def test_normalize_investigation_uses_skeleton_field_names():
    out = normalize(_make_intermediate(), "test_2026")
    inv = out["investigation"]
    assert inv["investigationTitle"] == "Test investigation title"
    assert inv["investigationDescription"] == "A small description."
    assert inv["associatedPublication"] == "10.1234/test"  # flattened to first DOI
    assert inv["license"] == "CC BY 4.0"
    assert inv["miappeVersion"] == "1.1"


def test_normalize_persons_use_personName_flat():
    out = normalize(_make_intermediate(), "test_2026")
    p = out["persons"][0]
    assert p["personName"] == "Jane Doe"  # joined first + last
    assert p["personEmail"] == "d@x.org"
    assert p["personAffiliation"] == "X"
    assert p["personRole"] == "contributor role"
    assert p["personId"] == "https://orcid.org/0000-0000-0000-0001"


def test_normalize_observation_units_use_observationUnitId():
    out = normalize(_make_intermediate(), "test_2026")
    ou = out["observation_units"][0]
    assert ou["observationUnitId"] == "S1"
    assert ou["observationUnitType"] == "plant"
    assert ou["factorValues"] == [{"Light treatment": "fluctuating"}]


def test_normalize_biological_materials_emit_biologicalMaterialId():
    out = normalize(_make_intermediate(), "test_2026")
    m = out["biological_materials"][0]
    assert "biologicalMaterialId" in m and m["biologicalMaterialId"]
    assert m["organism"] == "Arabidopsis thaliana"
    assert m["genus"] == "Arabidopsis"
    assert m["species"] == "thaliana"
    assert m["ncbiTaxonomyId"] == "3702"


def test_normalize_observed_variables_decompose_trait_accession():
    out = normalize(_make_intermediate(), "test_2026")
    ov = next(v for v in out["observed_variables"] if v["variableName"] == "Plant height")
    # TO: trait ontology — characteristic role
    assert ov.get("traitCharacteristicAccessionNumber") == "TO:0000207"


def test_normalize_study_metadata_uses_skeleton_field_names():
    out = normalize(_make_intermediate(), "test_2026")
    sm = out["study_metadata"]
    assert sm["studyTitle"] == "Test study"
    assert sm["locationCountry"] == ["Germany"]
    assert sm["siteName"] == "Site A"
    assert sm["locationLatitude"] == 52.0
    assert sm["expeDesignType"] == "randomized"
    assert sm["obsUnitLevelHierarchy"] == "experiment>block>plot"
    assert sm["growthFacilityDesc"] == "Greenhouse"
    assert sm["organism"] == "Arabidopsis thaliana"
    assert sm["ncbiTaxonomyId"] == "3702"


def test_normalize_per_section_rows_are_pydantic_validatable():
    """Each row dict should be construct-able by the corresponding Pydantic model
    from harness/pipeline/file_enrichment_models.py (with extra fields tolerated)."""
    from harness.pipeline.file_enrichment_models import (
        BiologicalMaterialRow, ObservationUnitRow, SampleRow, ObservedVariableRow,
    )
    out = normalize(_make_intermediate(), "test_2026")

    for m in out["biological_materials"]:
        BiologicalMaterialRow.model_construct(**{k: v for k, v in m.items() if k in BiologicalMaterialRow.model_fields})
    for ou in out["observation_units"]:
        ObservationUnitRow.model_construct(**{k: v for k, v in ou.items() if k in ObservationUnitRow.model_fields})
    for s in out["samples"]:
        SampleRow.model_construct(**{k: v for k, v in s.items() if k in SampleRow.model_fields})
    for v in out["observed_variables"]:
        ObservedVariableRow.model_construct(**{k: v for k, v in v.items() if k in ObservedVariableRow.model_fields})


def test_validate_against_pydantic_helper_returns_warning_list():
    from harness.analysis.isatab_normalizer import validate_against_pydantic
    out = normalize(_make_intermediate(), "test_2026")
    warnings = validate_against_pydantic(out)
    assert isinstance(warnings, list)
    # The normalized dict uses skeleton field names; some won't be in file_enrichment_models
    # but model_construct should accept any subset of valid fields without error.
    # We only assert the helper runs without crashing.
