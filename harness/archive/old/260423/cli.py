#!/usr/bin/env python3
"""
cli.py — Single-document pipeline runner.

Uses scripts in /code/:
    ingest.py        → PDF parsing + structured JSON assembly
    llm_study.py     → Study-level LLM extraction
    file_evidence.py → Supplemental file evidence summarization
    llm_obsunits.py  → Observation units + samples LLM extraction
    ner.py           → NER: PhraseMatcher + EntityRuler + vector similarity + dependency parsing
    build_skeleton.py → MIAPPE skeleton assembly

Usage:
    uv run cli.py -i input_pdfs/jordan_2017.pdf
    uv run cli.py -i input_pdfs/jordan_2017.pdf --model gpt-4.1
    uv run cli.py -i input_pdfs/jordan_2017.pdf --stage1-only
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
CODE_DIR = REPO_ROOT / "code"
WORKING_V2_DIR = CODE_DIR / "working-v2"


def run(cmd: list[str], label: str) -> bool:
    """Run a subprocess command, streaming output. Returns True on success."""
    print(f"\n{'='*60}")
    print(f"  {label}")
    print(f"{'='*60}")
    result = subprocess.run(cmd, cwd=REPO_ROOT)
    if result.returncode != 0:
        print(f"\n[cli] ERROR: {label} failed (exit {result.returncode})")
        return False
    return True


def resolve_script(name: str, use_test: bool) -> Path:
    """Resolve a stage script path, preferring working-v2 when --test is enabled."""
    if use_test:
        candidates = {
            "ingest.py": WORKING_V2_DIR / "ingest_v2.py",
            "llm_study.py": WORKING_V2_DIR / "llm_study.py",
            "file_evidence.py": WORKING_V2_DIR / "file_evidence.py",
            "llm_obsunits.py": WORKING_V2_DIR / "llm_obsunits.py",
            "ner.py": WORKING_V2_DIR / "ner.py",
            "build_skeleton.py": CODE_DIR / "build_skeleton.py",
        }
        path = candidates.get(name)
        if path and path.exists():
            return path
    return CODE_DIR / name


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the full MIAPPE extraction pipeline (refactored) on a single PDF."
    )
    parser.add_argument("--input", "-i", required=True, help="Input PDF file")
    parser.add_argument(
        "--model", "-m", default="gpt-5-mini",
        help="OpenAI model for LLM stages (default: gpt-5-mini)"
    )
    parser.add_argument(
        "--output-dir", default="outputs",
        help="Root output directory (default: outputs/)"
    )
    parser.add_argument(
        "--stage1-only", action="store_true",
        help="Stop after ingest (PDF parsing only, no LLM)"
    )
    parser.add_argument(
        "--skip-ner", action="store_true",
        help="Stop after llm_obsunits (skip NER and skeleton)"
    )
    parser.add_argument(
        "--test", action="store_true",
        help="Run the pipeline against code/working-v2 scripts where available"
    )
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    if not input_path.exists():
        raise SystemExit(f"Input file not found: {input_path}")

    date_str = datetime.now().strftime("%y%m%d")
    run_name = f"{input_path.stem}_{date_str}"
    doc_dir = Path(args.output_dir) / run_name

    print(f"[cli] Input:      {input_path}")
    print(f"[cli] Output dir: {doc_dir}")
    print(f"[cli] Model:      {args.model}")
    print(f"[cli] Run name:   {run_name}")
    print(f"[cli] Test mode:  {args.test}")

    uv = ["uv", "run", "python"]

    # ------------------------------------------------------------------
    # ingest.py: PDF parsing + structured JSON
    # ------------------------------------------------------------------
    ingest_cmd = [
        *uv, str(resolve_script("ingest.py", args.test)),
        "--input", str(input_path),
        "--output-dir", args.output_dir,
        "--run-name", run_name,
    ]
    if not run(ingest_cmd, "ingest.py: PDF parsing + structured JSON"):
        raise SystemExit(1)

    if args.stage1_only:
        print(f"\n[cli] Ingest complete. Output: {doc_dir}")
        return

    # ------------------------------------------------------------------
    # llm_study.py: study-level LLM extraction
    # ------------------------------------------------------------------
    llm_study_cmd = [
        *uv, str(resolve_script("llm_study.py", args.test)),
        "--input", str(doc_dir),
        "--model", args.model,
    ]
    if not run(llm_study_cmd, "llm_study.py: study-level LLM extraction"):
        raise SystemExit(1)

    file_evidence_script = resolve_script("file_evidence.py", args.test)
    if file_evidence_script.exists():
        file_evidence_cmd = [
            *uv, str(file_evidence_script),
            "--input", str(doc_dir),
        ]
        if not run(file_evidence_cmd, "file_evidence.py: supplemental file evidence summarization"):
            raise SystemExit(1)
    if args.test:
        file_evidence_llm_script = WORKING_V2_DIR / "file_evidence_llm.py"
        if file_evidence_llm_script.exists():
            file_evidence_llm_cmd = [
                *uv, str(file_evidence_llm_script),
                "--input", str(doc_dir),
                "--model", args.model,
            ]
            if not run(file_evidence_llm_cmd, "file_evidence_llm.py: LLM enrichment of supplemental file evidence"):
                raise SystemExit(1)

    # ------------------------------------------------------------------
    # llm_obsunits.py: observation units + samples
    # ------------------------------------------------------------------
    obsunits_cmd = [
        *uv, str(resolve_script("llm_obsunits.py", args.test)),
        "--input", str(doc_dir),
        "--model", args.model,
    ]
    if not run(obsunits_cmd, "llm_obsunits.py: observation units + samples"):
        raise SystemExit(1)

    if args.skip_ner:
        print(f"\n[cli] Stopped after llm_obsunits. Output: {doc_dir}")
        return

    # ------------------------------------------------------------------
    # ner.py: PhraseMatcher + EntityRuler + vector similarity
    # ------------------------------------------------------------------
    ner_cmd = [
        *uv, str(resolve_script("ner.py", args.test)),
        "--input", str(doc_dir),
        "--no-log",
    ]
    if not run(ner_cmd, "ner.py: ontology grounding + vector similarity"):
        raise SystemExit(1)

    # ------------------------------------------------------------------
    # build_skeleton.py: MIAPPE skeleton assembly
    # ------------------------------------------------------------------
    skeleton_cmd = [
        *uv, str(resolve_script("build_skeleton.py", args.test)),
        "--input", str(doc_dir),
        "--no-log",
    ]
    if not run(skeleton_cmd, "build_skeleton.py: MIAPPE skeleton assembly"):
        raise SystemExit(1)

    # ------------------------------------------------------------------
    # Done
    # ------------------------------------------------------------------
    print(f"\n{'='*60}")
    print(f"  Pipeline complete.")
    print(f"  Output: {doc_dir}/")
    print(f"{'='*60}\n")

    if doc_dir.exists():
        key_files = [
            "*_ingest.json",
            "*_llm_study.json",
            "*_file_evidence.json",
            "*_file_evidence_enriched.json",
            "*_llm_obsunits.json",
            "*_skeleton.json",
        ]
        for pattern in key_files:
            matches = list(doc_dir.glob(pattern))
            if matches:
                print(f"  {matches[0].name}")


if __name__ == "__main__":
    main()
