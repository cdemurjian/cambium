#!/usr/bin/env python3
"""Spawn one Codex review per run directory for MIAPPE extraction quality."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "harness" / "resources" / "schemas" / "miappe_run_review_schema.json"


def find_run_dirs(root: Path) -> list[Path]:
    run_dirs: list[Path] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        if list(child.glob("*_ingest.json")) and list(child.glob("*_skeleton.json")) and (child / "skeleton_summary.json").exists():
            run_dirs.append(child)
    return run_dirs


def find_single(run_dir: Path, pattern: str) -> Path:
    matches = sorted(run_dir.glob(pattern))
    if len(matches) != 1:
        raise SystemExit(f"Expected exactly one {pattern} in {run_dir}, found {len(matches)}")
    return matches[0]


def build_prompt(run_dir: Path, ingest_path: Path, skeleton_path: Path, summary_path: Path) -> str:
    return f"""You are reviewing the quality of a MIAPPE extraction run.

Your task is to assess how well the overall extraction process worked for this one study.

Read these files in order:
1. Ingest JSON: {ingest_path}
2. Skeleton JSON: {skeleton_path}
3. Skeleton summary JSON: {summary_path}

Working directory for this review: {run_dir}

Review goals:
- Determine what kind of study this is from the ingest evidence.
- Judge whether the skeleton structure is appropriate for that study type.
- Distinguish between fields that are correctly empty versus fields that look missing or broken.
- Focus on MIAPPE object recovery quality, especially biological materials, observation units, samples, observed variables, observations, data files, and analytical summaries.
- Evaluate linkage quality. Strong linkage means observations are connected to observation units, biological materials, and samples when appropriate.
- Evaluate whether the extraction result aligns with the evidence in the ingest file.

Important review rules:
- Do not assume that zero samples is wrong. A study may legitimately have no physical sample layer.
- Do not assume that zero observations is wrong. A supplement may legitimately contain only summary-level outputs such as GWAS or population-statistics tables.
- Do not reward raw row counts by themselves. Prefer correct structure and correct linkage over larger counts.
- If a field is empty but that seems appropriate for the study type, say so explicitly under likely_correct_empties.
- If a field is filled but looks suspicious, overgeneralized, duplicated, or weakly evidenced, call that out under suspicious_or_broken_patterns.
- Pay attention to whether analytical summaries are being used appropriately instead of misfiled as MIAPPE observations.

Return valid JSON only, matching the provided schema exactly.
Be concrete and study-specific. Keep each list item short and direct.
"""


def run_review(run_dir: Path, model: str) -> tuple[Path, Path]:
    ingest_path = find_single(run_dir, "*_ingest.json")
    skeleton_path = find_single(run_dir, "*_skeleton.json")
    summary_path = run_dir / "skeleton_summary.json"
    prompt_path = run_dir / "miappe_review_prompt.txt"
    out_path = run_dir / "miappe_review.json"
    prompt = build_prompt(run_dir, ingest_path, skeleton_path, summary_path)
    prompt_path.write_text(prompt, encoding="utf-8")

    cmd = [
        "codex",
        "exec",
        "-m",
        model,
        "-C",
        str(run_dir),
        "--sandbox",
        "read-only",
        "--output-schema",
        str(SCHEMA_PATH),
        "--output-last-message",
        str(out_path),
        prompt,
    ]
    subprocess.run(cmd, check=True, cwd=REPO_ROOT)

    data = json.loads(out_path.read_text(encoding="utf-8"))
    review_md = run_dir / "miappe_review.md"
    review_md.write_text(render_markdown(data), encoding="utf-8")
    return out_path, review_md


def render_markdown(data: dict) -> str:
    lines = [
        f"# {data['doc_id']}",
        "",
        f"- Run dir: `{data['run_dir']}`",
        f"- Overall rating: `{data['overall_rating']}`",
        "",
        "## Overall Verdict",
        data["overall_verdict"],
        "",
        "## Coverage Assessment",
        data["coverage_assessment"],
        "",
        "## Entity Linkage Assessment",
        data["entity_linkage_assessment"],
        "",
        "## Evidence Alignment Assessment",
        data["evidence_alignment_assessment"],
        "",
        "## Filled Keys Interpretation",
    ]
    for item in data["filled_keys_interpretation"]:
        lines.append(f"- {item}")
    lines.extend(["", "## Empty Keys Interpretation"])
    for item in data["empty_keys_interpretation"]:
        lines.append(f"- {item}")
    lines.extend(["", "## Strengths"])
    for item in data["strengths"]:
        lines.append(f"- {item}")
    lines.extend(["", "## Weaknesses"])
    for item in data["weaknesses"]:
        lines.append(f"- {item}")
    lines.extend(["", "## Likely Correct Empties"])
    for item in data["likely_correct_empties"]:
        lines.append(f"- {item}")
    lines.extend(["", "## Suspicious Or Broken Patterns"])
    for item in data["suspicious_or_broken_patterns"]:
        lines.append(f"- {item}")
    lines.extend(["", "## Next Steps"])
    for item in data["next_steps"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run per-study Codex reviews for harness output directories.")
    parser.add_argument("--input", required=True, help="Root containing run directories.")
    parser.add_argument("--model", default="gpt-5.4", help="Codex model to use.")
    args = parser.parse_args()

    root = Path(args.input).expanduser().resolve()
    if not root.exists():
        raise SystemExit(f"Input path does not exist: {root}")

    run_dirs = find_run_dirs(root)
    if not run_dirs:
        raise SystemExit(f"No run directories found under {root}")

    for run_dir in run_dirs:
        print(f"[review] reviewing {run_dir.name}")
        json_path, md_path = run_review(run_dir, args.model)
        print(f"[review] wrote {json_path}")
        print(f"[review] wrote {md_path}")


if __name__ == "__main__":
    main()
