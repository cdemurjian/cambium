# Pipeline-Fixes — Startup / Handoff for a fresh agent (260531)

You are picking up an **in-progress, well-specified remediation effort**. Two prior chats finished and merged their work to `main`; this doc hands you the remaining **pipeline-quality fixes**. Read this top-to-bottom before touching anything.

---

## 0. TL;DR — what you're doing

A 16-study audit (`harness/analysis/pipeline_quality_audit_260531.md`) found concrete faithfulness/robustness defects in the MIAPPE-extraction pipeline. They were turned into a task-by-task TDD plan: **`harness/analysis/pipeline_quality_fixes_SPEC_260531.md`** — that spec is your bible. Two milestones are already DONE and merged. Your job is to execute the **remaining** milestones, in order, following the spec exactly.

**Execution method:** subagent-per-task (superpowers `subagent-driven-development`) OR inline tight TDD — confirm with the human which they want for this session. Either way: **strict TDD + the mandatory content-inspection rule (below).**

---

## 1. Workspace (IMPORTANT — single worktree now)

The earlier chats used extra git worktrees and that caused shared-terminal output interleaving. **Both other agents are done.** Work in the single main checkout:

```
/home/cdemu/code/ai-metadata-extraction
```

Setup:
```bash
cd /home/cdemu/code/ai-metadata-extraction
git fetch origin
git switch main && git pull --ff-only        # main is at the merged tip (see §2)
git switch -c pipeline-fixes-2 main           # fresh branch for your work
uv run pytest tests/ -q                        # establish baseline (see §3)
```
If `git switch main` fails because the checkout is on another branch with local changes, check `git status` first and ask the human — do NOT discard anyone's uncommitted work.

**Stale worktrees to clean up (confirm with human first):** `git worktree list` may still show `aime-fixes` (the pipeline-fixes worktree — its work is fully merged to main; safe to `git worktree remove`) and `.claude/worktrees/agent-a58836ef`. Consolidate to the single checkout above.

**Do NOT create a new worktree unless the human asks.** One checkout avoids the interleaving problem entirely.

---

## 2. Current state (what's already DONE and merged to `main`)

`main` contains, on top of the two ingest-acquisition merges (PR #5 = P1/P1.5, PR #6 = P2/P3):

- **M-EVAL (F11) — gold evaluator fixed.** `harness/analysis/evaluate.py`:
  - content-based list alignment (was: exact synthetic-`*Id` join → uniform 0.00);
  - snake/camel scalar-key normalization;
  - `_cc`/hyphenated prediction-path resolver (`_resolve_pred_path`);
  - **over-credit fix:** BM alignment is identity-only (`infraspecificName`, `biologicalMaterialName`) — `genus`/`species` were excluded because they are study-level constants and manufactured fake credit (knoch BM "f1 0.31" was fake; true 0.00). Post-fix gold scores + honest interpretation: `harness/analysis/gold_scores_postfix_260531.md`.
- **M0 / F1 — analytical_summaries roll-up.** `harness/pipeline/skeleton.py` `collapse_oversized_summaries()` groups oversized `analytical_summaries` by `summaryType` and replaces each with one roll-up row (count + min/max/mean) + a linkage_note. **observations are deliberately untouched** (a prior attempt destroyed 9,252 real evans BLUPs — do not repeat). Verified: knoch analytical_summaries 120,110→449; evans observations 9,252→9,252 unchanged; all other sections byte-stable.

**Tests added/maintained:** `tests/test_evaluate.py` (10), `tests/test_skeleton_hardening.py` (`TestCollapseOversizedSummaries`, 4).

---

## 3. Test baseline (memorize this)

```
uv run pytest tests/ -q
# EXPECT: 381 passed, 29 skipped, 1 failed
```
The **one** expected failure is pre-existing and unrelated:
`tests/test_build_gold_from_isatab.py::test_build_gold_uses_corrected_when_review_returns_correction`.
Anything else failing = you broke something. Re-establish this green baseline before changing code.

---

## 4. The MANDATORY content-inspection rule (this is non-negotiable)

**A file getting smaller / a count dropping is NOT evidence a fix works.** This rule exists because it already caught two real bugs (F1 silently destroying 9,252 real observations while the file shrank; F11 reporting a fabricated 0.31). For EVERY Tier-1/Tier-2 verification:

1. Snapshot the artifact before (`cp <file> /tmp/<x>.before.json`).
2. Prove **no real data destroyed** — sample actual rows before/after; if a count dropped, explain every dropped row by category.
3. Prove **non-targeted sections are byte-identical** (compare actual JSON, not just `len()`): `biological_materials`, `observation_units`, `samples`, real `observations`, `persons`.
4. Prove the transformation is **faithful** (roll-up count == bucket size; min/max/mean recomputed by hand).
5. Put the real before/after numbers + sample rows in the commit body / review note — never "size decreased so it works."

Also: **no filler shell commands** (no `echo OK`/`sleep` probes). For stateful git ops, one command per step and verify via a file or `git ls-remote` if stdout looks noisy.

---

## 5. Remaining work (DO IN THIS ORDER — full detail in the SPEC)

All section/line anchors in the spec are HINTS — **re-grep the function name before editing** (PR #5/#6 moved lines in `ingest.py`/`artifact.py`/`config.py`/`helpers.py`/`ner.py`).

### M0 (finish) — Tier 1, free
- **F7 — stop feeding analytical raw rows to NER + guard `nlp.max_length`.** `harness/pipeline/ner.py`: drop `"raw_row_excerpt"` (and `"context"`) from the field list at **`ner.py:1267`** (`extract_file_enrichment_text`); add a hard `NER_MAX_INPUT_CHARS` cap that truncates + logs instead of letting spaCy crash. ⚠️ The vector-bloat/chunking fixes are ALREADY shipped (`NER_CHUNK_SIZE` @ ~631, `VECTOR_SENTENCE_MAX_CHARS` @ ~1530) — do not duplicate; the excerpt-drop + max_length guard + relation-emission guard are the new parts. Verify (Tier 1): re-run `ner.py` then `skeleton.py` on `knoch_2024_cc` (was the silent crasher), assert NER rc=0 and `*_ner_entities.json` non-empty. Largely subsumed by F1 but keep as defense-in-depth.

### M1 — skeleton-quality, Tier 1, free. Papers: guerra-2019, suarez-gonzalez-2016, le_floch_2026, geraldes-2013
- **F3** demote `ENV_VARIABLE`/factor strings out of `observed_variables` (`skeleton.py:build_observed_variables_from_file_enrichment`).
- **F8** wire up dead `linkedObservationUnitIds` (`reverse_index_observation_unit_links`); remove confirmed-dead `merge_observed_variables`/`filter_final_observed_variables`.
- **F9** ontology accession placement (route `^[A-Z]+:[0-9]+$` to `*Accession`, not the label field) + null unjustified/generic-reused PO/PATO + correct over-broadcast taxa (suarez balsamifera must be 73824, not 3691).
- **F10** repo accessions → `dataFileLink`; null self-referential `materialSourceDoi` (== publication DOI). ⚠️ PR #6 M23 already threads `source_url`→`dataFileLink` — re-confirm current behavior first, fill only the gap.
- **F-misc** gate the unconditional Nominatim geocoding hop (skip when coords already present).

### M2 — deterministic enrichment, Tier 1, free. Papers: evans-2014, knoch_2024, heuermann_2024
- **F6b** add `"numerical": "numeric"` to `_VALUE_TYPE_ALIASES` (`file_enrichment_models.py`) — 1-line bug, 130k rows mislabeled `text`.
- **F-art** write compact file_evidence unindented so on-disk size honors the 256 KB Read cap (`artifact.py:build_file_evidence_compact`).
- **F6a** deterministically relink unlinked observations from `raw_row_excerpt` (post-pass; keep it Tier-1/free — do NOT add a `claude -p` repair call here, that's deferred to M5).

### M3–M6 — PAID LLM rounds (exactly 4; confirm budget with human before each)
Per the spec's run/review rule: make ALL of a milestone's changes, do **one** run on its 3 papers, review with content-inspection, and if still broken make one more change round but **flag it and do NOT re-run**.
- **M3 study** (gpt-5-mini): F4 (env paired objects), F5b (dead NCBI binomial), F5-dates, F5-rcbd, F12a (expected-count capture). Papers: evans-2014, suarez-gonzalez-2016, mckown-2013.
- **M4 obsunits** (gpt-5-mini): F-obs1 (100% first-pass validation failure — snake vs camel), F5-counts (guard fabricated `totalObservationUnits`). Papers: le_floch_2026, geraldes-2014, geraldes-2013.
- **M5 harness** (`claude -p`): F12b (thread expected-count search-target into `file_enrichment.md`; never fabricate). Papers: nagle-2023-regeneration, zhang-2018, guerra-2019.
- **M6 integration** (full pipeline): compose-check all fixes. Papers: knoch_2024, evans-2014, le_floch_2026.

**DEFERRED — do NOT start without coordinating:** F-ing (ingest section-segmentation) collides with ingest code; left out on purpose.

---

## 6. The cost model + staged files (good news for paid runs)

- **Tiers:** Tier 0 = unit test (free); Tier 1 = re-run only the affected deterministic stage on existing `outputs/harness_test_v3_260525/<slug>_cc/` (free, no API); Tier 2 = paid LLM run. **M-EVAL/M0/M1/M2 are all free.** Only M3–M6 cost money (4 rounds total).
- **Staged ingest set NOW EXISTS** (the spec said to confirm this before paid runs — done): the other chat produced `input_pdfs/files/<paper>/{data,supplemental,publisher}/` (42 papers; gitignored/local) plus comparison outputs `outputs/acquisition_batch_260531/` and `outputs/p2_compare/`. Use `--use-staged-files` for the M3/M5/M6 runs so you have a stable, comparable input. Recovery vs hand-staged ground truth is 71% (see `harness/analysis/ingest_acquisition_HANDOFF.md`).

### Tier-1 re-run commands (no LLM)
```bash
# skeleton only:
uv run python harness/pipeline/skeleton.py --input outputs/harness_test_v3_260525/<slug>_cc --no-log
# ner + skeleton (for F7):
uv run python harness/pipeline/ner.py --input outputs/harness_test_v3_260525/<slug>_cc --no-log
uv run python harness/pipeline/skeleton.py --input outputs/harness_test_v3_260525/<slug>_cc --no-log
# artifact only (for F-art):
uv run python harness/pipeline/artifact.py --input outputs/harness_test_v3_260525/<slug>_cc
```
Re-running a stage OVERWRITES that study's outputs in the batch dir (gitignored/ephemeral — fine). Snapshot to /tmp first if you want a before/after diff (you do — see §4).

### Gold eval (Tier 1, the regression metric)
```bash
uv run python harness/analysis/evaluate.py \
  --gold input_pdfs/gold_standard \
  --predictions outputs/harness_test_v3_260525 \
  --studies heuermann_2024 hobby_2025 knoch_2024 le_floch_2026
cat outputs/harness_test_v3_260525/_gold_corpus_rollup.tsv
```
The evaluator now resolves `<slug>_cc/<hyphenated>_skeleton.json` automatically. Re-run after each fix to watch recall/precision move. Treat it as a **relative** metric (gold stubs are thin / `isa_tab_derived`, need curator sign-off — see `gold_scores_postfix_260531.md`).

### Inspecting big skeletons (never raw-Read a 100 MB file)
```bash
.venv/bin/python3 -c "import json;d=json.load(open('PATH_skeleton.json'));print({k:(len(v) if isinstance(v,(list,dict)) else v) for k,v in d.items()})"
```

---

## 7. Reference docs (all on `main`)
- `harness/analysis/pipeline_quality_fixes_SPEC_260531.md` — the task-by-task plan (YOUR BIBLE).
- `harness/analysis/pipeline_quality_audit_260531.md` — the audit that justifies each fix.
- `harness/analysis/gold_scores_postfix_260531.md` — gold scoring after F11; how to read it.
- `harness/analysis/ingest_acquisition_HANDOFF.md` — where the staged files + acquisition code live.
- `CLAUDE.md` — repo conventions (`uv run python`, stage order, git hygiene).

## 8. Git hygiene
Work on a fresh branch off `main`; commit per task (TDD). Never `git add outputs/` or `input_pdfs/` (gitignored). The human controls merges/pushes to `main`. If stdout looks garbled, verify state by writing to a file and reading it, or `git ls-remote origin refs/heads/main`.

## 9. The one-paragraph status to tell the human at startup
"M-EVAL (gold evaluator, F11 + over-credit fix) and M0/F1 (analytical_summaries roll-up) are done and merged to main (test baseline 381 passed / 29 skipped / 1 known-unrelated failure). Remaining free work: F7 (NER), M1 (F3/F8/F9/F10/F-misc), M2 (F6b/F-art/F6a). Then 4 paid rounds M3–M6. Staged files exist for the paid runs. I'll follow the SPEC task-by-task with strict TDD + content inspection."
