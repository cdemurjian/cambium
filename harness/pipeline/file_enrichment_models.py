from __future__ import annotations

import json
from typing import List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


Confidence = Literal["High", "Medium", "Low"]


def _coerce_string_field(value):
    """Coerce dict/list values to a JSON string so model_validate doesn't raise.

    Harness subagents (notably codex gpt-5.5) sometimes emit structured
    objects (dicts, lists) in fields the schema declares as Optional[str] —
    e.g. analytical_summaries[i].raw_row_excerpt as a {'row_values': [...]}
    dict, or context as a {'start': ..., 'end': ..., 'file': ...} block.
    The information is real evidence and should be preserved as text rather
    than dropped or raised on.
    """
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            return str(value)
    return value


def _coerce_list_field(value):
    """Coerce a non-list value into a single-element list.

    Subagents (notably codex gpt-5.5) sometimes emit a single string in a
    field the schema declares as List[str] — e.g. source_columns: 'numeric'
    instead of source_columns: ['numeric']. Wrap it rather than raise.
    """
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [value] if value else []
    # dict or scalar — coerce to string and wrap
    return [str(value)]


# Shared alias maps for Literal-valued fields. Harness subagents emit
# domain-natural value-type and summary-type labels (e.g. "BLUP", "p-value",
# "Qst", "GWAS_single_marker_association") that don't match the controlled
# Literal sets directly. These aliases coerce subagent emissions to the
# canonical controlled vocabulary at validation time.
#
# Belt-and-suspenders strategy:
#   1. The alias maps cover KNOWN-good domain variants and route them to a
#      specific canonical Literal (e.g. "p-value" -> "numeric").
#   2. For any other unknown value, the normalize functions fall back to a
#      catch-all canonical Literal ("other" for summaryType, "text" for
#      valueType) rather than raising a ValidationError. The original
#      free-text value is NOT preserved at this point — that's a Phase 3
#      job (add a sibling `*_raw` field for evidence preservation). For now
#      the priority is "don't crash on new papers."
_VALUE_TYPE_VALID = {"numeric", "ordinal", "nominal", "date", "text", "boolean"}
_VALUE_TYPE_FALLBACK = "text"

_SUMMARY_TYPE_VALID = {"gwas_summary", "association_summary", "population_statistic",
                       "gene_level_summary", "marker_summary", "other"}
_SUMMARY_TYPE_FALLBACK = "other"

_VALUE_TYPE_ALIASES: dict[str, str] = {
    # Original aliases (pre-Phase 2)
    "categorical": "nominal",
    "category": "nominal",
    "string": "text",
    "number": "numeric",
    "numerical": "numeric",
    "integer": "numeric",
    # Statistical-result labels with numeric storage:
    "blup": "numeric",
    "p-value": "numeric",
    "p_wald": "numeric",
    "continuous": "numeric",
    "decimal": "numeric",
    "estimate": "numeric",
    "qst": "numeric",
    "fst": "numeric",
    "spa": "numeric",
    "ihs": "numeric",
    "bayes factor / spearman rho": "numeric",
    "group mean / anova": "numeric",
    # Phase 2 follow-up additions:
    "composite": "text",  # composite statistical outputs (mixed numeric+categorical)
    # Non-numeric statistical outputs:
    "tree topology": "text",
    "categorical/tree": "text",  # phylogenetic tree topology labels
}

_SUMMARY_TYPE_ALIASES: dict[str, str] = {
    # Original aliases (pre-Phase 2)
    "gwas": "gwas_summary",
    "qst_summary": "population_statistic",
    "pairwise_linkage_disequilibrium": "population_statistic",
    "association": "association_summary",
    "population_stat": "population_statistic",
    "population_genetic_window_summary": "population_statistic",
    "gene_summary": "gene_level_summary",
    "gene_level_selection_summary": "gene_level_summary",
    "gene_level_directional_selection_summary": "gene_level_summary",
    "marker": "marker_summary",
    # Population-genetics variants:
    "qst": "population_statistic",
    "fst_window": "population_statistic",
    "fst_window_genome_wide": "population_statistic",
    "spa_allele_cline": "population_statistic",
    "spa_window_genome_wide": "population_statistic",
    "ihs_window_genome_wide": "population_statistic",
    "ld_summary": "population_statistic",
    "population_genetic_statistic": "population_statistic",
    "local_ancestry_estimate": "population_statistic",
    "selection_coefficient": "population_statistic",
    # Phase 2 follow-up additions:
    "selection_scan_threshold": "population_statistic",  # significance threshold for selection scans
    # Association-style summaries:
    "bayenv_climate_association": "association_summary",
    "phenotypic_group_comparison": "association_summary",
    "gene_expression_group_comparison": "association_summary",
    # GWAS variants whose names don't start with "gwas_" so the prefix catch misses them:
    "chromosome_gwas_snp_count_single_marker": "gwas_summary",
    "chromosome_gwas_window_count_sliding_window": "gwas_summary",
    # Gene-level:
    "pathway_gene_gwas_hit_summary": "gene_level_summary",
    "pathway_gene_association": "gene_level_summary",
    "pathway_gene_association_total": "gene_level_summary",
    "pathway_gene_snp_count": "gene_level_summary",  # per-pathway gene SNP enumeration
    # Misc descriptive — route to the catch-all "other":
    "genomic_region_size": "other",
    "divergence_estimate": "other",
    "phylogenetic_result": "other",
    "phylogenetic_tree": "other",  # tree-shaped output, not a quantitative summary
}


class _BaseRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_file: Optional[str] = None
    source_sheet: Optional[str] = None
    row_number: Optional[Union[int, str]] = None
    evidence_text: Optional[str] = None
    confidence: Optional[Confidence] = None
    notes: Optional[str] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalize_confidence(cls, value):
        if isinstance(value, str):
            return value.capitalize()
        return value

    @field_validator("evidence_text", "notes", "source_file", "source_sheet", mode="before")
    @classmethod
    def coerce_text_field(cls, value):
        return _coerce_string_field(value)


class BiologicalMaterialRow(_BaseRow):
    biologicalMaterialId: Optional[str] = None
    biologicalMaterialExtId: List[str] = []
    organism: Optional[str] = None
    genus: Optional[str] = None
    species: Optional[str] = None
    infraspecificName: Optional[str] = None
    biologicalMaterialLatitude: Optional[Union[float, str]] = None
    biologicalMaterialLongitude: Optional[Union[float, str]] = None
    biologicalMaterialAltitude: Optional[Union[float, str]] = None
    biologicalMaterialPreprocessing: Optional[str] = None
    materialSourceId: Optional[str] = None
    materialSourceDoi: Optional[str] = None
    materialSourceAccNumber: Optional[str] = None
    materialSourceAccName: Optional[str] = None
    materialSourceInstCode: Optional[str] = None
    materialSourceInstName: Optional[str] = None
    materialSourceOtherIds: List[str] = []
    materialSourceLatitude: Optional[Union[float, str]] = None
    materialSourceLongitude: Optional[Union[float, str]] = None
    materialSourceAltitude: Optional[Union[float, str]] = None
    materialSourceDesc: Optional[str] = None
    linkedObservationUnitIds: List[str] = []
    linkedSampleIds: List[str] = []

    @field_validator("biologicalMaterialExtId", "materialSourceOtherIds",
                     "linkedObservationUnitIds", "linkedSampleIds", mode="before")
    @classmethod
    def coerce_list_fields(cls, value):
        return _coerce_list_field(value)


class ObservationUnitRow(_BaseRow):
    obsUnitId: Optional[str] = None
    obsUnitType: Optional[str] = None
    externalId: List[str] = []
    spatialDistribution: List[str] = []
    obsUnitFactorValue: List[str] = []
    linkedBiologicalMaterialIds: List[str] = []
    linkedSampleIds: List[str] = []
    linkedDataFiles: List[str] = []

    @field_validator("externalId", "spatialDistribution", "obsUnitFactorValue",
                     "linkedBiologicalMaterialIds", "linkedSampleIds", "linkedDataFiles",
                     mode="before")
    @classmethod
    def coerce_list_fields(cls, value):
        return _coerce_list_field(value)


class SampleRow(_BaseRow):
    sampleId: Optional[str] = None
    developmentStage: Optional[str] = None
    anatomicalEntity: Optional[str] = None
    sampleDesc: Optional[str] = None
    collectionDate: Optional[str] = None
    externalId: List[str] = []
    linkedObservationUnitIds: List[str] = []
    linkedBiologicalMaterialIds: List[str] = []
    linkedDataFiles: List[str] = []

    @field_validator("externalId", "linkedObservationUnitIds",
                     "linkedBiologicalMaterialIds", "linkedDataFiles", mode="before")
    @classmethod
    def coerce_list_fields(cls, value):
        return _coerce_list_field(value)


class ObservedVariableRow(_BaseRow):
    narrative_variableId: Optional[str] = None  # anchor ID from the study JSON; null when this OV is supplemental-only
    narrative_anchor_chain: List[str] = []  # M17: ordered list of intermediate anchors for multi-hop alignment auditing
    variableId: Optional[str] = None
    variableName: Optional[str] = None
    variableAccNumber: Optional[str] = None
    traitName: Optional[str] = None
    traitEntity: Optional[str] = None
    traitEntityAccessionNumber: Optional[str] = None
    traitCharacteristic: Optional[str] = None
    traitCharacteristicAccessionNumber: Optional[str] = None
    traitAccNumber: Optional[str] = None
    methodName: Optional[str] = None
    methodAccNumber: Optional[str] = None
    methodDesc: Optional[str] = None
    methodRef: Optional[str] = None
    scaleName: Optional[str] = None
    scaleAccNumber: Optional[str] = None
    timeScale: Optional[str] = None
    source_columns: List[str] = []
    linkedObservationUnitIds: List[str] = []
    linkedSampleIds: List[str] = []

    @field_validator("source_columns", "linkedObservationUnitIds", "linkedSampleIds",
                     "narrative_anchor_chain",  # M17
                     mode="before")
    @classmethod
    def coerce_list_fields(cls, value):
        return _coerce_list_field(value)


class DataFileRow(_BaseRow):
    dataFileLink: Optional[str] = None
    dataFileDesc: Optional[str] = None
    dataFileVersion: Optional[str] = None
    file_name: Optional[str] = None
    file_type: Optional[str] = None
    sheet_names: List[str] = []
    identifier_columns: List[str] = []
    grouping_columns: List[str] = []
    variable_columns: List[str] = []
    observation_count_estimate: Optional[Union[int, str]] = None

    @field_validator("sheet_names", "identifier_columns", "grouping_columns", "variable_columns",
                     mode="before")
    @classmethod
    def coerce_list_fields(cls, value):
        return _coerce_list_field(value)


class ObservationRow(_BaseRow):
    observationId: Optional[str] = None
    obsUnitId: Optional[str] = None
    sampleId: Optional[str] = None
    biologicalMaterialId: Optional[str] = None
    variableId: Optional[str] = None
    variableName: Optional[str] = None
    value: Optional[Union[str, int, float, bool]] = None
    valueUnit: Optional[str] = None
    valueType: Optional[Literal["numeric", "ordinal", "nominal", "date", "text", "boolean"]] = None
    timepoint: Optional[str] = None
    raw_row_excerpt: Optional[str] = None

    @field_validator("raw_row_excerpt", mode="before")
    @classmethod
    def coerce_excerpt(cls, value):
        return _coerce_string_field(value)

    @field_validator("valueType", mode="before")
    @classmethod
    def normalize_value_type(cls, value):
        if isinstance(value, str):
            normalized = value.strip().lower()
            mapped = _VALUE_TYPE_ALIASES.get(normalized, normalized)
            if mapped in _VALUE_TYPE_VALID:
                return mapped
            # Unknown value — fall back to the catch-all canonical Literal
            # rather than raising. Phase 2 follow-up.
            return _VALUE_TYPE_FALLBACK
        return value


class AnalyticalSummaryRow(_BaseRow):
    summaryType: Optional[Literal["gwas_summary", "association_summary", "population_statistic", "gene_level_summary", "marker_summary", "other"]] = None
    variableId: Optional[str] = None
    variableName: Optional[str] = None
    statisticName: Optional[str] = None
    entityType: Optional[str] = None
    entityId: Optional[str] = None
    context: Optional[str] = None
    value: Optional[Union[str, int, float, bool]] = None
    valueUnit: Optional[str] = None
    valueType: Optional[Literal["numeric", "ordinal", "nominal", "date", "text", "boolean"]] = None
    raw_row_excerpt: Optional[str] = None

    @field_validator("context", "raw_row_excerpt", mode="before")
    @classmethod
    def coerce_text_fields(cls, value):
        return _coerce_string_field(value)

    @field_validator("summaryType", mode="before")
    @classmethod
    def normalize_summary_type(cls, value):
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized.startswith("gwas_"):
                return "gwas_summary"
            mapped = _SUMMARY_TYPE_ALIASES.get(normalized, normalized)
            if mapped in _SUMMARY_TYPE_VALID:
                return mapped
            # Unknown value — fall back to the catch-all "other" rather than
            # raising. Preserves the categorical guarantee for downstream
            # consumers (always one of 6 Literals) while tolerating new
            # variants from papers we haven't seen. Phase 2 follow-up.
            return _SUMMARY_TYPE_FALLBACK
        return value

    @field_validator("valueType", mode="before")
    @classmethod
    def normalize_value_type(cls, value):
        if isinstance(value, str):
            normalized = value.strip().lower()
            mapped = _VALUE_TYPE_ALIASES.get(normalized, normalized)
            if mapped in _VALUE_TYPE_VALID:
                return mapped
            return _VALUE_TYPE_FALLBACK
        return value


class LinkageNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_file: Optional[str] = None
    source_sheet: Optional[str] = None
    note: str
    confidence: Optional[Confidence] = None
    # Alignment-trail fields (Phase 2): populated only when the note records an
    # observed_variables alignment decision; null for unrelated linkage notes.
    scope: Optional[str] = None
    narrative_anchor: Optional[str] = None
    supplemental_variableId: Optional[str] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalize_confidence(cls, value):
        if isinstance(value, str):
            return value.capitalize()
        return value


class UnresolvedQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_file: Optional[str] = None
    source_sheet: Optional[str] = None
    question: str
    evidence_text: Optional[str] = None
    confidence: Optional[Confidence] = None
    # Structured reference to a named-but-unfetched data deposit (P2 #7). Lets the
    # subagent point a missing answer at the specific deposit it likely lives in.
    deposit_id: Optional[str] = None
    deposit_type: Optional[str] = None
    deposit_url: Optional[str] = None
    resolved: Optional[bool] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalize_confidence(cls, value):
        if isinstance(value, str):
            return value.capitalize()
        return value


class FileEnrichmentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    biological_materials: List[BiologicalMaterialRow]
    observation_units: List[ObservationUnitRow]
    samples: List[SampleRow]
    observed_variables: List[ObservedVariableRow]
    data_files: List[DataFileRow]
    observations: List[ObservationRow]
    analytical_summaries: List[AnalyticalSummaryRow]
    linkage_notes: List[LinkageNote]
    unresolved_questions: List[UnresolvedQuestion]

    @model_validator(mode="after")
    def audit_linking_expectations(self):
        unlinked_observations = [
            row for row in self.observations
            if row.obsUnitId is None and row.sampleId is None and row.biologicalMaterialId is None
        ]
        if unlinked_observations:
            raise ValueError(
                f"{len(unlinked_observations)} observations have no obsUnitId, sampleId, or biologicalMaterialId; move summary-only rows to analytical_summaries"
            )
        # Note (Phase 2): the previous "samples present but no observations reference
        # sampleId" check was removed. Legitimate studies often separate physical samples
        # (e.g. DNA extractions for genotyping) from observations (e.g. field-measured
        # phenotypes attached to plants/genotypes), so the check fired false-positive
        # across all four trial studies. The harness's validate_file_enrichment_output
        # in llm_harness.py still surfaces this condition as a non-blocking warning.
        return self
