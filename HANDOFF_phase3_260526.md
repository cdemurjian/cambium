# Handoff — Phase 2.5c completion + Phase 3 e2e batch (2026-05-26)

This document hands off the state of the ai-metadata-extraction pipeline after a
session that (1) shipped the Phase 2.5c cleanup (M1–M23), (2) ran a 32-run Phase 3
e2e batch across 16 studies × 2 harnesses, and (3) diagnosed + fixed a spaCy
NER size-cap bug. Read this top-to-bottom before continuing.

---

## 0. Orientation — read these first (in order)

1. `CLAUDE.md` — repo guidance, the 9-stage pipeline flow, active code paths.
2. This file (`HANDOFF_phase3_260526.md`).
3. `staged_file_pdf.md` — current PDF + staged-file inventory (what's ready to run, what needs manual pulls, papoutsoglou sub-study breakdown).
4. `docs/superpowers/specs/2026-05-25-pipeline-phase2-5c-design.md` — the M1–M24 spec (rationale layer).
5. `docs/superpowers/plans/2026-05-25-pipeline-phase2-5c.md` — the executable plan (what was actually built).
6. `docs/superpowers/specs/2026-05-17-pipeline-phase3-design.md` — Phase 3 design (the 10-study expansion goal; we ran 16 studies incl. 4 trial + 4 gold).
7. `harness/analysis/meta_analysis_260525.md` — the deep meta-analysis the Phase 2.5c spec derives from (immutable reference).

---

## 1. Git state

- **Branches:** Phase 2.5c work (M1–M23, 12 commits) is merged into BOTH `main`
  (fast-forward to `064217b`) and `gold_standard` (merge commit `a0fde93`).
  Neither pushed to origin yet — the user controls pushes.
- **Current branch:** `gold_standard` (the active checkout). A separate agent is
  doing gold-standard ISA-Tab work on this branch in parallel.
- **Uncommitted working-tree changes (as of handoff):**
  - `harness/pipeline/ner.py` — **the NER chunking fix (THIS SESSION, not yet committed)**
  - `harness/resources/targets/file_enrichment_target.json` — from the OTHER agent (gold_standard), leave alone
  - `pyproject.toml` — from the OTHER agent, leave alone
  - Untracked: `harness/analysis/meta_analysis_260525.md`, `scripts/pipeline_smoke.py`, `staged_file_pdf.md`, the new scripts below
- **Pre-existing test failure (NOT ours):** `tests/test_build_gold_from_isatab.py::test_build_gold_uses_corrected_when_review_returns_correction`
  fails on `gold_standard` independent of our changes (verified by git-stash test).
  176 passed / 1 failed is the current baseline on this branch.

### TODO: commit the NER fix
The chunking fix in `harness/pipeline/ner.py` is smoke-tested but uncommitted.
Suggested commit (on `gold_standard`, or cherry-pick to `main`):
```
ner: chunk + stitch via Doc.from_docs for inputs over spaCy's 1M-char max_length
```

---

## 2. What Phase 2.5c shipped (M1–M23) — already merged

12 commits, `cd6f1fe`..`064217b`. Summary (full detail in the plan doc):

| M-items | File(s) | What |
|---|---|---|
| M1–M6 | `harness/pipeline/skeleton.py` | miappeVersion hardcode, investigation DOI fallback, ORCID surfacing, envParam dedupe, geocode logging, materialSourceDoi linkage. (M3 + M6-guard fixed in follow-up commit `ad5c579`.) |
| M7–M8 | `tests/test_skeleton_floor_assertions.py`, `tests/test_skeleton_investigation_block.py` (new) | floor tests repointed at `phase2_5_followup_cc_260525/` + investigation regression test |
| M9–M12 | `harness/skills/file_enrichment.md` | F4 haplotype tightening, allele-vs-individual rule, **dual-level OU clarifier (M11 — see §5 caveat)**, per-row source coords |
| M13–M14 | `harness/skills/study_extraction.md` | infraspecificName + methodAccNumber/scaleAccNumber catalog rows |
| M15 | `harness/skills/obsunit_extraction.md` | PO + PATO lookup hint tables |
| M16–M17 | `harness/pipeline/file_enrichment_models.py` | materialSource coords (pre-existing) + narrative_anchor_chain |
| M18–M19 | `harness/resources/targets/file_enrichment_target.json` | method/scale accession promotion + analytical_summaries cardinality guidance |
| M20 | `harness/pipeline/artifact.py` | `build_file_evidence_compact` dynamic <200KB threshold |
| M21 | `harness/pipeline/skeleton.py` | `dedupe_haplotype_bms_when_canonical_present` defense-in-depth |
| M22 | `harness/resources/ontologies/{po_tissues,pato_characteristics}.json` + `skeleton.py:load_seed_ontologies` | PO/PATO seed lookups |
| M23 | `harness/pipeline/{ingest,artifact,file_context}.py` + `file_enrichment.md` | source_url plumbing → dataFileLink |

**M24 (verification rerun) was NOT done as originally specced** — superseded by the
broader Phase 3 batch (§3) which exercises M1–M23 across 16 studies instead of 4.

---

## 3. Phase 3 e2e batch — DONE, results need review

- **Script:** `scripts/run_phase3.sh` (gitignored — `scripts/*` is gitignored except 2 whitelisted entries).
- **Output root:** `outputs/harness_test_v3_260525/`
- **Batch log:** `outputs/harness_test_v3_260525/batch_213149.log`
- **Per-run status:** `outputs/harness_test_v3_260525/<slug>_<harness>/_pipeline_status.log` (per-stage exit codes)
- **Ran:** 16 studies × 2 harnesses (claude-code Opus 4.7 + codex) = 32 runs, ~6h wall-clock, **0 hard failures**.
- **Run dir naming:** `<slug>_cc/` and `<slug>_codex/`. Files INSIDE use slugified stems (underscores→hyphens): e.g. `heuermann_2024_cc/heuermann-2024_skeleton.json`.

### Studies run (16)
Trial (4): evans-2014, geraldes-2015, guerra-2019, suarez-gonzalez-2016
Phase 3 (8): mckown-2013, mckown-2017, mckown-2018, geraldes-2013, geraldes-2014, nagle-2023-regeneration, nagle-2023-rooting, zhang-2018
Gold (4): heuermann_2024, hobby_2025, knoch_2024, le_floch_2026

### Skipped (not staged): mckown-2014-gwas, mckown-2014-stromata (empty `input_pdfs/files/<slug>/` — DOI collision on 10.1111/mec.12969, verify which PDF is which before staging)

### Result split: 19 clean OK / 13 DEGRADED / 0 FAIL
(Earlier in-session I miscounted "26 DEGRADED" — that was a double-counting grep. The real number is **13**.)

**The 13 DEGRADED runs** (NER size-cap only — skeleton still written, just missing
NER-derived ontology grounding):
evans-2014_cc, evans-2014_codex, geraldes-2015_codex, heuermann_2024_cc,
heuermann_2024_codex, hobby_2025_cc, hobby_2025_codex, knoch_2024_cc,
knoch_2024_codex, mckown-2013_codex, mckown-2017_codex, mckown-2018_cc,
suarez-gonzalez-2016_codex

---

## 4. The NER size-cap bug + fix (THIS SESSION)

**Symptom:** `ner.py` crashed with `ValueError: [E088] Text of length N exceeds
maximum of 1000000` on the 13 DEGRADED runs. spaCy's default `nlp.max_length` is
1M chars; bumping it isn't viable (~1GB RAM per 100k chars → 35M chars = ~350GB).

**Root cause:** `paper_text` passed to spaCy concatenates the file_enrichment LLM
output. Codex emits far more verbose output than CC, so codex runs blow past 1M
chars (evans codex = 35M chars). The same PDF under CC was 5.9M.

**Fix (in `harness/pipeline/ner.py`, uncommitted):** added `_chunked_nlp(nlp_obj, text, chunk_size=800_000)`
near line 624. When text > 800k chars, it splits at newline boundaries, runs nlp
per chunk, and stitches via `spacy.tokens.Doc.from_docs(docs, ensure_whitespace=True)`.
Replaced all 3 `nlp(paper_text)` call sites (lines ~682, ~1427, ~1769).
Cross-chunk dep relations are lost (acceptable — chunked tail is tabular supplement
dumps, not narrative prose).

**Smoke-tested:** 2.5M synthetic → 4 chunks → 385k tokens/35k entities;
real evans codex 35M → 44 chunks → 8.5M tokens/637k entities. Both clean.
Test suite: 176 passed / 1 pre-existing failure (unrelated).

### Re-run script for the 13 DEGRADED runs (CHEAP — no LLM/API cost)
**`scripts/rerun_degraded_ner.sh`** — re-runs ONLY the 4 post-LLM stages
(ner → skeleton → ner --depparse → skeleton) on runs whose `_pipeline_status.log`
shows a FAILed ner stage. The expensive LLM stages (ingest, llm_study,
file_enrichment, obsunits) already succeeded and their outputs are on disk, so
ner.py just re-reads the existing `*_ner_text.txt` and skeleton.py rebuilds.

```bash
bash scripts/rerun_degraded_ner.sh
# default DST = outputs/harness_test_v3_260525
# writes outputs/harness_test_v3_260525/rerun_ner_<timestamp>.log
```
It pre-flight-checks the spaCy model, re-runs each of the 13, and verifies a
`*_ner_entities.json` lands per run. **Run this next** (the chunking fix makes it work).

---

## 5. OPEN DECISIONS (need the user)

### 5a. guerra-2019 + 4 others: M11 "files-only" conservatism (NOT a bug)
M11's dual-level OU clarifier made the **claude-code harness** strictly emit only
biological_materials/observation_units/samples that are ENUMERATED in supplemental
files. When supplements contain only GWAS summaries (not per-individual rows), CC
emits ~0 and skeleton.py backfills 1. Codex still extrapolates from narrative.

Affected (cc collapses, codex doesn't — except guerra where both collapse):
```
study                     cc_BM  codex_BM   note
guerra-2019                   1         1    both collapsed (supplements = GWAS summaries only)
nagle-2023-regeneration       1      1219    cc-only collapse
nagle-2023-rooting            1      1148    cc-only collapse
zhang-2018                    1       917    cc-only collapse
heuermann_2024                1       384    cc-only collapse
hobby_2025                    2         1    both collapsed (samples=0 both)
```
guerra-2019's CC linkage_note documents the decision explicitly (read
`outputs/harness_test_v3_260525/guerra-2019_cc/guerra-2019_llm_file_enrichment.json`
→ linkage_notes → the observation_units-scoped note).

**This breaks the Task 2 floor test** (`tests/test_skeleton_floor_assertions.py`
asserts guerra OUs ≥ 1383). Two paths (USER MUST CHOOSE):
- **Path A:** accept stricter "files-only" semantics; lower the guerra floor to ≥1, document the behavior change.
- **Path B:** add a skeleton.py pass that synthesizes OUs from narrative counts
  (`study_metadata.numberOfPlantsPerStudy` / "461 clones × 3 ramets" cues) when
  file_enrichment emits zero. Keeps the cleaner skill prompt; recovers row counts.
  This would generalize across all 5 collapsed studies.

### 5b. codex bloat
- `le_floch_2026_codex`: 43,293 BMs / 166,765 OUs / 511,642 observations (CC: 104 BMs). Codex treated matrix cells as BMs.
- `evans-2014_codex`: OVs dropped 56→15 vs baseline.
Candidate for a codex-specific skill clarifier on BM granularity.

### 5c. analytical_summaries hypertrophy (M19 working as designed, but extreme)
knoch_2024_codex = 120,110 rows; le_floch/hobby codex = 80,187. Downstream consumers
must handle these volumes. Not a bug — M19's per-cell guidance is being followed.

### 5d. papoutsoglou_2020 sub-study representation (deferred by user)
papoutsoglou is a MIAPPE-evaluation META-paper wrapping 6 sub-datasets. User decided:
do NOT add a `sub_studies/` subdir; instead make each sub-study its own gold-standard
entry IF it has its own PDF. Discovery run already done:
- **Script:** `scripts/discover_papoutsoglou_substudies.py`
- **Output:** `outputs/papoutsoglou_substudy_discovery_260525/` (+ `discovery_summary.{json,md}`)
- **Got PDFs (2/8):** inacio_2017_cork_oak (1.9MB), junker_2015_arabidopsis (2.2MB)
- **Need manual pull (6/8):** li_2019_barley, oury_2018_wheat (data paper, may have no PDF),
  monclus_2012_poplar ⭐, baute_2015_maize_biparental, dellacqua_2015_maize_magic, baute_2016_maize_chamber.
  Primary DOIs + landing URLs in `staged_file_pdf.md` and the discovery_summary.md.
papoutsoglou_2020 / schulthess_2022 / shi_2025 were EXCLUDED from the Phase 3 batch
(papoutsoglou=sub-study TBD; the other two have only publisher PDFs, no real supplements).

---

## 6. Scripts created this session (all in `scripts/`, gitignored)

| Script | Purpose |
|---|---|
| `scripts/run_phase3.sh` | The 32-run e2e batch driver. Per-study CC-then-codex. Pre-flight staged-file check, spaCy health check, per-stage status logging, resumable (skips runs with existing `*_skeleton.json`). Handles both flat (Phase 3) + nested (gold) layouts. |
| `scripts/rerun_degraded_ner.sh` | **RUN NEXT.** Cheap re-run of NER+skeleton on the 13 DEGRADED runs (no LLM cost). |
| `scripts/run_ingest_manifests.sh` | `--plan-files` discovery for the 4 mckown + 7 gold studies → file manifests. |
| `scripts/run_zenodo_pulls.sh` | wget the 9 Zenodo archives for hobby/le_floch/papoutsoglou. |
| `scripts/discover_papoutsoglou_substudies.py` | Unpaywall-driven PDF discovery for the 8 papoutsoglou sub-study primary DOIs. |

---

## 7. Recommended next steps (in order)

1. **`bash scripts/rerun_degraded_ner.sh`** — recover NER grounding on the 13 DEGRADED runs (cheap, ~30-60 min, no API cost). Verify entities land.
2. **Commit the NER fix** in `harness/pipeline/ner.py`.
3. **Decide guerra Path A vs B (§5a)** — affects 5 studies + the floor test.
4. **Review the full row-count grid** (regenerate with the python in §8) once NER re-run completes, to compare clean-vs-DEGRADED ontology fill deltas.
5. **Stage the 2 skipped mckowns** (verify DOI collision) + the 6 papoutsoglou sub-study PDFs if pursuing that track.
6. Consider the codex-bloat skill clarifier (§5b) before any wider corpus run.

---

## 8. Useful commands

```bash
# Full row-count grid across all 32 runs (the audit table from this session):
python3 -c "
import json; from pathlib import Path
NEW = Path('outputs/harness_test_v3_260525')
SLUGS = ['evans-2014','geraldes-2015','guerra-2019','suarez-gonzalez-2016','mckown-2013','mckown-2017','mckown-2018','geraldes-2013','geraldes-2014','nagle-2023-regeneration','nagle-2023-rooting','zhang-2018','heuermann_2024','hobby_2025','knoch_2024','le_floch_2026']
for s in SLUGS:
    fs=s.replace('_','-')
    for h in ['cc','codex']:
        p=NEW/f'{s}_{h}'/f'{fs}_skeleton.json'
        if p.exists():
            d=json.load(open(p))
            print(f'{s:<26}{h:<6} BM={len(d.get(\"biological_materials\") or []):>6} OU={len(d.get(\"observation_units\") or []):>6} smp={len(d.get(\"samples\") or []):>6} OV={len(d.get(\"observed_variables\") or []):>5}')
"

# Per-run status (which stage failed):
cat outputs/harness_test_v3_260525/<slug>_<cc|codex>/_pipeline_status.log

# Re-run a single study's full pipeline (if needed):
#   see scripts/run_phase3.sh run_one() for the 9-stage sequence

# Test suite (expect 176 passed / 1 pre-existing gold-isatab failure):
uv run pytest tests/ -q
```

---

## 9. Key invariants / gotchas

- **spaCy model `en_core_web_md` must be installed** in the venv (`uv sync` does NOT include it): `uv run python -m spacy download en_core_web_md`. If missing, ner.py crashes and run_phase3.sh aborts at the health check.
- **Staged files are COPIED (not symlinked)** into run dirs via `artifact.py:copy_staged_file` (`shutil.copy2`). Symlinks don't work with claude-code/codex subagents — confirmed the current path copies.
- **`outputs/` is gitignored** — skeleton refreshes are on-disk state only; never `git add` them.
- **Two layouts:** Phase 3 flat (`input_pdfs/<slug>.pdf` + `input_pdfs/files/<slug>/`) vs gold nested (`input_pdfs/gold_standard/<slug>/<slug>.pdf` + `.../files/`).
- **Harness models:** claude-code uses `--model claude-opus-4-7` (Max plan, free); codex uses its default (OpenAI, costs $). Per memory: main session = Opus xhigh, harness subagent default = Sonnet 4.6 (but Phase 3 forced Opus on CC for quality).
