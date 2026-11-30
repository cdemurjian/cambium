from pathlib import Path

import pytest

from harness.analysis.isatab_variants import (
    BiologicalMaterial,
    EnvParam,
    IntermediateGold,
    ObservationUnit,
    ObservedVariable,
    Person,
    Publication,
    Sample,
    Study,
    Variant,
)


def test_variant_enum_has_5_members():
    assert {v.value for v in Variant} == {
        "classic_miappe", "genetic_resources", "packed_isatab",
        "multi_substudy", "isa_xlsx",
    }


def test_intermediate_gold_construction_with_defaults():
    g = IntermediateGold(source_variant=Variant.A_CLASSIC)
    assert g.publications == []
    assert g.persons == []
    assert g.biological_materials == []
    assert g.investigation_title is None


def test_subdataclasses_construct_with_minimal_args():
    p = Person(last_name="Doe", email="d@x.org")
    assert p.first_name is None and p.last_name == "Doe"
    pub = Publication(doi="10.1234/x")
    assert pub.title is None
    s = Study(identifier="S1", title="t")
    assert s.country is None
    bm = BiologicalMaterial(genus="Arabidopsis", species="thaliana")
    assert bm.organism is None
    ou = ObservationUnit(identifier="OU1")
    assert ou.factor_values == []
    sm = Sample(anatomical_entity="leaf")
    assert sm.anatomical_entity_accession is None
    ov = ObservedVariable(variable_name="Plant height")
    assert ov.unit is None
    ep = EnvParam(name="Air temperature Day", value="22", unit="C")
    assert ep.accession is None


from harness.analysis.isatab_variants import detect_variant


def test_detect_variant_a_for_heuermann_layout(tmp_path):
    study = tmp_path / "test"
    isa = study / "isa_tab"
    isa.mkdir(parents=True)
    (isa / "i_investigation_X.txt").write_text("Investigation Title\tFoo")
    (isa / "s_X_study.txt").write_text("Source Name")
    (isa / "a_X_phenotyping.txt").write_text("Sample Name")
    assert detect_variant(study) == Variant.A_CLASSIC


def test_detect_variant_b_for_genetic_resources_layout(tmp_path):
    study = tmp_path / "test"
    isa = study / "isa_tab" / "yellow_rust"
    isa.mkdir(parents=True)
    (isa / "i_investigation.txt").write_text(
        "Investigation Title\tFoo\n"
        "Comment[Person ID]\thttps://orcid.org/0000-0000\n"
    )
    (isa / "s_X.txt").write_text("Source Name")
    (isa / "a_X.txt").write_text("Sample Name")
    assert detect_variant(study) == Variant.B_GENETIC


def test_detect_variant_c_for_packed_isatab(tmp_path):
    study = tmp_path / "test"
    isa = study / "isa_tab" / "subdir"
    isa.mkdir(parents=True)
    (isa / "ISATab.txt").write_text(
        "ONTOLOGY SOURCE REFERENCE\nINVESTIGATION\nInvestigation Title\tFoo\n"
    )
    assert detect_variant(study) == Variant.C_PACKED


def test_detect_variant_d_for_multi_substudy(tmp_path):
    study = tmp_path / "test"
    inner = study / "isa_tab" / "files"
    inner.mkdir(parents=True)
    (inner / "i_investigation.txt").write_text("Investigation Title\tFoo")
    for i in range(12):
        (inner / f"s_xx{i}.txt").write_text("Source Name")
    (inner / "d_xx_virtual_trial.txt").write_text("observationUnitName")
    assert detect_variant(study) == Variant.D_MULTI_SUBSTUDY


def test_detect_variant_e_for_xlsx(tmp_path):
    study = tmp_path / "test"
    isa = study / "isa_tab"
    isa.mkdir(parents=True)
    (isa / "isa.study.xlsx").write_bytes(b"PK\x03\x04")
    assert detect_variant(study) == Variant.E_XLSX


def test_detect_raises_when_isa_tab_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        detect_variant(tmp_path / "no-such-study")


from harness.analysis.isatab_variants import extract_variant_a


def test_extract_variant_a_on_minimal_fixture(tmp_path):
    study = tmp_path / "test_2026"
    isa = study / "isa_tab"
    isa.mkdir(parents=True)
    for fname in ("i_investigation.txt", "s_test_study.txt", "a_test_phenotyping.txt"):
        src = Path(__file__).parent / "fixtures" / "isa_minimal" / fname
        (isa / fname).write_bytes(src.read_bytes())

    g = extract_variant_a(study)

    assert g.source_variant == Variant.A_CLASSIC
    assert g.investigation_title == "Test investigation title"
    assert g.investigation_identifier == "TEST001"
    assert len(g.persons) == 2
    assert g.persons[0].last_name == "Doe"
    assert g.persons[0].first_name == "Jane"
    assert g.persons[0].email == "doe@example.org"
    assert g.persons[0].orcid == "https://orcid.org/0000-0000-0000-0001"
    assert len(g.publications) == 1
    assert g.publications[0].doi == "10.1234/test.2026.001"
    assert len(g.studies) == 1
    assert g.studies[0].identifier == "S1"
    assert g.studies[0].country == "Germany"
    assert g.studies[0].latitude == 52.0
    assert g.studies[0].design_type == "randomized complete block design"
    assert len(g.biological_materials) == 1
    assert g.biological_materials[0].genus == "Arabidopsis"
    assert g.biological_materials[0].species == "thaliana"
    assert g.biological_materials[0].ncbi_taxonomy_id == "3702"
    assert {ov.variable_name for ov in g.observed_variables} == {"Plant height", "Leaf count"}
    assert {s.anatomical_entity for s in g.samples} == {"leaf", "rosette"}


from harness.analysis.isatab_variants import extract_variant_b


def test_extract_variant_b_on_genetic_resources_fixture(tmp_path):
    study = tmp_path / "genres"
    isa = study / "isa_tab" / "yellow_rust"
    isa.mkdir(parents=True)
    for fname in ("i_investigation.txt", "s_YR.txt", "a_YR.txt"):
        src = Path(__file__).parent / "fixtures" / "isa_minimal_b" / fname
        (isa / fname).write_bytes(src.read_bytes())

    g = extract_variant_b(study)

    assert g.source_variant == Variant.B_GENETIC
    assert g.investigation_title == "Genetic resources panel evaluation"
    assert len(g.persons) == 2
    assert g.persons[0].last_name == "Schulthess"
    assert g.persons[0].orcid == "https://orcid.org/0000-0002-9365-0939"
    # Biological materials: distinct from s_*.txt
    assert len(g.biological_materials) == 2
    bm_ids = {m.material_source_id for m in g.biological_materials}
    assert bm_ids == {"IPK_001", "IPK_002"}
    # Observed variables from a_*.txt
    names = {ov.variable_name for ov in g.observed_variables}
    assert names == {"YR_Early", "YR_Late", "YR"}
    # Samples should be empty (no Characteristics[Organism part] in this variant)


from harness.analysis.isatab_variants import extract_variant_c


def test_extract_variant_c_on_packed_isatab_fixture(tmp_path):
    study = tmp_path / "packed"
    isa = study / "isa_tab" / "yield_prebreeding"
    isa.mkdir(parents=True)
    src = Path(__file__).parent / "fixtures" / "isa_minimal_c" / "ISATab.txt"
    (isa / "ISATab.txt").write_bytes(src.read_bytes())

    g = extract_variant_c(study)

    assert g.source_variant == Variant.C_PACKED
    assert g.investigation_title == "Pre-breeding yield evaluation"
    assert g.investigation_identifier == "TESTC001"
    assert len(g.persons) == 2
    assert g.persons[0].orcid == "https://orcid.org/0000-0002-9365-0939"
    assert len(g.publications) == 1
    assert g.publications[0].doi == "10.1234/packed.2026.001"
    assert len(g.studies) == 1
    assert g.studies[0].country == "Germany"
    assert g.studies[0].latitude == 51.827721
    assert g.studies[0].design_type == "incomplete blocks design"
    # No biological_materials, samples, observed_variables — variant C has no tables
    assert g.biological_materials == []
    assert g.samples == []
    assert g.observed_variables == []


from harness.analysis.isatab_variants import extract_variant_d


def test_extract_variant_d_on_multi_substudy_fixture(tmp_path):
    study = tmp_path / "papout"
    inner = study / "isa_tab" / "files"
    inner.mkdir(parents=True)
    src_root = Path(__file__).parent / "fixtures" / "isa_minimal_d" / "files"
    for f in src_root.iterdir():
        (inner / f.name).write_bytes(f.read_bytes())

    g = extract_variant_d(study)

    assert g.source_variant == Variant.D_MULTI_SUBSTUDY
    assert g.investigation_title == "Multi-substudy wheat trial network"
    assert len(g.persons) == 1
    # Biological materials: distinct (genus, species, materialSourceId) tuples
    assert len(g.biological_materials) == 2
    bm_ids = {m.material_source_id for m in g.biological_materials}
    assert bm_ids == {"IPK_W001", "IPK_W002"}
    # Observation units: one per s_*.txt; externalId = decoded URN
    assert len(g.observation_units) == 1
    ou = g.observation_units[0]
    assert ou.external_id == "urn:URGI/study/BTH_Rennes_2010_TECH"
    # Observed variables: from d_*.txt headers (zel, prot, G, W) enriched with t_*.txt
    ov_names = {ov.variable_name for ov in g.observed_variables}
    assert ov_names == {"zel", "prot", "G", "W"}
    zel = next(ov for ov in g.observed_variables if ov.variable_name == "zel")
    assert zel.variable_db_id == "WIPO:0000070"
    assert zel.method_name == "Direct measure"
    assert zel.scale_name == "ml"


from harness.analysis.isatab_variants import extract_variant_e


def test_extract_variant_e_on_xlsx_fixture(tmp_path):
    study = tmp_path / "lefloch"
    isa = study / "isa_tab"
    isa.mkdir(parents=True)
    src = Path(__file__).parent / "fixtures" / "isa_minimal_e" / "isa.study.xlsx"
    (isa / "isa.study.xlsx").write_bytes(src.read_bytes())

    g = extract_variant_e(study)

    assert g.source_variant == Variant.E_XLSX
    assert g.investigation_title == "Le Floch test fixture"
    assert g.investigation_identifier == "TESTE001"
    assert g.license == "CC BY 4.0"
    assert len(g.biological_materials) == 1
    m = g.biological_materials[0]
    assert m.genus == "Populus"
    assert m.species == "trichocarpa"
    assert m.infraspecific_name == "Nisqually-1"
    assert m.latitude == 48.45
    assert m.material_source_doi == "10.1234/material"
    assert m.ncbi_taxonomy_id == "3694"
