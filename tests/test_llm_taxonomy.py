"""F5b — the study-stage NCBI taxonomy enrichment must feed the FULL 'Genus species'
binomial to the lookup, not a bare species epithet.

The dead-enrichment bug: run_stage2 passed `study_metadata.species.value` (e.g.
'trichocarpa') straight to extract_primary_binomial, whose pattern requires
'Genus species' — so it returned None and the NCBI lookup never ran (taxonomyId
stayed null on every real run). study_binomial() builds the binomial from organism
(preferred) or genus+species so the lookup actually fires.
"""
from harness.pipeline.llm import study_binomial


def test_full_binomial_from_organism():
    meta = {
        "organism": {"value": "Populus trichocarpa"},
        "genus": {"value": "Populus"},
        "species": {"value": "trichocarpa"},
    }
    assert study_binomial(meta) == "Populus trichocarpa"


def test_binomial_from_genus_species_when_organism_missing():
    meta = {"genus": {"value": "Populus"}, "species": {"value": "balsamifera"}}
    assert study_binomial(meta) == "Populus balsamifera"


def test_bare_species_alone_yields_none():
    # The exact dead-enrichment input: a bare epithet with no genus can't form a binomial.
    meta = {"species": {"value": "trichocarpa"}}
    assert study_binomial(meta) is None


def test_organism_list_takes_first_valid_binomial():
    meta = {"organism": {"value": ["Populus trichocarpa", "Populus balsamifera"]}}
    assert study_binomial(meta) == "Populus trichocarpa"


def test_multispecies_field_uses_first_epithet():
    meta = {"genus": {"value": "Populus"}, "species": {"value": "trichocarpa; balsamifera"}}
    assert study_binomial(meta) == "Populus trichocarpa"


def test_plain_string_fields_supported():
    # study_metadata fields may be plain strings rather than {"value": ...} dicts.
    meta = {"organism": "Populus trichocarpa"}
    assert study_binomial(meta) == "Populus trichocarpa"


def test_empty_meta_yields_none():
    assert study_binomial({}) is None
