# Pipeline Quality Fixes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the highest-leverage faithfulness/robustness defects found in the 260531 pipeline audit (`harness/analysis/pipeline_quality_audit_260531.md`), with a cost-disciplined test plan that uses ≤4 paid LLM rounds.

**Architecture:** Most fixes are deterministic post-processing in `skeleton.py` / `ner.py` / `artifact.py` / `evaluate.py` and are validated **for free** by re-running only that stage on the *existing* batch outputs (`outputs/harness_test_v3_260525/<slug>_cc/`) — no API calls. Only prompt/schema changes to the study, obsunits, and CC-harness stages need paid runs; those are batched into ≤4 rounds.

**Tech Stack:** Python 3.11, `uv`, pytest, Pydantic v2, spaCy, OpenAI (`gpt-5-mini`), Claude Code (`claude -p`).

---

## CRITICAL: read before starting

### Pipeline stage order (verified against `cli.py` + a batch `_pipeline_status.log`)
```
ingest → llm_study → file_enrichment(CC harness) → llm_obsunits → ner → skeleton → ner_depparse → skeleton
```
- `llm_study` runs **before** the CC harness and is fed in as harness context.
- `llm_obsunits` runs **after** the CC harness and **consumes** its file-enrichment evidence (by design).
- The bare `cli.py` openai path runs `study → obsunits` (no harness); the *batch* used the harness path above. When re-running stages manually, call the stage scripts directly (commands in each task), not `cli.py`.

### Line numbers are HINTS, not gospel
All `file:line` anchors below were captured on `main` @ `4959ceb` (post PR #5). **Re-grep the function name before editing** — PR #5 / the active ingest chat touched `ingest.py`, `artifact.py`, `config.py`, `helpers.py`, `ner.py`, so lines may drift. Function/symbol names are stable.

### Verified symbol map (so subagents don't hunt)
| Symbol | Location |
|---|---|
| `build_miappe_skeleton` | `harness/pipeline/skeleton.py:2329` |
| `build_observed_variables_from_file_enrichment` | `skeleton.py:920` |
| `reverse_index_observation_unit_links` (dead) | `skeleton.py:1977` |
| `merge_observed_variables` / `filter_final_observed_variables` (dead) | `skeleton.py:998` / `:1049` |
| `decompose_trait_ontology` | `skeleton.py:533` |
| `dedupe_haplotype_bms_when_canonical_present` (pattern to mirror) | `skeleton.py:1601` |
| `_sanitize_observations_inplace` | `skeleton.py:1964` |
| materialSourceDoi backfill | `skeleton.py:145-162` |
| `geocode_site` (Nominatim) | `skeleton.py:2283` |
| `_VALUE_TYPE_ALIASES` (missing `"numerical"`) | `file_enrichment_models.py:69-99` |
| `build_file_evidence_compact` | `artifact.py:860` |
| `extract_primary_binomial` / `fetch_ncbi_taxonomy_id` | `llm.py:160` / `:178` |
| NCBI enrichment block (bug) | `llm.py:560-569` |
| `ObsUnitLLMOutput` (camelCase, extra=forbid) | `llm.py:1018` |
| `extract_file_enrichment_text` | `ner.py:1209` (call site `:1785`) |
| `_compare_list_section` / `compare_study` / `PRIMARY_KEYS` | `evaluate.py:113` / `:140` / `:25` |
| prompt pointers `STAGE2_PROMPT_PATH` / `OBSUNIT_PROMPT_PATH` / `FUZZY_THRESHOLD` | `config.py:22` / `:23` / `:126` |

### Baseline first (do this before any change)
```bash
cd /home/cdemu/code/ai-metadata-extraction
uv run pytest tests/ -q
```
Record pass/fail counts. Kickoff noted a pre-existing `test_build_gold_from_isatab` failure; PR #5 added `test_acquisition_*`, `test_artifact_docx`, `test_ner_chunking`. **Establish YOUR green baseline before changing anything.** Do not "restore" the §5a floor values in `tests/test_skeleton_floor_assertions.py` — they were intentionally lowered.

### Git hygiene
Work on a feature branch off `main` (`git switch -c pipeline-fixes main`). Commit per task. Never `git add outputs/` or `input_pdfs/` (gitignored). The human controls merges/pushes.

---

## The smart-testing model (READ — this governs every milestone)

Three **validation tiers**. Always use the cheapest tier a fix allows. "If a fix doesn't need the harness run, don't do it. If it's just the study phase, do that."

- **Tier 0 — unit test only (free).** Pure deterministic logic. `pytest`. Always write these (TDD).
- **Tier 1 — deterministic stage re-run on EXISTING outputs (free, no API).** For `skeleton.py`, `ner.py`, `artifact.py`, `evaluate.py` fixes: re-run only that stage against `outputs/harness_test_v3_260525/<slug>_cc/` and diff the result. No LLM, no `claude -p`.
- **Tier 2 — paid LLM run ($).** Only for prompt/schema changes to study (`gpt-5-mini`), obsunits (`gpt-5-mini`), or the CC harness (`claude -p`). **Batched into ≤4 rounds total.**

**The run/review rule (your instruction):** for each milestone that needs a run, make the milestone's changes, do **one** run on the 3 assigned papers, then **review the output**. If still broken: make one more round of changes, **flag it at the end, and DO NOT re-run** (or fold the re-run into the next milestone's paid run). Never burn a second paid run on the same milestone.

### MANDATORY content-inspection rule (NOT size/count alone)
**A file getting smaller is NOT evidence the fix is correct.** Every Tier-1 / Tier-2 verification MUST inspect actual row CONTENT before/after, not just byte size or array length. For every reviewed study:
1. **Snapshot before:** copy the pre-fix artifact to a private path (`cp <file> /tmp/<unique>.before.json`).
2. **Prove no real data destroyed:** sample 3–5 actual rows from any array the fix touches, before vs after. If the fix collapses aggregate stats, show the *collapsed* rows really were aggregate stats (not per-individual measurements). If a row count dropped, explain every dropped row by category.
3. **Prove non-targeted sections are byte-identical:** assert the arrays the fix should NOT touch (`biological_materials`, `observation_units`, `samples`, real `observations`, `persons`) are unchanged — compare actual JSON, not just `len()`.
4. **Prove the transformation is faithful:** for roll-ups, verify the summary row's count == original bucket size and its min/max/mean match a hand-recomputation on the real values.
5. **Write the before/after comparison (real numbers + sample rows) into the review note**, never "size decreased so it works."
This rule exists because the first F1 attempt shrank evans 29→5 MB while silently destroying 9,252 real per-plant BLUP observations — the size drop *looked* like success. Size/count is a smoke test; content diff is the actual test.

**Paid-round budget:** exactly **4** Tier-2 rounds (M3 study, M4 obsunits, M5 harness, M6 integration). Everything in M0–M2 + M-EVAL is Tier 0/1 (free).

### Comparison baseline
The other chat is producing a fresh `--use-staged-files` ingest set so re-runs have a clean, stable input to compare against. **Before any Tier-2 run, confirm that staged set exists** (ask the human / check for the new `outputs/` dir they name). Tier-1 re-runs use the existing `harness_test_v3_260525` outputs and need nothing new.

### How to re-run a single stage on an existing run dir (no LLM)
```bash
# skeleton only (Tier 1) — deterministic, no API
uv run python harness/pipeline/skeleton.py --input outputs/harness_test_v3_260525/<slug>_cc --no-log
# ner + skeleton (Tier 1) — for ner.py fixes
uv run python harness/pipeline/ner.py --input outputs/harness_test_v3_260525/<slug>_cc --no-log
uv run python harness/pipeline/skeleton.py --input outputs/harness_test_v3_260525/<slug>_cc --no-log
# artifact only (Tier 1) — deterministic supplement summaries
uv run python harness/pipeline/artifact.py --input outputs/harness_test_v3_260525/<slug>_cc
# evaluator (Tier 1)
uv run python harness/analysis/evaluate.py --gold input_pdfs/gold_standard --predictions <staged_pred_dir>
```
⚠️ Tier-1 skeleton/ner re-runs **overwrite** `*_skeleton.json` / `*_ner_*.json` in the batch dir. That's fine (outputs are gitignored/ephemeral) but if you want the pre-fix file for diffing, copy it first: `cp <slug>_cc/<stem>_skeleton.json /tmp/<stem>_skeleton.before.json`.

### Inspecting big skeletons (never raw-Read knoch's 107 MB file)
```bash
.venv/bin/python3 -c "import json;d=json.load(open('PATH_skeleton.json'));print({k:(len(v) if isinstance(v,(list,dict)) else v) for k,v in d.items()})"
```

---

## Milestone → fix → tier → papers map (the whole plan at a glance)

| Milestone | Fixes | Tier | Papers (review targets) | Run command |
|---|---|---|---|---|
| **M-EVAL** | F11 evaluator | 0+1 | heuermann_2024, knoch_2024, le_floch_2026 | `evaluate.py` (free) |
| **M0** bloat | F1, F7 | 0+1 | knoch_2024, hobby_2025, evans-2014 | skeleton+ner (free) |
| **M1** skeleton-quality | F3, F8, F9, F10, F-misc | 0+1 | guerra-2019, suarez-gonzalez-2016, le_floch_2026, geraldes-2013 | skeleton (free) |
| **M2** deterministic enrich | F6a, F6b, F-art | 0+1 | evans-2014, knoch_2024, heuermann_2024 | artifact + relink (free) |
| **M3** study (PAID #1) | F4, F5b, F5-dates, F5-rcbd, F12a | 2 | evans-2014, suarez-gonzalez-2016, mckown-2013 | `llm.py --task study` (gpt-5-mini) |
| **M4** obsunits (PAID #2) | F-obs1, F5-counts | 2 | le_floch_2026, geraldes-2014, geraldes-2013 | `llm.py --task obsunits` (gpt-5-mini) |
| **M5** harness (PAID #3) | F12b | 2 | nagle-2023-regeneration, zhang-2018, guerra-2019 | `llm_harness.py` (`claude -p`) |
| **M6** integration (PAID #4) | full-pipeline sanity | 2 | knoch_2024, evans-2014, le_floch_2026 | full `cli.py --claude-code` |

> **Out of scope (owned elsewhere — do NOT touch):** all ingest *file-acquisition* P-fixes; the already-shipped NER vector-bloat fix and §5a floor changes. **F-ing (ingest section-segmentation)** is high collision-risk with the active ingest chat — it is documented at the end as **DEFERRED**, not scheduled, pending coordination.

---

# M-EVAL — Fix the gold evaluator FIRST (free; unblocks measurement)

**Why first:** every other fix's "did it help?" question is unanswerable while `evaluate.py` returns structural 0.00. Audit proof: list sections are joined by exact `*Id` key (`_compare_list_section:117-118`), but skeleton mints synthetic `*Id`s while gold uses semantic slugs → 0/602 key overlap → all fields scored against `{}`. `persons` (keyed on shared `personName`) is the only nonzero section, which proves the mechanism. Scalar sections also fail on snake↔camel divergence.

### Task E1: content-based alignment for list sections

**Files:**
- Modify: `harness/analysis/evaluate.py` (`PRIMARY_KEYS:25-31`, `_compare_list_section:113-137`)
- Test: `tests/test_evaluate.py` (exists — add cases)

- [ ] **Step 1: Write the failing test** (`tests/test_evaluate.py`)

```python
from harness.analysis.evaluate import _compare_list_section

def test_list_section_aligns_on_content_not_synthetic_id():
    # Same biological material, different ID conventions (gold slug vs minted serial).
    gold = [{"biologicalMaterialId": "brassica_napus_poll_027",
             "genus": "Brassica", "species": "napus", "infraspecificName": "Poll-027"}]
    pred = [{"biologicalMaterialId": "knoch-2024_BM_0001",
             "genus": "Brassica", "species": "napus", "infraspecificName": "Poll-027"}]
    score, _ = _compare_list_section("biological_materials", gold, pred)
    # Content matches on genus/species/infraspecificName → recall must be > 0,
    # even though the *Id fields differ.
    assert score.recall > 0.0, "content-identical rows must align despite differing synthetic IDs"
```

- [ ] **Step 2: Run it — expect FAIL** (`uv run pytest tests/test_evaluate.py::test_list_section_aligns_on_content_not_synthetic_id -v`). Expected: recall == 0.0 under the current exact-`*Id` join.

- [ ] **Step 3: Implement content-based alignment.** Replace the `*Id`-keyed dict join in `_compare_list_section` with greedy bipartite max-similarity matching on **content** fields, and add per-section content keys.

```python
# near PRIMARY_KEYS (keep PRIMARY_KEYS for back-compat reference; add this):
CONTENT_KEYS = {
    "biological_materials": ("infraspecificName", "genus", "species", "biologicalMaterialName"),
    "observation_units": ("observationUnitName", "observationUnitType"),
    "samples": ("anatomicalEntity", "developmentStage", "sampleName"),
    "observed_variables": ("variableName", "traitEntity", "traitName"),
    "persons": ("personName",),
    "environment": ("envParam",),
}

def _row_similarity(section: str, g: dict, p: dict) -> float:
    keys = CONTENT_KEYS.get(section) or ()
    scores = []
    for k in keys:
        gv, pv = g.get(k), p.get(k)
        if gv is None and pv is None:
            continue
        _, s = _match_field(f"{section}.{k}", gv, pv)
        scores.append(s)
    return sum(scores) / len(scores) if scores else 0.0

def _greedy_align(section, gold, pred, threshold=0.5):
    """Return list of (gold_row|{}, pred_row|{}) pairs; unmatched rows pair with {}."""
    pairs, used = [], set()
    for g in (r for r in gold if isinstance(r, dict)):
        best_j, best_s = -1, threshold
        for j, p in enumerate(pred):
            if j in used or not isinstance(p, dict):
                continue
            s = _row_similarity(section, g, p)
            if s >= best_s:
                best_s, best_j = s, j
        if best_j >= 0:
            used.add(best_j); pairs.append((g, pred[best_j]))
        else:
            pairs.append((g, {}))
    for j, p in enumerate(pred):
        if isinstance(p, dict) and j not in used:
            pairs.append(({}, p))
    return pairs
```
Then rewrite the body of `_compare_list_section` to iterate `_greedy_align(section, gold, pred)` pairs (instead of `gold_by_key`/`pred_by_key`), comparing each pair's union of fields exactly as today (`_match_field`), and keeping the same recall/precision/f1 math.

- [ ] **Step 4: Run the test — expect PASS.** Also run `uv run pytest tests/test_evaluate.py -q` (no regressions).

- [ ] **Step 5: Commit.** `git add harness/analysis/evaluate.py tests/test_evaluate.py && git commit -m "fix(eval): align list sections on content, not synthetic IDs (F11)"`

### Task E2: snake↔camel normalization for scalar sections

**Files:** Modify `evaluate.py` (`_compare_scalar_section:97-110`); Test: `tests/test_evaluate.py`

- [ ] **Step 1: Failing test**
```python
from harness.analysis.evaluate import _compare_scalar_section
def test_scalar_section_normalizes_snake_camel():
    gold = {"obsUnitLevelHierarchy": "block > carrier > plant"}
    pred = {"obs_unit_level_hierarchy": "block > carrier > plant"}
    score, _ = _compare_scalar_section("experimental_design", gold, pred)
    assert score.recall > 0.0, "camelCase gold key must match snake_case pred key"
```
- [ ] **Step 2: Run — expect FAIL** (shared keys = ∅ today).
- [ ] **Step 3: Implement.** Add a `_canon(key)` that strips `_` and lowercases (`"obs_unit_level_hierarchy"` → `"obsunitlevelhierarchy"`); in `_compare_scalar_section`, build `{_canon(k): v}` maps for gold and pred and iterate the canonical key union, comparing values with `_match_field`.
- [ ] **Step 4: Run — expect PASS** + full `tests/test_evaluate.py`.
- [ ] **Step 5: Commit.** `fix(eval): normalize snake/camel keys in scalar sections (F11)`

### Task E3: fix the predictions path/filename lookup + run the 4 gold studies

**Files:** Modify `evaluate.py:236-237` (`pred_path` construction).

- [ ] **Step 1:** The evaluator expects `predictions/<study>/<study>_skeleton.json`, but real runs are `<study>_cc/<study-with-hyphens>_skeleton.json`. Add resolution that, for each study, tries in order: `predictions/<study>/<study>_skeleton.json`, then `predictions/<study>_cc/<study.replace('_','-')>_skeleton.json`, then a glob `predictions/<study>*/*_skeleton.json`.
- [ ] **Step 2: Run for real (Tier 1, free)** against the 4 gold studies. Stage prediction symlinks the way the audit did:
```bash
mkdir -p /tmp/eval_pred
for g in heuermann_2024 hobby_2025 knoch_2024 le_floch_2026; do
  stem=$(echo $g | tr '_' '-'); mkdir -p /tmp/eval_pred/$g
  ln -sf "$PWD/outputs/harness_test_v3_260525/${g}_cc/${stem}_skeleton.json" /tmp/eval_pred/$g/${g}_skeleton.json
done
uv run python harness/analysis/evaluate.py --gold input_pdfs/gold_standard --predictions /tmp/eval_pred \
  --studies heuermann_2024 hobby_2025 knoch_2024 le_floch_2026
```
- [ ] **Step 3: REVIEW.** Read `/tmp/eval_pred/_gold_corpus_rollup.tsv`. **Expected:** BM/OU/samples/OV are no longer uniformly 0.00 where content genuinely agrees (e.g. geraldes-2014's enumerated OUs, heuermann OVs). Sections that are still 0 now reflect *real* divergence, not the join bug.
- [ ] **Step 4:** Write the post-fix scores into a short note appended to `harness/analysis/pipeline_quality_audit_260531.md` (or a sibling `..._goldscores_postfix.md`), and **flag which gold stubs need curator sign-off** (le_floch empty env/OV/design; papoutsoglou/schulthess bm/ov/env empty; all four are `annotator:isa_tab_derived`).
- [ ] **Step 5: Commit.** `fix(eval): resolve _cc/hyphen prediction paths; record post-fix gold scores (F11)`

---

# M0 — Output bloat (free: skeleton + ner re-run). Papers: knoch_2024, hobby_2025, evans-2014

### Task F1 (REWORKED): summarize oversized `analytical_summaries` in skeleton — and ONLY analytical_summaries

**Why:** knoch `analytical_summaries=120,110` → 107.8 MB skeleton, byte-identical passthrough from file-enrichment (hobby 41,532; evans 23,895). `analytical_summaries` are aggregate statistics (heritabilities, pairwise correlations, GWAS p-values, prediction R²) — safe to roll up. They're also the proximate NER-crash cause (handled defensively in F7).

**⚠️ HARD CONSTRAINT — do NOT collapse `observations`.** A prior attempt collapsed `observations` too and **destroyed 9,252 real per-plant BLUP measurements** in evans (it keyed on `(summaryType, variableName)`, but every observation row has `variableName=null`, so all 9,252 collapsed into ONE row). `observations` are real MIAPPE per-individual data — leave them entirely alone in F1. NER-side volume is F7's job.

**Investigation findings (verified — build on these, don't re-derive):**
- evans `observations` (9,252): real per-plant BLUPs; `variableName=null` on every row but `variableId` IS populated (`bud_flush_CA_BLUP`). **Out of scope for F1.**
- knoch `analytical_summaries` (120,110): grouping by `(summaryType, variableName)` only shrinks to ~57,698 (rows spread across ~51,215 tiny buckets; largest 307). Grouping by **`summaryType` alone** collapses 119,668 rows across 7 oversized types to ~8 rows. So **collapse at the `summaryType` grain**, not `(summaryType, variableName)`. knoch summaryType counts: heritability 44,030 · pairwise_correlation 24,238 · qtl_colocalisation 18,904 · feature_importance/qtl_hit/differential_expression 10,000 each · prediction_accuracy 2,496 · go_term_enrichment 442.
- hobby (41,532), evans (23,895) analytical_summaries: same shape; coarse `summaryType` grain collapses them effectively.

**Files:** Modify `skeleton.py:build_miappe_skeleton` where `top_level_analytical_summaries` is built (currently ~L2718, AFTER `dedupe_haplotype_bms_when_canonical_present`). Mirror the roll-up style of `dedupe_haplotype_bms_when_canonical_present:1601`. Test: `tests/test_skeleton_hardening.py`.

- [ ] **Step 1: Write failing unit tests** (three):
```python
def test_collapse_summaries_rolls_up_oversized_summaryType():
    from harness.pipeline.skeleton import collapse_oversized_summaries
    rows = [{"summaryType": "heritability", "variableName": f"trait_{i%9000}",
             "value": str(i/1000)} for i in range(5000)]
    notes = []
    out = collapse_oversized_summaries(rows, notes, threshold=500)
    assert len(out) < 50                                    # diverse variableName, still collapses by summaryType
    roll = [r for r in out if r.get("statisticName") == "rollup_count"]
    assert roll and int(roll[0]["value"]) == 5000          # count preserved
    assert any("collapsed" in (n.get("note","")) for n in notes)

def test_collapse_summaries_preserves_numeric_min_max_mean():
    from harness.pipeline.skeleton import collapse_oversized_summaries
    rows = [{"summaryType": "t", "variableName": "v", "value": str(v)}
            for v in (1.0, 2.0, 3.0)] * 400                # 1200 rows
    out = collapse_oversized_summaries(rows, [], threshold=500)
    roll = [r for r in out if r.get("statisticName") == "rollup_count"][0]
    assert roll["valueMin"] == 1.0 and roll["valueMax"] == 3.0
    assert abs(roll["valueMean"] - 2.0) < 1e-9

def test_collapse_summaries_small_passthrough_unchanged():
    from harness.pipeline.skeleton import collapse_oversized_summaries
    rows = [{"summaryType": "h2", "variableName": "x", "value": str(i)} for i in range(10)]
    notes = []
    assert collapse_oversized_summaries(rows, notes, threshold=500) == rows
    assert notes == []
```
- [ ] **Step 2: Run — expect FAIL** (`collapse_oversized_summaries` undefined).
- [ ] **Step 3: Implement `collapse_oversized_summaries(rows, linkage_notes, threshold=ANALYTICAL_SUMMARY_ROLLUP_THRESHOLD)`** in `skeleton.py`:
  - Cheap exit: if `len(rows) <= threshold`, return unchanged.
  - Group rows by **`summaryType` alone** (the coarse grain that makes knoch shrink).
  - For each group **over `threshold`**: replace with ONE roll-up row `{summaryType, variableName: "<rolled up: N variables>", statisticName: "rollup_count", value: <count>, valueMin/valueMax/valueMean from parseable numeric values (None if none), source_file: first row's, notes: "collapsed N raw rows (audit F1)"}`; append `linkage_notes` entry `{scope:"analytical_summaries", note:"F1 roll-up: collapsed N '<summaryType>' rows from <file> ...", confidence:"High"}`.
  - Groups at/under threshold pass through unchanged; preserve first-seen order.
  - Add module constant `ANALYTICAL_SUMMARY_ROLLUP_THRESHOLD = 500`.
  - Call ONCE on `top_level_analytical_summaries` only. **Add NO observation collapse.**
- [ ] **Step 4: Run unit tests — expect PASS** + full `tests/test_skeleton_hardening.py` (no regressions).
- [ ] **Step 5: Tier-1 CONTENT verification (free) — follow the MANDATORY content-inspection rule above.** For knoch_2024, hobby_2025, evans-2014: snapshot before, re-run skeleton:
```bash
cd /home/cdemu/code/aime-fixes
for s in knoch_2024 hobby_2025 evans-2014; do
  st=$(echo $s | tr '_' '-'); d=outputs/harness_test_v3_260525/${s}_cc
  cp "$d/${st}_skeleton.json" /tmp/${st}_F1.before.json
  uv run python harness/pipeline/skeleton.py --input "$d" --no-log
done
```
Then for EACH study, verify and record with actual content:
  1. `analytical_summaries` length dropped substantially (knoch to low-hundreds or fewer, NOT ~57k).
  2. **`observations` length byte-identical before vs after** (evans MUST stay 9,252 — regression guard for the prior bug).
  3. `biological_materials`/`observation_units`/`samples`/`observed_variables`/`persons` byte-identical before vs after.
  4. Sample 3 roll-up rows; hand-check `value`==bucket count and min/max/mean against raw rows in the before-snapshot.
  5. `linkage_notes` gained one entry per collapsed bucket.
- [ ] **Step 6: REVIEW gate.** If evans `observations` != 9,252 after, or any non-targeted section changed → regression; fix before commit. Put the real before/after table in the commit body.
- [ ] **Step 7: Commit.** `fix(skeleton): roll up oversized analytical_summaries by summaryType (F1)`

### Task F7: stop feeding analytical raw rows to NER + guard `nlp.max_length`

**Why:** `extract_file_enrichment_text:1209` emits `raw_row_excerpt` (knoch 24.3 MB) into NER text; no `nlp.max_length` guard → knoch's 26 MB `ner_text.txt` crashed both NER passes (rc=1) and skeleton "succeeded" with no NER enrichment (silent).

⚠️ **Overlap caveat:** the shipped NER vector-bloat fix (`NER_CHUNK_SIZE`, `VECTOR_SENTENCE_MAX_CHARS` already present at `ner.py:631,1530`) and PR #5 touched `ner.py`. **Re-read `extract_file_enrichment_text` and the chunking path first.** The `raw_row_excerpt` drop and the relation-emission guard are the genuinely new parts; if a `max_length` override already exists, relabel that sub-step as "verify, don't duplicate."

**Files:** Modify `ner.py:1209-1267` (`extract_file_enrichment_text` field list) and the spaCy setup near `iter_nlp_chunks:634`. Test: `tests/test_ner_chunking.py` (exists).

- [ ] **Step 1: Failing test** — feed a synthetic file-enrichment dict with 50k rows whose only bulk is `raw_row_excerpt`, assert `extract_file_enrichment_text(...)` output length is bounded (e.g. < 2 MB) and excludes the raw excerpt text.
- [ ] **Step 2: Run — expect FAIL.**
- [ ] **Step 3: Implement.** Remove `"raw_row_excerpt"` (and `"context"`) from the field list at `ner.py:1267`; keep `variableName/statisticName/evidence_text/notes`. Add an explicit cap: if assembled text exceeds a constant `NER_MAX_INPUT_CHARS` (e.g. 5_000_000), truncate with a logged warning rather than passing it to spaCy. (Largely subsumed by F1, but keep as defense-in-depth so a future bloat source can't silently crash NER.)
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5: Tier-1 verification (free).** Re-run ner+skeleton on knoch (the crasher) **after F1**:
```bash
d=outputs/harness_test_v3_260525/knoch_2024_cc
uv run python harness/pipeline/ner.py --input "$d" --no-log && echo "NER rc=$?"
uv run python harness/pipeline/skeleton.py --input "$d" --no-log
```
**Expected:** NER exits rc=0 (previously rc=1); `knoch-2024_ner_entities.json` non-empty.
- [ ] **Step 6: Commit.** `fix(ner): drop raw_row_excerpt from NER text + cap input size (F7)`

---

# M1 — Skeleton-quality fixes (free: skeleton re-run). Papers: guerra-2019, suarez-gonzalez-2016, le_floch_2026, geraldes-2013

### Task F3: demote env/factor strings out of `observed_variables`
**Files:** `skeleton.py:build_observed_variables_from_file_enrichment:920` (+ wherever OVs are finalized). Test: `tests/test_skeleton_hardening.py`.
- [ ] **Step 1: Failing test** — build OV input with a row tagged `source_label="ENV_VARIABLE"` (e.g. variableName "silt loam soil") plus a real trait row; assert the env row is excluded from final OVs (or moved to environment/a compact catalog) and the real trait survives. Also assert dedup of `V_soil_type` vs `V_silt_loam_entisol_yolo_series` (param-name vs value-string).
- [ ] **Step 2: Run — expect FAIL.**
- [ ] **Step 3: Implement** a filter that drops/relabels OVs where `source_label == "ENV_VARIABLE"` OR (method, scale, traitEntity all null AND the variableName never aligns to a measured trait); dedupe param-vs-value pairs.
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5: Tier-1 (free):** re-run skeleton on guerra-2019, mckown-2018, zhang-2018; **REVIEW** OV counts drop (guerra removes 8 `V_*`, zhang ~8, mckown-2018 ~12) and no real trait is lost.
- [ ] **Step 6: Commit.** `fix(skeleton): demote ENV_VARIABLE strings out of observed_variables (F3)`

### Task F8: wire up the dead `linkedObservationUnitIds`
**Files:** `skeleton.py:build_miappe_skeleton` (call `reverse_index_observation_unit_links:1977` after assembly); delete/repair `merge_observed_variables:998` + `filter_final_observed_variables:1049` if confirmed dead. Test: `tests/test_skeleton_hardening.py`.
- [ ] **Step 1:** First confirm dead-ness: `grep -n "reverse_index_observation_unit_links\|merge_observed_variables\|filter_final_observed_variables" harness/pipeline/*.py` — if only definitions (no call sites), they're dead.
- [ ] **Step 2: Failing test** — assemble a skeleton with observations referencing OUs; assert ≥1 OV ends with non-empty `linkedObservationUnitIds`.
- [ ] **Step 3: Run — expect FAIL** (currently 0/N populated).
- [ ] **Step 4: Implement** the call to `reverse_index_observation_unit_links(observed_variables, observations)` in `build_miappe_skeleton`; remove the two confirmed-dead functions (or wire them if they were meant to run).
- [ ] **Step 5: Run — expect PASS** + Tier-1 re-run on geraldes-2013 (has observations) and confirm links populate.
- [ ] **Step 6: Commit.** `fix(skeleton): populate linkedObservationUnitIds; drop dead OV-merge fns (F8)`

### Task F9: ontology accession placement + justification (+ taxon correctness hook)
**Files:** `skeleton.py:decompose_trait_ontology:533`; PO/PATO seed lookup tables; the NCBI backfill path. Test: `tests/test_skeleton_hardening.py`.
- [ ] **Step 1: Failing tests (three):** (a) an accession-shaped value (`"PO:0009025"`) handed in as a label must end up in `anatomicalEntityAccession`/`traitEntityAccession`, with the human label retained in the label field; (b) a generic re-used accession (`PATO:0000025` for two different traits) must be nulled unless seed-table-justified; (c) given organism "Populus balsamifera", the assigned taxon must be 73824, never 3691.
- [ ] **Step 2: Run — expect FAIL.**
- [ ] **Step 3: Implement:** (a) route any `^[A-Z]+:[0-9]+$` value to the matching `*Accession` field; (b) require PO/PATO accessions to trace to a verified seed entry or paper text, else null; (c) correct per-organism taxon assignment (ties into F5b).
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5: Tier-1 (free):** re-run skeleton on suarez-gonzalez-2016 + le_floch_2026; **REVIEW** suarez balsamifera→73824 (was 3691), no accession sits in a label field, le_floch's invented PO/PATO are nulled.
- [ ] **Step 6: Commit.** `fix(skeleton): correct ontology accession placement + unjustified-accession nulling (F9)`

### Task F10: data-repo accessions → `dataFileLink`; null self-referential `materialSourceDoi`
⚠️ **Overlap:** PR #5 / `phase-2.5c` M23 already threads `source_url`→`dataFileLink`. **Re-confirm current behavior first** (`grep -n dataFileLink harness/pipeline/skeleton.py harness/skills/file_enrichment.md`) and only fill the remaining gap.
**Files:** `skeleton.py` dataFileLink wiring + materialSourceDoi backfill `:145-162`; ingest `discovered_links` threading. Test: `tests/test_skeleton_hardening.py`.
- [ ] **Step 1: Failing tests:** (a) when a BM's `materialSourceDoi` equals the study's `associatedPublication` DOI → it must be nulled; (b) when `file_context.source_url` is null but ingest `discovered_links` has a Dryad/SRA/e!DAL/Zenodo DOI → it surfaces in `dataFileLink`.
- [ ] **Step 2: Run — expect FAIL.**
- [ ] **Step 3: Implement** the equality-null guard in the materialSourceDoi backfill (`:159-162`) and the discovered_links fallback in dataFileLink wiring.
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5: Tier-1 (free):** re-run skeleton on geraldes-2013, knoch_2024, zhang-2018; **REVIEW** materialSourceDoi no longer == pub DOI; repo DOIs appear in dataFileLink where present in ingest.
- [ ] **Step 6: Commit.** `fix(skeleton): repo accessions in dataFileLink; null self-referential materialSourceDoi (F10)`

### Task F-misc: gate the unconditional geocoding network hop
**Files:** `skeleton.py:geocode_site:2283` and its call site. Test: `tests/test_skeleton_hardening.py`.
- [ ] **Step 1: Failing test** — when a study already has lat/long, assert `geocode_site` is **not** invoked (monkeypatch it to raise, run assembly, expect no raise). (Persons-inflation is an omission, not harm — leave persons as-is.)
- [ ] **Step 2: Run — expect FAIL.**
- [ ] **Step 3: Implement** a guard: skip geocoding when coordinates are already present; optionally gate behind a `--geocode/--no-geocode` flag defaulting to current behavior.
- [ ] **Step 4: Run — expect PASS** + Tier-1 spot-check that coordinate-bearing studies don't hit the network.
- [ ] **Step 5: Commit.** `fix(skeleton): skip geocoding when coordinates already present (F-misc)`

---

# M2 — Deterministic enrichment fixes (free). Papers: evans-2014, knoch_2024, heuermann_2024

### Task F6b: add `"numerical"` value-type alias (1-line bug, 130k rows mislabeled)
**Files:** `file_enrichment_models.py:_VALUE_TYPE_ALIASES:69-99`. Test: `tests/test_file_enrichment_models_coercion.py` (exists).
- [ ] **Step 1: Failing test**
```python
def test_numerical_alias_maps_to_numeric():
    from harness.pipeline.file_enrichment_models import _VALUE_TYPE_ALIASES, _VALUE_TYPE_VALID
    assert _VALUE_TYPE_ALIASES.get("numerical") == "numeric"
    assert _VALUE_TYPE_ALIASES["numerical"] in _VALUE_TYPE_VALID
```
- [ ] **Step 2: Run — expect FAIL** (`"numerical"` absent; currently falls back to `"text"`).
- [ ] **Step 3: Implement** — add `"numerical": "numeric",` to `_VALUE_TYPE_ALIASES` (sits right next to existing `"numerics"`). Optionally widen `_SUMMARY_TYPE_ALIASES` for any other near-misses found.
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5: Tier-1 (free):** re-run `artifact.py` is NOT where this applies (coercion runs during enrichment-model validation). Instead, re-run skeleton on knoch/heuermann and confirm rows formerly `valueType:"text"` with numeric values now read `"numeric"`. (If coercion only happens at harness ingestion time, note that the full effect needs the M5 harness run; the unit test is the binding check.)
- [ ] **Step 6: Commit.** `fix(enrichment): map "numerical"->numeric value type (F6b)`

### Task F-art: compact file_evidence must be measured as written (256 KB Read cap)
**Files:** `artifact.py:build_file_evidence_compact:860-891`. Test: `tests/test_artifact_compact_evidence.py` (exists).
- [ ] **Step 1: Read the function** — it already measures `len(json.dumps(compact, ensure_ascii=False))` (`:886`) but confirm whether the **written** file uses the same serialization (no `indent=2`). If write uses indent while measurement doesn't, on-disk size exceeds the budget (evans 274 KB).
- [ ] **Step 2: Failing test** — build a compact evidence object near the budget; write it via the real writer; assert on-disk bytes ≤ 256*1024.
- [ ] **Step 3: Run — expect FAIL** (if indent mismatch confirmed).
- [ ] **Step 4: Implement** — serialize the written file with the same `ensure_ascii=False` and **no indent** used for measurement (or measure the exact bytes written).
- [ ] **Step 5: Tier-1 (free):** re-run `artifact.py` on evans-2014; assert `evans-2014_file_evidence_compact.json` ≤ 256 KB.
```bash
d=outputs/harness_test_v3_260525/evans-2014_cc
uv run python harness/pipeline/artifact.py --input "$d"
du -k "$d/evans-2014_file_evidence_compact.json"
```
- [ ] **Step 6: Commit.** `fix(artifact): write compact evidence unindented to honor 256KB Read cap (F-art)`

### Task F6a: deterministically relink unlinked observations (don't swallow the invariant)
**Why:** evans shipped 49% of observations with all link IDs null though `BESC-*` IDs sit in `raw_row_excerpt`; `audit_linking_expectations` raises but `llm_harness.py` swallows it.
**Design choice (keeps it Tier 1, free):** implement the relink as a **deterministic post-pass over existing file-enrichment output** (run inside skeleton assembly or as a standalone helper), NOT as a new `claude -p` repair call. This validates without a paid harness run.
**Files:** new helper in `skeleton.py` (or `llm_harness.py` post-pass) `relink_observations_from_excerpt(observations, biological_materials)`; surface the audit as a logged warning + a `linkage_notes` entry instead of silent swallow. Test: `tests/test_skeleton_hardening.py`.
- [ ] **Step 1: Failing test** — observations with null `biologicalMaterialId`/`obsUnitId` but a `raw_row_excerpt` containing a known BM external ID (e.g. `"BESC-15"`); assert the relink populates the link from the excerpt by matching against the BM table.
- [ ] **Step 2: Run — expect FAIL.**
- [ ] **Step 3: Implement** the deterministic matcher (regex the excerpt for known BM IDs / externalIds; fill the link when unambiguous; leave null + add a `linkage_notes` count when not).
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5: Tier-1 (free):** re-run skeleton on evans-2014; **REVIEW** the null-link fraction drops from ~49% and a linkage_notes entry records any residue.
- [ ] **Step 6: Commit.** `fix(skeleton): deterministically relink observations from raw_row_excerpt (F6a)`

> **Note on F6a scope:** if the swallow-the-exception path in `llm_harness.py:~230` should *also* gain a real repair sub-call, that is a Tier-2 change — defer it to M5 (harness round) and keep M2 free.

---

# M3 — Study phase (PAID round #1, gpt-5-mini). Papers: evans-2014, suarez-gonzalez-2016, mckown-2013

> Make ALL M3 changes, then do **one** study run on the 3 papers, review, and (if needed) one more change round WITHOUT re-running. Confirm the fresh staged-ingest set exists before running.

### Task F5b: fix the dead NCBI taxonomy enrichment
**Files:** `llm.py:560-569` (NCBI block in `run_stage2`). Test: `tests/` new `test_llm_taxonomy.py`.
- [ ] **Step 1: Failing test** (Tier 0, no API) — monkeypatch `fetch_ncbi_taxonomy_id` to echo its arg; call the binomial-extraction path with a study_metadata carrying `organism="Populus trichocarpa"`, `genus="Populus"`, `species="trichocarpa"`; assert a full binomial (`"Populus trichocarpa"`) reaches `extract_primary_binomial`, not the bare epithet `"trichocarpa"`.
- [ ] **Step 2: Run — expect FAIL** (current code passes `study_meta.get("species")` = `"trichocarpa"` → regex needs `Genus species` → returns None).
- [ ] **Step 3: Implement** — at `llm.py:563`, build the binomial from `organism` (preferred) or `f"{genus} {species}"` fallback before calling `extract_primary_binomial`; and **delete the junk top-level write** `data["taxonomyId"] = ...` at `:569` (keep only the `study_metadata` one).
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5:** (validated by the shared M3 run below.)
- [ ] **Step 6: Commit.** `fix(llm-study): feed full binomial to NCBI lookup; drop junk taxonomyId key (F5b)`

### Task F4: emit environment as paired objects (fix envParam↔value scramble)
**Files:** study prompt `harness/resources/prompts/llm_api_prompt.md` (the `envParam`/`envParamValue` contract) + the skeleton consumption site that currently zips two lists (M4 env path). Test: `tests/test_skeleton_hardening.py` for the consumption-side assertion.
- [ ] **Step 1: Failing test (Tier 0)** — feed the skeleton env-builder two parallel lists of unequal/misaligned length; assert it raises or realigns rather than silently zipping mismatched pairs. (Prompt change itself is validated by the M3 run.)
- [ ] **Step 2: Run — expect FAIL.**
- [ ] **Step 3: Implement** — (prompt) instruct the model to emit `environment` as a list of `{"envParam":..., "envParamValue":..., "envParamUnit":...}` objects; (skeleton) add a length/pairing assertion and prefer the object form when present, falling back to the zipped form only when lengths match.
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5:** (validated by M3 run — check evans/mckown-2018/zhang env pairs are sane.)
- [ ] **Step 6: Commit.** `fix(llm-study,skeleton): emit/consume environment as paired objects (F4)`

### Task F5-dates & F5-rcbd: prompt guidance (study)
**Files:** `harness/resources/prompts/llm_api_prompt.md` + `harness/skills/study_extraction.md`. (Prompt-only; no separate unit test — validated by M3 run + eval.)
- [ ] **Step 1:** Add explicit guidance: distinguish **editorial dates** ("Received/Accepted/Submitted") from **study/experiment dates**; if only editorial dates exist, leave study dates null. Do not upgrade "random[ized] block design" to "complete" (RCBD) or attach `AGRO:00000340` unless the paper states completeness. (Leave heuermann-style genuinely-complete blocks alone — that flag was REFUTED.)
- [ ] **Step 2: Commit the prompt change.** `fix(prompt-study): editorial-vs-study dates + no RCBD over-spec (F5-dates,F5-rcbd)`

### Task F12a: extract expected counts at the study stage (for the harness search-target)
**Why (your idea, safe form):** the study stage runs *before* the harness, so it's where an expected-count hint must originate. The count is a **search target + coverage check, never a fabrication license.**
**Files:** study prompt + the study Pydantic model in `llm.py` (add optional fields). Test: schema test.
- [ ] **Step 1: Failing test (Tier 0)** — assert the study model accepts `expectedBiologicalMaterialCount` / `expectedObservationUnitCount` (optional ints) with a grounding-quote field, and that they're optional (None when unstated).
- [ ] **Step 2: Run — expect FAIL** (fields absent).
- [ ] **Step 3: Implement** — add the optional fields to the study model + prompt instruction: "If the paper states a panel/sample size (e.g. '1,219 clones'), record it as expectedBiologicalMaterialCount with the quote. This is a hint for downstream enumeration; never fabricate rows to match it."
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5: Commit.** `feat(llm-study): capture expected panel/sample counts as enumeration hints (F12a)`

### M3 PAID RUN (one shot)
- [ ] Confirm fresh staged-ingest set exists (ask human).
- [ ] Run study on the 3 papers (gpt-5-mini), e.g. per existing run dirs:
```bash
for s in evans-2014 suarez-gonzalez-2016 mckown-2013; do
  uv run python harness/pipeline/llm.py --task study --input outputs/harness_test_v3_260525/${s}_cc --model gpt-5-mini
done
```
- [ ] **REVIEW** each `*_llm_study.json`: F5b → `study_metadata.taxonomyId.ncbiTaxonomyId` populated + correct (suarez balsamifera 73824); no junk top-level `taxonomyId`; F4 → environment pairs sane; F5-dates → no editorial dates as study dates; F5-rcbd → no unwarranted RCBD/AGRO; F12a → expected counts captured where stated.
- [ ] **If still broken:** make one more change round, **flag at end, DO NOT re-run** (fold any re-run into M6).
- [ ] Commit any review-driven tweaks.

---

# M4 — Obsunits phase (PAID round #2, gpt-5-mini). Papers: le_floch_2026, geraldes-2014, geraldes-2013

> obsunits consumes existing file-enrichment evidence (already on disk in the batch dirs), so this run needs no harness re-run.

### Task F-obs1: fix 100% first-pass validation failure (snake vs camel; legacy prompt)
**Files:** `harness/resources/prompts/obsunit_samples_prompt.txt`; `config.py:23` (`OBSUNIT_PROMPT_PATH`); `ObsUnitLLMOutput` at `llm.py:1018` (camelCase + `extra="forbid"`). Test: parse test.
- [ ] **Step 1: Failing test (Tier 0)** — take a representative obsunits payload in the **prompt's** field casing and assert `ObsUnitLLMOutput.model_validate(...)` succeeds on first pass (no repair).
- [ ] **Step 2: Run — expect FAIL** (prompt emits `unit_type`/`design_type`; model wants camelCase, `extra="forbid"` rejects).
- [ ] **Step 3: Implement** — align the prompt's field names to the model's camelCase (preferred) OR add `validation_alias`/`AliasChoices` to the model for the snake_case variants; repoint `config.py:OBSUNIT_PROMPT_PATH` to the non-LEGACY prompt; de-duplicate the schema if it's drifted across 3 places.
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5: Commit.** `fix(obsunits): align prompt field casing to ObsUnitLLMOutput; drop legacy prompt (F-obs1)`

### Task F5-counts: guard fabricated `totalObservationUnits`
**Files:** `llm.py:run_stage2_5:1085` (obsunits) + the `ExperimentalDesign` model validator. Test: validator test.
- [ ] **Step 1: Failing test (Tier 0)** — a `totalObservationUnits` value that is neither a substring of source evidence nor a derivable product (e.g. le_floch `41796`) must be nulled (or flagged `confidence=Low`); a supported count passes through.
- [ ] **Step 2: Run — expect FAIL.**
- [ ] **Step 3: Implement** — null/flag counts not grounded in evidence; reconcile against the enumerated OU array length at skeleton (emit a `linkage_notes` reconciliation entry: expected vs enumerated vs gap — this is the **F12 coverage check**).
- [ ] **Step 4: Run — expect PASS.**
- [ ] **Step 5: Commit.** `fix(obsunits,skeleton): guard ungrounded totalObservationUnits + reconcile vs enumerated (F5-counts/F12c)`

### M4 PAID RUN (one shot)
```bash
for s in le_floch_2026 geraldes-2014 geraldes-2013; do
  uv run python harness/pipeline/llm.py --task obsunits --input outputs/harness_test_v3_260525/${s}_cc --model gpt-5-mini
done
```
- [ ] **REVIEW** each `*_llm_obsunits.json`: first-pass validation succeeds (check logs for "repair"); le_floch `totalObservationUnits` no longer `41796`; geraldes-2014 reconciles 498-vs-434 with a note.
- [ ] **If still broken:** one more change round, **flag at end, DO NOT re-run.**
- [ ] Commit review tweaks.

---

# M5 — CC harness phase (PAID round #3, `claude -p`). Papers: nagle-2023-regeneration, zhang-2018, guerra-2019

> §5a honest-zero cases — the right place to prove the count-as-target behaves correctly (find real IDs if present; emit 0 + name the deposit if absent; **never fabricate**).

### Task F12b: thread expected-count search target into the file-enrichment harness
**Files:** `harness/skills/file_enrichment.md` (subagent instructions); `file_context.py`/`file_enrichment_models.py` to pass `expectedBiologicalMaterialCount` from study into `file_context`. Test: file_context unit test.
- [ ] **Step 1: Failing test (Tier 0)** — assert the study's expected counts (F12a) are propagated into the `file_context` object the harness consumes.
- [ ] **Step 2: Run — expect FAIL.**
- [ ] **Step 3: Implement** — thread the field into file_context; add to `file_enrichment.md`: *"The paper describes ~N individuals. Look for a supplement table of ~N rows and enumerate its real IDs. If no such table is in the retrieved files, emit 0 and name the missing deposit in linkage_notes/unresolved_questions — DO NOT invent rows to reach N."* (Reinforces the existing anti-fabrication guardrail.)
- [ ] **Step 4: Run — expect PASS** (Tier 0).
- [ ] **Step 5: (optional) F6a harness-side repair** — if M2's deterministic relink left residue, add the real repair sub-call here (Tier 2).
- [ ] **Step 6: Commit.** `feat(harness): pass expected-count search target into file-enrichment; reinforce no-fabrication (F12b)`

### M5 PAID RUN (one shot, `claude -p`)
```bash
for s in nagle-2023-regeneration zhang-2018 guerra-2019; do
  uv run python harness/pipeline/llm_harness.py --task file-enrichment \
    --input outputs/harness_test_v3_260525/${s}_cc --harness claude-code
done
```
- [ ] **REVIEW** each `*_llm_file_enrichment.json` + resulting linkage_notes: the harness either enumerated real IDs (if a table was present) or **emitted 0 and named the deposit** (ORNL `doi:10.25983/2263365` for nagle; SRA/BESC for zhang; TGDR050 for guerra) — and did **not** fabricate `<slug>_BM_0001…` rows.
- [ ] **If still broken:** one more change round, **flag at end, DO NOT re-run** (fold into M6).
- [ ] Commit review tweaks.

---

# M6 — Integration sanity (PAID round #4, full pipeline). Papers: knoch_2024, evans-2014, le_floch_2026

> One end-to-end run to confirm the fixes compose (bloat gone → NER survives → skeleton sane → eval scores real).
- [ ] Confirm fresh staged-ingest set exists.
- [ ] Full pipeline (staged files, claude-code) on the 3 papers:
```bash
for s in knoch_2024 evans-2014 le_floch_2026; do
  uv run python harness/pipeline/cli.py -i input_pdfs/<path-to-pdf-or-staged> --claude-code --use-staged-files
done   # adjust input path per how the fresh staged set is organized
```
- [ ] **REVIEW:** knoch skeleton single-digit MB (F1); NER rc=0 (F7); no env-as-OV (F3); ontology accessions placed right (F9); eval scores non-zero where content agrees (F11).
- [ ] Run full `uv run pytest tests/ -q` — green except the known pre-existing failure.
- [ ] **Final report:** append a "fixes verified" section to `harness/analysis/pipeline_quality_audit_260531.md` (before/after numbers) and list any items flagged "still broken, not re-run" for human decision.
- [ ] Commit.

---

## DEFERRED (coordinate before scheduling)

**F-ing — ingest section-segmentation defects** (disjoint `section_text_plain` vs `section_text_markdown`; References→EOF absorption; `"Funding"→"Findings"` fuzzy misclass at `config.py:FUZZY_THRESHOLD=80`). High collision-risk with the active ingest chat. **Do not start without coordinating** — it touches the same files (`ingest.py`, `config.py`) the ingest owner is editing. When cleared: unify on one segmenter, teach `find_closest_section` the Funding/Author-Contributions/Data-Availability boundaries, raise/qualify the fuzzy threshold. Validate by asserting plain vs markdown section lengths agree within tolerance on evans-2014 (currently 28,178 vs 469 chars for Methods).

---

## Self-Review (completed by author)

**Spec coverage vs audit:** F1✓ F3✓ F4✓ F5b✓ F5-dates✓ F5-rcbd✓ F5-counts✓ F6a✓ F6b✓ F7✓ F8✓ F9(a/b/c)✓ F10✓ F11✓ F12(a/b/c)✓ F-art✓ F-misc✓ F-ing(deferred)✓. All audit "Prioritized NEW fixes" #1–#11 mapped.

**Tier discipline:** M-EVAL/M0/M1/M2 are Tier 0/1 (free); paid runs limited to M3(study), M4(obsunits), M5(harness), M6(integration) = exactly 4. F6a kept free by implementing the relink as a deterministic post-pass; harness-side repair explicitly deferred to M5.

**Ordering correctness:** study-before-harness, obsunits-after-harness verified against `cli.py` + `_pipeline_status.log`; F12 split accordingly (12a study, 12b harness, 12c skeleton reconciliation).

**Anchor honesty:** all line numbers tagged as hints with "re-grep first"; overlap caveats flagged on F7/F10 (PR #5) and F-ing (active ingest chat).

**Open decisions for the human:** (1) confirm fresh staged-ingest set before M3/M5/M6; (2) prune/re-prioritize milestones; (3) doc location (this spec is in tracked `harness/analysis/`).
