from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional


@dataclass
class Opts:
    backend: Optional[str] = None          # "claude-code" | "codex" | None (OpenAI-only)
    use_staged_files: bool = False
    only: Optional[str] = None             # run exactly one stage
    start_from: Optional[str] = None       # start the chain at this stage
    until: Optional[str] = None            # end the chain after this stage (inclusive)
    force: bool = False
    yolo: bool = False
    model: Optional[str] = None          # OpenAI stages (study/obsunits)
    harness_model: Optional[str] = None  # claude -p / codex stage; None => config default
    no_geocode: bool = True                # skeleton runs with --no-geocode by default


# Canonical ordered chain. NOTE: study + obsunits (cheap OpenAI calls) run BEFORE
# the harness (claude -p file-enrichment) by design — this is an intentional reorder,
# not the historical order. It is dependency-safe: obsunits reads only the study output
# (*_llm_study.json) and artifact's *_file_evidence.json (via load_supporting_file_evidence
# in llm.py) — it does NOT consume the harness output *_llm_file_enrichment.json.
# `merge` is a non-subprocess pseudo-stage (discovery only).
_BASE_CHAIN = ["ingest", "merge", "artifact", "study", "obsunits",
               "harness", "ner", "skeleton", "ner-dep", "skeleton2"]

_STAGE_META = {
    "ingest":    {"glob": "*_ingest.json"},
    "merge":     {"glob": None},
    "artifact":  {"glob": "*_file_evidence.json"},
    "study":     {"glob": "*_llm_study.json", "checkpoint": "C1"},
    "obsunits":  {"glob": "*_llm_obsunits.json"},
    "harness":   {"glob": "*_llm_file_enrichment.json", "checkpoint": "C2"},
    "ner":       {"glob": "*_ner_entities.json"},
    "skeleton":  {"glob": "*_skeleton.json"},
    "ner-dep":   {"glob": None},
    "skeleton2": {"glob": None},
}


@dataclass
class Stage:
    name: str
    output_glob: Optional[str] = None
    checkpoint_before: Optional[str] = None
    kind: str = "subprocess"               # "subprocess" | "merge"


def build_stage_plan(opts: Opts) -> list[Stage]:
    if opts.only:
        if opts.only not in _STAGE_META:
            raise ValueError(f"unknown --only stage: {opts.only}")
        return [Stage(opts.only, _STAGE_META[opts.only]["glob"], None,
                      kind="merge" if opts.only == "merge" else "subprocess")]

    chain = list(_BASE_CHAIN)
    if opts.use_staged_files:
        chain.remove("merge")
    if opts.backend is None:
        chain.remove("harness")

    if opts.start_from:
        if opts.start_from not in chain:
            raise ValueError(f"--from stage not in plan: {opts.start_from}")
        chain = chain[chain.index(opts.start_from):]

    # --until bounds the END of the chain (inclusive). It is applied AFTER the
    # --from slice so the index is relative to the already-sliced chain; looking
    # it up in _BASE_CHAIN would silently produce a wrong-length plan.
    if opts.until:
        if opts.until not in _STAGE_META:
            raise ValueError(f"unknown --until stage: {opts.until}")
        if opts.until not in chain:
            if (opts.start_from
                    and _BASE_CHAIN.index(opts.until) < _BASE_CHAIN.index(opts.start_from)):
                raise ValueError(
                    f"--until {opts.until} precedes --from {opts.start_from}; "
                    f"that plan would run no stages"
                )
            raise ValueError(f"--until stage not in plan: {opts.until}")
        chain = chain[: chain.index(opts.until) + 1]

    plan: list[Stage] = []
    for name in chain:
        meta = _STAGE_META[name]
        plan.append(Stage(
            name=name,
            output_glob=meta["glob"],
            checkpoint_before=meta.get("checkpoint"),
            kind="merge" if name == "merge" else "subprocess",
        ))
    return plan


def confirm_checkpoint(
    label: str,
    payload: str,
    *,
    yolo: bool,
    isatty: Callable[[], bool] = sys.stdin.isatty,
    reader: Callable[[], str] = input,
) -> None:
    """Gate a checkpoint. yolo => proceed silently. Non-TTY without yolo => abort
    (never hang a background run). Otherwise print payload and require 'y'."""
    if yolo:
        return
    if not isatty():
        raise SystemExit(
            f"[cli] checkpoint {label} reached on a non-interactive stdin. "
            f"Re-run with --yolo to bypass checkpoints in unattended mode."
        )
    print(f"\n{'=' * 60}\n  CHECKPOINT {label}\n{'=' * 60}")
    print(payload)
    answer = reader().strip().lower()
    if answer != "y":
        raise SystemExit(f"[cli] checkpoint {label} declined — stopping.")


_REVIEW_SECTIONS = [
    "observation_units", "observed_variables", "observations",
    "biological_materials", "samples", "analytical_summaries", "data_files",
]


# Object families the file-enrichment "too-large escape clause" can cap
# (harness/skills/file_enrichment.md). When it fires, the subagent enumerates at
# most 10,000 rows and records the real total in linkage_notes — which is honest,
# but a reader of the REVIEW counts alone would take "9999" for the study's size.
_CAPPABLE_SECTIONS = ("biological_materials", "observation_units", "samples",
                      "observations", "analytical_summaries")
_TRUNCATION_MARKERS = ("too-large escape clause", "partial enumeration",
                       "rows enumerated", "not enumerated")


def _truncated_sections(skeleton: dict) -> list[str]:
    """Sections whose count is a capped enumeration rather than a real total.

    Detected from the linkage_notes the escape clause is required to write, not
    from a magic number — the model emits 9999 as readily as 10000, and a study
    could legitimately have exactly 10,000 rows.
    """
    notes = skeleton.get("linkage_notes")
    if not isinstance(notes, list):
        return []
    blob = " ".join(
        str(n.get("note", "")) for n in notes if isinstance(n, dict)
    ).lower()
    if not any(marker in blob for marker in _TRUNCATION_MARKERS):
        return []
    out = []
    for section in _CAPPABLE_SECTIONS:
        rows = skeleton.get(section)
        if isinstance(rows, list) and len(rows) >= 9_000:
            out.append(section)
    return out


def compute_review(skeleton: dict) -> dict:
    def lst(key):
        v = skeleton.get(key)
        return v if isinstance(v, list) else []

    ous = lst("observation_units")
    typ = sum(1 for u in ous if u.get("observationUnitType") is not None)
    pub = (skeleton.get("study_metadata") or {}).get("associatedPublication")
    return {
        "counts": {s: len(lst(s)) for s in _REVIEW_SECTIONS},
        "truncated_sections": _truncated_sections(skeleton),
        "ou_type_populated": f"{typ}/{len(ous)}",
        "sanity": {
            "f9_invalid_po": sum(
                1 for o in lst("observed_variables")
                if o.get("traitEntityAccessionNumber") == "PO:0030104"
            ),
            "f10_selfref": sum(
                1 for b in lst("biological_materials")
                if pub and b.get("materialSourceDoi") == pub
            ),
            "data_files_with_link": sum(
                1 for d in lst("data_files") if d.get("dataFileLink")
            ),
        },
    }


def format_review(study: str, skeleton: dict) -> str:
    r = compute_review(skeleton)
    lines = [f"\n######## REVIEW: {study} ########"]
    truncated = set(r["truncated_sections"])
    for sec, n in r["counts"].items():
        mark = "  <-- TRUNCATED (capped enumeration, see linkage_notes)" if sec in truncated else ""
        lines.append(f"  {sec:24} {n}{mark}")
    lines.append(f"  OU type populated        {r['ou_type_populated']}")
    s = r["sanity"]
    lines.append(
        f"  SANITY: F9 invalid PO:0030104={s['f9_invalid_po']} (want 0) | "
        f"F10 self-ref={s['f10_selfref']} (want 0) | "
        f"data_files w/link={s['data_files_with_link']}"
    )
    lines.append(f"######## END REVIEW: {study} ########")
    return "\n".join(lines)


def write_status(run_dir: Path, stage: str, rc: int, elapsed_s: float) -> None:
    line = f"{stage} | rc={rc} | {elapsed_s:.1f}s\n"
    with open(Path(run_dir) / "_pipeline_status.log", "a", encoding="utf-8") as fh:
        fh.write(line)


def stage_output_exists(run_dir: Path, stage: Stage) -> bool:
    if not stage.output_glob:
        return False
    return bool(list(Path(run_dir).glob(stage.output_glob)))


def build_file_manifest(run_dir: Path) -> str:
    files_root = Path(run_dir) / "files"
    if not files_root.is_dir():
        return "  (no files/ directory — acquisition produced no local files)"
    rows = []
    for p in sorted(files_root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(files_root)
            kb = p.stat().st_size / 1024
            rows.append(f"  {str(rel):50} {kb:8.1f} KB")
    return "\n".join(rows) if rows else "  (files/ is empty)"
