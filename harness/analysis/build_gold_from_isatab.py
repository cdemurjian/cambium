"""Orchestrator for ISA-Tab → skeleton-shaped gold JSON conversion.

See: docs/superpowers/specs/2026-05-25-gold-standard-phase2-design.md
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from harness.analysis.isatab_gold_review import run_review_task
from harness.analysis.isatab_normalizer import normalize, validate_against_pydantic
from harness.analysis.isatab_variants import (
    Variant,
    detect_variant,
    extract_variant_a,
    extract_variant_b,
    extract_variant_c,
    extract_variant_d,
    extract_variant_e,
)


_EXTRACTORS = {
    Variant.A_CLASSIC: extract_variant_a,
    Variant.B_GENETIC: extract_variant_b,
    Variant.C_PACKED: extract_variant_c,
    Variant.D_MULTI_SUBSTUDY: extract_variant_d,
    Variant.E_XLSX: extract_variant_e,
}


def build_gold_for_study(
    study_dir: Path,
    output_path: Path,
    *,
    review: bool = True,
    review_model: str = "claude-sonnet-4-6",
    review_runner: str = "claude",
) -> dict[str, Any]:
    """Build skeleton-shaped gold JSON for one study directory."""
    variant = detect_variant(study_dir)
    extractor = _EXTRACTORS[variant]
    intermediate = extractor(study_dir)
    gold = normalize(intermediate, study_id=study_dir.name)
    output_path.write_text(json.dumps(gold, indent=2, ensure_ascii=False))

    warnings = validate_against_pydantic(gold)
    if warnings:
        print(f"  [warn] {study_dir.name}: {len(warnings)} pydantic-shape warning(s)", file=sys.stderr)
        for w in warnings[:5]:
            print(f"         {w}", file=sys.stderr)

    if review:
        status, corrected = run_review_task(
            study_dir, output_path, model=review_model, runner=review_runner
        )
        if status == "corrected" and corrected:
            output_path.write_text(json.dumps(corrected, indent=2, ensure_ascii=False))
            print(f"  [review] {study_dir.name}: corrected by LLM")
            gold = corrected
        elif status == "approved":
            print(f"  [review] {study_dir.name}: approved")
        else:
            print(f"  [review] {study_dir.name}: error — kept deterministic", file=sys.stderr)

    return gold


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build skeleton-shaped gold JSON from MIAPPE ISA-Tab files."
    )
    parser.add_argument(
        "--gold-root", required=True, type=Path,
        help="Root directory containing per-study folders (e.g. input_pdfs/gold_standard).",
    )
    parser.add_argument(
        "--studies", nargs="+", required=True,
        help="One or more study folder names.",
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing gold JSONs.")
    parser.add_argument(
        "--no-review", dest="review", action="store_false", default=True,
        help="Skip the LLM review pass (default: review enabled).",
    )
    parser.add_argument(
        "--review-model", default="claude-sonnet-4-6",
        help="Model name for the LLM review pass (default: claude-sonnet-4-6).",
    )
    parser.add_argument(
        "--review-runner", default="claude", choices=["claude", "codex"],
        help="Subprocess runner for the LLM review pass.",
    )
    args = parser.parse_args(argv)

    if not args.gold_root.is_dir():
        print(f"error: --gold-root not a directory: {args.gold_root}", file=sys.stderr)
        return 2

    rc = 0
    for study in args.studies:
        study_dir = args.gold_root / study
        if not study_dir.is_dir():
            print(f"  [skip] {study}: directory not found", file=sys.stderr)
            rc = 1
            continue
        out = study_dir / f"{study}_gold.json"
        if out.exists() and not args.force:
            print(f"  [skip] {study}: {out.name} exists (use --force to overwrite)")
            continue
        try:
            gold = build_gold_for_study(
                study_dir, out,
                review=args.review,
                review_model=args.review_model,
                review_runner=args.review_runner,
            )
        except Exception as exc:
            print(f"  [fail] {study}: {exc}", file=sys.stderr)
            rc = 1
            continue
        n_traits = len(gold.get("observed_variables", []))
        n_samples = len(gold.get("samples", []))
        n_mats = len(gold.get("biological_materials", []))
        n_persons = len(gold.get("persons", []))
        print(f"  [ok]   {study}: traits={n_traits} samples={n_samples} mats={n_mats} persons={n_persons} -> {out}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
