"""
llm_harness.py — run-directory coding-harness extraction for supplemental MIAPPE enrichment.

Primary supported task:
- inspect a run directory
- build deterministic supplemental-file context artifacts
- read ingest/study/MIAPPE target resources
- write row-level MIAPPE-style enrichment JSON for file-dependent objects
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

try:
    from .config import DEFAULT_HARNESS, HARNESS_CONFIGS, SKILLS_DIR
    from .artifact import build_file_evidence, build_file_evidence_compact
    from .file_context import ensure_file_context
    from .file_enrichment_models import FileEnrichmentOutput
    from .miappe_targets import write_file_enrichment_target
except ImportError:
    PIPELINE_DIR = Path(__file__).resolve().parent
    if str(PIPELINE_DIR) not in sys.path:
        sys.path.insert(0, str(PIPELINE_DIR))
    from config import DEFAULT_HARNESS, HARNESS_CONFIGS, SKILLS_DIR
    from artifact import build_file_evidence, build_file_evidence_compact
    from file_context import ensure_file_context
    from file_enrichment_models import FileEnrichmentOutput
    from miappe_targets import write_file_enrichment_target


SCHEMAS_DIR = SKILLS_DIR.parent / "resources" / "schemas"
MIAPPE_RESOURCE_PATH = SKILLS_DIR.parent / "resources" / "miappe.json"


_PIPELINE_ARTIFACT_PATTERNS = [
    "_ingest.json",
    "_llm_study.json",
    "_file_evidence.json",
    "_file_evidence_compact.json",
    "_file_context.json",
    "_llm_file_enrichment.json",
    "_harness_file_enrichment.jsonl",
    "_llm_obsunits.json",
    "_harness_obsunits.jsonl",
    "_skeleton.json",
    "_ner_entities.json",
    "_ner_phrases.json",
    "_ner_phrases_debug.json",
    "_ner_phrases_summary.txt",
    "_ner_vectors.json",
    "_ner_vectors_summary.txt",
    "_ner_depparse_ents.json",
    "_ner_text.txt",
    "_console.txt",
    "_summary.json",
    "_summary.txt",
    # Staged copies the harness puts in the run dir:
    "file_enrichment_output_schema.json",
    "file_enrichment_target.json",
    "obsunit_harness_output_schema.json",
    # Phase 2 batch logs at parent level (defensive — they live one dir up,
    # but include the pattern in case a future caller drops them here):
    "phase2_batch_",
]
_PIPELINE_DIR_NAMES = {"files", "auxiliary"}


def archive_subagent_scratch_files(doc_dir: Path) -> int:
    """Move non-pipeline files in doc_dir to doc_dir/auxiliary/<timestamp>/.

    Pipeline artifacts (see _PIPELINE_ARTIFACT_PATTERNS) and the `files/` and
    `auxiliary/` subdirectories are preserved. Returns the number of files
    moved.
    """
    auxiliary_root = doc_dir / "auxiliary"
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest_dir: Optional[Path] = None
    moved = 0
    for child in sorted(doc_dir.iterdir()):
        if child.is_dir() and child.name in _PIPELINE_DIR_NAMES:
            continue
        if child.is_dir():
            continue
        if any(p in child.name for p in _PIPELINE_ARTIFACT_PATTERNS):
            continue
        if dest_dir is None:
            dest_dir = auxiliary_root / ts
            dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(child), str(dest_dir / child.name))
        moved += 1
    if moved:
        print(f"[harness] archived {moved} subagent scratch file(s) to {dest_dir}")
    return moved


def write_json(path: Path, data: object, indent: int | None = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=indent, ensure_ascii=False), encoding="utf-8")


def build_command(instruction: str, harness_cfg: dict, model: str) -> list[str]:
    cmd = [
        harness_cfg["executable"],
        *harness_cfg.get("subcommand", []),
    ]
    model_flag = harness_cfg.get("model_flag")
    if model_flag:
        cmd.extend([model_flag, model])
    cmd.extend(harness_cfg.get("extra_flags", []))
    prompt_flag = harness_cfg.get("prompt_flag")
    if prompt_flag:
        cmd.extend([prompt_flag, instruction])
    else:
        cmd.append(instruction)
    return cmd


DEFAULT_TIMEOUT_SECONDS = 600
FILE_ENRICHMENT_TIMEOUT_SECONDS = 1800


def run_harness(cmd: list[str], cwd: Path, log_path: Optional[Path] = None, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> str:
    print(f"[harness] Running: {cmd[0]} {cmd[1][:80]}...")
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        partial_stdout = exc.stdout or ""
        partial_stderr = exc.stderr or ""
        if log_path is not None:
            log_path.write_text(partial_stdout, encoding="utf-8")
            print(f"[harness] Partial stream log saved after timeout: {log_path}")
        raise RuntimeError(
            f"Harness timed out after {timeout} seconds.\n"
            f"Partial STDERR: {partial_stderr[:2000]}\n"
            f"Partial STDOUT: {partial_stdout[:2000]}"
        ) from exc
    if log_path is not None:
        log_path.write_text(result.stdout, encoding="utf-8")
        print(f"[harness] Stream log saved: {log_path}")
    if result.returncode != 0:
        raise RuntimeError(
            f"Harness exited {result.returncode}:\n"
            f"STDERR: {result.stderr[:2000]}\n"
            f"STDOUT: {result.stdout[:2000]}"
        )
    return result.stdout


def load_skill(skill_name: str) -> str:
    path = SKILLS_DIR / skill_name
    if not path.exists():
        raise FileNotFoundError(f"Skill file not found: {path}")
    return path.read_text(encoding="utf-8")


def stage_schema_copy(doc_dir: Path, schema_name: str) -> Path:
    src = SCHEMAS_DIR / schema_name
    if not src.exists():
        raise FileNotFoundError(f"Schema file not found: {src}")
    dest = doc_dir / schema_name
    shutil.copy2(src, dest)
    return dest


def stage_file_copy(doc_dir: Path, src: Path) -> Path:
    if not src.exists():
        raise FileNotFoundError(f"Required file not found: {src}")
    dest = doc_dir / src.name
    shutil.copy2(src, dest)
    return dest


def validate_obsunit_output(out_path: Path) -> None:
    try:
        data = json.loads(out_path.read_text(encoding="utf-8"))
        try:
            from .llm import ObsUnitLLMOutput
        except ImportError:
            from llm import ObsUnitLLMOutput
        ObsUnitLLMOutput.model_validate(data)
        print("✅ [harness] obsunit output schema OK")
    except Exception as exc:
        print(f"⚠️ [harness] obsunit output validation warning: {exc}")


def validate_file_enrichment_output(out_path: Path) -> None:
    def audit_file_enrichment_data(data: dict) -> list[str]:
        observations = data.get("observations", []) or []
        samples = data.get("samples", []) or []
        analytical_summaries = data.get("analytical_summaries", []) or []
        warnings: list[str] = []

        unlinked_count = sum(
            1 for row in observations
            if row.get("obsUnitId") in (None, "", [])
            and row.get("sampleId") in (None, "", [])
            and row.get("biologicalMaterialId") in (None, "", [])
        )
        if unlinked_count:
            warnings.append(
                f"{unlinked_count} observations have no obsUnitId, sampleId, or biologicalMaterialId; move summary-only rows to analytical_summaries"
            )

        sample_linked_count = sum(1 for row in observations if row.get("sampleId") not in (None, "", []))
        if samples and sample_linked_count == 0:
            warnings.append(
                "samples are present but no observations reference sampleId; propagate sample links or remove the weak sample layer"
            )

        if analytical_summaries:
            warnings.append(
                f"{len(analytical_summaries)} analytical_summaries rows present for non-MIAPPE summary outputs"
            )
        return warnings

    try:
        data = json.loads(out_path.read_text(encoding="utf-8"))
        FileEnrichmentOutput.model_validate(data)
        for warning in audit_file_enrichment_data(data):
            print(f"⚠️ [harness] file enrichment audit: {warning}")
        print("✅ [harness] file enrichment output schema OK")
    except Exception as exc:
        print(f"⚠️ [harness] file enrichment output validation warning: {exc}")
        try:
            data = json.loads(out_path.read_text(encoding="utf-8"))
            for warning in audit_file_enrichment_data(data):
                print(f"⚠️ [harness] file enrichment audit: {warning}")
        except Exception:
            pass


def ensure_file_evidence(doc_dir: Path, ingest_path: Path, doc_slug: str) -> Path:
    """Ensure file_evidence is on disk; always emit the compact companion too.

    Always emits both the full and compact files. The compact companion stays
    under ~200 KB so the harness subagent's Read tool call lands under the
    256 KB cap. The full file is preserved for forensics. Returns the
    compact path; the harness skill prompt substitutes it as
    `{file_evidence_path}`.
    """
    full_path = doc_dir / f"{doc_slug}_file_evidence.json"
    compact_path = doc_dir / f"{doc_slug}_file_evidence_compact.json"
    if not full_path.exists():
        parsed_doc = json.loads(ingest_path.read_text(encoding="utf-8"))
        evidence = build_file_evidence(parsed_doc)
        write_json(full_path, evidence)
        print(f"[harness] file evidence JSON written: {full_path}")
    if not compact_path.exists():
        evidence = json.loads(full_path.read_text(encoding="utf-8"))
        # Unindented (indent=None) so the compact companion honors the 256 KB Read cap (F-art).
        write_json(compact_path, build_file_evidence_compact(evidence), indent=None)
        print(f"[harness] file evidence compact JSON written: {compact_path}")
    return compact_path


def run_obsunit_task(doc_dir: Path, harness_cfg: dict, model: str) -> None:
    ingest_files = sorted(doc_dir.glob("*_ingest.json"))
    if not ingest_files:
        raise SystemExit(f"[harness] No *_ingest.json found in {doc_dir}")

    for ingest_path in ingest_files:
        doc_slug = ingest_path.name.replace("_ingest.json", "")
        out_path = doc_dir / f"{doc_slug}_llm_obsunits.json"
        log_path = doc_dir / f"{doc_slug}_harness_obsunits.jsonl"

        print(f"[harness] obsunit extraction for {doc_slug}")

        skill = load_skill("obsunit_extraction.md")
        schema_path = stage_schema_copy(doc_dir, "obsunit_harness_output_schema.json")
        instruction = (
            skill
            .replace("{run_dir}", str(doc_dir))
            .replace("{ingest_path}", str(ingest_path))
            .replace("{schema_path}", str(schema_path))
            .replace("{out_path}", str(out_path))
        )

        cmd = build_command(instruction, harness_cfg, model)
        run_harness(cmd, cwd=doc_dir, log_path=log_path)

        if out_path.exists():
            print(f"✅ [harness] obsunit JSON written: {out_path}")
            validate_obsunit_output(out_path)
        else:
            print(f"⚠️ [harness] obsunits: output file not found after harness run: {out_path}")


def run_file_enrichment_task(doc_dir: Path, harness_cfg: dict, model: str, timeout: int) -> None:
    ingest_files = sorted(doc_dir.glob("*_ingest.json"))
    if not ingest_files:
        raise SystemExit(f"[harness] No *_ingest.json found in {doc_dir}")

    for ingest_path in ingest_files:
        doc_slug = ingest_path.name.replace("_ingest.json", "")
        study_path = doc_dir / f"{doc_slug}_llm_study.json"
        if not study_path.exists():
            raise SystemExit(f"[harness] Study JSON not found for {doc_slug}: {study_path}")

        print(f"[harness] file enrichment for {doc_slug}")

        out_path = doc_dir / f"{doc_slug}_llm_file_enrichment.json"
        log_path = doc_dir / f"{doc_slug}_harness_file_enrichment.jsonl"
        file_evidence_path = ensure_file_evidence(doc_dir, ingest_path, doc_slug)
        file_context_path = ensure_file_context(doc_dir, doc_slug)
        target_src = write_file_enrichment_target()

        skill = load_skill("file_enrichment.md")
        schema_path = stage_schema_copy(doc_dir, "file_enrichment_output_schema.json")
        target_path = stage_file_copy(doc_dir, target_src)
        supplemental_dir = doc_dir / "files"
        instruction = (
            skill
            .replace("{run_dir}", str(doc_dir))
            .replace("{ingest_path}", str(ingest_path))
            .replace("{study_path}", str(study_path))
            .replace("{miappe_path}", str(MIAPPE_RESOURCE_PATH))
            .replace("{target_path}", str(target_path))
            .replace("{schema_path}", str(schema_path))
            .replace("{supplemental_dir}", str(supplemental_dir))
            .replace("{file_context_path}", str(file_context_path))
            .replace("{file_evidence_path}", str(file_evidence_path))
            .replace("{out_path}", str(out_path))
        )

        cmd = build_command(instruction, harness_cfg, model)
        run_harness(cmd, cwd=doc_dir, log_path=log_path, timeout=timeout)

        if out_path.exists():
            print(f"✅ [harness] file enrichment JSON written: {out_path}")
            validate_file_enrichment_output(out_path)
            archive_subagent_scratch_files(doc_dir)
        else:
            print(f"⚠️ [harness] file enrichment: output file not found after harness run: {out_path}")


def find_doc_dirs(input_dir: Path) -> list[Path]:
    if list(input_dir.glob("*_ingest.json")):
        return [input_dir]
    return [d for d in sorted(input_dir.iterdir()) if d.is_dir() and list(d.glob("*_ingest.json"))]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run coding-harness extraction tasks for harness run directories"
    )
    parser.add_argument("--task", choices=["obsunits", "file-enrichment"], required=True)
    parser.add_argument("--input", "-i", required=True, help="Run directory (or parent of run dirs)")
    parser.add_argument("--model", "-m", default=None, help="Override default model for the harness")
    parser.add_argument(
        "--harness",
        default=DEFAULT_HARNESS,
        choices=list(HARNESS_CONFIGS.keys()),
        help=f"Harness to use (default: {DEFAULT_HARNESS})",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=None,
        help="Override harness subprocess timeout in seconds.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_path = Path(args.input).expanduser().resolve()
    if not input_path.exists():
        raise SystemExit(f"Input path does not exist: {input_path}")

    harness_cfg = HARNESS_CONFIGS[args.harness]
    model = args.model or harness_cfg["default_model"]

    print(f"[harness] task={args.task}  harness={args.harness}  model={model}")

    doc_dirs = find_doc_dirs(input_path)
    if not doc_dirs:
        raise SystemExit(f"No run directories with *_ingest.json found under {input_path}")

    for doc_dir in doc_dirs:
        if args.task == "obsunits":
            run_obsunit_task(doc_dir, harness_cfg, model)
        elif args.task == "file-enrichment":
            timeout = args.timeout or FILE_ENRICHMENT_TIMEOUT_SECONDS
            run_file_enrichment_task(doc_dir, harness_cfg, model, timeout)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
