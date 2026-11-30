"""Three places where skeleton assembly discarded data the pipeline had already extracted.

Found by six independent MIAPPE-completeness reviews (2026-09-14) and confirmed in code:

1. The observed-variable merge (``_aligned_entry`` / ``_solo_entry``) copied the
   descriptive fields from the NARRATIVE side only, and never emitted ``traitName`` or the
   trait/method/scale accession numbers at all. ``traitName`` — mandatory in MIAPPE — was
   empty on 471 of 491 corpus observed variables while the correct value sat in the same
   record's ``sources.supplemental``.
2. ``build_biological_materials_from_file_enrichment`` read ``biologicalMaterialLatitude``;
   the enrichment writes provenance on ``materialSourceLatitude``. 4,179 rows across 9
   studies lost coordinates the enrichment had extracted.
3. ``build_samples`` read snake_case keys; the obsunit model (``SampleRow``) emits
   camelCase. All 58 obsunit-path samples in the corpus lost sampleType, collectionMethod,
   developmentStage, samplesPerUnit and totalSamples. ``sourceObservationUnit`` was never
   read, so every sample attached to OU_001.
"""

import inspect

from harness.pipeline import skeleton as sk
from harness.pipeline.skeleton import (
    _ov_aligned_entry,
    _ov_solo_entry,
    build_biological_materials_from_file_enrichment,
    build_samples,
    link_samples_by_source_observation_unit,
)


# ---------------------------------------------------------------------------
# 1. Observed-variable merge
# ---------------------------------------------------------------------------
class TestObservedVariableMerge:
    def test_aligned_falls_back_to_supplemental_for_blank_narrative_fields(self):
        """resende-2017: method/scale/entity for BWD were in the supplemental block and
        dropped because the narrative side had none."""
        nar = {"variableId": "BWD", "variableName": "Basic wood density",
               "methodName": None, "scaleName": None, "traitEntity": None}
        sup = {"variableId": "bwd", "variableName": "BWD",
               "methodName": "water displacement on a 3-5 cm wood disk",
               "scaleName": "kg m-3", "traitEntity": "wood"}
        e = _ov_aligned_entry(nar, sup, "exact")
        assert e["methodName"] == "water displacement on a 3-5 cm wood disk"
        assert e["scaleName"] == "kg m-3"
        assert e["traitEntity"] == "wood"

    def test_aligned_narrative_value_still_wins_when_present(self):
        """Fill blanks only — never override what the paper-derived side already stated."""
        nar = {"variableName": "a", "methodName": "narrative method", "scaleName": "cm"}
        sup = {"variableName": "a", "methodName": "supplemental method", "scaleName": "mm"}
        e = _ov_aligned_entry(nar, sup, "exact")
        assert e["methodName"] == "narrative method"
        assert e["scaleName"] == "cm"

    def test_aligned_emits_trait_name_and_accessions(self):
        """mckown-2018 bud_break_JD: 'Bud-break phenology' sat in sources.supplemental."""
        nar = {"variableName": "Bud break"}
        sup = {"variableName": "bud_break_JD", "traitName": "Bud-break phenology",
               "traitAccessionNumber": "TO:0000344",
               "methodAccessionNumber": "M:1", "scaleAccessionNumber": "S:1"}
        e = _ov_aligned_entry(nar, sup, "fuzzy")
        assert e["traitName"] == "Bud-break phenology"
        assert e["traitAccessionNumber"] == "TO:0000344"
        assert e["methodAccessionNumber"] == "M:1"
        assert e["scaleAccessionNumber"] == "S:1"

    def test_trait_name_that_merely_copies_the_variable_name_is_not_surfaced(self):
        """build_observed_variables_from_file_enrichment defaults traitName to the variable
        name. 61 of 471 corpus values are such copies; surfacing them would assert a trait the
        source never named. The other 410 are distinct and are surfaced."""
        nar = {"variableName": "Height at 2 years (cm)"}
        sup = {"variableName": "Height at 2 years (cm)", "traitName": "height at 2 years (CM)"}
        assert _ov_aligned_entry(nar, sup, "exact")["traitName"] is None

    def test_solo_supplemental_emits_a_distinct_trait_name(self):
        ov = {"variableName": "Realised pollen dispersal distance",
              "traitName": "pollen dispersal distance"}
        assert _ov_solo_entry(ov, "supplemental")["traitName"] == "pollen dispersal distance"

    def test_solo_skips_a_copied_trait_name(self):
        ov = {"variableName": "SNP call", "traitName": "SNP call"}
        assert _ov_solo_entry(ov, "supplemental")["traitName"] is None

    def test_sources_are_still_preserved_verbatim(self):
        nar, sup = {"variableName": "a"}, {"variableName": "b"}
        assert _ov_aligned_entry(nar, sup, "exact")["sources"] == {"narrative": nar, "supplemental": sup}

    def test_build_miappe_skeleton_uses_the_module_level_helpers(self):
        """The helpers used to be nested inside build_miappe_skeleton and untestable. A unit
        test of a function cannot catch a call site that never runs, so pin the call."""
        src = inspect.getsource(sk.build_miappe_skeleton)
        assert "_ov_aligned_entry(" in src
        assert "_ov_solo_entry(" in src
        assert "def _aligned_entry" not in src, "nested copy must not shadow the fixed helper"


# ---------------------------------------------------------------------------
# 2. Material-source (provenance) coordinates
# ---------------------------------------------------------------------------
class TestMaterialSourceCoordinates:
    def test_material_source_coordinates_are_carried_as_their_own_fields(self):
        """mckown-2013: 443 of 461 accessions had provenance lat/long/elevation (S1_Climate)
        in the enrichment output and 0 in the skeleton."""
        fe = {"biological_materials": [{
            "biologicalMaterialId": "BESC-101", "materialSourceLatitude": 49.2831,
            "materialSourceLongitude": -123.1207, "materialSourceAltitude": 150}]}
        bm = build_biological_materials_from_file_enrichment(fe)[0]
        assert bm["materialSourceLatitude"] == 49.2831
        assert bm["materialSourceLongitude"] == -123.1207
        assert bm["materialSourceAltitude"] == 150

    def test_provenance_is_not_copied_into_the_studied_material_location(self):
        """MIAPPE keeps these apart: for a common garden, `latitude` is the planting site and
        materialSourceLatitude is where the accession came from. Conflating them would put
        every tree in its home forest instead of the garden it was measured in."""
        fe = {"biological_materials": [{"biologicalMaterialId": "BESC-101",
                                        "materialSourceLatitude": 49.2831}]}
        assert build_biological_materials_from_file_enrichment(fe)[0]["latitude"] is None

    def test_studied_material_location_is_still_read(self):
        fe = {"biological_materials": [{"biologicalMaterialId": "EWN01",
                                        "biologicalMaterialLatitude": -33.0691}]}
        assert build_biological_materials_from_file_enrichment(fe)[0]["latitude"] == -33.0691


# ---------------------------------------------------------------------------
# 3. Obsunit-path samples: casing + sample->OU link
# ---------------------------------------------------------------------------
# Field names and values as emitted in outputs/wieghill-2018_260806/*_llm_obsunits.json
# (SampleRow in llm.py is camelCase, extra="forbid").
WIEGHILL_SAMPLE = {
    "sampleType": "leaf tissue",
    "sampleDesc": "Fresh leaf tissue (LPI 9 ±1) collected for metabolite profiling",
    "anatomicalEntity": "vascular leaf",
    "anatomicalEntityAccession": "PO:0009025",
    "developmentStage": "leaf plastochron index 9 ±1",
    "collectionDate": "July 2012",
    "collectionMethod": "Leaves from south-facing upper canopy branches",
    "storageMethod": "kept on dry ice during transport; stored at -80 C",
    "purpose": "GC-MS metabolomics",
    "sourceObservationUnit": "plant (field tree / ramet)",
    "samplesPerUnit": 1,
    "totalSamples": 1051,
    "confidence": "High",
}

# Verbatim observationUnitType values from outputs/wieghill-2018_260806/*_skeleton.json
WIEGHILL_OUS = [
    {"observationUnitId": "OU_001", "observationUnitType": "plant (field tree / ramet)"},
    {"observationUnitId": "OU_002", "observationUnitType": "genotype/accession (analytical unit)"},
    {"observationUnitId": "OU_003", "observationUnitType": "plant (potted cutting / ramet)"},
]


class TestBuildSamplesReadsTheCamelCaseTheModelEmits:
    def test_camel_case_fields_are_read(self):
        s = build_samples({"samples": [WIEGHILL_SAMPLE]})[0]
        assert s["sampleType"] == "leaf tissue"
        assert s["anatomicalEntity"] == "vascular leaf"
        assert s["anatomicalEntityAccession"] == "PO:0009025"
        assert s["developmentStage"] == "leaf plastochron index 9 ±1"
        assert s["collectionDate"] == "July 2012"
        assert s["collectionMethod"] == "Leaves from south-facing upper canopy branches"
        assert s["storageMethod"] == "kept on dry ice during transport; stored at -80 C"
        assert s["samplesPerUnit"] == 1
        assert s["totalSamples"] == 1051

    def test_sample_description_prefers_sample_desc_over_purpose(self):
        s = build_samples({"samples": [WIEGHILL_SAMPLE]})[0]
        assert s["sampleDescription"].startswith("Fresh leaf tissue")

    def test_legacy_snake_case_payloads_still_work(self):
        legacy = {"sample_type": "leaf tissue", "anatomical_entity": "leaf",
                  "collection_method": "branch cuttings", "purpose": "DNA extraction"}
        s = build_samples({"samples": [legacy]})[0]
        assert s["sampleType"] == "leaf tissue"
        assert s["anatomicalEntity"] == "leaf"
        assert s["collectionMethod"] == "branch cuttings"
        assert s["sampleDescription"] == "DNA extraction"


def _samples_from(sources):
    return build_samples({"samples": [dict(WIEGHILL_SAMPLE, sourceObservationUnit=v) for v in sources]})


class TestLinkSamplesBySourceObservationUnit:
    def test_exact_type_match_links(self):
        s = _samples_from(["plant (field tree / ramet)"])
        link_samples_by_source_observation_unit(s, WIEGHILL_OUS)
        assert s[0]["observationUnitId"] == "OU_001"

    def test_trailing_qualifier_is_tolerated(self):
        """Verbatim from wieghill: 'plant (field tree / ramet) (implied)'."""
        s = _samples_from(["plant (field tree / ramet) (implied)"])
        link_samples_by_source_observation_unit(s, WIEGHILL_OUS)
        assert s[0]["observationUnitId"] == "OU_001"

    def test_unique_prefix_match_links(self):
        """Verbatim from wieghill: 'genotype/accession' vs 'genotype/accession (analytical unit)'."""
        s = _samples_from(["genotype/accession"])
        link_samples_by_source_observation_unit(s, WIEGHILL_OUS)
        assert s[0]["observationUnitId"] == "OU_002"

    def test_wieghill_samples_reach_the_units_the_paper_describes(self):
        """The completeness review found all 7 wieghill samples on OU_001; the sequencing
        sample belongs to the genotype unit and the RNA-seq samples to the potted cuttings."""
        s = _samples_from(["plant (field tree / ramet)", "plant (field tree / ramet) (implied)",
                           "genotype/accession", "plant (potted cutting / ramet)",
                           "plant (potted cutting / ramet)"])
        link_samples_by_source_observation_unit(s, WIEGHILL_OUS)
        assert [x["observationUnitId"] for x in s] == ["OU_001", "OU_001", "OU_002", "OU_003", "OU_003"]

    def test_ambiguous_match_is_left_for_the_existing_heuristic(self):
        """'plant' prefixes two units; guessing would be worse than not linking."""
        s = _samples_from(["plant"])
        link_samples_by_source_observation_unit(s, WIEGHILL_OUS)
        assert s[0]["observationUnitId"] is None

    def test_existing_link_is_never_overwritten(self):
        s = _samples_from(["plant (field tree / ramet)"])
        s[0]["observationUnitId"] = "OU_003"
        link_samples_by_source_observation_unit(s, WIEGHILL_OUS)
        assert s[0]["observationUnitId"] == "OU_003"

    def test_private_source_key_never_reaches_the_output(self):
        s = _samples_from(["plant (field tree / ramet)", "no such unit"])
        link_samples_by_source_observation_unit(s, WIEGHILL_OUS)
        assert all("_source_observation_unit" not in x for x in s)

    def test_private_key_is_cleared_even_when_there_are_no_units(self):
        s = _samples_from(["plant (field tree / ramet)"])
        link_samples_by_source_observation_unit(s, [])
        assert "_source_observation_unit" not in s[0]

    def test_build_miappe_skeleton_calls_the_linker(self):
        src = inspect.getsource(sk.build_miappe_skeleton)
        assert "link_samples_by_source_observation_unit(" in src


# ---------------------------------------------------------------------------
# Follow-up: traitAccessionNumber must not surface skeleton's own fuzzy guesses
# ---------------------------------------------------------------------------
class TestTraitAccessionNumberIsNotAFuzzyGuess:
    """Surfacing traitAccessionNumber exposed skeleton's own fuzzy ontology guesses.

    Re-scoring after the merge fix found 5 of 10 newly visible trait accession numbers wrong:
    screened pulp yield grounded to a GRAPEVINE yield term (CO_356:2000168), wood density to
    an anatomy term (PO:0005848), trunk diameter to "height" (PATO:0000119), a pollen
    dispersal DISTANCE to the anatomy term "pollen" (PO:0025281). All 272 corpus values sit
    on the NARRATIVE side, set by _fuzzy_ontology_lookup / NER mention matching on the
    variable name; the enrichment extraction wrote none. Only an extracted (supplemental)
    accession may be surfaced; the guess stays in sources for audit.
    """

    def test_narrative_side_guess_is_not_surfaced_when_aligned(self):
        nar = {"variableName": "Screened pulp yield", "traitAccessionNumber": "CO_356:2000168"}
        sup = {"variableName": "SPY"}
        assert _ov_aligned_entry(nar, sup, "exact")["traitAccessionNumber"] is None

    def test_extracted_supplemental_accession_is_surfaced_when_aligned(self):
        nar = {"variableName": "Bud break", "traitAccessionNumber": "PATO:0000119"}
        sup = {"variableName": "bud_break_JD", "traitAccessionNumber": "TO:0000344"}
        assert _ov_aligned_entry(nar, sup, "exact")["traitAccessionNumber"] == "TO:0000344"

    def test_narrative_only_variable_does_not_surface_its_guess(self):
        ov = {"variableName": "Basic wood density", "traitAccessionNumber": "PO:0005848"}
        assert _ov_solo_entry(ov, "narrative")["traitAccessionNumber"] is None

    def test_supplemental_only_variable_surfaces_its_extracted_accession(self):
        ov = {"variableName": "sire count", "traitAccessionNumber": "TO:0000999"}
        assert _ov_solo_entry(ov, "supplemental")["traitAccessionNumber"] == "TO:0000999"

    def test_the_guess_is_still_preserved_for_audit(self):
        nar = {"variableName": "SPY", "traitAccessionNumber": "CO_356:2000168"}
        e = _ov_aligned_entry(nar, {"variableName": "SPY"}, "exact")
        assert e["sources"]["narrative"]["traitAccessionNumber"] == "CO_356:2000168"
