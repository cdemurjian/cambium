#!/usr/bin/env python3
"""Generate a presentation-friendly HTML report for rebuilt MIAPPE skeletons."""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path


FIELD_CHECKS = {
    "investigationTitle": lambda d: bool((d.get("study_metadata") or {}).get("investigationTitle")),
    "investigationDescription": lambda d: bool((d.get("study_metadata") or {}).get("investigationDescription")),
    "associatedPublication": lambda d: bool((d.get("study_metadata") or {}).get("associatedPublication")),
    "studyTitle": lambda d: bool((d.get("study_metadata") or {}).get("studyTitle")),
    "studyDescription": lambda d: bool((d.get("study_metadata") or {}).get("studyDescription")),
    "studyStartDate": lambda d: bool((d.get("study_metadata") or {}).get("studyStartDate")),
    "studyEndDate": lambda d: bool((d.get("study_metadata") or {}).get("studyEndDate")),
    "contactInst": lambda d: bool((d.get("study_metadata") or {}).get("contactInst")),
    "locationCountry": lambda d: bool((d.get("study_metadata") or {}).get("locationCountry")),
    "siteName": lambda d: bool((d.get("study_metadata") or {}).get("siteName")),
    "locationLatitude": lambda d: (d.get("study_metadata") or {}).get("locationLatitude") not in (None, "", [], {}),
    "locationLongitude": lambda d: (d.get("study_metadata") or {}).get("locationLongitude") not in (None, "", [], {}),
    "locationAltitude": lambda d: (d.get("study_metadata") or {}).get("locationAltitude") not in (None, "", [], {}),
    "expeDesignDesc": lambda d: bool((d.get("study_metadata") or {}).get("expeDesignDesc")),
    "expeDesignType": lambda d: bool((d.get("study_metadata") or {}).get("expeDesignType")),
    "obsUnitLevelHierarchy": lambda d: bool((d.get("study_metadata") or {}).get("obsUnitLevelHierarchy")),
    "growthFacilityDesc": lambda d: bool((d.get("study_metadata") or {}).get("growthFacilityDesc")),
    "growthFacilityType": lambda d: bool((d.get("study_metadata") or {}).get("growthFacilityType")),
    "culturalPractice": lambda d: bool((d.get("study_metadata") or {}).get("culturalPractice")),
    "personName": lambda d: bool((d.get("study_metadata") or {}).get("personName")),
    "personAffiliation": lambda d: bool((d.get("study_metadata") or {}).get("personAffiliation")),
    "personRole": lambda d: bool((d.get("study_metadata") or {}).get("personRole")),
    "organism": lambda d: any(x.get("organism") for x in d.get("biological_materials") or []),
    "genus": lambda d: any(x.get("genus") for x in d.get("biological_materials") or []),
    "species": lambda d: any(x.get("species") for x in d.get("biological_materials") or []),
    "materialSourceInstName": lambda d: any(x.get("materialSourceId") for x in d.get("biological_materials") or []),
    "materialSourceDesc": lambda d: any(x.get("notes") for x in d.get("biological_materials") or []),
    "envParam": lambda d: bool((d.get("study_metadata") or {}).get("envParam")),
    "envParamValue": lambda d: bool((d.get("study_metadata") or {}).get("envParamValue")),
    "obsUnitType": lambda d: any(x.get("observationUnitType") for x in d.get("observation_units") or []),
    "observationUnitDescription": lambda d: any(x.get("observationUnitDescription") for x in d.get("observation_units") or []),
    "totalCount": lambda d: any(x.get("totalCount") not in (None, "", [], {}) for x in d.get("observation_units") or []),
    "identifierPattern": lambda d: any(x.get("identifierPattern") for x in d.get("observation_units") or []),
    "spatialDistribution": lambda d: any(x.get("spatialDistribution") for x in d.get("observation_units") or []),
    "obsUnitFactorValue": lambda d: any((x.get("factorValues") or []) for x in d.get("observation_units") or []),
    "sampleType": lambda d: any(x.get("sampleType") for x in d.get("samples") or []),
    "developmentStage": lambda d: any(x.get("developmentStage") for x in d.get("samples") or []),
    "anatomicalEntity": lambda d: any(x.get("anatomicalEntity") for x in d.get("samples") or []),
    "sampleDesc": lambda d: any(x.get("sampleDescription") for x in d.get("samples") or []),
    "collectionDate": lambda d: any(x.get("collectionDate") for x in d.get("samples") or []),
    "collectionMethod": lambda d: any(x.get("collectionMethod") for x in d.get("samples") or []),
    "samplesPerUnit": lambda d: any(x.get("samplesPerUnit") not in (None, "", [], {}) for x in d.get("samples") or []),
    "totalSamples": lambda d: any(x.get("totalSamples") not in (None, "", [], {}) for x in d.get("samples") or []),
    "storageMethod": lambda d: any(x.get("storageMethod") for x in d.get("samples") or []),
    "variableName": lambda d: any(x.get("variableName") for x in d.get("observed_variables") or []),
    "traitName": lambda d: any(x.get("traitName") for x in d.get("observed_variables") or []),
    "traitAccNumber": lambda d: any(x.get("traitAccessionNumber") for x in d.get("observed_variables") or []),
    "observations": lambda d: any(x.get("observations") for x in d.get("observed_variables") or []),
    "analysisMethods": lambda d: bool((d.get("study_metadata") or {}).get("analysisMethods")),
}


def load_skeletons(root: Path) -> list[tuple[str, dict]]:
    items = []
    paths = sorted(root.rglob("*_skeleton.json"))
    if not paths:
        paths = sorted(root.rglob("*_stage3_miappe_skeleton.json"))
    for path in paths:
        if path.name.endswith("_stage3_miappe_skeleton.json"):
            doc_id = path.name.replace("_stage3_miappe_skeleton.json", "")
        else:
            doc_id = path.name.replace("_skeleton.json", "")
        items.append((doc_id, json.loads(path.read_text(encoding="utf-8"))))
    return items


def section_presence(data: dict) -> dict[str, bool]:
    sections = {}
    for key in [
        "investigation",
        "persons",
        "biological_materials",
        "environment",
        "observation_units",
        "samples",
        "observed_variables",
        "experimental_design",
    ]:
        value = data.get(key)
        if isinstance(value, list):
            sections[key] = len(value) > 0
        elif isinstance(value, dict):
            sections[key] = any(v not in (None, "", [], {}) for v in value.values())
        else:
            sections[key] = value not in (None, "", [], {})
    return sections


def build_summary(items: list[tuple[str, dict]]) -> tuple[dict[str, int], dict[str, list[tuple[str, int, float]]]]:
    total = len(items)
    coverage_buckets = {"90+": [], "80-89": [], "50-79": [], "<50": []}
    for field, fn in FIELD_CHECKS.items():
        count = sum(1 for _, data in items if fn(data))
        pct = round((count / total) * 100, 1) if total else 0.0
        if pct >= 90:
            coverage_buckets["90+"].append((field, count, pct))
        elif pct >= 80:
            coverage_buckets["80-89"].append((field, count, pct))
        elif pct >= 50:
            coverage_buckets["50-79"].append((field, count, pct))
        else:
            coverage_buckets["<50"].append((field, count, pct))

    section_counts = {key: 0 for key in section_presence(items[0][1]).keys()} if items else {}
    for _, data in items:
        for key, present in section_presence(data).items():
            if present:
                section_counts[key] += 1
    return section_counts, coverage_buckets


def render_bucket(title: str, rows: list[tuple[str, int, float]], total: int) -> str:
    rows = sorted(rows, key=lambda x: (-x[2], x[0]))
    html_rows = []
    for field, count, pct in rows:
        html_rows.append(
            f"<tr><td>{html.escape(field)}</td><td>{count}/{total}</td><td>{pct:.1f}%</td></tr>"
        )
    return (
        f"<section class='card'><h3>{html.escape(title)}</h3>"
        "<table><thead><tr><th>Field</th><th>Coverage</th><th>Percent</th></tr></thead>"
        f"<tbody>{''.join(html_rows)}</tbody></table></section>"
    )


def render_study(doc_id: str, data: dict) -> str:
    sm = data.get("study_metadata") or {}
    headline_bits = [
        sm.get("studyTitle") or doc_id,
        sm.get("organism"),
        sm.get("locationCountry"),
    ]
    headline = " | ".join(str(x) for x in headline_bits if x)
    pretty = html.escape(json.dumps(data, indent=2, ensure_ascii=False))
    counts = {
        "persons": len(data.get("persons") or []),
        "materials": len(data.get("biological_materials") or []),
        "env": len(data.get("environment") or []),
        "obs_units": len(data.get("observation_units") or []),
        "samples": len(data.get("samples") or []),
        "variables": len(data.get("observed_variables") or []),
    }
    return f"""
    <details class="study">
      <summary>
        <span class="study-id">{html.escape(doc_id)}</span>
        <span class="study-headline">{html.escape(headline)}</span>
        <span class="study-counts">OU {counts['obs_units']} | S {counts['samples']} | OV {counts['variables']}</span>
      </summary>
      <div class="study-meta">
        <div class="chips">
          <span>Persons {counts['persons']}</span>
          <span>Materials {counts['materials']}</span>
          <span>Environment {counts['env']}</span>
          <span>Experimental Design {'yes' if data.get('experimental_design') else 'no'}</span>
        </div>
        <pre>{pretty}</pre>
      </div>
    </details>
    """


def generate_html(root: Path, output: Path) -> None:
    items = load_skeletons(root)
    if not items:
        raise SystemExit(f"No skeleton JSON files found under {root}")

    total = len(items)
    section_counts, coverage_buckets = build_summary(items)

    sections_html = "".join(
        f"<div class='stat'><div class='label'>{html.escape(name)}</div><div class='value'>{count}/{total}</div></div>"
        for name, count in section_counts.items()
    )
    bucket_html = "".join(
        render_bucket(title, coverage_buckets[title], total)
        for title in ["90+", "80-89", "50-79", "<50"]
    )
    studies_html = "".join(render_study(doc_id, data) for doc_id, data in items)

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MIAPPE Skeleton Report</title>
<style>
:root {{
  --bg: #f6f1e8;
  --paper: #fffdf8;
  --ink: #1f2a22;
  --muted: #5c6a61;
  --line: #d8cfbf;
  --accent: #1f6f50;
  --accent-soft: #dff0e7;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: Georgia, "Times New Roman", serif;
  color: var(--ink);
  background:
    radial-gradient(circle at top left, #efe4cf 0, transparent 28%),
    linear-gradient(180deg, #f2ebdf 0%, var(--bg) 45%, #efe7da 100%);
}}
.wrap {{ max-width: 1400px; margin: 0 auto; padding: 32px 24px 56px; }}
h1, h2, h3 {{ margin: 0 0 12px; line-height: 1.05; }}
h1 {{ font-size: 3rem; letter-spacing: -0.04em; }}
h2 {{ font-size: 1.5rem; margin-top: 32px; }}
p {{ color: var(--muted); max-width: 80ch; }}
.hero {{
  background: linear-gradient(135deg, rgba(255,253,248,0.92), rgba(255,248,237,0.88));
  border: 1px solid var(--line);
  border-radius: 24px;
  padding: 28px;
  box-shadow: 0 12px 40px rgba(74, 56, 32, 0.08);
}}
.stats {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px;
  margin-top: 20px;
}}
.stat, .card {{
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 18px;
  padding: 16px;
}}
.stat .label {{ color: var(--muted); font-size: 0.9rem; text-transform: capitalize; }}
.stat .value {{ font-size: 1.6rem; margin-top: 6px; font-weight: 700; }}
.grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 16px;
  margin-top: 18px;
}}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ text-align: left; padding: 8px 6px; border-bottom: 1px solid #eee3d1; font-size: 0.95rem; }}
th {{ color: var(--muted); font-weight: 600; }}
.study-list {{ margin-top: 18px; display: grid; gap: 12px; }}
.study {{
  background: rgba(255,253,248,0.9);
  border: 1px solid var(--line);
  border-radius: 18px;
  overflow: hidden;
}}
.study summary {{
  list-style: none;
  cursor: pointer;
  display: grid;
  grid-template-columns: 220px 1fr auto;
  gap: 12px;
  align-items: center;
  padding: 16px 18px;
  background: linear-gradient(90deg, rgba(31,111,80,0.10), rgba(255,253,248,0.5));
}}
.study summary::-webkit-details-marker {{ display: none; }}
.study-id {{ font-weight: 700; }}
.study-headline {{ color: var(--muted); }}
.study-counts {{ color: var(--accent); font-weight: 700; white-space: nowrap; }}
.study-meta {{ padding: 0 18px 18px; }}
.chips {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0 14px; }}
.chips span {{
  background: var(--accent-soft);
  color: var(--accent);
  border-radius: 999px;
  padding: 5px 10px;
  font-size: 0.85rem;
}}
pre {{
  margin: 0;
  padding: 16px;
  background: #17211c;
  color: #ecf5ef;
  border-radius: 14px;
  overflow: auto;
  font-size: 0.84rem;
  line-height: 1.45;
}}
</style>
</head>
<body>
  <div class="wrap">
    <section class="hero">
      <h1>MIAPPE Skeleton Report</h1>
      <p>Rebuilt skeletons for {total} studies. Summary metrics are based on the final JSON artifacts in <code>{html.escape(str(root))}</code>.</p>
      <div class="stats">{sections_html}</div>
    </section>

    <h2>Coverage Buckets</h2>
    <div class="grid">{bucket_html}</div>

    <h2>Study Skeletons</h2>
    <p>Each study expands to the full rebuilt <code>stage3_miappe_skeleton.json</code> so you can present both the summary and the concrete per-study output from one page.</p>
    <div class="study-list">{studies_html}</div>
  </div>
</body>
</html>
"""
    output.write_text(html_doc, encoding="utf-8")
    print(f"wrote {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate HTML report for MIAPPE skeleton outputs.")
    parser.add_argument("--input", required=True, help="Root directory containing skeleton JSON files.")
    parser.add_argument("--output", required=True, help="Output HTML report path.")
    args = parser.parse_args()
    generate_html(Path(args.input).expanduser().resolve(), Path(args.output).expanduser().resolve())


if __name__ == "__main__":
    main()
