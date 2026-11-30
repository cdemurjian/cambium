from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List
import sys

try:
    from .config import RESOURCES_DIR
except ImportError:
    PIPELINE_DIR = Path(__file__).resolve().parent
    if str(PIPELINE_DIR) not in sys.path:
        sys.path.insert(0, str(PIPELINE_DIR))
    from config import RESOURCES_DIR


def ensure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, data: Dict[str, object]) -> None:
    ensure_directory(path.parent)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


MIAPPE_RESOURCE_PATH = RESOURCES_DIR / "miappe.json"
TARGETS_DIR = RESOURCES_DIR / "targets"
FILE_ENRICHMENT_TARGET_PATH = TARGETS_DIR / "file_enrichment_target.json"

TARGET_OBJECTS = [
    "biological_material",
    "observation_unit",
    "sample",
    "observed_variable",
    "data_file",
]

TARGET_SECTION_NAMES = {
    "BIOLOGICAL MATERIAL",
    "OBSERVATION UNIT",
    "SAMPLE",
    "OBSERVED VARIABLE",
    "DATA FILE",
}

TARGET_FIELD_CODENAMES = {
    "BIOLOGICAL MATERIAL": [
        "biologicalMaterialId",
        "organism",
        "genus",
        "species",
        "infraspecificName",
        "biologicalMaterialLatitude",
        "biologicalMaterialLongitude",
        "biologicalMaterialAltitude",
        "biologicalMaterialPreprocessing",
        "materialSourceId",
        "materialSourceDoi",
        "materialSourceAccNumber",
        "materialSourceAccName",
        "materialSourceInstCode",
        "materialSourceInstName",
        "materialSourceOtherIds",
        "materialSourceLatitude",
        "materialSourceLongitude",
        "materialSourceAltitude",
        "materialSourceDesc",
    ],
    "OBSERVATION UNIT": [
        "obsUnitId",
        "obsUnitType",
        "externalId",
        "spatialDistribution",
        "obsUnitFactorValue",
    ],
    "SAMPLE": [
        "sampleId",
        "developmentStage",
        "anatomicalEntity",
        "sampleDesc",
        "collectionDate",
        "externalId",
    ],
    "OBSERVED VARIABLE": [
        "variableId",
        "variableName",
        "variableAccNumber",
        "traitName",
        "traitEntity",
        "traitEntityAccessionNumber",
        "traitCharacteristic",
        "traitCharacteristicAccessionNumber",
        "traitAccNumber",
        "methodName",
        "methodAccNumber",
        "methodDesc",
        "methodRef",
        "scaleName",
        "scaleAccNumber",
        "timeScale",
    ],
    "DATA FILE": [
        "dataFileLink",
        "dataFileDesc",
        "dataFileVersion",
    ],
}

EXTRACTION_NOTES = {
    "biological_material": [
        "Use this object for genotype, accession, provenance, seed lot, clone source, or other material identity records that are row-like in supplemental tables.",
        "Preserve per-row origin metadata and explicit IDs when present.",
    ],
    "observation_unit": [
        "Use this object for measured units such as plant, tree, plot, pot, block, family row, or other experimental units with traceable identifiers.",
        "Keep grouping and spatial context in obsUnitFactorValue and spatialDistribution when a row carries them.",
    ],
    "sample": [
        "Use this object only when the supplemental evidence shows a traceable physical sample, tissue aliquot, extraction product, or library.",
        "Keep sample-to-observation-unit linkage explicit whenever IDs allow it.",
    ],
    "observed_variable": [
        "Use this object for variable definitions, not value rows.",
        "Prefer one record per distinct trait/method/scale combination.",
    ],
    "data_file": [
        "Use this object for the actual files or sheets holding observation matrices.",
        "Describe how IDs and variable columns are organized in the matrix.",
    ],
    "observations_extension": [
        "Emit row-level measurements in the harness output observations array when a file contains actual values.",
        "Link each observation to the best available observation unit, sample, observed variable, and source file/sheet.",
    ],
}


def load_miappe_resource(path: Path = MIAPPE_RESOURCE_PATH) -> Dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _filtered_section(section: Dict[str, object]) -> Dict[str, object]:
    section_name = str(section.get("section_name") or "")
    wanted = set(TARGET_FIELD_CODENAMES.get(section_name, []))
    fields = [
        field
        for field in section.get("fields", [])
        if isinstance(field, dict) and str(field.get("codename") or "") in wanted
    ]
    section_copy = dict(section)
    section_copy["fields"] = fields
    section_copy["field_count"] = len(fields)
    return section_copy


def build_file_enrichment_target(miappe: Dict[str, object]) -> Dict[str, object]:
    object_graph = miappe.get("object_graph", {}) or {}
    sections = miappe.get("sections", []) or []
    field_index = miappe.get("field_index", {}) or {}

    filtered_sections = []
    filtered_field_index: Dict[str, object] = {}
    for section in sections:
        if not isinstance(section, dict):
            continue
        section_name = str(section.get("section_name") or "")
        if section_name not in TARGET_SECTION_NAMES:
            continue
        filtered = _filtered_section(section)
        filtered_sections.append(filtered)
        for field in filtered["fields"]:
            key = f"{section_name}::{field['codename']}"
            if key in field_index:
                filtered_field_index[key] = field_index[key]

    return {
        "source": miappe.get("source"),
        "notes": [
            "Derived from harness/resources/miappe.json for supplemental file enrichment.",
            "Scope is intentionally limited to MIAPPE objects whose values commonly come from supplemental tables or supporting files.",
            "Narrative study metadata stays in the study extraction step and should be used only as context here.",
        ],
        "target_objects": TARGET_OBJECTS,
        "object_graph": {
            name: object_graph.get(name)
            for name in TARGET_OBJECTS
            if name in object_graph
        },
        "sections": filtered_sections,
        "field_index": filtered_field_index,
        "extraction_notes": EXTRACTION_NOTES,
        "output_guidance": {
            "primary_arrays": [
                "biological_materials",
                "observation_units",
                "samples",
                "observed_variables",
                "data_files",
                "observations",
                "analytical_summaries",
            ],
            "secondary_arrays": [
                "linkage_notes",
                "unresolved_questions",
            ],
        },
    }


def write_file_enrichment_target(path: Path = FILE_ENRICHMENT_TARGET_PATH) -> Path:
    ensure_directory(path.parent)
    target = build_file_enrichment_target(load_miappe_resource())
    write_json(path, target)
    return path


def main() -> None:
    path = write_file_enrichment_target()
    print(f"[miappe_targets] Wrote {path}")


if __name__ == "__main__":
    main()
