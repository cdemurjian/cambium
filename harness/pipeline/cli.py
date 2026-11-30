#!/usr/bin/env python3
"""Canonical single-document pipeline runner.

Chain: ingest -> artifact -> [C1] -> study -> obsunits -> [C2] -> harness
       -> ner -> skeleton -> ner --depparse-only -> skeleton

Discovery (default) live-pulls + merges into input_pdfs/files/<stem>/.
--use-staged-files imports the staged tree instead. Two confirmation
checkpoints (C1 after files, C2 before the harness) unless --yolo.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# Dual import: relative when loaded as a package (pytest / `python -m`), sibling
# when run as a script (`uv run python harness/pipeline/cli.py`), where sys.path[0]
# is harness/pipeline/ rather than the repo root. Mirrors llm_harness.py.
try:
    from .runner import (
        Opts, Stage, build_stage_plan, confirm_checkpoint, stage_output_exists,
        write_status, build_file_manifest, format_review,
    )
    from .file_merge import merge_run_files
    from .helpers import slugify
except ImportError:
    if str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    from runner import (
        Opts, Stage, build_stage_plan, confirm_checkpoint, stage_output_exists,
        write_status, build_file_manifest, format_review,
    )
    from file_merge import merge_run_files
    from helpers import slugify

PIPELINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PIPELINE_DIR.parent.parent
FILES_ROOT = REPO_ROOT / "input_pdfs" / "files"
UV = ["uv", "run", "python"]
STAGES = {n: PIPELINE_DIR / f"{n}.py" for n in ("ingest", "artifact", "llm", "ner", "skeleton", "llm_harness")}


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Canonical single-doc pipeline runner.")
    p.add_argument("--input", "-i", required=True)
    p.add_argument("--output-dir", default="outputs")
    p.add_argument("--run-name", default=None)
    p.add_argument("--model", "-m", default=None,
                   help="model for the OpenAI stages (study/obsunits); NOT the harness")
    p.add_argument("--harness-model", default=None,
                   help="model for the claude -p / codex harness stage. Omit to use "
                        "config.py HARNESS_CONFIGS[<backend>]['default_model']. Kept "
                        "separate from -m so an OpenAI model cannot leak into the harness.")
    p.add_argument("--use-staged-files", action="store_true")
    p.add_argument("--staged-files-root", default=None)
    p.add_argument("--yolo", action="store_true", help="skip both confirmation checkpoints")
    p.add_argument("--force", action="store_true", help="re-run stages even if output exists")
    p.add_argument("--from", dest="start_from", default=None)
    p.add_argument("--until", default=None,
                   help="stop after this stage (inclusive); pairs with --from. "
                        "Lets a non-TTY caller stop at a checkpoint boundary "
                        "without --yolo, which skips both checkpoints.")
    p.add_argument("--only", default=None)
    p.add_argument("--geocode", action="store_true", help="enable Nominatim geocoding (default: off / --no-geocode)")
    b = p.add_mutually_exclusive_group()
    b.add_argument("--claude-code", action="store_true")
    b.add_argument("--codex", action="store_true")
    args = p.parse_args(argv)
    if args.only and (args.start_from or args.until):
        p.error("--only runs exactly one stage; it cannot be combined with --from or --until")
    if "ingest" in (args.only, args.start_from):
        # --only/--from force run_dir == input_path, i.e. an existing RUN dir, and
        # ingest accepts any .txt in a directory (ingest.py + config.py INPUT
        # extensions). A run dir holds *_ner_text.txt, *_ner_phrases_summary.txt
        # and *_ner_vectors_summary.txt, so this would re-ingest the NER dump as
        # if it were the paper. There is no legitimate use: a fresh run already
        # starts at ingest.
        p.error("ingest cannot be resumed onto a run directory; start a fresh run from the PDF")
    return args


_RUN_DATE_SUFFIX_RE = re.compile(r"_\d{6}$")


def study_stem_from_run_dir(name: str) -> str:
    """Map a run-directory name back to its curated staging slug.

    Run dirs carry decorations the staging tree does not: a backend suffix
    (_cc/_codex) and/or a _YYMMDD run date. input_pdfs/files/ is keyed by the
    bare slug, so `--only merge` on outputs/guerra-2019_260603 must resolve to
    guerra-2019, not guerra-2019_260603. Commit 099fd7d slugified only the
    fresh-run branch and left this one wrong.

    Only a 6-digit suffix is treated as a run date — le_floch_2026's _2026 is
    part of the study name.
    """
    for suffix in ("_cc", "_codex"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    name = _RUN_DATE_SUFFIX_RE.sub("", name)
    return slugify(name)


def opts_from_args(args) -> Opts:
    backend = "claude-code" if args.claude_code else ("codex" if args.codex else None)
    return Opts(backend=backend, use_staged_files=args.use_staged_files, only=args.only,
                start_from=args.start_from, until=args.until, force=args.force,
                yolo=args.yolo, model=args.model, harness_model=args.harness_model,
                no_geocode=not args.geocode)


def build_argv(stage: Stage, run_dir: Path, input_path: Path, args, opts) -> list[str]:
    model = opts.model or "gpt-5-mini"
    backend = opts.backend
    if stage.name == "ingest":
        cmd = [*UV, str(STAGES["ingest"]), "--input", str(input_path),
               "--output-dir", args.output_dir, "--run-name", run_dir.name]
        if args.use_staged_files:
            cmd.append("--use-staged-files")
        if args.staged_files_root:
            cmd += ["--staged-files-root", args.staged_files_root]
        return cmd
    if stage.name == "artifact":
        return [*UV, str(STAGES["artifact"]), "--input", str(run_dir)]
    if stage.name == "study":
        return [*UV, str(STAGES["llm"]), "--task", "study", "--input", str(run_dir), "--model", model]
    if stage.name == "obsunits":
        return [*UV, str(STAGES["llm"]), "--task", "obsunits", "--input", str(run_dir), "--model", model]
    if stage.name == "harness":
        if not backend:
            # `backend or "claude-code"` used to silently pick the PAID claude -p
            # path here. On a full run the harness stage is only in the plan when
            # a backend was requested, but --only/--from harness bypasses that.
            raise SystemExit(
                "the harness stage needs an explicit --claude-code or --codex; "
                "refusing to default to the paid claude -p backend"
            )
        cmd = [*UV, str(STAGES["llm_harness"]), "--task", "file-enrichment",
               "--input", str(run_dir), "--harness", backend]
        if opts.harness_model:
            cmd += ["--model", opts.harness_model]
        return cmd
    if stage.name in ("ner", "ner-dep"):
        cmd = [*UV, str(STAGES["ner"]), "--input", str(run_dir), "--no-log"]
        if stage.name == "ner-dep":
            cmd.append("--depparse-only")
        return cmd
    if stage.name in ("skeleton", "skeleton2"):
        cmd = [*UV, str(STAGES["skeleton"]), "--input", str(run_dir), "--no-log"]
        if not args.geocode:
            cmd.append("--no-geocode")
        return cmd
    raise ValueError(f"no argv for stage {stage.name}")


def run_stage_subprocess(stage: Stage, run_dir: Path, *, argv: list[str]) -> tuple[int, float]:
    print(f"\n{'=' * 60}\n  {stage.name}\n{'=' * 60}")
    t0 = time.monotonic()
    rc = subprocess.run(argv, cwd=REPO_ROOT).returncode
    return rc, time.monotonic() - t0


def run_pipeline(opts: Opts, *, run_dir: Path, study: str,
                 execute, confirm=confirm_checkpoint,
                 merge=merge_run_files, files_root: Path = FILES_ROOT) -> int:
    plan = build_stage_plan(opts)
    for stage in plan:
        if stage.checkpoint_before == "C1":
            confirm("C1", build_file_manifest(run_dir), yolo=opts.yolo)
        elif stage.checkpoint_before == "C2":
            confirm("C2", f"  study+obsunits complete in {run_dir.name}", yolo=opts.yolo)

        if stage.kind == "merge":
            res = merge(run_dir, files_root, stem=study)
            print(f"[cli] merge: +{res['added']} files, {res['skipped_duplicate']} dup-skipped")
            write_status(run_dir, "merge", 0, 0.0)
            continue

        if not opts.force and stage_output_exists(run_dir, stage):
            print(f"[cli] skip {stage.name} (output exists; use --force to re-run)")
            continue

        rc, elapsed = execute(stage, run_dir)
        write_status(run_dir, stage.name, rc, elapsed)
        if rc != 0:
            print(f"[cli] ERROR: {stage.name} failed (rc={rc}) — stopping.")
            return rc

    skel = sorted(run_dir.glob("*_skeleton.json"))
    if skel:
        print(format_review(study, json.loads(skel[0].read_text())))
    return 0


def main(argv=None) -> int:
    args = parse_args(argv)
    input_path = Path(args.input).expanduser().resolve()
    opts = opts_from_args(args)

    if args.only or args.start_from:
        run_dir = input_path
        if not run_dir.is_dir():
            raise SystemExit(f"--only/--from requires an existing run directory: {run_dir}")
        study = study_stem_from_run_dir(run_dir.name)
    else:
        if not input_path.exists():
            raise SystemExit(f"Input not found: {input_path}")
        run_name = args.run_name or f"{input_path.stem}_{datetime.now():%y%m%d}"
        run_dir = (Path(args.output_dir) / run_name).resolve()
        study = slugify(input_path.stem)

    def execute(stage, rd):
        return run_stage_subprocess(stage, rd, argv=build_argv(stage, rd, input_path, args, opts))

    return run_pipeline(opts, run_dir=run_dir, study=study, execute=execute)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
