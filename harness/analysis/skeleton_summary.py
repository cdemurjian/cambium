#!/usr/bin/env python3
"""Summarize rebuilt skeleton outputs across one or more run directories."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


TOP_LEVEL_KEYS = [
    "investigation",
    "study_metadata",
    "persons",
    "biological_materials",
    "environment",
    "observation_units",
    "samples",
    "observed_variables",
    "observations",
    "data_files",
    "analytical_summaries",
    "linkage_notes",
    "unresolved_questions",
    "experimental_design",
]


def is_filled(value) -> bool:
    if isinstance(value, dict):
        return any(is_filled(v) for v in value.values())
    if isinstance(value, list):
        return len(value) > 0
    return value not in (None, "", [], {})


def load_skeletons(root: Path) -> list[tuple[str, Path, dict]]:
    items: list[tuple[str, Path, dict]] = []
    for path in sorted(root.rglob("*_skeleton.json")):
        doc_id = path.name.replace("_skeleton.json", "")
        items.append((doc_id, path, json.loads(path.read_text(encoding="utf-8"))))
    return items


def summarize_study(doc_id: str, data: dict) -> dict:
    filled_keys = [key for key in TOP_LEVEL_KEYS if is_filled(data.get(key))]
    empty_keys = [key for key in TOP_LEVEL_KEYS if key not in filled_keys]

    obs = data.get("observations", []) or []
    file_obs = 0
    dep_obs = 0
    for ov in data.get("observed_variables", []) or []:
        for row in ov.get("observations", []) or []:
            if row.get("pattern_name") == "file_enrichment":
                file_obs += 1
            elif row.get("pattern_name") == "dependency_parsing":
                dep_obs += 1

    summary = {
        "doc_id": doc_id,
        "filled_keys": filled_keys,
        "empty_keys": empty_keys,
        "counts": {
            "persons": len(data.get("persons") or []),
            "biological_materials": len(data.get("biological_materials") or []),
            "environment": len(data.get("environment") or []),
            "observation_units": len(data.get("observation_units") or []),
            "samples": len(data.get("samples") or []),
            "observed_variables": len(data.get("observed_variables") or []),
            "observations": len(obs),
            "data_files": len(data.get("data_files") or []),
            "analytical_summaries": len(data.get("analytical_summaries") or []),
            "linkage_notes": len(data.get("linkage_notes") or []),
            "unresolved_questions": len(data.get("unresolved_questions") or []),
        },
        "linkage_stats": {
            "linked_observations": sum(
                1 for row in obs
                if row.get("obsUnitId") or row.get("sampleId") or row.get("biologicalMaterialId")
            ),
            "sample_linked_observations": sum(1 for row in obs if row.get("sampleId")),
            "obsunit_linked_observations": sum(1 for row in obs if row.get("obsUnitId")),
            "biomaterial_linked_observations": sum(1 for row in obs if row.get("biologicalMaterialId")),
            "file_enrichment_variable_observations": file_obs,
            "dependency_parsing_variable_observations": dep_obs,
        },
    }
    return summary


def build_overall(studies: list[dict]) -> dict:
    total = len(studies)
    filled_counts = {key: 0 for key in TOP_LEVEL_KEYS}
    aggregate_counts = {
        "persons": 0,
        "biological_materials": 0,
        "environment": 0,
        "observation_units": 0,
        "samples": 0,
        "observed_variables": 0,
        "observations": 0,
        "data_files": 0,
        "analytical_summaries": 0,
        "linkage_notes": 0,
        "unresolved_questions": 0,
    }
    aggregate_linkage = {
        "linked_observations": 0,
        "sample_linked_observations": 0,
        "obsunit_linked_observations": 0,
        "biomaterial_linked_observations": 0,
        "file_enrichment_variable_observations": 0,
        "dependency_parsing_variable_observations": 0,
    }

    for study in studies:
        for key in study["filled_keys"]:
            filled_counts[key] += 1
        for key, value in study["counts"].items():
            aggregate_counts[key] += value
        for key, value in study["linkage_stats"].items():
            aggregate_linkage[key] += value

    return {
        "study_count": total,
        "filled_key_counts": filled_counts,
        "empty_key_counts": {key: total - filled_counts[key] for key in TOP_LEVEL_KEYS},
        "aggregate_counts": aggregate_counts,
        "aggregate_linkage_stats": aggregate_linkage,
    }


def render_text(overall: dict, studies: list[dict]) -> str:
    lines: list[str] = []
    lines.append("Skeleton Summary")
    lines.append("")
    lines.append(f"Studies: {overall['study_count']}")
    lines.append("")
    lines.append("Filled In Keys:")
    for key, count in overall["filled_key_counts"].items():
        lines.append(f"- {key}: {count}/{overall['study_count']}")
    lines.append("")
    lines.append("Empty Keys:")
    for key, count in overall["empty_key_counts"].items():
        lines.append(f"- {key}: {count}/{overall['study_count']}")
    lines.append("")
    lines.append("Sample Summary Stats:")
    for key, value in overall["aggregate_counts"].items():
        lines.append(f"- {key}: {value}")
    for key, value in overall["aggregate_linkage_stats"].items():
        lines.append(f"- {key}: {value}")
    for study in studies:
        lines.append("")
        lines.append(study["doc_id"])
        lines.append(f"Filled In Keys: {', '.join(study['filled_keys']) if study['filled_keys'] else 'none'}")
        lines.append(f"Empty Keys: {', '.join(study['empty_keys']) if study['empty_keys'] else 'none'}")
        lines.append("Sample Summary Stats:")
        for key, value in study["counts"].items():
            lines.append(f"- {key}: {value}")
        for key, value in study["linkage_stats"].items():
            lines.append(f"- {key}: {value}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize skeleton outputs.")
    parser.add_argument("--input", required=True, help="Root directory containing run dirs with *_skeleton.json files.")
    parser.add_argument("--output-prefix", required=True, help="Output prefix for .txt and .json summary files.")
    args = parser.parse_args()

    root = Path(args.input).expanduser().resolve()
    items = load_skeletons(root)
    if not items:
        raise SystemExit(f"No *_skeleton.json files found under {root}")

    studies = [summarize_study(doc_id, data) for doc_id, _path, data in items]
    overall = build_overall(studies)
    payload = {"overall": overall, "studies": studies}

    prefix = Path(args.output_prefix).expanduser().resolve()
    prefix.parent.mkdir(parents=True, exist_ok=True)
    json_path = prefix.with_suffix(".json")
    txt_path = prefix.with_suffix(".txt")
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    text = render_text(overall, studies)
    txt_path.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nWrote {txt_path}")
    print(f"Wrote {json_path}")


if __name__ == "__main__":
    main()
