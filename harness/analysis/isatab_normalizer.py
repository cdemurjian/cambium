"""IntermediateGold → skeleton-shaped JSON normalizer.

See: docs/superpowers/specs/2026-05-25-gold-standard-phase2-design.md
"""
from __future__ import annotations

import datetime
import re
from typing import Any

from harness.analysis.isatab_variants import (
    BiologicalMaterial,
    IntermediateGold,
    ObservationUnit,
    ObservedVariable,
    Person,
    Sample,
    Study,
)


ENTITY_NAMESPACES = {"PO", "BTO", "EO", "CHEBI"}
CHARACTERISTIC_NAMESPACES = {"PATO", "TO"}


def _slugify(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower()
    return s or "unknown"


def _decompose_trait_curie(curie: str | None) -> dict[str, str]:
    """Split a CURIE like 'TO:0000207' into traitEntity/Characteristic field."""
    if not curie or ":" not in curie:
        return {}
    ns, _ = curie.split(":", 1)
    ns_upper = ns.strip().upper()
    if ns_upper in CHARACTERISTIC_NAMESPACES:
        return {"traitCharacteristicAccessionNumber": curie}
    if ns_upper in ENTITY_NAMESPACES:
        return {"traitEntityAccessionNumber": curie}
    if ns_upper.startswith("CO_"):
        return {"traitCharacteristicAccessionNumber": curie}
    return {"traitEntityAccessionNumber": curie}


def _person_to_skeleton(p: Person) -> dict[str, Any]:
    parts = [s for s in (p.first_name, p.mid_initials, p.last_name) if s]
    name = " ".join(parts) if parts else None
    out: dict[str, Any] = {}
    if name:
        out["personName"] = name
    if p.affiliation:
        out["personAffiliation"] = p.affiliation
    if p.roles:
        out["personRole"] = p.roles
    if p.orcid:
        out["personId"] = p.orcid
    if p.email:
        out["personEmail"] = p.email
    return out


def _bm_to_skeleton(m: BiologicalMaterial) -> dict[str, Any]:
    base_id = _slugify(" ".join(s for s in (m.genus, m.species, m.infraspecific_name) if s))
    out: dict[str, Any] = {"biologicalMaterialId": base_id or "unknown"}
    if m.organism:
        out["organism"] = m.organism
    if m.ncbi_taxonomy_id:
        out["ncbiTaxonomyId"] = m.ncbi_taxonomy_id
    if m.genus:
        out["genus"] = m.genus
    if m.species:
        out["species"] = m.species
    if m.infraspecific_name:
        out["infraspecificName"] = m.infraspecific_name
    if m.latitude is not None:
        out["latitude"] = m.latitude
    if m.longitude is not None:
        out["longitude"] = m.longitude
    if m.altitude is not None:
        out["altitude"] = m.altitude
    if m.material_source_id:
        out["materialSourceId"] = m.material_source_id
    if m.material_source_doi:
        out["materialSourceDoi"] = m.material_source_doi
    if m.notes:
        out["notes"] = m.notes
    return out


def _ou_to_skeleton(ou: ObservationUnit) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if ou.identifier:
        out["observationUnitId"] = ou.identifier
    if ou.type:
        out["observationUnitType"] = ou.type
    if ou.description:
        out["observationUnitDescription"] = ou.description
    if ou.external_id:
        out["externalId"] = ou.external_id
    if ou.factor_values:
        out["factorValues"] = ou.factor_values
    if ou.spatial_distribution:
        out["spatialDistribution"] = ou.spatial_distribution
    return out


def _sample_to_skeleton(s: Sample) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if s.anatomical_entity:
        out["anatomicalEntity"] = s.anatomical_entity
        out["sampleId"] = _slugify(s.anatomical_entity)
    if s.anatomical_entity_accession:
        out["anatomicalEntityAccession"] = s.anatomical_entity_accession
    if s.sample_type:
        out["sampleType"] = s.sample_type
    if s.development_stage:
        out["developmentStage"] = s.development_stage
    return out


def _ov_to_skeleton(v: ObservedVariable) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if v.variable_name:
        out["variableName"] = v.variable_name
        out["variableId"] = _slugify(v.variable_name)
    if v.variable_db_id:
        out["variableId"] = v.variable_db_id
    if v.method_name:
        out["methodName"] = v.method_name
    if v.method_desc:
        out["methodDesc"] = v.method_desc
    if v.scale_name:
        out["scaleName"] = v.scale_name
    if v.scale_type:
        out["scaleType"] = v.scale_type
    if v.trait_entity:
        out["traitEntity"] = v.trait_entity
    if v.trait_characteristic:
        out["traitCharacteristic"] = v.trait_characteristic
    out.update(_decompose_trait_curie(v.trait_accession))
    return out


def _study_metadata_from_intermediate(g: IntermediateGold) -> dict[str, Any]:
    sm: dict[str, Any] = {}
    if not g.studies:
        return sm
    s = g.studies[0]
    if s.title:
        sm["studyTitle"] = s.title
    if s.description:
        sm["studyDescription"] = s.description
    if s.start_date:
        sm["studyStartDate"] = s.start_date
    if s.end_date:
        sm["studyEndDate"] = s.end_date
    if s.country:
        sm["locationCountry"] = [s.country] if isinstance(s.country, str) else s.country
    if s.experimental_site:
        sm["siteName"] = s.experimental_site
    if s.latitude is not None:
        sm["locationLatitude"] = s.latitude
    if s.longitude is not None:
        sm["locationLongitude"] = s.longitude
    if s.design_type:
        sm["expeDesignType"] = s.design_type
    if s.design_type_accession:
        sm["expeDesignTypeAccession"] = s.design_type_accession
    if s.observation_unit_level_hierarchy:
        sm["obsUnitLevelHierarchy"] = s.observation_unit_level_hierarchy
    if s.observation_unit_description:
        sm["obsUnitDesc"] = s.observation_unit_description
    if s.growth_facility_desc:
        sm["growthFacilityDesc"] = s.growth_facility_desc
    if s.growth_facility_type:
        sm["growthFacilityType"] = s.growth_facility_type
    if s.contact_institution:
        sm["contactInst"] = s.contact_institution
    if g.biological_materials:
        bm = g.biological_materials[0]
        if bm.organism:
            sm["organism"] = bm.organism
        if bm.genus:
            sm["genus"] = bm.genus
        if bm.species:
            sm["species"] = bm.species
        if bm.ncbi_taxonomy_id:
            sm["ncbiTaxonomyId"] = bm.ncbi_taxonomy_id
    return sm


def _investigation_from_intermediate(g: IntermediateGold) -> dict[str, Any]:
    inv: dict[str, Any] = {}
    if g.investigation_title:
        inv["investigationTitle"] = g.investigation_title
    if g.investigation_description:
        inv["investigationDescription"] = g.investigation_description
    if g.publications:
        doi = next((p.doi for p in g.publications if p.doi and p.doi.lower() != "na"), None)
        if doi:
            inv["associatedPublication"] = doi
    if g.submission_date:
        inv["submissionDate"] = g.submission_date
    if g.public_release_date:
        inv["publicReleaseDate"] = g.public_release_date
    if g.license:
        inv["license"] = g.license
    if g.miappe_version:
        inv["miappeVersion"] = g.miappe_version
    return inv


def _environment_from_intermediate(g: IntermediateGold) -> list[dict[str, Any]]:
    out = []
    for ep in g.environment_params:
        rec = {}
        if ep.name:
            rec["envParam"] = ep.name
        if ep.value:
            rec["envParamValue"] = ep.value
        if ep.unit:
            rec["unit"] = ep.unit
        if rec:
            out.append(rec)
    return out


def _experimental_design_from_intermediate(g: IntermediateGold) -> dict[str, Any]:
    if not g.studies or not g.studies[0].design_type:
        return {}
    s = g.studies[0]
    out: dict[str, Any] = {}
    if s.design_type:
        out["expeDesignType"] = s.design_type
    if s.design_type_accession:
        out["expeDesignTypeAccession"] = s.design_type_accession
    if s.observation_unit_level_hierarchy:
        out["obsUnitLevelHierarchy"] = s.observation_unit_level_hierarchy
    if s.factor_names:
        out["factors"] = s.factor_names
    return out


def normalize(intermediate: IntermediateGold, study_id: str) -> dict[str, Any]:
    """Map IntermediateGold to skeleton-shaped JSON."""
    return {
        "document_id": study_id,
        "annotator": "isa_tab_derived",
        "annotation_date": datetime.date.today().isoformat(),
        "source_variant": intermediate.source_variant.value,
        "investigation": _investigation_from_intermediate(intermediate),
        "study_metadata": _study_metadata_from_intermediate(intermediate),
        "persons": [_person_to_skeleton(p) for p in intermediate.persons],
        "biological_materials": [_bm_to_skeleton(m) for m in intermediate.biological_materials],
        "environment": _environment_from_intermediate(intermediate),
        "observation_units": [_ou_to_skeleton(o) for o in intermediate.observation_units],
        "samples": [_sample_to_skeleton(s) for s in intermediate.samples],
        "observed_variables": [_ov_to_skeleton(v) for v in intermediate.observed_variables],
        "experimental_design": _experimental_design_from_intermediate(intermediate),
    }


def validate_against_pydantic(out: dict[str, Any]) -> list[str]:
    """Run a best-effort Pydantic-shape check on a normalized gold dict.

    Returns a list of warning strings (empty if no issues). Doesn't raise.
    Intended for diagnostic use by the orchestrator / LLM review.
    """
    warnings: list[str] = []
    try:
        from harness.pipeline.file_enrichment_models import (
            BiologicalMaterialRow, ObservationUnitRow, SampleRow, ObservedVariableRow,
        )
    except ImportError:
        return ["pydantic models not importable; skipped validation"]

    section_models = [
        ("biological_materials", BiologicalMaterialRow),
        ("observation_units", ObservationUnitRow),
        ("samples", SampleRow),
        ("observed_variables", ObservedVariableRow),
    ]
    for section, model in section_models:
        for i, row in enumerate(out.get(section, [])):
            try:
                model.model_construct(**{k: v for k, v in row.items() if k in model.model_fields})
            except Exception as exc:
                warnings.append(f"{section}[{i}]: {type(exc).__name__}: {exc}")
    return warnings
