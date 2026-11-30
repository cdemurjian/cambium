"""
evaluate.py — Compare pipeline skeleton output against gold standard annotations.

Metrics computed per document:
  - study_metadata field recall: fraction of gold non-null fields found in skeleton
  - OV name recall: fraction of gold trait names matched in skeleton (rapidfuzz, threshold 80)
  - OV accession precision: fraction of skeleton OV accessions that match gold
  - Sample anatomical entity recall: fraction of gold sample entities found in skeleton

Usage:
    uv run python code/evaluate.py --gold evaluation/gold_standard/ --predictions outputs/working/<run>/
"""

import argparse
import json
from pathlib import Path

try:
    from rapidfuzz import fuzz, process as rfprocess
    HAS_RAPIDFUZZ = True
except ImportError:
    HAS_RAPIDFUZZ = False

FUZZY_THRESHOLD = 80
STUDY_METADATA_FIELDS = [
    "studyTitle", "organism", "genus", "species",
    "locationCountry", "siteName", "expeDesignType",
]


def _str_norm(v) -> str:
    if isinstance(v, list):
        return " ".join(str(x).strip().lower() for x in v if x)
    return str(v).strip().lower() if v else ""


def _fuzzy_match(needle: str, haystack: list[str], threshold: int = FUZZY_THRESHOLD) -> bool:
    """Return True if needle fuzzy-matches any element in haystack."""
    if not needle:
        return False
    needle_n = needle.strip().lower()
    for h in haystack:
        h_n = str(h).strip().lower()
        if not h_n:
            continue
        if needle_n in h_n or h_n in needle_n:
            return True
        if HAS_RAPIDFUZZ:
            score = fuzz.token_set_ratio(needle_n, h_n)
            if score >= threshold:
                return True
    return False


def eval_study_metadata(gold: dict, skeleton: dict) -> dict:
    gold_sm = gold.get("study_metadata", {})
    skel_sm = skeleton.get("study_metadata", {})

    matched = 0
    total = 0
    details = {}

    for field in STUDY_METADATA_FIELDS:
        gold_val = gold_sm.get(field)
        if gold_val is None:
            continue
        total += 1
        skel_val = skel_sm.get(field)
        gold_norm = _str_norm(gold_val)
        skel_norm = _str_norm(skel_val)

        if not gold_norm:
            total -= 1
            continue

        # For list fields, check if at least one gold value matches
        gold_list = gold_val if isinstance(gold_val, list) else [gold_val]
        skel_list = skel_val if isinstance(skel_val, list) else [skel_val] if skel_val else []
        skel_strs = [_str_norm(s) for s in skel_list if s]

        hit = any(_fuzzy_match(_str_norm(g), skel_strs or [skel_norm]) for g in gold_list)
        if hit:
            matched += 1
        details[field] = {"gold": gold_val, "pred": skel_val, "match": hit}

    recall = matched / total if total > 0 else 0.0
    return {"recall": recall, "matched": matched, "total": total, "details": details}


def eval_ov_name_recall(gold: dict, skeleton: dict) -> dict:
    gold_ovs = gold.get("observed_variables", [])
    skel_ovs = skeleton.get("observed_variables", [])

    gold_names = [ov.get("variableName", "") for ov in gold_ovs if ov.get("variableName")]
    skel_names = [ov.get("variableName", "") for ov in skel_ovs if ov.get("variableName")]

    if not gold_names:
        return {"recall": None, "matched": 0, "total": 0, "details": []}

    matched = 0
    details = []
    for gn in gold_names:
        hit = _fuzzy_match(gn, skel_names)
        if hit:
            matched += 1
        details.append({"gold": gn, "match": hit})

    recall = matched / len(gold_names)
    return {"recall": recall, "matched": matched, "total": len(gold_names), "details": details}


def eval_ov_accession_precision(gold: dict, skeleton: dict) -> dict:
    gold_ovs = gold.get("observed_variables", [])
    skel_ovs = skeleton.get("observed_variables", [])

    gold_accs = {
        ov.get("traitAccessionNumber")
        for ov in gold_ovs
        if ov.get("traitAccessionNumber")
    }
    skel_accs = [
        ov.get("traitAccessionNumber")
        for ov in skel_ovs
        if ov.get("traitAccessionNumber")
    ]

    if not skel_accs:
        return {"precision": None, "correct": 0, "total_pred": 0}
    if not gold_accs:
        return {"precision": None, "correct": 0, "total_pred": len(skel_accs), "note": "no gold accessions to compare"}

    correct = sum(1 for a in skel_accs if a in gold_accs)
    precision = correct / len(skel_accs)
    return {"precision": precision, "correct": correct, "total_pred": len(skel_accs)}


def eval_sample_recall(gold: dict, skeleton: dict) -> dict:
    gold_samples = gold.get("samples", [])
    skel_samples = skeleton.get("samples", [])

    gold_entities = [s.get("anatomicalEntity", "") for s in gold_samples if s.get("anatomicalEntity")]
    skel_entities = [s.get("anatomicalEntity", "") for s in skel_samples if s.get("anatomicalEntity")]

    if not gold_entities:
        return {"recall": None, "matched": 0, "total": 0}

    matched = 0
    for ge in gold_entities:
        if _fuzzy_match(ge, skel_entities):
            matched += 1

    recall = matched / len(gold_entities)
    return {"recall": recall, "matched": matched, "total": len(gold_entities)}


def find_skeleton(pred_dir: Path, doc_id: str) -> Path | None:
    """Find skeleton JSON for a given doc_id under predictions root."""
    # Direct path: pred_dir/<doc_id>/<doc_id>_stage3_miappe_skeleton.json
    direct = pred_dir / doc_id / f"{doc_id}_stage3_miappe_skeleton.json"
    if direct.exists():
        return direct
    # Search recursively
    for p in pred_dir.rglob(f"{doc_id}_stage3_miappe_skeleton.json"):
        return p
    return None


def evaluate_document(gold_path: Path, pred_dir: Path) -> dict | None:
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    doc_id = gold.get("document_id", gold_path.stem.replace("_gold", ""))

    skel_path = find_skeleton(pred_dir, doc_id)
    if not skel_path:
        print(f"  [WARN] No skeleton found for {doc_id} under {pred_dir}")
        return None

    skeleton = json.loads(skel_path.read_text(encoding="utf-8"))

    sm = eval_study_metadata(gold, skeleton)
    ov_recall = eval_ov_name_recall(gold, skeleton)
    ov_prec = eval_ov_accession_precision(gold, skeleton)
    smp = eval_sample_recall(gold, skeleton)

    return {
        "document_id": doc_id,
        "skeleton_path": str(skel_path),
        "study_metadata_recall": sm["recall"],
        "study_metadata_matched": sm["matched"],
        "study_metadata_total": sm["total"],
        "ov_name_recall": ov_recall["recall"],
        "ov_name_matched": ov_recall["matched"],
        "ov_name_total": ov_recall["total"],
        "ov_accession_precision": ov_prec["precision"],
        "ov_accession_correct": ov_prec["correct"],
        "ov_accession_total_pred": ov_prec["total_pred"],
        "sample_recall": smp["recall"],
        "sample_matched": smp["matched"],
        "sample_total": smp["total"],
        "study_metadata_details": sm["details"],
        "ov_name_details": ov_recall["details"],
    }


def fmt_pct(v) -> str:
    if v is None:
        return "  N/A"
    return f"{v*100:5.1f}%"


def print_results_table(results: list[dict]):
    print()
    header = (
        f"{'Document':<30} {'SM Recall':>10} {'OV Recall':>10} "
        f"{'OV AccPrec':>10} {'Smp Recall':>10}"
    )
    print(header)
    print("-" * len(header))

    agg = {"sm": [], "ov_r": [], "ov_p": [], "smp": []}
    for r in results:
        doc = r["document_id"][:29]
        sm_r = fmt_pct(r["study_metadata_recall"])
        ov_r = fmt_pct(r["ov_name_recall"])
        ov_p = fmt_pct(r["ov_accession_precision"])
        smp_r = fmt_pct(r["sample_recall"])
        detail_sm = f"  ({r['study_metadata_matched']}/{r['study_metadata_total']} fields)"
        detail_ov = f"  ({r['ov_name_matched']}/{r['ov_name_total']} traits)"
        print(f"{doc:<30} {sm_r}{detail_sm}  {ov_r}{detail_ov}  {ov_p}  {smp_r}")

        if r["study_metadata_recall"] is not None:
            agg["sm"].append(r["study_metadata_recall"])
        if r["ov_name_recall"] is not None:
            agg["ov_r"].append(r["ov_name_recall"])
        if r["ov_accession_precision"] is not None:
            agg["ov_p"].append(r["ov_accession_precision"])
        if r["sample_recall"] is not None:
            agg["smp"].append(r["sample_recall"])

    print("-" * len(header))
    avg = lambda lst: sum(lst) / len(lst) if lst else None
    print(
        f"{'AGGREGATE':<30} {fmt_pct(avg(agg['sm'])):>10}  "
        f"{fmt_pct(avg(agg['ov_r'])):>10}  "
        f"{fmt_pct(avg(agg['ov_p'])):>10}  "
        f"{fmt_pct(avg(agg['smp'])):>10}"
    )
    print()


def print_field_details(results: list[dict]):
    for r in results:
        doc = r["document_id"]
        print(f"\n--- {doc}: study_metadata field details ---")
        for field, info in r.get("study_metadata_details", {}).items():
            status = "✓" if info["match"] else "✗"
            pred_short = str(info["pred"])[:60] if info["pred"] else "(null)"
            gold_short = str(info["gold"])[:60]
            print(f"  {status} {field:<30} gold={gold_short!r:<40} pred={pred_short!r}")


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate pipeline skeleton against gold standard annotations."
    )
    parser.add_argument("--gold", required=True, help="Directory with *_gold.json files")
    parser.add_argument("--predictions", required=True, help="Root directory of pipeline run outputs")
    parser.add_argument("--verbose", "-v", action="store_true", help="Print per-field details")
    parser.add_argument("--output-json", help="Optional path to write full results as JSON")
    args = parser.parse_args()

    gold_dir = Path(args.gold).expanduser().resolve()
    pred_dir = Path(args.predictions).expanduser().resolve()

    if not gold_dir.is_dir():
        raise SystemExit(f"Gold standard directory not found: {gold_dir}")
    if not pred_dir.is_dir():
        raise SystemExit(f"Predictions directory not found: {pred_dir}")

    gold_files = sorted(gold_dir.glob("*_gold.json"))
    if not gold_files:
        raise SystemExit(f"No *_gold.json files found in {gold_dir}")

    print(f"Evaluating {len(gold_files)} document(s)...")
    print(f"  Gold:        {gold_dir}")
    print(f"  Predictions: {pred_dir}")

    if not HAS_RAPIDFUZZ:
        print("[WARN] rapidfuzz not installed — using substring matching only")

    results = []
    for gf in gold_files:
        print(f"\n  Processing: {gf.name}")
        result = evaluate_document(gf, pred_dir)
        if result:
            results.append(result)

    if not results:
        print("No results to display.")
        return

    print_results_table(results)

    if args.verbose:
        print_field_details(results)

    if args.output_json:
        out = Path(args.output_json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"Full results written to {out}")


if __name__ == "__main__":
    main()
