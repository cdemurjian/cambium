"""Field-by-field comparator for gold JSON vs extracted skeleton.

Since Phase 2 makes gold and skeleton share field names, this comparator does
not need a per-field MATCH_CONFIG. Field types are sniffed by suffix:
- Keys ending in 'Id', 'Date', 'AccessionNumber': exact match (case-insensitive)
- Keys named 'latitude', 'longitude', 'altitude': coord_within 0.05°
- All other strings: fuzzy match (rapidfuzz token_set_ratio >= 80)
- List sections: element-wise matched-pair scoring with primary-key alignment

See: docs/superpowers/specs/2026-05-25-gold-standard-phase2-design.md
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz


# Section → primary-key field for list-section alignment
PRIMARY_KEYS = {
    "biological_materials": "biologicalMaterialId",
    "observation_units": "observationUnitId",
    "samples": "sampleId",
    "observed_variables": "variableId",
    "persons": "personName",
}

# Section → CONTENT fields used to align gold/pred rows (audit F11).
# The pipeline mints synthetic *Id values (e.g. "knoch-2024_BM_0001") while gold
# uses semantic slugs, so joining on PRIMARY_KEYS forced 0 overlap. Align on the
# meaning of the row instead, falling back to the primary key when it is shared.
# NOTE: genus/species are deliberately EXCLUDED from biological_materials keys.
# They are study-level constants (every BM in a study shares them), so including
# them lets two DIFFERENT cultivars match on taxonomy alone (audit F11 over-credit:
# knoch scored BM recall 0.479 by matching 481 synthetic "spring-type breeding
# line" rows to real gold cultivars purely on Brassica/napus). Align on identity
# fields only; genus/species mismatches are still surfaced via per-field scoring.
CONTENT_KEYS = {
    "biological_materials": ("infraspecificName", "biologicalMaterialName"),
    "observation_units": ("observationUnitName", "observationUnitType"),
    "samples": ("anatomicalEntity", "developmentStage", "sampleName"),
    "observed_variables": ("variableName", "traitEntity", "traitName"),
    "persons": ("personName",),
    "environment": ("envParam",),
}

# Minimum mean content similarity for two rows to be considered the same entity.
ROW_ALIGN_THRESHOLD = 0.5

SCALAR_SECTIONS = {"investigation", "study_metadata", "experimental_design"}
LIST_SECTIONS = set(PRIMARY_KEYS.keys()) | {"environment"}


@dataclass
class FieldResult:
    field_path: str
    gold_value: Any
    pred_value: Any
    matched: bool
    score: float


@dataclass
class SectionScore:
    section: str
    recall: float
    precision: float
    f1: float
    total_gold_fields: int
    total_pred_fields: int


@dataclass
class StudyResult:
    study_id: str
    section_scores: dict[str, SectionScore] = field(default_factory=dict)
    field_results: list[FieldResult] = field(default_factory=list)


def _match_field(field_path: str, gold: Any, pred: Any) -> tuple[bool, float]:
    """Field-type-aware match dispatch by suffix sniffing."""
    if gold is None or pred is None:
        return (False, 0.0)
    key = field_path.rsplit(".", 1)[-1].rstrip("[]")
    # Numeric: latitude/longitude/altitude
    if key in ("latitude", "longitude", "altitude", "locationLatitude", "locationLongitude"):
        try:
            gv, pv = float(gold), float(pred)
            ok = abs(gv - pv) <= 0.05
            return (ok, 1.0 if ok else 0.0)
        except (TypeError, ValueError):
            pass
    # Exact-match IDs and dates and accession numbers
    if key.endswith("Id") or key.endswith("Date") or key.endswith("AccessionNumber") or key in ("ncbiTaxonomyId",):
        gv = str(gold).strip().lower()
        pv = str(pred).strip().lower()
        ok = gv == pv
        return (ok, 1.0 if ok else 0.0)
    # List of countries / similar: set overlap
    if isinstance(gold, list) and isinstance(pred, list):
        g = {str(x).strip().lower() for x in gold if x is not None}
        p = {str(x).strip().lower() for x in pred if x is not None}
        if not g and not p:
            return (False, 0.0)
        inter = len(g & p)
        union = len(g | p) or 1
        j = inter / union
        return (j >= 0.5, j)
    # Default: fuzzy
    score = fuzz.token_set_ratio(str(gold), str(pred)) / 100.0
    return (score >= 0.8, score)


def _canon_key(key: str) -> str:
    """Canonicalize a field name for snake_case<->camelCase matching (audit F11).

    Gold stubs use camelCase (obsUnitLevelHierarchy) while skeletons emit
    snake_case (obs_unit_level_hierarchy); stripping underscores and lowercasing
    makes the two comparable so substantively-equal fields aren't scored 0.
    """
    return key.replace("_", "").lower()


def _compare_scalar_section(section: str, gold: dict, pred: dict) -> tuple[SectionScore, list[FieldResult]]:
    fields: list[FieldResult] = []
    # Index each side by canonical key, keeping the original key for the field path.
    gold_canon = {_canon_key(k): (k, v) for k, v in gold.items()}
    pred_canon = {_canon_key(k): (k, v) for k, v in pred.items()}
    for ck in sorted(set(gold_canon) | set(pred_canon)):
        gk, gv = gold_canon.get(ck, (None, None))
        pk, pv = pred_canon.get(ck, (None, None))
        path = f"{section}.{gk or pk}"
        matched, score = _match_field(path, gv, pv)
        fields.append(FieldResult(path, gv, pv, matched, score))
    matched_count = sum(1 for f in fields if f.matched)
    total_g = sum(1 for f in fields if f.gold_value is not None)
    total_p = sum(1 for f in fields if f.pred_value is not None)
    recall = matched_count / total_g if total_g else 0.0
    precision = matched_count / total_p if total_p else 0.0
    f1 = (2 * recall * precision / (recall + precision)) if (recall + precision) else 0.0
    return SectionScore(section, recall, precision, f1, total_g, total_p), fields


def _row_similarity(section: str, g: dict, p: dict) -> float:
    """Mean field-match score over the section's CONTENT keys (audit F11).

    Used to align gold/pred rows by meaning rather than by synthetic *Id. Returns
    0.0 when no content key is populated on either side.
    """
    keys = CONTENT_KEYS.get(section) or ()
    scores: list[float] = []
    for k in keys:
        gv, pv = g.get(k), p.get(k)
        if gv is None and pv is None:
            continue
        _, s = _match_field(f"{section}.{k}", gv, pv)
        scores.append(s)
    return sum(scores) / len(scores) if scores else 0.0


def _align_rows(section: str, gold: list, pred: list,
                threshold: float = ROW_ALIGN_THRESHOLD) -> list[tuple[dict, dict]]:
    """Greedy bipartite alignment of gold/pred rows on content similarity.

    Each gold row pairs with its most-similar unused pred row above ``threshold``;
    unmatched gold rows pair with ``{}`` (pure recall miss) and unmatched pred rows
    pair with ``{}`` (pure precision miss). Falls back to the primary key when no
    content key matches, preserving exact-ID behavior for already-aligned data.
    """
    gold_rows = [r for r in gold if isinstance(r, dict)]
    pred_rows = [r for r in pred if isinstance(r, dict)]
    pkey = PRIMARY_KEYS.get(section)
    used: set[int] = set()
    pairs: list[tuple[dict, dict]] = []
    for g in gold_rows:
        best_j, best_s = -1, threshold
        for j, p in enumerate(pred_rows):
            if j in used:
                continue
            s = _row_similarity(section, g, p)
            # Exact shared primary key is a definitive match regardless of content.
            if pkey and g.get(pkey) is not None and g.get(pkey) == p.get(pkey):
                s = 1.0
            if s >= best_s:
                best_s, best_j = s, j
        if best_j >= 0:
            used.add(best_j)
            pairs.append((g, pred_rows[best_j]))
        else:
            pairs.append((g, {}))
    for j, p in enumerate(pred_rows):
        if j not in used:
            pairs.append(({}, p))
    return pairs


def _compare_list_section(section: str, gold: list, pred: list) -> tuple[SectionScore, list[FieldResult]]:
    """Align list elements on content similarity, then compare per field."""
    fields: list[FieldResult] = []
    for idx, (g, p) in enumerate(_align_rows(section, gold, pred)):
        for k in sorted(set(g) | set(p)):
            path = f"{section}[{idx}].{k}"
            gv, pv = g.get(k), p.get(k)
            matched, score = _match_field(path, gv, pv)
            fields.append(FieldResult(path, gv, pv, matched, score))
    matched_count = sum(1 for f in fields if f.matched)
    total_g = sum(1 for f in fields if f.gold_value is not None)
    total_p = sum(1 for f in fields if f.pred_value is not None)
    recall = matched_count / total_g if total_g else 0.0
    precision = matched_count / total_p if total_p else 0.0
    f1 = (2 * recall * precision / (recall + precision)) if (recall + precision) else 0.0
    return SectionScore(section, recall, precision, f1, total_g, total_p), fields


def compare_study(gold: dict, pred: dict) -> StudyResult:
    study_id = gold.get("document_id") or pred.get("document_id") or "unknown"
    result = StudyResult(study_id=study_id)
    for section in SCALAR_SECTIONS:
        if section in gold or section in pred:
            score, fields = _compare_scalar_section(section, gold.get(section) or {}, pred.get(section) or {})
            result.section_scores[section] = score
            result.field_results.extend(fields)
    for section in LIST_SECTIONS:
        if section in gold or section in pred:
            score, fields = _compare_list_section(section, gold.get(section) or [], pred.get(section) or [])
            result.section_scores[section] = score
            result.field_results.extend(fields)
    return result


def _fmt(v: Any) -> str:
    if v is None:
        return "_(missing)_"
    if isinstance(v, list):
        return ", ".join(str(x) for x in v[:10]) + ("…" if len(v) > 10 else "")
    s = str(v).replace("|", "\\|").replace("\n", " ")
    return s if len(s) <= 80 else s[:77] + "…"


def render_study_diff(result: StudyResult) -> str:
    lines = [f"# Compare — {result.study_id}", ""]
    order = ["investigation", "study_metadata", "biological_materials",
             "observation_units", "samples", "observed_variables", "persons",
             "environment", "experimental_design"]
    for section in order:
        score = result.section_scores.get(section)
        if score is None:
            continue
        lines.append(f"## {section}")
        lines.append(f"_recall_={score.recall:.2f}, _precision_={score.precision:.2f}, "
                     f"_F1_={score.f1:.2f} (gold={score.total_gold_fields}, pred={score.total_pred_fields})")
        lines.append("")
        lines.append("| field | gold | extracted | match? | score |")
        lines.append("|---|---|---|---|---|")
        for fr in result.field_results:
            if not fr.field_path.startswith(section + ".") and not fr.field_path.startswith(section + "["):
                continue
            mark = "✅" if fr.matched else ("⚠️" if fr.score > 0 else "❌")
            lines.append(f"| `{fr.field_path}` | {_fmt(fr.gold_value)} | {_fmt(fr.pred_value)} | {mark} | {fr.score:.2f} |")
        lines.append("")
    return "\n".join(lines)


def render_corpus_rollup(results: list[StudyResult]) -> tuple[str, dict]:
    sections = ["investigation", "study_metadata", "biological_materials",
                "observation_units", "samples", "observed_variables", "persons",
                "environment", "experimental_design"]
    headers = ["study"] + [f"{sec}_{m}" for sec in sections for m in ("recall", "precision", "f1")] + ["macro_f1"]
    lines = ["\t".join(headers)]
    studies_json = []
    for r in results:
        row = [r.study_id]
        section_data: dict[str, dict[str, float]] = {}
        f1s: list[float] = []
        for sec in sections:
            sc = r.section_scores.get(sec)
            if sc is None:
                row.extend(["", "", ""])
                section_data[sec] = {}
                continue
            row.extend([f"{sc.recall:.4f}", f"{sc.precision:.4f}", f"{sc.f1:.4f}"])
            section_data[sec] = {"recall": sc.recall, "precision": sc.precision, "f1": sc.f1}
            f1s.append(sc.f1)
        macro_f1 = sum(f1s) / len(f1s) if f1s else 0.0
        row.append(f"{macro_f1:.4f}")
        lines.append("\t".join(row))
        studies_json.append({"study_id": r.study_id, "sections": section_data, "macro_f1": macro_f1})
    return "\n".join(lines) + "\n", {"studies": studies_json}


def _resolve_pred_path(predictions: Path, study: str) -> Path | None:
    """Find a study's skeleton under several run-dir layouts (audit F11).

    Real batch runs are named `<study>_cc/<study-with-hyphens>_skeleton.json`,
    not the `<study>/<study>_skeleton.json` the evaluator originally assumed.
    Try, in order: the plain layout, the `_cc`/hyphenated layout, then a glob.
    """
    hyphen = study.replace("_", "-")
    candidates = [
        predictions / study / f"{study}_skeleton.json",
        predictions / f"{study}_cc" / f"{hyphen}_skeleton.json",
        predictions / f"{study}_cc" / f"{study}_skeleton.json",
    ]
    for c in candidates:
        if c.exists():
            return c
    globbed = sorted(predictions.glob(f"{study}*/*_skeleton.json"))
    return globbed[0] if globbed else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare extracted skeletons against gold JSONs.")
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--predictions", required=True, type=Path)
    parser.add_argument("--studies", nargs="+")
    args = parser.parse_args(argv)

    if not args.gold.is_dir() or not args.predictions.is_dir():
        print("error: --gold and --predictions must be directories", file=sys.stderr)
        return 2

    studies = args.studies or sorted(
        p.name for p in args.gold.iterdir()
        if p.is_dir() and (p / f"{p.name}_gold.json").exists()
    )

    results: list[StudyResult] = []
    missing_gold: list[str] = []
    missing_pred: list[str] = []
    for study in studies:
        gold_path = args.gold / study / f"{study}_gold.json"
        pred_path = _resolve_pred_path(args.predictions, study)
        if not gold_path.exists():
            missing_gold.append(study); continue
        if pred_path is None:
            missing_pred.append(study); continue
        result = compare_study(json.loads(gold_path.read_text()), json.loads(pred_path.read_text()))
        results.append(result)
        (args.predictions / study).mkdir(parents=True, exist_ok=True)
        (args.predictions / study / f"{study}_compare.md").write_text(render_study_diff(result))

    if results:
        tsv, rollup = render_corpus_rollup(results)
        (args.predictions / "_gold_corpus_rollup.tsv").write_text(tsv)
        (args.predictions / "_gold_corpus_rollup.json").write_text(json.dumps(rollup, indent=2))

    for s in missing_gold:
        print(f"  [skip] {s}: no gold JSON")
    for s in missing_pred:
        print(f"  [skip] {s}: no skeleton found")
    print(f"  [done] {len(results)} studies scored -> {args.predictions}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
