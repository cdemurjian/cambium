"""Coercion + alias regression tests for harness/pipeline/file_enrichment_models.py.

Each test exercises a vocabulary or shape that was historically emitted by a
harness subagent and would have failed Pydantic validation without the
coercions added in commits 9196f25 / a1ef1f2 / 0ef3038. Treat this file as
the canonical contract for the model's behaviour on imperfect subagent output.
"""

import pytest

from harness.pipeline.file_enrichment_models import (
    AnalyticalSummaryRow,
    BiologicalMaterialRow,
    FileEnrichmentOutput,
    ObservationRow,
    ObservedVariableRow,
)


class TestValueTypeAliases:
    """Original (pre-Phase-2) + Phase-2 additions to _VALUE_TYPE_ALIASES."""

    @pytest.mark.parametrize("raw,expected", [
        ("categorical", "nominal"),
        ("Category", "nominal"),
        ("STRING", "text"),
        ("number", "numeric"),
        ("integer", "numeric"),
        ("numerical", "numeric"),
        ("Numerical", "numeric"),
        ("BLUP", "numeric"),
        ("p-value", "numeric"),
        ("p_wald", "numeric"),
        ("continuous", "numeric"),
        ("decimal", "numeric"),
        ("estimate", "numeric"),
        ("Qst", "numeric"),
        ("FST", "numeric"),
        ("SPA", "numeric"),
        ("iHS", "numeric"),
        ("Bayes Factor / Spearman rho", "numeric"),
        ("group mean / ANOVA", "numeric"),
        ("composite", "text"),
        ("tree topology", "text"),
        ("categorical/tree", "text"),
    ])
    def test_value_type_alias_maps_correctly(self, raw, expected):
        row = AnalyticalSummaryRow(valueType=raw)
        assert row.valueType == expected, f"{raw!r} -> {row.valueType!r}, expected {expected!r}"


class TestSummaryTypeAliases:
    """Original + Phase-2 additions to _SUMMARY_TYPE_ALIASES."""

    @pytest.mark.parametrize("raw,expected", [
        ("GWAS", "gwas_summary"),
        ("gwas_anything_prefix", "gwas_summary"),
        ("Qst_summary", "population_statistic"),
        ("association", "association_summary"),
        ("marker", "marker_summary"),
        ("Qst", "population_statistic"),
        ("FST_window", "population_statistic"),
        ("Bayenv_climate_association", "association_summary"),
        ("chromosome_GWAS_SNP_count_single_marker", "gwas_summary"),
        ("pathway_gene_GWAS_hit_summary", "gene_level_summary"),
        ("pathway_gene_association", "gene_level_summary"),
        ("pathway_gene_association_total", "gene_level_summary"),
        ("pathway_gene_snp_count", "gene_level_summary"),
        ("phylogenetic_result", "other"),
        ("phylogenetic_tree", "other"),
        ("genomic_region_size", "other"),
        ("selection_scan_threshold", "population_statistic"),
    ])
    def test_summary_type_alias_maps_correctly(self, raw, expected):
        row = AnalyticalSummaryRow(summaryType=raw)
        assert row.summaryType == expected


class TestUnknownValueFallback:
    """Unknown values must fall through to the canonical Literal, not raise."""

    def test_unknown_value_type_falls_to_text(self):
        row = ObservationRow(valueType="totally_invented_type_name")
        assert row.valueType == "text"

    def test_unknown_summary_type_falls_to_other(self):
        row = AnalyticalSummaryRow(summaryType="totally_invented_summary")
        assert row.summaryType == "other"

    def test_unknown_value_type_in_analytical_summary_falls_to_text(self):
        row = AnalyticalSummaryRow(valueType="some_genotype_call_form")
        assert row.valueType == "text"


class TestStringFieldCoercion:
    """Dict / list values in declared-string fields must serialize to JSON."""

    def test_dict_context_serializes_to_json_string(self):
        row = AnalyticalSummaryRow(
            context={"start": "276664", "end": "300000", "chr": "15"}
        )
        assert isinstance(row.context, str)
        assert '"start"' in row.context
        assert '"276664"' in row.context

    def test_list_raw_row_excerpt_serializes_to_json_string(self):
        row = AnalyticalSummaryRow(raw_row_excerpt=["ch6", "9520"])
        assert isinstance(row.raw_row_excerpt, str)
        assert '"ch6"' in row.raw_row_excerpt

    def test_string_field_passes_through(self):
        row = AnalyticalSummaryRow(context="already a string")
        assert row.context == "already a string"

    def test_none_field_passes_through(self):
        row = AnalyticalSummaryRow()
        assert row.context is None


class TestListFieldCoercion:
    """Single string / None values for declared-list fields must wrap, not raise."""

    def test_string_to_single_element_list_for_source_columns(self):
        ov = ObservedVariableRow(source_columns="numeric")
        assert ov.source_columns == ["numeric"]

    def test_none_to_empty_list(self):
        ov = ObservedVariableRow(source_columns=None)
        assert ov.source_columns == []

    def test_list_passes_through(self):
        ov = ObservedVariableRow(source_columns=["a", "b"])
        assert ov.source_columns == ["a", "b"]


class TestRealWorldEdgeCases:
    """Vocabulary values seen in production runs that previously broke."""

    def test_diploid_genotype_value_type(self):
        # gpt-5.5 suarez emitted this in observations.valueType — falls back to "text".
        row = ObservationRow(valueType="diploid genotype")
        assert row.valueType == "text"

    def test_alpha_polymorphism_substitution_input(self):
        # gpt-5.5 suarez emitted this in analytical_summaries.summaryType — falls back to "other".
        row = AnalyticalSummaryRow(summaryType="alpha / polymorphism-substitution input")
        assert row.summaryType == "other"


class TestAuditLinkingExpectations:
    """The relaxed audit_linking_expectations validator (Phase 2 fix) must
    raise on real orphans but NOT on legitimate sample-only outputs."""

    def test_orphan_observation_raises(self):
        with pytest.raises(Exception, match="have no obsUnitId"):
            FileEnrichmentOutput(
                biological_materials=[],
                observation_units=[],
                samples=[],
                observed_variables=[],
                data_files=[],
                observations=[{"observationId": "x", "value": 1}],
                analytical_summaries=[],
                linkage_notes=[],
                unresolved_questions=[],
            )

    def test_samples_present_zero_observations_does_NOT_raise(self):
        # Phase 2 softened this — DNA samples don't need observation links.
        out = FileEnrichmentOutput(
            biological_materials=[],
            observation_units=[],
            samples=[{"sampleId": "s1"}],
            observed_variables=[],
            data_files=[],
            observations=[],
            analytical_summaries=[],
            linkage_notes=[],
            unresolved_questions=[],
        )
        assert len(out.samples) == 1


class TestBiologicalMaterialSourceCoordinates:
    """M16 — verify materialSourceLatitude/Longitude/Altitude are accepted."""

    def test_material_source_coords_roundtrip(self):
        row = BiologicalMaterialRow(
            biologicalMaterialId="BM_001",
            materialSourceLatitude=39.067,
            materialSourceLongitude=-8.73,
            materialSourceAltitude=10.0,
        )
        assert row.materialSourceLatitude == 39.067
        assert row.materialSourceLongitude == -8.73
        assert row.materialSourceAltitude == 10.0

    def test_material_source_coords_accept_strings(self):
        """The pipeline allows string-typed coordinates for cases where the
        LLM emits the value with a unit suffix or as a non-parseable string."""
        row = BiologicalMaterialRow(
            biologicalMaterialId="BM_001",
            materialSourceLatitude="39.067 N",
            materialSourceLongitude="-8.73 W",
            materialSourceAltitude="10 m",
        )
        assert row.materialSourceLatitude == "39.067 N"

    def test_material_source_coords_default_none(self):
        row = BiologicalMaterialRow(biologicalMaterialId="BM_001")
        assert row.materialSourceLatitude is None
        assert row.materialSourceLongitude is None
        assert row.materialSourceAltitude is None


class TestNarrativeAnchorChain:
    """M17 — verify narrative_anchor_chain list field is accepted + coerced."""

    def test_anchor_chain_accepts_list(self):
        ov = ObservedVariableRow(
            variableId="V_test",
            narrative_anchor_chain=["intermediate_anchor", "final_anchor"],
        )
        assert ov.narrative_anchor_chain == ["intermediate_anchor", "final_anchor"]

    def test_anchor_chain_coerces_string_to_single_element_list(self):
        ov = ObservedVariableRow(
            variableId="V_test",
            narrative_anchor_chain="single_anchor",
        )
        assert ov.narrative_anchor_chain == ["single_anchor"]

    def test_anchor_chain_default_empty_list(self):
        ov = ObservedVariableRow(variableId="V_test")
        assert ov.narrative_anchor_chain == []

    def test_anchor_chain_accepts_none(self):
        ov = ObservedVariableRow(
            variableId="V_test",
            narrative_anchor_chain=None,
        )
        assert ov.narrative_anchor_chain == []
