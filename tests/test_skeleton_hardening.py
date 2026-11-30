import json
import pytest
from pathlib import Path

from harness.pipeline.skeleton import (
    _lookup_ncbi_taxid,
    load_stage2,
    _route_accession_in_label,
    attach_narrative_variableId_deterministically,
    attach_publication_as_material_source,
    backfill_ncbi_taxonomy_ids,
    build_biological_materials,
    build_environment,
    build_observation_units,
    build_observed_variables_from_file_enrichment,
    build_samples_from_file_enrichment,
    collapse_oversized_summaries,
    decompose_trait_ontology,
    dedupe_data_files,
    demote_environment_ovs,
    fill_data_file_links_from_discovered,
    load_discovered_links,
    relink_observations_from_excerpt,
    reverse_index_observation_unit_links,
    should_geocode,
)


class TestShouldGeocode:
    """F-misc: gate the (network) Nominatim geocoding hop."""

    def test_skip_when_both_coords_present(self):
        # Both coordinates known → no geocoding needed (avoid the network hop).
        assert should_geocode(45.0, -120.0) is False

    def test_zero_coords_are_present_not_missing(self):
        # 0.0 is a valid coordinate (equator / prime meridian), not "missing".
        assert should_geocode(0.0, 0.0) is False

    def test_geocode_when_latitude_missing(self):
        assert should_geocode(None, -120.0) is True

    def test_geocode_when_longitude_missing(self):
        # Empty string counts as missing (matches _is_missing semantics).
        assert should_geocode(45.0, "") is True

    def test_geocode_when_both_missing(self):
        assert should_geocode(None, None) is True

    def test_disabled_never_geocodes(self):
        # --no-geocode (geocode_enabled=False) skips even when coords are missing.
        assert should_geocode(None, None, geocode_enabled=False) is False
        assert should_geocode(45.0, None, geocode_enabled=False) is False


class TestCollapseOversizedSummaries:
    def test_collapse_summaries_rolls_up_oversized_summaryType(self):
        rows = [
            {
                "summaryType": "heritability",
                "variableName": f"trait_{i % 9000}",
                "value": str(i / 1000),
            }
            for i in range(5000)
        ]
        notes: list = []
        out = collapse_oversized_summaries(rows, notes, threshold=500)
        # Grouping by summaryType (not variableName) collapses everything.
        assert len(out) < 50
        rollup = [r for r in out if r.get("statisticName") == "rollup_count"]
        assert len(rollup) == 1
        assert rollup[0]["value"] == 5000
        assert any("collapsed" in n["note"] for n in notes)

    def test_collapse_summaries_preserves_numeric_min_max_mean(self):
        values = [1.0, 2.0, 3.0]
        rows = [
            {"summaryType": "t", "variableName": f"v{i}", "value": str(values[i % 3])}
            for i in range(1200)
        ]
        notes: list = []
        out = collapse_oversized_summaries(rows, notes, threshold=500)
        rollup = [r for r in out if r.get("statisticName") == "rollup_count"]
        assert len(rollup) == 1
        assert rollup[0]["valueMin"] == 1.0
        assert rollup[0]["valueMax"] == 3.0
        assert rollup[0]["valueMean"] == pytest.approx(2.0)

    def test_collapse_summaries_small_passthrough_unchanged(self):
        rows = [
            {"summaryType": "t", "variableName": f"v{i}", "value": str(i)}
            for i in range(10)
        ]
        notes: list = []
        out = collapse_oversized_summaries(rows, notes, threshold=500)
        assert out == rows
        assert notes == []

    def test_under_threshold_type_passes_through_when_total_over(self):
        rows = [
            {"summaryType": "big", "variableName": f"b{i}", "value": str(i)}
            for i in range(600)
        ]
        rows += [
            {"summaryType": "small", "variableName": f"s{i}", "value": str(i)}
            for i in range(5)
        ]
        notes: list = []
        out = collapse_oversized_summaries(rows, notes, threshold=500)
        small_rows = [r for r in out if r.get("summaryType") == "small"]
        big_rollups = [
            r
            for r in out
            if r.get("summaryType") == "big"
            and r.get("statisticName") == "rollup_count"
        ]
        assert len(small_rows) == 5
        assert len(big_rollups) == 1


class TestDemoteEnvironmentOVs:
    """Tests for F3: ENV_VARIABLE OVs must be removed before alignment."""

    def _make_input(self):
        """Three-row fixture: ENV param, ENV value-twin, real TRAIT."""
        env_param = {
            "variableId": "V_soil_type",
            "variableName": "soil type",
            "source_label": "ENV_VARIABLE",
            "methodName": None,
            "scaleName": None,
            "traitEntity": None,
        }
        env_value = {
            "variableId": "V_silt_loam_entisol_yolo_series",
            "variableName": "silt loam (Entisol, Yolo series)",
            "source_label": "ENV_VARIABLE",
        }
        real_trait = {
            "variableId": "DBH",
            "variableName": "Diameter at breast height",
            "source_label": "TRAIT",
            "methodName": "Field measurement",
            "scaleName": "mm",
            "traitEntity": "stem",
        }
        return [env_param, env_value, real_trait]

    def test_no_surviving_env_variable_ovs(self):
        ovs = self._make_input()
        notes: list = []
        result = demote_environment_ovs(ovs, notes)
        labels = [o.get("source_label") for o in result]
        assert "ENV_VARIABLE" not in labels

    def test_real_trait_survives(self):
        ovs = self._make_input()
        notes: list = []
        result = demote_environment_ovs(ovs, notes)
        ids = [o["variableId"] for o in result]
        assert "DBH" in ids

    def test_audit_note_appended_per_dropped_ov(self):
        ovs = self._make_input()
        notes: list = []
        demote_environment_ovs(ovs, notes)
        # Exactly two ENV_VARIABLE rows dropped → exactly two notes (no spurious notes).
        assert len(notes) == 2
        for note in notes:
            assert "note" in note
            assert "source" in note
            assert "F3" in note["note"]

    def test_both_env_rows_removed_by_rule1(self):
        """Both env_param and env_value are ENV_VARIABLE — both removed by rule 1; only real trait remains."""
        ovs = self._make_input()
        notes: list = []
        result = demote_environment_ovs(ovs, notes)
        # Exactly one row survives (the real trait).
        assert len(result) == 1
        assert result[0]["variableId"] == "DBH"

    def test_empty_input_is_safe(self):
        notes: list = []
        result = demote_environment_ovs([], notes)
        assert result == []
        assert notes == []

    def test_only_real_traits_passes_through_unchanged(self):
        real = [
            {"variableId": "DBH", "source_label": "TRAIT", "variableName": "DBH"},
            {"variableId": "HT", "source_label": "GENE", "variableName": "height"},
        ]
        notes: list = []
        result = demote_environment_ovs(list(real), notes)
        assert result == real
        assert notes == []

    def test_ov_missing_source_label_passes_through(self):
        """An OV with no source_label key is not an ENV row — the .get guard keeps it."""
        ov = {"variableId": "X", "variableName": "mystery trait"}
        notes: list = []
        result = demote_environment_ovs([ov], notes)
        assert result == [ov]
        assert notes == []


class TestReverseIndexObservationUnitLinks:
    """Tests for F8: reverse_index_observation_unit_links contract."""

    def test_reverse_index_populates_linked_observation_unit_ids(self):
        ovs = [
            {"variableId": "FT", "variableName": "Flowering Date", "linkedObservationUnitIds": []},
            {"variableId": "PHT_m", "variableName": "Plant height in m"},   # no pre-set field
            {"variableId": "UNUSED", "variableName": "no obs"},
        ]
        obs = [
            {"variableId": "FT", "obsUnitId": "OU_2"},
            {"variableId": "FT", "obsUnitId": "OU_1"},                      # dup var, two OUs
            {"variableName": "Plant height in m", "obsUnitId": "OU_3"},     # name match, no id
            {"variableId": "NOPE", "obsUnitId": "OU_9"},                    # unmatched -> ignored
            {"variableId": "FT"},                                           # no obsUnitId -> ignored
        ]
        updated = reverse_index_observation_unit_links(ovs, obs)
        assert updated == 2
        assert ovs[0]["linkedObservationUnitIds"] == ["OU_1", "OU_2"]      # deduped, sorted
        assert ovs[1]["linkedObservationUnitIds"] == ["OU_3"]              # field created
        assert (ovs[2].get("linkedObservationUnitIds") or []) == []        # no obs -> empty

    def test_reverse_index_preserves_existing_ids(self):
        """Pre-existing IDs come first, new ones are appended sorted; total is deduped."""
        ovs = [
            {
                "variableId": "HT",
                "variableName": "Height",
                "linkedObservationUnitIds": ["OU_1", "OU_3"],  # already populated by LLM
            },
        ]
        obs = [
            {"variableId": "HT", "obsUnitId": "OU_3"},   # duplicate of existing -> ignored
            {"variableId": "HT", "obsUnitId": "OU_2"},   # new -> appended sorted
            {"variableId": "HT", "obsUnitId": "OU_4"},   # new -> appended sorted
        ]
        updated = reverse_index_observation_unit_links(ovs, obs)
        assert updated == 1
        result = ovs[0]["linkedObservationUnitIds"]
        # Existing ids stay first, then sorted new additions
        assert result[:2] == ["OU_1", "OU_3"]
        assert set(result) == {"OU_1", "OU_2", "OU_3", "OU_4"}

    def test_reverse_index_empty_inputs_return_zero(self):
        """Empty observations or OVs must not crash; returns 0."""
        assert reverse_index_observation_unit_links([], []) == 0
        assert reverse_index_observation_unit_links(
            [{"variableId": "X", "variableName": "X"}], []
        ) == 0
        assert reverse_index_observation_unit_links(
            [], [{"variableId": "X", "obsUnitId": "OU_1"}]
        ) == 0


class TestRouteAccessionInLabel:
    """F9(a): a bare ontology accession in a LABEL field must be moved to its
    paired *Accession field (never left as a human label)."""

    def test_helper_moves_bare_accession_into_empty_accession_field(self):
        row = {"traitEntity": "PO:0009025", "traitEntityAccessionNumber": None}
        _route_accession_in_label(row, "traitEntity", "traitEntityAccessionNumber")
        assert row["traitEntityAccessionNumber"] == "PO:0009025"
        assert row["traitEntity"] is None

    def test_helper_does_not_overwrite_populated_accession_but_clears_label(self):
        # accession field already populated -> keep it, still strip the bare label
        row = {"traitEntity": "PO:0009025", "traitEntityAccessionNumber": "PO:9999999"}
        _route_accession_in_label(row, "traitEntity", "traitEntityAccessionNumber")
        assert row["traitEntityAccessionNumber"] == "PO:9999999"  # NOT overwritten
        assert row["traitEntity"] is None                         # bare label cleared

    def test_helper_leaves_real_label_untouched(self):
        row = {"traitEntity": "leaf", "traitEntityAccessionNumber": None}
        _route_accession_in_label(row, "traitEntity", "traitEntityAccessionNumber")
        assert row["traitEntity"] == "leaf"            # real label survives
        assert row["traitEntityAccessionNumber"] is None

    def test_helper_handles_missing_keys_gracefully(self):
        row = {}
        _route_accession_in_label(row, "traitEntity", "traitEntityAccessionNumber")
        assert row.get("traitEntity") is None
        assert row.get("traitEntityAccessionNumber") is None

    def test_ov_builder_routes_accession_shaped_label_to_accession_field(self):
        file_data = {
            "observed_variables": [
                {
                    "variableName": "leaf area",
                    "traitEntity": "PO:0009025",
                    "traitEntityAccessionNumber": None,
                    "traitCharacteristic": "PATO:0001323",
                    "traitCharacteristicAccessionNumber": None,
                }
            ]
        }
        observed, _term_index = build_observed_variables_from_file_enrichment(file_data)
        assert len(observed) == 1
        ov = observed[0]
        assert ov["traitEntityAccessionNumber"] == "PO:0009025"
        assert ov["traitEntity"] != "PO:0009025"  # bare accession not left as label
        assert ov["traitEntity"] is None
        assert ov["traitCharacteristicAccessionNumber"] == "PATO:0001323"
        assert ov["traitCharacteristic"] is None

    def test_samples_builder_routes_anatomical_accession(self):
        file_data = {
            "samples": [
                {
                    "sampleId": "S1",
                    "anatomicalEntity": "PO:0009025",
                    "linkedObservationUnitIds": [],
                }
            ]
        }
        samples = build_samples_from_file_enrichment(file_data)
        assert len(samples) == 1
        s = samples[0]
        assert s["anatomicalEntityAccession"] == "PO:0009025"
        assert s["anatomicalEntity"] is None  # bare accession not left as label

    def test_samples_builder_keeps_real_anatomical_label(self):
        file_data = {
            "samples": [
                {
                    "sampleId": "S1",
                    "anatomicalEntity": "leaf",
                    "linkedObservationUnitIds": [],
                }
            ]
        }
        samples = build_samples_from_file_enrichment(file_data)
        assert samples[0]["anatomicalEntity"] == "leaf"
        assert samples[0]["anatomicalEntityAccession"] is None


def _seed_like_lookup():
    """Mimic the merged seed+NER ontology_lookup: seed terms carry source='seed';
    NER-derived terms (kernel/content/weight) do not."""
    return {
        # --- seed PO/PATO (curated, trustworthy) ---
        "leaf": {"id": "PO:0025034", "source": "seed", "label": "leaf"},
        "area": {"id": "PATO:0001323", "source": "seed", "label": "area"},
        # --- NER-derived fuzzy terms (NOT seed) ---
        "kernel": {"id": "PO:0030104", "source": None, "label": "kernel"},
        "weight": {"id": "PATO:0000128", "source": None, "label": "weight"},
        "content": {"id": "PATO:0000025", "source": None, "label": "content"},
    }


class TestDecomposeTraitOntologyGate:
    """F9(b): gate unjustified PO/PATO assignments in decompose_trait_ontology."""

    def test_unjustified_fuzzy_pato_po_left_null(self):
        # 'thousand kernel weight' fuzzy-matches NER 'kernel'->PO:0030104 (NOT a
        # seed term) -> must be left null (the le_floch invented-accession case).
        ovs = [{"variableName": "thousand kernel weight (TKW)"}]
        decompose_trait_ontology(ovs, _seed_like_lookup())
        ov = ovs[0]
        assert ov.get("traitEntityAccessionNumber") != "PO:0030104"
        assert ov.get("traitEntityAccessionNumber") is None

    def test_exact_seed_match_survives(self):
        # 'leaf area': 'leaf'->PO:0025034 and 'area'->PATO:0001323 are BOTH exact
        # seed-table keys -> the decomposition must survive (no over-nulling).
        ovs = [{"variableName": "leaf area"}]
        decompose_trait_ontology(ovs, _seed_like_lookup())
        ov = ovs[0]
        assert ov.get("traitEntityAccessionNumber") == "PO:0025034"
        assert ov.get("traitCharacteristicAccessionNumber") == "PATO:0001323"

    def test_same_accession_not_reused_across_distinct_variable_names(self):
        # Both names would fuzzy-resolve the characteristic to the same NER
        # 'content'->PATO:0000025; the second distinct variableName must not
        # reuse it. (And being non-seed, neither survives the justification gate
        # anyway, so the entity 'leaf' seed match is what's asserted to persist.)
        ovs = [
            {"variableName": "leaf chlorophyll content"},
            {"variableName": "leaf nitrogen content"},
        ]
        decompose_trait_ontology(ovs, _seed_like_lookup())
        accs = [ov.get("traitCharacteristicAccessionNumber") for ov in ovs]
        # PATO:0000025 is non-seed, so the justification gate blocks it on BOTH
        # names — it must never appear at all (not merely "not reused").
        assert accs.count("PATO:0000025") == 0
        # the real seed entity match (leaf) still survives on both
        assert ovs[0].get("traitEntityAccessionNumber") == "PO:0025034"
        assert ovs[1].get("traitEntityAccessionNumber") == "PO:0025034"


class TestBalsamiferaTaxonSeed:
    """F9(c): Populus balsamifera NCBI taxid is 73824 (3691 is P. deltoides)."""

    def test_balsamifera_taxid_corrected(self):
        assert _lookup_ncbi_taxid("Populus balsamifera") == "73824"
        assert _lookup_ncbi_taxid("Populus balsamifera") != "3691"

    def test_backfill_distinct_organisms_get_distinct_taxa(self):
        bms = [
            {"organism": "Populus balsamifera"},
            {"organism": "Populus trichocarpa"},
        ]
        backfill_ncbi_taxonomy_ids(bms)
        assert bms[0]["ncbiTaxonomyId"] == "73824"
        assert bms[1]["ncbiTaxonomyId"] == "3694"


# ---------------------------------------------------------------------------
# F10(a): attach_publication_as_material_source — no self-referential DOI
# ---------------------------------------------------------------------------

class TestF10MaterialSourceDoi:
    PUB_DOI = "doi:10.1111/1755-0998.12056"

    def test_material_source_doi_not_self_referential(self):
        """BM with no pre-existing materialSourceDoi must NOT get pub DOI."""
        bm = {"biologicalMaterialId": "BM_001"}
        attach_publication_as_material_source([bm], self.PUB_DOI)
        assert bm.get("materialSourceDoi") is None

    def test_existing_equal_material_source_doi_is_nulled(self):
        """Pre-existing materialSourceDoi == pub DOI (exact match) must be nulled."""
        bm = {"materialSourceDoi": self.PUB_DOI}
        attach_publication_as_material_source([bm], self.PUB_DOI)
        assert bm.get("materialSourceDoi") is None

    def test_existing_equal_material_source_doi_variant_prefix_is_nulled(self):
        """Pre-existing materialSourceDoi with no doi: prefix, matching same accession."""
        # pub DOI is "doi:10.1111/..." — stored value lacks the prefix
        bm = {"materialSourceDoi": "10.1111/1755-0998.12056"}
        attach_publication_as_material_source([bm], self.PUB_DOI)
        assert bm.get("materialSourceDoi") is None

    def test_existing_equal_material_source_doi_mixed_case_is_nulled(self):
        """Case-insensitive canonical comparison catches case variants."""
        bm = {"materialSourceDoi": "DOI:10.1111/1755-0998.12056"}
        attach_publication_as_material_source([bm], self.PUB_DOI)
        assert bm.get("materialSourceDoi") is None

    def test_true_source_doi_preserved(self):
        """BM with a real (different) materialSourceDoi must be left untouched."""
        real_doi = "doi:10.5061/dryad.1051d"
        bm = {"materialSourceDoi": real_doi}
        attach_publication_as_material_source([bm], self.PUB_DOI)
        assert bm.get("materialSourceDoi") == real_doi

    def test_bm_count_unchanged_after_attach(self):
        """attach_publication_as_material_source must not add or remove rows."""
        bms = [
            {"biologicalMaterialId": f"BM_{i:04d}"}
            for i in range(72)
        ]
        attach_publication_as_material_source(bms, self.PUB_DOI)
        assert len(bms) == 72
        assert all(bm.get("materialSourceDoi") is None for bm in bms)


# ---------------------------------------------------------------------------
# F10(b): fill_data_file_links_from_discovered — discovered_links fallback
# ---------------------------------------------------------------------------

_DRYAD_DISCOVERED_LINK = {
    "accession": "10.5061/dryad.1051d",
    "category": "data",
    "is_parseable_for_llm": False,
    "kind": "repository_landing",
    "repository": "Dryad",
    "url": "https://doi.org/10.5061/dryad.1051d",
}

_PUBLISHER_DISCOVERED_LINK = {
    "category": "publisher",
    "kind": "publisher_pdf",
    "url": "https://onlinelibrary.wiley.com/doi/pdf/10.1111/1755-0998.12056",
}


class TestF10DataFileLinkFallback:
    def test_null_datafilelink_filled_from_single_data_deposit(self):
        """Single data deposit fills all null dataFileLink rows."""
        rows = [{"dataFileLink": None, "file_name": "genotype.csv"}]
        fill_data_file_links_from_discovered(rows, [_DRYAD_DISCOVERED_LINK])
        assert rows[0]["dataFileLink"] == "https://doi.org/10.5061/dryad.1051d"

    def test_non_null_datafilelink_not_overwritten(self):
        """Pre-existing non-null dataFileLink must not be changed."""
        existing = "https://datadryad.org/downloads/file_stream/9999"
        rows = [{"dataFileLink": existing, "file_name": "genotype.csv"}]
        fill_data_file_links_from_discovered(rows, [_DRYAD_DISCOVERED_LINK])
        assert rows[0]["dataFileLink"] == existing

    def test_publisher_only_discovered_link_ignored(self):
        """category != 'data' records must be ignored; dataFileLink stays None."""
        rows = [{"dataFileLink": None, "file_name": "paper.pdf"}]
        fill_data_file_links_from_discovered(rows, [_PUBLISHER_DISCOVERED_LINK])
        assert rows[0]["dataFileLink"] is None

    def test_empty_discovered_links_no_change(self):
        """Empty discovered_links list must leave rows untouched."""
        rows = [{"dataFileLink": None, "file_name": "data.csv"}]
        fill_data_file_links_from_discovered(rows, [])
        assert rows[0]["dataFileLink"] is None

    def test_empty_data_files_no_crash(self):
        """Empty data_files list must not raise."""
        fill_data_file_links_from_discovered([], [_DRYAD_DISCOVERED_LINK])  # must not raise

    def test_multiple_null_rows_filled_when_single_deposit(self):
        """All null rows filled when exactly one data deposit exists."""
        rows = [
            {"dataFileLink": None, "file_name": "genotype.csv"},
            {"dataFileLink": None, "file_name": "README.txt"},
        ]
        fill_data_file_links_from_discovered(rows, [_DRYAD_DISCOVERED_LINK])
        assert rows[0]["dataFileLink"] == "https://doi.org/10.5061/dryad.1051d"
        assert rows[1]["dataFileLink"] == "https://doi.org/10.5061/dryad.1051d"

    # M1 — accession-only link construction (no url field)
    def test_accession_only_deposit_builds_doi_url(self):
        """When a deposit has accession but no url, the filled link is https://doi.org/<accession>."""
        deposit = {
            "category": "data",
            "accession": "10.5061/dryad.abcd1234",
            # intentionally NO 'url' key
        }
        rows = [{"dataFileLink": None, "file_name": "phenotype.tsv"}]
        fill_data_file_links_from_discovered(rows, [deposit])
        assert rows[0]["dataFileLink"] == "https://doi.org/10.5061/dryad.abcd1234"

    # M2(a) — multi-deposit substring match routes to the correct deposit
    def test_multi_deposit_substring_match_routes_to_matching_deposit(self):
        """With two data deposits, a row whose source_file contains deposit B's accession
        as a substring gets deposit B's link, not deposit A's.

        Contract: the matching logic checks accession first, then repository, iterating
        deposits in order.  We use distinct non-overlapping accessions and repository names
        so deposit_a cannot accidentally match via its repository substring.
        """
        deposit_a = {
            "category": "data",
            "accession": "10.5061/zenodo.1111",
            "repository": "Zenodo",
            "url": "https://zenodo.org/record/1111",
        }
        deposit_b = {
            "category": "data",
            "accession": "10.6084/figshare.2222",
            "repository": "Figshare",
            "url": "https://figshare.com/articles/2222",
        }
        # source_file contains deposit_b's accession — deposit_a cannot match (no 'zenodo'
        # or '10.5061/zenodo.1111' substring present).
        rows = [{"dataFileLink": None, "file_name": "table1.csv",
                 "source_file": "suppl_10.6084/figshare.2222_table1.csv"}]
        fill_data_file_links_from_discovered(rows, [deposit_a, deposit_b])
        assert rows[0]["dataFileLink"] == "https://figshare.com/articles/2222"

    # M2(b) — multi-deposit no-match fallback uses first deposit + canonical note
    def test_multi_deposit_no_match_uses_first_deposit_and_records_canonical_note(self):
        """When no substring match is found, the fallback deposit (first) is used
        and I1: a structured entry is appended to the notes list passed in."""
        deposit_a = {
            "category": "data",
            "accession": "10.5061/dryad.aaaa",
            "repository": "Dryad",
            "url": "https://doi.org/10.5061/dryad.aaaa",
        }
        deposit_b = {
            "category": "data",
            "accession": "10.5061/dryad.bbbb",
            "repository": "Figshare",
            "url": "https://doi.org/10.5061/dryad.bbbb",
        }
        rows = [{"dataFileLink": None, "file_name": "unrelated_file.csv"}]
        notes: list = []
        fill_data_file_links_from_discovered(rows, [deposit_a, deposit_b], notes=notes)
        # Falls back to first deposit
        assert rows[0]["dataFileLink"] == "https://doi.org/10.5061/dryad.aaaa"
        # I1: canonical note was appended to the notes list
        assert len(notes) == 1
        assert "source" in notes[0]
        assert "skeleton.py" in notes[0]["source"]
        assert "note" in notes[0]
        assert "F10" in notes[0]["note"]


class TestRelinkObservationsFromExcerpt:
    """F6a: deterministically relink unlinked observations from raw_row_excerpt."""

    # Shared BM fixtures
    _BMS_BESC = [
        {"biologicalMaterialId": "BM_BESC-15", "materialSourceId": "BESC-15", "materialSourceAccessionNumber": "BESC-15"},
        {"biologicalMaterialId": "BM_BESC-99", "materialSourceId": "BESC-99", "materialSourceAccessionNumber": "BESC-99"},
    ]

    def test_recover_single_match(self):
        """An unlinked obs with a uniquely-matching accession token is relinked."""
        obs = [
            {
                "obsUnitId": None,
                "sampleId": None,
                "biologicalMaterialId": None,
                "variableId": "height",
                "value": 27.4,
                "raw_row_excerpt": "BESC-15 CA_Height=27.45",
            }
        ]
        notes: list = []
        n = relink_observations_from_excerpt(obs, self._BMS_BESC, notes)
        assert n == 1
        assert obs[0]["biologicalMaterialId"] == "BM_BESC-15"
        # Only biologicalMaterialId is filled — obsUnitId and sampleId stay null
        assert obs[0]["obsUnitId"] is None
        assert obs[0]["sampleId"] is None
        # A linkage_notes entry mentioning "relink" is appended
        assert len(notes) == 1
        assert "relink" in notes[0]["note"].lower()

    def test_residue_no_matching_bm(self):
        """An excerpt token with no matching BM leaves the obs null; note reports residue."""
        obs = [
            {
                "obsUnitId": None,
                "sampleId": None,
                "biologicalMaterialId": None,
                "variableId": "height",
                "value": 5.0,
                "raw_row_excerpt": "BESC-10 CA_Height=5.0",  # BESC-10 not in BM table
            }
        ]
        notes: list = []
        n = relink_observations_from_excerpt(obs, self._BMS_BESC, notes)
        assert n == 0
        assert obs[0]["biologicalMaterialId"] is None
        assert obs[0]["obsUnitId"] is None
        assert obs[0]["sampleId"] is None
        # Still appends exactly one linkage_notes entry surfacing the residue
        assert len(notes) == 1
        assert "relink" in notes[0]["note"].lower()
        # The note must mention the residue (1 unlinked)
        assert "1" in notes[0]["note"]

    def test_ambiguous_token_left_null(self):
        """Two BMs sharing the same extracted token → obs left null (no guess)."""
        bms_ambig = [
            {"biologicalMaterialId": "BM_CA-01-01", "materialSourceId": "CA-01-01", "materialSourceAccessionNumber": "CA-01-01"},
            {"biologicalMaterialId": "BM_CA-01-02", "materialSourceId": "CA-01-02", "materialSourceAccessionNumber": "CA-01-02"},
        ]
        # Both CA-01-01 and CA-01-02 share the token "CA-01" under the spec regex,
        # BUT with the full-accession regex [A-Z]{2,}(?:-\d+)+ they resolve to distinct
        # tokens (CA-01-01 vs CA-01-02), so this test uses a single-digit token clash.
        # Build an ambiguous scenario: two BMs whose materialSourceId extracts the same token.
        bms_same_prefix = [
            {"biologicalMaterialId": "BM_AB-1", "materialSourceId": "AB-1", "materialSourceAccessionNumber": "AB-1"},
            {"biologicalMaterialId": "BM_AB-1-X", "materialSourceId": "AB-1", "materialSourceAccessionNumber": "AB-1"},
        ]
        obs = [
            {
                "obsUnitId": None,
                "sampleId": None,
                "biologicalMaterialId": None,
                "variableId": "height",
                "value": 1.0,
                "raw_row_excerpt": "AB-1 height=1.0",
            }
        ]
        notes: list = []
        n = relink_observations_from_excerpt(obs, bms_same_prefix, notes)
        assert n == 0
        assert obs[0]["biologicalMaterialId"] is None

    def test_already_linked_untouched(self):
        """An obs with obsUnitId already set is not modified even if its excerpt matches."""
        obs = [
            {
                "obsUnitId": "OU_BESC-15",
                "sampleId": "S_BESC-15",
                "biologicalMaterialId": "BM_BESC-15",
                "variableId": "height",
                "value": 27.4,
                "raw_row_excerpt": "BESC-15 CA_Height=27.45",
            }
        ]
        notes: list = []
        n = relink_observations_from_excerpt(obs, self._BMS_BESC, notes)
        assert n == 0
        # Existing links untouched
        assert obs[0]["obsUnitId"] == "OU_BESC-15"
        assert obs[0]["biologicalMaterialId"] == "BM_BESC-15"

    def test_total_observation_count_and_order_preserved(self):
        """Feed 3 obs (1 recoverable, 1 residue, 1 already-linked) → total count = 3, order preserved."""
        obs = [
            {
                "obsUnitId": None,
                "sampleId": None,
                "biologicalMaterialId": None,
                "variableId": "height",
                "value": 27.4,
                "raw_row_excerpt": "BESC-15 CA_Height=27.45",  # recoverable
            },
            {
                "obsUnitId": None,
                "sampleId": None,
                "biologicalMaterialId": None,
                "variableId": "height",
                "value": 5.0,
                "raw_row_excerpt": "BESC-10 CA_Height=5.0",  # no matching BM (residue)
            },
            {
                "obsUnitId": "OU_BESC-99",
                "sampleId": "S_BESC-99",
                "biologicalMaterialId": "BM_BESC-99",
                "variableId": "height",
                "value": 3.0,
                "raw_row_excerpt": "BESC-99 CA_Height=3.0",  # already linked
            },
        ]
        notes: list = []
        n = relink_observations_from_excerpt(obs, self._BMS_BESC, notes)
        assert n == 1
        # Total row count and order preserved
        assert len(obs) == 3
        assert obs[0]["biologicalMaterialId"] == "BM_BESC-15"  # recovered
        assert obs[1]["biologicalMaterialId"] is None           # residue, untouched
        assert obs[2]["biologicalMaterialId"] == "BM_BESC-99"  # already linked, untouched
        assert obs[2]["obsUnitId"] == "OU_BESC-99"             # existing link preserved


class TestBuildEnvironment:
    """F4: build_environment must never emit confidently-wrong (param, value) pairs.

    Three precedence paths:
    1. Object form (preferred): curated["environment"] list of dicts with envParam key.
    2. Derive from experimental_factors (correct pairing): env-typed factors with
       expeFactorDesc and expeFactorValues.
    3. Flat fallback (guarded): legacy envParam/envParamValue flat lists — safe only
       when lengths match; mismatched lengths MUST NOT mis-zip.
    """

    # -----------------------------------------------------------------------
    # Test 1: mismatched flat lists must not mis-pair
    # -----------------------------------------------------------------------
    def test_mismatched_flat_lists_do_not_mispair(self):
        """2 params + 3 values: positional zip would pair precipitation with '30C'
        (temperature's second value). The guarded fallback must NOT do that.

        Expected guarded behavior: each param gets envParamValue=None when lengths
        differ (safe null rather than confident wrong pair).
        """
        curated = {
            "envParam": {"value": ["temperature", "precipitation"]},
            "envParamValue": {"value": ["20C", "30C", "500mm"]},
        }
        result = build_environment(curated)

        # Mismatched lengths trigger the guard: two entries (one per param),
        # each with envParamValue=None — no confident wrong pairing.
        assert len(result) == 2
        param_names = {e["envParam"] for e in result}
        assert param_names == {"temperature", "precipitation"}

        # The key assertion: "precipitation" must NOT be paired with "30C"
        # (which is unambiguously a temperature value in this fixture).
        for entry in result:
            if entry["envParam"] == "precipitation":
                assert entry["envParamValue"] is None, (
                    "precipitation was paired with a value that isn't unambiguously "
                    "precipitation's — the positional mis-zip is still happening"
                )
            if entry["envParam"] == "temperature":
                assert entry["envParamValue"] is None, (
                    "temperature value cannot be safely assigned when lengths differ"
                )

        # All emitted envParam keys must be present (composition guard).
        for entry in result:
            assert "envParam" in entry

    # -----------------------------------------------------------------------
    # Test 2: object form is preferred over flat lists
    # -----------------------------------------------------------------------
    def test_object_form_is_preferred(self):
        """When curated['environment'] is a list of dicts with envParam, use it
        directly and do NOT fall back to the flat lists (even if those exist).
        """
        curated = {
            "environment": [
                {"envParam": "drought treatment", "envParamValue": "well-watered", "envParamUnit": None},
                {"envParam": "drought treatment", "envParamValue": "drought", "envParamUnit": None},
            ],
            # Flat lists present but should be IGNORED when object form exists.
            "envParam": {"value": ["something_else"]},
            "envParamValue": {"value": ["wrong_value"]},
        }
        result = build_environment(curated)

        assert len(result) == 2
        assert result[0]["envParam"] == "drought treatment"
        assert result[0]["envParamValue"] == "well-watered"
        assert result[1]["envParam"] == "drought treatment"
        assert result[1]["envParamValue"] == "drought"

        # Flat list values must NOT appear.
        all_params = [e["envParam"] for e in result]
        all_values = [e.get("envParamValue") for e in result]
        assert "something_else" not in all_params
        assert "wrong_value" not in all_values

    # -----------------------------------------------------------------------
    # Test 3: equal-length flat lists still pair correctly (back-compat)
    # -----------------------------------------------------------------------
    def test_equal_length_flat_lists_still_pair(self):
        """When flat lists have equal length and no object form / factors,
        positional pairing is safe and must be preserved for back-compat.
        """
        curated = {
            "envParam": {"value": ["temperature", "precipitation"]},
            "envParamValue": {"value": ["20C", "500mm"]},
        }
        result = build_environment(curated)

        assert len(result) == 2
        # Order-preserving positional pairing.
        assert result[0]["envParam"] == "temperature"
        assert result[0]["envParamValue"] == "20C"
        assert result[1]["envParam"] == "precipitation"
        assert result[1]["envParamValue"] == "500mm"

    # -----------------------------------------------------------------------
    # Test 4: derive from experimental_factors when no flat lists / object form
    # -----------------------------------------------------------------------
    def test_derive_from_factors(self):
        """curated with experimental_factors[env] and NO flat lists / object form:
        the builder should derive one object per (factor, value) pair.
        Factor keys: expeFactorType, expeFactorDesc, expeFactorValues (from schema).
        """
        curated = {
            "experimental_factors": [
                {
                    "expeFactorType": "environment",
                    "expeFactorDesc": "temperature",
                    "expeFactorValues": ["20C", "30C"],
                },
                {
                    # Non-environment factor — must be ignored.
                    "expeFactorType": "genotype",
                    "expeFactorDesc": "genotype",
                    "expeFactorValues": ["wild-type", "mutant"],
                },
            ]
        }
        result = build_environment(curated)

        assert len(result) == 2, f"Expected 2 (one per value of temperature factor), got {len(result)}: {result}"
        assert result[0]["envParam"] == "temperature"
        assert result[0]["envParamValue"] == "20C"
        assert result[1]["envParam"] == "temperature"
        assert result[1]["envParamValue"] == "30C"

        # Non-environment factor values must NOT appear.
        all_params = [e["envParam"] for e in result]
        assert "genotype" not in all_params

        # envParam key must be present in each entry (composition guard for
        # _environment_has_real_entries check).
        for entry in result:
            assert "envParam" in entry


class TestObservationUnitFieldCasing:
    """Obsunit-derived OUs must read the camelCase keys the obsunit LLM model
    (ObservationUnitRow in llm.py) actually emits — obsUnitType / obsUnitDescription /
    totalCount / identifierPattern / spatialDistribution. The original reader used
    snake_case keys that never exist, silently nulling all 5 fields (hit guerra/nagle,
    the studies that fall back to obsunit-derived OUs)."""

    def test_camelcase_obsunit_row_populates_all_five_fields(self):
        # Shape exactly as run_stage2_5 writes it (model_dump of ObservationUnitRow).
        obsunit_data = {
            "observation_units": [
                {
                    "obsUnitType": "clone",
                    "obsUnitDescription": "clonal trial, one ramet per clone",
                    "totalCount": 461,
                    "identifierPattern": "PROV-###",
                    "spatialDistribution": ["California clonal trial"],
                    "evidence_text": "461 clones from 101 provenances",
                    "confidence": "High",
                    "notes": "ramets per clone not specified",
                }
            ]
        }
        units = build_observation_units(obsunit_data)
        assert len(units) == 1
        u = units[0]
        assert u["observationUnitType"] == "clone"
        assert u["observationUnitDescription"] == "clonal trial, one ramet per clone"
        assert u["totalCount"] == 461
        assert u["identifierPattern"] == "PROV-###"
        assert u["spatialDistribution"] == ["California clonal trial"]
        # carry-through (snake fields that already matched) still work
        assert u["evidence_text"] == "461 clones from 101 provenances"
        assert u["confidence"] == "High"

    def test_totalcount_zero_is_preserved_not_dropped(self):
        # 0 is a real grounded count, not "missing" — must survive the camelCase read.
        units = build_observation_units(
            {"observation_units": [{"obsUnitType": "plot", "totalCount": 0}]}
        )
        assert units[0]["totalCount"] == 0

    def test_legacy_snake_case_row_still_works(self):
        # Defensive: a legacy snake_case obsunit row (older outputs) must still map.
        units = build_observation_units(
            {
                "observation_units": [
                    {
                        "unit_type": "plot",
                        "unit_type_definition": "field plot",
                        "total_count": 12,
                        "identifier_pattern": "P-#",
                        "spatial_info": "block A",
                    }
                ]
            }
        )
        u = units[0]
        assert u["observationUnitType"] == "plot"
        assert u["observationUnitDescription"] == "field plot"
        assert u["totalCount"] == 12
        assert u["identifierPattern"] == "P-#"
        assert u["spatialDistribution"] == "block A"


class TestBiologicalMaterialSourceUnwrap:
    """The study LLM emits materialSourceInstName in the wrapped {"value": X} form.
    build_biological_materials must unwrap it to a plain string (joining list values),
    not copy the dict through into materialSourceId — a raw dict both mis-serialises
    the field AND crashes the F6a relink pass (regex.search on a dict). 6 of 7 corpus
    studies (all but evans) emit this wrapped form."""

    def test_wrapped_string_value_is_unwrapped(self):
        bms = build_biological_materials(
            {
                "Scientific Name": {"value": "Populus trichocarpa"},
                "materialSourceInstName": {"value": "GreenWood Resources"},
            }
        )
        assert bms[0]["materialSourceId"] == "GreenWood Resources"
        assert isinstance(bms[0]["materialSourceId"], str)

    def test_wrapped_list_value_is_joined_to_string(self):
        # geraldes-2013: the LLM put a list of institutions under .value.
        bms = build_biological_materials(
            {
                "Scientific Name": {"value": "Populus trichocarpa"},
                "materialSourceInstName": {"value": ["UBC Botanical Garden", "ORNL"]},
            }
        )
        assert bms[0]["materialSourceId"] == "UBC Botanical Garden; ORNL"

    def test_plain_string_passthrough(self):
        bms = build_biological_materials(
            {"Scientific Name": {"value": "Populus trichocarpa"}, "materialSourceInstName": "X"}
        )
        assert bms[0]["materialSourceId"] == "X"

    def test_absent_source_stays_none(self):
        bms = build_biological_materials({"Scientific Name": {"value": "Populus trichocarpa"}})
        assert bms[0]["materialSourceId"] is None


class TestRelinkRobustToNonStringFields:
    """Defense-in-depth: relink_observations_from_excerpt must never crash the whole
    skeleton when a BM source field (or an observation excerpt) is a non-string
    (dict/list) — it should skip such values rather than raise."""

    def test_dict_valued_bm_source_field_does_not_crash(self):
        notes = []
        bms = [
            {
                "biologicalMaterialId": "BM_001",
                "materialSourceId": {"value": "GreenWood Resources"},  # un-fixed wrapped form
                "materialSourceAccessionNumber": None,
            }
        ]
        obs = [{"obsUnitId": None, "sampleId": None, "biologicalMaterialId": None,
                "raw_row_excerpt": "Geno=BESC-1"}]
        n = relink_observations_from_excerpt(obs, bms, notes)  # must not raise
        assert isinstance(n, int)

    def test_list_valued_bm_source_field_does_not_crash(self):
        notes = []
        bms = [{"biologicalMaterialId": "BM_001", "materialSourceId": ["UBC", "ORNL"],
                "materialSourceAccessionNumber": None}]
        obs = [{"obsUnitId": None, "sampleId": None, "biologicalMaterialId": None,
                "raw_row_excerpt": "BESC-1"}]
        assert isinstance(relink_observations_from_excerpt(obs, bms, notes), int)

    def test_dict_valued_excerpt_does_not_crash(self):
        notes = []
        bms = [{"biologicalMaterialId": "BESC-1", "materialSourceId": None,
                "materialSourceAccessionNumber": None}]
        obs = [{"obsUnitId": None, "sampleId": None, "biologicalMaterialId": None,
                "raw_row_excerpt": {"value": "BESC-1"}}]  # excerpt is a dict
        assert isinstance(relink_observations_from_excerpt(obs, bms, notes), int)


class TestLoadStage2DoesNotRewrapMaterialSourceFields:
    """Root cause of the materialSourceId dict crash.

    load_stage2 writes five fields unwrapped in the "material source" block, then
    a later generic pass-through loop lists the SAME five fields and rewraps them
    as {"value": X}. The second write wins, so every consumer downstream sees a
    dict where a scalar is declared. build_biological_materials' _field_value()
    unwrap rescues materialSourceId only — latitude/longitude/altitude are read
    raw at skeleton.py:479-481 and still receive the dict.

    Fixing this at the source is what keeps a *new* consumer from re-hitting it.
    """

    FIELDS = (
        "materialSourceInstName",
        "materialSourceDesc",
        "biologicalMaterialLatitude",
        "biologicalMaterialLongitude",
        "biologicalMaterialAltitude",
    )

    def _write(self, tmp_path, study_metadata):
        p = tmp_path / "study.json"
        p.write_text(json.dumps({"study_metadata": study_metadata}), encoding="utf-8")
        return p

    def test_material_source_fields_are_scalars_not_wrapped_dicts(self, tmp_path):
        sm = {
            "materialSourceInstName": {"value": "GreenWood Resources"},
            "materialSourceDesc": {"value": "commercial poplar nursery"},
            "biologicalMaterialLatitude": {"value": 45.52},
            "biologicalMaterialLongitude": {"value": -122.68},
            "biologicalMaterialAltitude": {"value": 15},
        }
        normed = load_stage2(self._write(tmp_path, sm))
        for field in self.FIELDS:
            assert not isinstance(normed.get(field), dict), (
                f"{field} was re-wrapped as a dict by the pass-through loop; "
                f"got {normed.get(field)!r}"
            )

    def test_unwrapped_values_survive_with_their_types(self, tmp_path):
        sm = {
            "materialSourceInstName": {"value": "GreenWood Resources"},
            "biologicalMaterialLatitude": {"value": 45.52},
            "biologicalMaterialAltitude": {"value": 15},
        }
        normed = load_stage2(self._write(tmp_path, sm))
        assert normed["materialSourceInstName"] == "GreenWood Resources"
        assert normed["biologicalMaterialLatitude"] == 45.52
        assert normed["biologicalMaterialAltitude"] == 15

    def test_bm_latlong_reach_build_biological_materials_as_scalars(self, tmp_path):
        """End-to-end: the dict must not land in the numeric BM coordinate fields."""
        sm = {
            "organism": {"value": "Populus trichocarpa"},
            "materialSourceInstName": {"value": "GreenWood Resources"},
            "biologicalMaterialLatitude": {"value": 45.52},
            "biologicalMaterialLongitude": {"value": -122.68},
        }
        normed = load_stage2(self._write(tmp_path, sm))
        bms = build_biological_materials(normed)
        assert bms, "expected at least one biological material row"
        for key in ("latitude", "longitude", "materialSourceId"):
            assert not isinstance(bms[0].get(key), dict), (
                f"biological_materials[0][{key!r}] is a dict: {bms[0].get(key)!r}"
            )

    def test_absent_fields_stay_absent(self, tmp_path):
        normed = load_stage2(self._write(tmp_path, {"organism": {"value": "Populus"}}))
        for field in self.FIELDS:
            assert normed.get(field) is None


class TestTaxonomyBackfillFromStudyMetadata:
    """BM rows often lack organism, so the local-lookup backfill had nothing to key on.

    The file-enrichment subagent populates per-row organism inconsistently — it did
    so for mckown-2013/-2017/-2018 but left it null for geraldes-2013/-2014,
    jordan-2017, bezemer-2016 and others. The study stage always knows the organism
    (llm_study.json carries "Populus trichocarpa"), so it is the natural fallback.

    Ambiguity must NOT be resolved by guessing: mckown-2017's study organism is
    ['Populus trichocarpa', 'Populus balsamifera'] and stamping either one across
    every row would invent data.
    """

    def test_study_organism_backfills_rows_that_lack_one(self):
        bms = [{"biologicalMaterialId": "A"}, {"biologicalMaterialId": "B"}]
        n = backfill_ncbi_taxonomy_ids(bms, study_organism="Populus trichocarpa")
        assert n == 2
        assert all(b["ncbiTaxonomyId"] == "3694" for b in bms)

    def test_row_level_organism_wins_over_study_level(self):
        bms = [{"biologicalMaterialId": "A", "organism": "Populus balsamifera"}]
        backfill_ncbi_taxonomy_ids(bms, study_organism="Populus trichocarpa")
        assert bms[0]["ncbiTaxonomyId"] == "73824"

    def test_existing_taxid_is_never_overwritten(self):
        bms = [{"biologicalMaterialId": "A", "ncbiTaxonomyId": "999"}]
        assert backfill_ncbi_taxonomy_ids(bms, study_organism="Populus trichocarpa") == 0
        assert bms[0]["ncbiTaxonomyId"] == "999"

    def test_ambiguous_multi_organism_study_does_not_backfill(self):
        """mckown-2017: two focal species — stamping one across all rows invents data."""
        bms = [{"biologicalMaterialId": "A"}]
        n = backfill_ncbi_taxonomy_ids(
            bms, study_organism=["Populus trichocarpa", "Populus balsamifera"])
        assert n == 0
        assert bms[0].get("ncbiTaxonomyId") is None

    def test_unknown_organism_stays_none(self):
        bms = [{"biologicalMaterialId": "A"}]
        assert backfill_ncbi_taxonomy_ids(bms, study_organism="Nothingus fakus") == 0
        assert bms[0].get("ncbiTaxonomyId") is None

    def test_no_study_organism_is_the_old_behaviour(self):
        bms = [{"biologicalMaterialId": "A", "organism": "Populus trichocarpa"}]
        assert backfill_ncbi_taxonomy_ids(bms) == 1
        assert bms[0]["ncbiTaxonomyId"] == "3694"

    def test_hybrid_cross_notation_is_not_resolved_to_one_parent(self):
        """resende-2017 is E. grandis x E. urophylla — neither parent's taxid is correct."""
        bms = [{"biologicalMaterialId": "A"}]
        n = backfill_ncbi_taxonomy_ids(
            bms, study_organism="Eucalyptus grandis × Eucalyptus urophylla")
        assert n == 0, "a hybrid must not be collapsed to one parent species"


class TestEucalyptusTaxidsPresent:
    """Verified against NCBI eutils (throttled); Populus trichocarpa cross-checked
    against the pre-existing table entry, which agreed at 3694."""

    def test_corpus_eucalyptus_species_resolve(self):
        for name, expected in [("Eucalyptus caesia", "592793"),
                               ("Eucalyptus moluccana", "468242"),
                               ("Eucalyptus microcarpa", "648813"),
                               ("Eucalyptus grandis", "71139"),
                               ("Eucalyptus urophylla", "99020")]:
            bms = [{"biologicalMaterialId": "A", "organism": name}]
            backfill_ncbi_taxonomy_ids(bms)
            assert bms[0].get("ncbiTaxonomyId") == expected, name


class TestTaxonomyBackfillWiring:
    """The function-level tests above passed while the WIRING was still broken.

    build_miappe_skeleton read curated["organism"], but load_stage2 stores the
    organism under "_organism_id" (a misnomer — it holds the name, not an ID), so
    the fallback silently received None for every study. Assert the key contract
    directly, since a unit test of the function cannot catch a wrong key.
    """

    def test_load_stage2_exposes_organism_under_the_key_the_skeleton_reads(self, tmp_path):
        p = tmp_path / "study.json"
        p.write_text(json.dumps({"study_metadata": {
            "organism": {"value": "Populus trichocarpa"},
            "genus": {"value": "Populus"},
            "species": {"value": "trichocarpa"},
        }}), encoding="utf-8")
        curated = load_stage2(p)
        assert curated.get("_organism_id") == "Populus trichocarpa"

    def test_end_to_end_rows_without_organism_get_a_taxid(self, tmp_path):
        """The full path: study JSON -> load_stage2 -> backfill -> taxid on rows."""
        p = tmp_path / "study.json"
        p.write_text(json.dumps({"study_metadata": {
            "organism": {"value": "Eucalyptus caesia"},
        }}), encoding="utf-8")
        curated = load_stage2(p)
        bms = [{"biologicalMaterialId": "A"}, {"biologicalMaterialId": "B"}]
        backfill_ncbi_taxonomy_ids(bms, study_organism=curated.get("_organism_id"))
        assert [b.get("ncbiTaxonomyId") for b in bms] == ["592793", "592793"]

    def test_semicolon_joined_multi_organism_is_rejected(self):
        """_field_value joins a list with '; ' — mckown-2017 arrives as a string."""
        bms = [{"biologicalMaterialId": "A"}]
        n = backfill_ncbi_taxonomy_ids(
            bms, study_organism="Populus trichocarpa; Populus balsamifera")
        assert n == 0 and bms[0].get("ncbiTaxonomyId") is None
