"""LLM review driver for the ISA-Tab → gold JSON converter.

Uses the existing claude-code harness pattern from harness/pipeline/llm_harness.py.
The LLM:
  1. Reads the deterministic gold JSON
  2. Skims the raw ISA-Tab files (uses Bash for big files, openpyxl for xlsx)
  3. Writes its verdict (approved or corrected gold) to <study_dir>/_gold_review_result.json
The stream-json transcript is logged to <study_dir>/_gold_review.jsonl for forensic audit.

See: docs/superpowers/specs/2026-05-25-gold-standard-phase2-design.md
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

try:
    from harness.pipeline.config import HARNESS_CONFIGS
    from harness.pipeline.llm_harness import build_command
except ImportError:
    PIPELINE_DIR = Path(__file__).resolve().parents[1] / "pipeline"
    if str(PIPELINE_DIR) not in sys.path:
        sys.path.insert(0, str(PIPELINE_DIR))
    from config import HARNESS_CONFIGS
    from llm_harness import build_command


DEFAULT_TIMEOUT_SECONDS = 600  # 10 min ceiling; expected runtime ~2-3 min for a structural review
SKILL_FILE = Path(__file__).parents[1] / "skills" / "isa_tab_gold_review.md"


def _load_skill_text() -> str:
    return SKILL_FILE.read_text(encoding="utf-8")


def _build_instruction(study_dir: Path, deterministic_gold_path: Path, result_path: Path) -> str:
    skill = _load_skill_text()
    isa_tab_dir = study_dir / "isa_tab"
    instruction = (
        skill.replace("{isa_tab_dir}", str(isa_tab_dir.resolve()))
             .replace("{deterministic_gold_path}", str(deterministic_gold_path.resolve()))
             .replace("{result_path}", str(result_path.resolve()))
    )
    return instruction


def run_review_task(
    study_dir: Path,
    deterministic_gold_path: Path,
    *,
    model: str = "claude-sonnet-4-6",
    runner: Literal["claude", "codex"] = "claude",
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    log_path: Path | None = None,
) -> tuple[Literal["approved", "corrected", "error"], dict | None]:
    """Drive an LLM review pass over the deterministic gold JSON via claude -p.

    Returns:
        ("approved", None)           — gold is correct, leave as-is
        ("corrected", new_gold_dict) — caller should replace the file
        ("error", None)              — LLM failed or output unparseable
    """
    if not deterministic_gold_path.exists():
        return ("error", None)
    if not study_dir.is_dir():
        return ("error", None)

    result_path = study_dir / "_gold_review_result.json"
    # Clear any prior result so we know if the LLM actually wrote it
    if result_path.exists():
        result_path.unlink()

    instruction = _build_instruction(study_dir, deterministic_gold_path, result_path)

    # Use the existing harness config — same flags as file_enrichment task
    harness_key = "claude-code" if runner == "claude" else "codex"
    harness_cfg = HARNESS_CONFIGS[harness_key]
    cmd = build_command(instruction, harness_cfg, model)

    if log_path is None:
        log_path = study_dir / "_gold_review.jsonl"

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(study_dir),
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as exc:
        try:
            partial = getattr(exc, "stdout", "") or ""
            log_path.write_text(
                f"# isa_tab_gold_review subprocess error for {study_dir.name}\n"
                f"# error: {exc}\n\n{partial}",
                encoding="utf-8",
            )
        except OSError:
            pass
        return ("error", None)

    # Save stream-json transcript for forensics
    try:
        log_path.write_text(result.stdout, encoding="utf-8")
    except OSError:
        pass

    if result.returncode != 0:
        return ("error", None)

    # Read the result file the LLM was supposed to write
    if not result_path.exists():
        return ("error", None)

    try:
        parsed = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return ("error", None)

    if not isinstance(parsed, dict):
        return ("error", None)

    status = parsed.get("status")
    if status == "approved":
        return ("approved", None)
    if status == "corrected":
        gold = parsed.get("gold")
        if isinstance(gold, dict):
            return ("corrected", gold)
        return ("error", None)
    return ("error", None)
