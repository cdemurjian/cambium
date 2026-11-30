# REPO STATUS — 2026-08-06

Definitive "where we are right now" for `ai-metadata-extraction`. Written by a 7-reviewer survey +
adversarial reconciliation pass, all claims re-verified against the working tree at `main` = `6f47d4f`.
Last development activity was **2026-06-03** — every markdown handoff doc in `harness/analysis/` predates
this file and several are wrong (see §8).

Verification convention: everything below was checked by running a command or reading source unless
explicitly tagged **UNVERIFIED**.

---

## 1. TL;DR

- **What this is.** A multi-stage pipeline that turns plant-science publications (PDF + supplementary
  files) into MIAPPE-aligned `*_skeleton.json` for TreeGenes/TPPS. Deterministic parsing + OpenAI
  extraction + a `claude -p` subagent for supplemental-file enrichment + spaCy NER + deterministic
  post-processing. All active source lives under `harness/`; `code/` was retired 2026-05-25.
- **Overall state: functional but blocked at the last stage.** The most recent real run
  (`outputs/guerra-2019_260603`, 2026-06-03) completed ingest→harness→NER and then died:
  `_pipeline_status.log` = `harness | rc=0 | 331.3s` / `ner | rc=0 | 48.8s` / `skeleton | rc=1 | 0.5s`,
  no `*_skeleton.json` written. ~$/331s of paid `claude -p` work was thrown away.
- **THE BLOCKER: the fix for that crash exists only in `git stash@{0}` and is on no branch.**
  `grep -c '_field_value' harness/pipeline/skeleton.py` → `0`. One `git stash drop` or reflog expiry from
  permanent loss. This is the single most important thing to do today (§4.1).
- **Scope correction to the handoff:** the crash hits **2 of 7** studies (guerra-2019,
  nagle-2023-regeneration — the "honest-zero" studies whose supplements lack per-individual tables), not
  the 6 of 7 that `CLI_RUNNER_STUDIES_HANDOFF_260603.md:15` claims. `geraldes-2013`, named there as a
  crasher, provably cannot crash.
- **Test baseline is green:** `uv run pytest tests/ -q` → **1 failed, 482 passed in 7.68s** (483
  collected, 34 files, zero skips). The single failure
  (`tests/test_build_gold_from_isatab.py::test_build_gold_uses_corrected_when_review_returns_correction`)
  is a *stale test* asserting a contract the implementation abandoned in `71d5d38`, not a product defect.
  Do **not** run bare `uv run pytest` — it collects `harness/archive/old/` and inflates to 508.
- **Acquisition (P1/P1.5/P2/P3) genuinely shipped and works** (PRs #5/#6, `1d8a883`/`603dd55`), 174
  acquisition tests green, corpus recovery 34% → **71%** against the frozen hand-staged denominator. But
  the *discovery* half of P2 silently no-ops: the "Data Availability" section is detected in only
  **2 of 18** papers, so the generic data-DOI catch-all → DataCite → ORNL chain is dead code in practice.
- **The runner rebuild shipped** (`cli.py` + pure `runner.py` + `file_merge.py`, 27 tests green), but the
  **`--until` flag was never implemented**, so a non-TTY/script caller can only use `--yolo`, which
  bypasses *both* checkpoints. That directly blocks the "light shell runner" ask.
- **Corpus reality:** 35 PDFs (32 unique DOIs), 7 gold-standard studies, but only **7 studies have a
  current-pipeline skeleton** (`outputs/FINAL/`). `outputs/` has grown to 24 GB, 399 of 565 run dirs are
  abandoned ingest-only stubs.

---

## 2. Architecture as it actually exists

**Canonical chain** (`harness/pipeline/runner.py:27-28`, `_BASE_CHAIN`), 10 entries:

```
ingest → merge → artifact → study → obsunits → harness → ner → skeleton → ner-dep → skeleton2
                              ↑C1                 ↑C2
```

`merge` is a non-subprocess pseudo-stage (discovery only; removed by `--use-staged-files`). `harness` is
removed when neither `--claude-code` nor `--codex` is passed — which also removes C2 entirely from an
OpenAI-only run. C1 is attached to `study` (i.e. fires *after* artifact), C2 to `harness`
(`runner.py:34,36`).

| Module | What it actually does |
|---|---|
| `harness/pipeline/ingest.py` (630 stmts, **18% covered**) | PDF → `*_ingest.json`. Layout-aware parse (`pymupdf4llm`/`pymupdf-layout`) with a plain-text fallback ladder; emits `section_text_markdown`, `section_text_plain`, `extraction_method`, `text_format`. Also drives live file acquisition: CrossRef → Unpaywall (`oa_locations` ranked) → Europe PMC (`fullTextXML` + `supplementaryFiles`) → publisher links, then calls `artifact.download_related_files` (ingest, **not** artifact, performs the downloads — `ingest.py:1019`). Two staged loaders: the categorized one and a flat one (`_load_staged_files_flat`, `ingest.py:218-266`) that mistypes everything as `supplemental_file`. `parse_document` (850-1119) is a single 270-line 0%-covered function. |
| `harness/pipeline/artifact.py` (**50% covered**) | Deterministic supplemental-file summaries → `*_file_evidence.json` + `*_file_evidence_compact.json`. Repository resolvers (Zenodo, Figshare, Dryad v1+v2/OAuth, SRA runinfo, GitHub `data/`, ORNL LabKey), download gate + magic-byte sniff (`reconcile_magic_bytes`), bounded archive extraction (`extract_archive`, traversal-safe, byte/member/depth caps), parsers for xlsx/xls/csv/tsv/docx/pdf/pptx. |
| `harness/pipeline/llm.py` (918 stmts, **36% covered**) | Three tasks behind `--task`: `study` (→ `*_llm_study.json`), `obsunits` (→ `*_llm_obsunits.json`), `file-evidence` (legacy, **not in the chain**). Pydantic v2 output models, JSON-repair second call for study and obsunits (none for file-evidence). Both `obsunits` and `file-evidence` **skip if the output file already exists** (`llm.py:1434-1437`) — independent of `cli.py --force`. |
| `harness/pipeline/llm_harness.py` (**26% covered**) | Shells out to `claude -p` / `codex -p` for the file-enrichment stage → `*_llm_file_enrichment.json` + `*_harness_file_enrichment.jsonl`. Fully buffered `subprocess.run(capture_output=True)` — nothing streams until it exits (a 331s call prints nothing). Archives subagent scratch under `<run_dir>/auxiliary/<ts>/`. |
| `harness/pipeline/file_context.py` (**31%**) / `file_enrichment_models.py` (**91%**) / `miappe_targets.py` (**35%**) | Scaffolding for the subagent: `*_file_context.json` (now carrying F12b `expected_counts`), Pydantic coercion models, MIAPPE target subsets. `file_context.py:213-215` still stubs `.xls` as unsupported even though `artifact.py:453` parses it with xlrd. |
| `harness/pipeline/ner.py` (1052 stmts, **14% covered**) | spaCy entities/phrases/vectors/relations. Streaming 200k-char chunks (`NER_CHUNK_SIZE`, `ner.py:631`), 5M-char input cap (`ner.py:637`), 200-char vector-sentence truncation (`ner.py:1539`). `run_vector_similarity` (1555-1664), `process_document_depparse` (721-826) and `process_directory` (1766+) are all **0% covered**, and the term set harvested from `analytical_summaries` (`ner.py:1202-1204`) is uncapped. |
| `harness/pipeline/skeleton.py` (**52% covered**) | 36-step deterministic assembly → `*_skeleton.json`. Biological materials (file-enrichment first, narrative fallback at `:2813`), persons/CrossRef merge, environment, OV alignment + trait decomposition, sample grounding/linking, growth-facility inference, optional Nominatim geocoding, then the F-series post-fixes (F15 dedupe `:3181`, F10b `:3184`, **F6a relink `:3202` ← crash site**, F1 rollup `:3208`, F8 `:3215`, F5-counts `:3220`). |
| `harness/pipeline/runner.py` (**89%**) / `cli.py` (**61%**) / `file_merge.py` (**100%**) | Pure plan/checkpoint/review logic + thin injectable orchestrator + sha-deduped run→staging merge. `runner.py` holds `_BASE_CHAIN`, `build_stage_plan`, `confirm_checkpoint` (fail-fast `SystemExit` on non-TTY without `--yolo`), `compute_review`, `write_status`. Root `cli.py` is a 22-line subprocess wrapper. |
| `harness/skills/*.md` | 6 prompt files; only **3 are loaded by code** — `obsunit_extraction.md` (`llm_harness.py:282`), `file_enrichment.md` (`llm_harness.py:321`), `isa_tab_gold_review.md` (`harness/analysis/isatab_gold_review.py:32`). `study_extraction.md`, `miappe_output_review.md`, `file_evidence.md` have no caller. |
| `harness/analysis/` | Non-pipeline tooling: `evaluate.py`, `build_gold_from_isatab.py`, `isatab_gold_review.py`, `acquisition_scripts/`, plus the markdown audit trail. |

---

## 3. What is DONE and verified working

| Area | Status | Evidence |
|---|---|---|
| OA file acquisition P1/P1.5/P2/P3 | **Merged, working** | `1d8a883` + PR #5 `11a739a`; `603dd55` PR #6. `uv run pytest tests/test_acquisition_*.py -q` → 174 passed. Live: 110 files fetched across the 18-paper `outputs/p2_compare` set — `dryad_api_v2` 32, `html_scrape` 17, `pdf_hyperlink` 16, `unpaywall` 13, `crossref_links` 10, `europepmc_api` 8, `github_api` 6, `sra_eutils` 5, `text_regex` 3. |
| Corpus recovery 34% → 71% | **Reproduces** | Recomputed against the original 90-file hand-staged denominator: 64/90 = 71%. (The shipped `staged_vs_pulled_compare.py` now prints 74% because 23 auto-pulled files were consolidated into its own denominator — the metric drifts upward with every run.) |
| Download gate + magic-byte sniff + bounded archive extraction | **Working** | `artifact.py:2967` rewrites suffix only for `''`/`.bin`; `reconcile_magic_bytes` (2737-2757) rejects mislabeled HTML; `extract_archive` (829) enforces byte/member/depth/node caps. `find outputs -type d -name '*_extracted'` → 14 real dirs. |
| All 18 fixes in `pipeline_quality_fixes_SPEC_260531.md` | **On main** | One commit each: `2d3ef1a`(F1) `5b8e92f`(F3) `41a83ba`(F4) `844e03b`(F5b) `6687531`(F5-dates) `09ac989`(F5-counts) `1736078`(F6a) `b7b07e4`(F6b) `abf85b6`(F7) `b6a8ea8`(F8) `4728f80`(F9) `cd244a6`(F10) `2f75310`+`e3e491b`+`7b5354a`+`4a36426`(F11) `fdcb1a8`(F12a) `2ad7865`(F12b) `dce64ed`(F-art) `f881927`(F-misc). |
| F1 analytical_summaries rollup | **Effective in output** | knoch skeleton 107.8 MB → 1,935,877 bytes; le_floch summaries 41019 → 1 row; mckown-2013 5109 → 93. |
| F12a→F12b expected-count threading | **End-to-end on disk** | `llm.py:1077-1082` → `file_context.py:298-346` → `harness/skills/file_enrichment.md:288-320`. All 7 `outputs/FINAL/*_cc/*_file_context.json` + guerra-2019_260603 carry `expected_counts` (guerra: 461 / 1383 / quote). |
| F-obs1 obsunit prompt casing | **Genuinely fixed** | The ```json example in `obsunit_samples_prompt.txt:104-226` validates against the `extra="forbid"` `ObsUnitLLMOutput` with zero drift. |
| CLI runner rebuild | **Merged, tested** | `bb140ef` + merge `400a0e0`, tip `6f47d4f`. `uv run pytest tests/test_runner.py tests/test_cli_runner.py tests/test_file_merge.py -q` → **27 passed** (15+9+3; the handoff's "29" is wrong). |
| Checkpoint semantics | **Correct** | `--yolo` returns before any prompt; non-TTY without `--yolo` raises `SystemExit` with a clear message (`runner.py:82-103`) — fail-fast, not a hang. Gate is on stdin only, so piping stdout still prompts. |
| Geocoding is opt-in via cli | **Correct** | `cli.py:60` `--geocode` defaults off; `cli.py:104-105` appends `--no-geocode` unless requested; `runner.py:18` `no_geocode=True`. (Caveat: the *manual* invocation in CLAUDE.md omits the flag and **will** hit Nominatim — `skeleton.py:2789` and `:3245` both default `geocode_enabled=True`.) |
| NER memory fixes | **Shipped** | Streaming chunks `ner.py:640-676` (replaced `Doc.from_docs`), `VECTOR_SENTENCE_MAX_CHARS=200` `ner.py:1539`, `NER_MAX_INPUT_CHARS=5_000_000` enforced `ner.py:1800-1806` (demonstrably firing: le_floch `ner_text.txt` = 5,002,802 bytes). |
| Test suite is offline and LLM-free | **Proven** | `unshare -rn uv run pytest tests/ -q` → identical result (1 failed, 482 passed). All 4 subprocess-touching test files mock `subprocess.run`; the one real subprocess call is an argparse mutual-exclusion check. |
| `evaluate.py` no longer scores uniform 0.00 | **Fixed by F11** | Reproducible: heuermann macro-F1 0.0996 (persons r=0.400/p=0.727/f1=0.516, investigation f1=0.250), knoch 0.0796 (study_metadata f1=0.186). The stored memory note calling it "structurally BROKEN → uniform 0.00" is **stale**. |
| FINAL skeleton quality | **Genuinely good** | mckown-2013: 461 BM/OU/sample rows, all 461 with `biologicalMaterialId`/`organism`/`ncbiTaxonomyId`/`genus`/`species`/`materialSourceId`/`externalId`/`linkedObservationUnitIds`/`linkedSampleIds` + per-row `source_file`/`source_sheet`/`row_number` provenance; 60 OVs with `methodName`/`methodDesc`/`scaleName` 60/60; 29 of 51 `study_metadata` fields populated. |

---

## 4. BLOCKERS (ranked)

### 4.1 — BLOCKER: skeleton-hardening fix exists only in `git stash@{0}`

**Symptom.** `skeleton.py` on `main` raises `TypeError: expected string or bytes-like object, got 'dict'`
at `relink_observations_from_excerpt` for any study whose biological_materials come from the narrative
fallback. No `*_skeleton.json` is written; there is no try/except around `build_miappe_skeleton` in
`process_directory` (`skeleton.py:3306-3318`), and because `cli.py` resumes by output-existence, the
stage re-crashes on every retry.

**Exact path (read on main):**
- `skeleton.py:321-327` writes `materialSourceInstName` **unwrapped**, then the pass-through loop at
  `skeleton.py:344-364` (`normed[field] = {"value": v}`) **overwrites it wrapped**. Field name appears at
  both `:323` and `:358`. ← root cause, and the stash does *not* fix this.
- `skeleton.py:469` `"materialSourceId": curated.get("materialSourceInstName"),` copies the dict through.
- `skeleton.py:1941-1942` `val = bm.get(field) or ""` then `_ACCESSION_TOKEN_RE.search(val)` — a non-empty
  dict is truthy, so `or ""` does **not** rescue it. Crash.

**Evidence.**
- `grep -c '_field_value' harness/pipeline/skeleton.py` → `0` (exit 1). `git log --oneline -1` → `6f47d4f`.
- `git stash list` → `stash@{0}: On m3-paid-rounds: assessment skeleton-hardening (OU-casing + materialSourceId) — paused, restore after runner merge`. Object SHA `880d471170bd70590939b64e3031097ae30195b9`.
- `git stash show --stat` → `skeleton.py +35/-8`, `tests/test_skeleton_hardening.py +141`.
- `git stash show -p stash@{0} | git apply --check --3way` → applies cleanly to `main` today.
- Live per-study repro over `outputs/FINAL/*_cc`: evans-2014 (file-enrich, 543 BM, msid=NoneType) ok;
  geraldes-2013 (72, NoneType) ok; **guerra-2019 (narrative, 1 BM, dict) → CRASH**; le_floch_2026 (9999,
  str) ok; mckown-2013 (461, str) ok; **nagle-2023-regeneration (narrative, 1, dict) → CRASH**;
  suarez-gonzalez-2016 (118, str) ok. → **2 of 7**, not 6 of 7.
- Production proof: `outputs/guerra-2019_260603/_pipeline_status.log` → `skeleton | rc=1 | 0.5s`, and no
  `*_skeleton.json` in that dir.

**Gate.** `build_biological_materials_from_file_enrichment` runs first (`skeleton.py:2811`); the
dict-producing narrative fallback (`:2813`) is only reached when it yields zero BMs — i.e. exactly the
"§5a honest-zero" studies. Stable predictor: any future honest-zero study will crash.

**Unblock steps (cheap, local, no LLM spend):**
```bash
cd /home/cdemu/code/ai-metadata-extraction
git stash branch skeleton-hardening stash@{0}   # branch, do NOT pop — this is the only copy
# review the 4 hunks: _field_value() helper, the :469 unwrap, camelCase-first reads in
# build_observation_units, isinstance guards at the two relink sites (:1941, :1964).
# BOTH halves are load-bearing: the isinstance guards cover a SECOND producer at skeleton.py:984
#   row.get("materialSourceInstName") or row.get("materialSourceId")
# which the :469 unwrap does not touch.
# ALSO fix the root cause the stash misses: the load_stage2 double-write at :321-327 vs :344-364.
uv run pytest tests/ -q                          # expect 483 collected, 482 passed, 1 known failure
uv run python harness/pipeline/cli.py -i outputs/guerra-2019_260603 --from skeleton --yolo
```
The `--from skeleton` recovery re-uses guerra's completed upstream stages, so it costs **no** LLM spend.

Also recommended in the same change: wrap `build_miappe_skeleton` in a per-document `try/except` in
`process_directory` (`skeleton.py:3306-3318`) so one bad study cannot abort a batch with zero output.

### 4.2 — BLOCKER (workflow): no `--until`, so scripted runs cannot stop at a checkpoint

`grep -n 'until' harness/pipeline/cli.py harness/pipeline/runner.py` → **no match**. The only bounded
lever is `--only`, and `--only ingest` is unusable because `cli.py:154-158` forces `run_dir == input_path`
for `--only`/`--from`, so ingest would receive the run directory. Worse, ingest accepts any `.txt` in a
directory (`ingest.py:1160-1167` + `config.py:73`), and a real run dir contains three
(`*_ner_text.txt`, `*_ner_phrases_summary.txt`, `*_ner_vectors_summary.txt`) — so `--from ingest --force`
would parse the NER dump as if it were the paper. Net: a non-TTY caller must use `--yolo`, which bypasses
**both** C1 and C2.

**Unblock (4 edits + tests, no LLM spend):**
1. `runner.py:9-18` `Opts`: add `until: Optional[str] = None`.
2. `runner.py` `build_stage_plan`: insert **after** the `--from` slice at `:65-68` so the index is
   relative to the already-sliced chain, and validate against `chain` (not `_BASE_CHAIN`):
   `if opts.until not in chain: raise ValueError(...)` then `chain = chain[: chain.index(opts.until) + 1]`;
   raise explicitly when `--until` precedes `--from` (the slice would otherwise silently yield an empty
   plan). Note `opts.only` short-circuits at `runner.py:53` before any of this.
3. `cli.py:59` argparse `--until`; widen the guard at `cli.py:65-66` to
   `if args.only and (args.start_from or args.until): p.error(...)`.
4. `cli.py:72-74` `opts_from_args`: pass `until=args.until`.

Unlocks: `--until artifact --yolo` (stop where C1 sits) / `--from study --until obsunits --yolo` (stop
where C2 sits) / `--from harness --yolo`.

### 4.3 — HIGH: NER vector-candidate explosion, actively regressing

`knoch-2024`'s NER **has never completed** — `outputs/harness_test_v3_260525/knoch_2024_cc/` contains
`knoch-2024_ner_text.txt` (2,402,208 B) and no `ner_entities.json` / `ner_phrases.json` /
`ner_vectors.json`; `_pipeline_status.log` shows `[stage:ner_first] FAIL rc=1` and
`[stage:ner_depparse] FAIL rc=1` in **both** the `_cc` and `_codex` runs — and the pipeline continued to
skeleton anyway with no NER inputs.

Mechanism (measured, and it is **term count**, not input size): `load_file_enrichment_terms`
(`ner.py:1202-1204`) harvests `variableName` + `statisticName` from *every* `analytical_summaries` row with
no cap. knoch = **51,272** unique terms (51,260 TRAIT); le_floch = 10,221 (10,010 GEO); a normal study
(mckown-2013) = **368**. `run_vector_similarity` is O(sentences × candidate_spans × terms) with no result
cap, **and it rebuilds every term vector on every chunk** (`ner.py:1590-1610` called per-chunk from
`:1846`) — for knoch that is ~13 chunks × 51,272 terms ≈ 666k redundant `nlp()` calls before any
`similarity()` work.

Regression proof on the newest run: guerra-2019 went **376 → 117,090** candidates (`ner_vectors.json`
151,369 B → 46,409,436 B) between FINAL and 260603. The text grew only 1.28× (99,927 → 127,802 B); the
**term set grew 6.4×** (70 → 447 total; TRAIT 57 → 427) while `analytical_summaries` barely moved
(324 → 341 rows). So the driver is `variableName` **diversity**, and 1.28 × 6.4 ≈ 8× does not explain
311× — `run_vector_similarity` is superlinear.

**Unblock:** (a) cap/sample the terms in `load_file_enrichment_terms`; (b) hoist `term_docs` construction
out of the per-chunk call; (c) add a length guard on `results` in `run_vector_similarity`
(`ner.py:1620-1655`). All local, no LLM spend.

---

## 5. Open items ledger

Severity: **B**=blocker, **H**=high, **M**=medium, **L**=low.

| # | Item | Sev | Where | Workstream |
|---|---|---|---|---|
| 1 | Skeleton-hardening fix only in `stash@{0}`; `main` crashes on narrative-fallback BMs (2/7 studies) | B | `stash@{0}` → `skeleton.py:469,1941,1964` + `tests/test_skeleton_hardening.py` | post-processing |
| 2 | `load_stage2` double-write creates the wrapped `{"value":…}` form (root cause the stash does not fix) | H | `skeleton.py:321-327` vs `:344-364` (field at `:323` and `:358`) | post-processing |
| 3 | `build_observation_units` reads 5 snake_case keys the `extra="forbid"` model never emits → 5 fields silently null on every obsunit-derived OU | H | `skeleton.py:1156-1163` vs `llm.py:938-951` (fix in stash) | post-processing |
| 4 | No `--until` flag; non-TTY callers must use `--yolo`, bypassing both checkpoints | B | `cli.py:59,65-66,72-74`; `runner.py:9-18,52-79` | orchestration |
| 5 | NER term explosion (knoch 51,272 terms; NER never completed) — uncapped harvest from `analytical_summaries` | H | `ner.py:1202-1204` | NER |
| 6 | `run_vector_similarity` rebuilds all term vectors per chunk (~666k redundant `nlp()` calls for knoch) | H | `ner.py:1590-1610` called from `:1846` | NER |
| 7 | No cap on `run_vector_similarity` results; capped input still yields 40 MB entities / 37.7 MB phrases (le_floch) | M | `ner.py:1620-1655` | NER |
| 8 | knoch NER fails rc=1 yet the pipeline proceeds to skeleton with missing NER inputs | H | `outputs/harness_test_v3_260525/knoch_2024_*/_pipeline_status.log` | NER / orchestration |
| 9 | `CombinedStudyLLMOutput` has no `environment` field + `extra="ignore"` → the "authoritative" top-level `environment` array is dropped before write; `build_environment` Path-1 unreachable | H | `llm.py:1060-1082`; `skeleton.py:562-565`; `llm_api_prompt.md:9-10` | LLM |
| 10 | `cli.py --force` / `--only obsunits` silently no-op — `llm.py` skips independently if the output exists (same for file-evidence) | H | `cli.py:133-135` + `llm.py:1434-1437`, `:1474-1476` | LLM / orchestration |
| 11 | Data-Availability section detected in only 2/18 papers (9/18 yield zero sections) → generic data-DOI catch-all + DataCite + ORNL chain is dead code | H | `ingest.py:982-984`; `ingest.py:862-917`; `artifact.py:2047` | acquisition |
| 12 | Wiley doubly blocked: no token, and `is_wiley_tdm_url` only matches `api.wiley.com/*/tdm` — supplements live on `onlinelibrary.wiley.com`. No JATS `<supplementary-material>` parser exists. 9 manual-pull stubs in the 18-paper set | H | `artifact.py:1836-1846,2641-2644`; `WILEY_UNLOCK_HANDOFF.md` | acquisition |
| 13 | `resolve_publisher_tdm()` is a guaranteed no-op (both branches gated on unset `SPRINGER_OA_KEY`/`ELSEVIER_API_KEY`; no Wiley branch) | M | `artifact.py:1903-1921`, called `ingest.py:998` | acquisition |
| 14 | `strip_reference_span()` is a no-op on `clean_text`-flattened FullText (5/18 runs) → reference-list DOIs still mined as deposits | M | `artifact.py:2024-2044` vs `helpers.py:43-46` | acquisition |
| 15 | Discovery pulls the same supplement archive twice and extracts both → members triplicated (guerra: md5 `1933bb2d…` in 3 locations). Needs content-hash dedupe before `extract_archive` | H | `artifact.py` `expand_archive_members` / `build_file_evidence` | acquisition |
| 16 | 65 Dryad `/downloads/file_stream/` 403s per 18-paper batch, ~half duplicating v2-API successes; miss the token-specific manual-pull reason (branch keys on 401 only) | M | `artifact.py:2645`, `:2230`, `:1287-1321` | acquisition |
| 17 | Flat staged loader hard-codes `artifact_type="supplemental_file"` → article PDFs summarized as supplements, landing/repo/article counters read 0. 8 existing runs affected | M | `ingest.py:250-254` (should call `artifact.infer_artifact_type_from_category`) | acquisition |
| 18 | `merge_run_files` derives category from `src.parent.name` → `<archive>_extracted` pseudo-categories the staged loaders never read. **LATENT** (`ls -d input_pdfs/files/*_extracted` → no matches) but will fire on the next discovery-mode merge | H | `file_merge.py:40`; `ingest.py:229-240`; `artifact.py:2529` | orchestration |
| 19 | `--only`/`--from` stem = `run_dir.name.replace("_cc","")…` — no slugify, no date-strip. `099fd7d` fixed only the fresh-run branch (`cli.py:164`); the resume branch at `cli.py:158` is still wrong | H | `cli.py:158` | orchestration |
| 20 | `--only harness` with no backend silently defaults to paid `claude -p`, and `--only` forces `checkpoint_before=None` so C2 never fires | H | `cli.py:94-96`; `runner.py:53-57` | orchestration |
| 21 | `--from ingest --force` re-ingests the run's own `*_ner_text.txt` as the paper | H | `cli.py:154-158` + `cli.py:80-87` | orchestration |
| 22 | Resume hazard: `skeleton` is glob-gated on `*_skeleton.json`, so `--from ner` silently skips the first skeleton pass and feeds a stale skeleton to `ner-dep`; `ner-dep`/`skeleton2` have no glob and always re-run | M | `runner.py:37-40,161-164`; `cli.py:133-135` | orchestration |
| 23 | `_pipeline_status.log` omits skipped stages, has no timestamps, is append-only across resumes (guerra log shows 3 of 9 stages) | M | `cli.py:133-138`; `runner.py:155-158` | orchestration |
| 24 | gold_standard-layout asymmetry: merge hardcodes `input_pdfs/files`, ingest reads `<pdf>.parent/files`. Reachable via `run_batch.sh:21` | M | `cli.py:43,128` vs `ingest.py:1011` | orchestration |
| 25 | C1 manifest is empty for flat-staged runs ("no files/ directory") because `_load_staged_files_flat` never populates `<run_dir>/files` | M | `runner.py:167-177` + `ingest.py:218-266` | orchestration |
| 26 | `merge` pseudo-stage always logs `rc=0 / 0.0s`, ignores `--force`, lets exceptions escape uncaught | L | `cli.py:127-131` | orchestration |
| 27 | CLAUDE.md:75's "compact companion stays under 256 KB" is **false** — le_floch's is 644,110 B (2.5×). The loop trims preview-row density only, no lever on table/sheet cardinality | H | `artifact.py:1026-1067`; `outputs/FINAL/le_floch_2026_cc/*_file_evidence_compact.json` | LLM / artifact |
| 28 | File-enrichment emits round-number caps (le_floch 9999 BM/OU/samples; mckown-2013 10000 observations) that skeleton passes through 1:1 — truncated data presented as complete. No `9999` constant exists in `harness/` | M | `skeleton.py:3190-3238`; `*_llm_file_enrichment.json` | LLM / post-processing |
| 29 | No prompt-token budget on the study task; `MAX_LLM_PROMPT_TOKENS=25000` is dead config, `format_sections_for_prompt` hardcodes 60000. Real prompts 24k–43k tokens (mckown-2013 = 42,770) | M | `config.py:29`; `llm.py:338-346,558-568` | LLM |
| 30 | `enrich_file_evidence` has no repair call and no fallback parsing — one malformed response aborts the stage | M | `llm.py:1383-1400` | LLM |
| 31 | `file_context.py` still stubs `.xls` while `artifact.py` parses it with xlrd → subagent sees zero rows for legacy `.xls` supplements | M | `file_context.py:213-215` vs `artifact.py:453-456` | LLM |
| 32 | `file_enrichment_output_schema.json` omits `observed_variables.narrative_anchor_chain` (M17) and `unresolved_questions.{deposit_id,deposit_type,deposit_url,resolved}` (P2 #7) → those model fields stay unpopulated | M | `harness/resources/schemas/file_enrichment_output_schema.json` vs `file_enrichment_models.py:235-263,385-398` | LLM |
| 33 | `llm_api_prompt.md`'s closing STRICT JSON block omits `environment` + the 3 expected-count fields the intro declares as outputs 7-8 | M | `harness/resources/prompts/llm_api_prompt.md` | LLM |
| 34 | `study_binomial`/`extract_primary_binomial` accepts non-binomials ("Triticum species") and short-circuits the genus+species fallback → null taxonomyId (le-floch-2026) | L | `llm.py:160-203` | LLM |
| 35 | Deterministic taxonomyId injection writes non-schema `source_section` + lowercase confidence into persisted `study_metadata` | L | `llm.py:587-600` | LLM |
| 36 | Stale model defaults: `DEFAULT_STUDY_MODEL` unused (`cli.py:78` hardcodes `"gpt-5-mini"`); `DEFAULT_OBSUNIT_MODEL`/`DEFAULT_FILE_EVIDENCE_MODEL` still `gpt-4.1`; harness defaults `claude-sonnet-4-6`/`gpt-5.4` unconfirmed against current availability | L | `config.py:25-27,40-69`; `cli.py:78` | LLM |
| 37 | `-m/--model` not forwarded to the harness stage; `opts.no_geocode` computed but never read | L | `cli.py:74,94-96,102-106` | orchestration |
| 38 | Gold corpus has **zero curator sign-off** — all 7 gold JSONs are `annotator='isa_tab_derived'` | H | `input_pdfs/gold_standard/*/*_gold.json` | evaluation |
| 39 | Gold corpus + `evaluation/` are gitignored → the only quality metric is unversioned local data, not CI-able | H | `.gitignore:22,43` | evaluation |
| 40 | `observation_units` can **never** score: `CONTENT_KEYS=('observationUnitName','observationUnitType')` exist in neither gold rows (`['observationUnitId']`, or `['factorValues','observationUnitId']`) nor the skeleton output; `ROW_ALIGN_THRESHOLD=0.5` | H | `harness/analysis/evaluate.py:43-53` | evaluation |
| 41 | Gold `observed_variables` are ISA-Tab protocol parameters, **identical across 4 unrelated studies** (heuermann/knoch/hobby/shi all = `['Imaging time','Camera configuration','Camera sensor','Camera view']`) → 0.000 by construction | H | `build_gold_from_isatab.py` + `isatab_variants.py` | evaluation |
| 42 | `experimental_design` under-credited: `'>'`-delimited hierarchy is one token to `token_set_ratio` (64.4 vs threshold 80) | M | `evaluate.py:115-116` | evaluation |
| 43 | Precision structurally capped: scoring counts the union of fields per aligned row; skeleton rows carry 17-23 fields vs gold's 2-6 | M | `evaluate.py:206-216` | evaluation |
| 44 | Stale test carried as "known-unrelated" across every handoff; also masks new failures in the same file. A sibling test (`:66-75`) passes **vacuously** with the same broken mock | M | `tests/test_build_gold_from_isatab.py:66-88` vs `isatab_gold_review.py:116-117` | tests |
| 45 | `ner.py` 14% covered — `run_vector_similarity`, `process_document_depparse` (a mandatory chain stage) and `process_directory` all 0% | H | `ner.py:721-826,1555-1664,1766+` | tests |
| 46 | `ingest.py` 18% covered — `parse_document` (850-1119) is a 270-line 0%-covered function containing the layout-vs-plaintext fork every downstream stage depends on | H | `ingest.py:407-473,636-685,850-1119` | tests |
| 47 | `llm_harness.py` 26% covered — subprocess orchestration/timeouts/`archive_subagent_scratch_files` unexercised; failures surface as short JSONL, not exceptions | M | `llm_harness.py:131-243,271-405` | tests |
| 48 | `skeleton.py` geocode helpers (2691-2786) and `process_directory` (3246-3319) 0% covered — untested network call in final assembly | M | `skeleton.py:2691-2786,3246-3319` | tests |
| 49 | No `conftest.py` / `[tool.pytest]` anywhere — the "no network in tests" invariant holds by author discipline alone | L | `tests/` | tests |
| 50 | `tests/test_ingest_plan_files.py:44` invokes a **relative** path → fails under any cwd but repo root | L | `tests/test_ingest_plan_files.py:44-51` | tests |
| 51 | Network resolvers (`fetch_ornl_files`, `fetch_sra_runinfo`, `fetch_github_files`, `fetch_dryad_v2_files`) have no direct tests — only their pure helpers | M | `tests/test_acquisition_resolvers.py`; `artifact.py:1343,1511,1543,1591` | tests |
| 52 | `scripts/pipeline_smoke.py` (tracked + documented in CLAUDE.md) imports the **gitignored** `scripts/refactor_smoke.py` → broken on a fresh clone; its `--baseline` targets the retired `code/archive/260426` | M | `scripts/pipeline_smoke.py`; `.gitignore:49-52` | scripts |
| 53 | 16 of 19 `scripts/` files are untracked and pre-date the runner rebuild; all but `run_batch.sh` drive stage scripts directly and encode the OLD chain | L | `scripts/` (`run_phase3.sh`, `run_assessment_260601.sh`, `test_pipeline_changes.sh`, …) | scripts |
| 54 | `scripts/test_pipeline_changes.sh:72-73`'s `grep -Ei "repair\|First-pass\|…" \|\| true` swallows stage output — this is what produced the bogus "obsunits silently fails" diagnosis | L | `scripts/test_pipeline_changes.sh:71-74` | scripts |
| 55 | `python-pptx` not a declared dependency (P2 #11 `.pptx` parser can never fire); `xlrd` is dev-group-only, so a non-dev sync loses `.xls` parsing | L | `pyproject.toml`; `artifact.py:453-491` | deps |
| 56 | CLAUDE.md:83 claims both Zenodo **and** Figshare record rejections in `_NON_DATA_REPO_RECORDS`; only Zenodo does, and `record_signature_from_url` matches zenodo.org only | L | `artifact.py:1377-1386,1454,1494-1497` | docs |
| 57 | 3 of 6 `harness/skills/*.md` have no caller (`study_extraction.md`, `miappe_output_review.md`, `file_evidence.md`); CLAUDE.md lists 2 of them as active | L | CLAUDE.md Active Code Paths | docs |
| 58 | `REPOSITORY_HOST_HINTS` imported into `artifact.py` but never used | L | `config.py:291`; `artifact.py:64,121` | cleanup |
| 59 | SPEC M6's final deliverable (a "fixes verified" before/after section in `pipeline_quality_audit_260531.md`) was silently dropped — the audit still reads as if none of the 18 fixes happened | M | `harness/analysis/pipeline_quality_audit_260531.md` | docs |
| 60 | The 4 most-current handoff docs are **untracked** — a fresh clone gets the 2026-05-31 picture and none of the June state, including the active blocker | H | `harness/analysis/*HANDOFF*.md` (`git status ??`) | docs |
| 61 | F-ing (ingest section segmentation) still DEFERRED and unstarted: disjoint `section_text_plain` vs `section_text_markdown`, References-to-EOF absorption, "Funding"→"Findings" fuzzy misclassification at threshold 80. Deferred for collision risk with a workstream that has since concluded | M | `ingest.py`, `config.py`; SPEC DEFERRED section | ingest |
| 62 | `staged_vs_pulled_compare.py` measures against a denominator the pipeline itself feeds → drifts upward (prints 74% vs the held-out 71%). Needs a frozen ground-truth manifest | M | `harness/analysis/acquisition_scripts/staged_vs_pulled_compare.py:55-56` | acquisition |
| 63 | Repo hygiene: 6 stale local branches with gone remotes (`m3-paid-rounds`, `pipeline-fixes`, `gold_standard`, `ingest-acquisition-p2`, `phase-2.5c`, `switch`) + an abandoned worktree `.claude/worktrees/agent-a58836ef` (160 behind) | L | `git branch -v`; `git worktree list` | cleanup |
| 64 | `outputs/` is 24 GB, mostly disposable: 399 ingest-only run dirs, an 11 GB `harness_test_v3_260525`, a 1.41 GB `geraldes-2013_codex` skeleton, one 1.65 GB suarez zip stored in 4 run dirs (~6.6 GB) | L | `outputs/` | cleanup |
| 65 | `llm.py:1443` prints `exp_design.get('design_type')` → always `'N/A'` (schema emits `expeDesignType`) | L | `llm.py:1443` | LLM |
| 66 | `cli.py` has no stdout line-buffering → banners interleave out of order when piped | L | `cli.py:111,129,134,140,145,149` | orchestration |
| 67 | REVIEW block prints from any pre-existing `*_skeleton.json`, so a single-stage run can report stale numbers as fresh | L | `cli.py:143-145` | orchestration |
| 68 | F5-counts guard never reconfirmed firing in-pipeline (M6 saw gpt-5-mini emit `None`, so nothing to null). Wired + unit-tested, no live proof | L | `llm.py:1233`; `skeleton.py:1572` | LLM |
| 69 | F12a environment object-form still not emitted; works only because `build_environment` Path-2 derives pairs from `experimental_factors` (see also #9) | L | `llm_api_prompt.md`; `skeleton.py` `build_environment` | LLM |

---

## 6. Corpus & data state

**Inputs — 5.3 GB total.**
- `input_pdfs/*.pdf` = **35 PDFs**, but only **32 unique papers**. Three duplicate pairs share an
  identical DOI *and* CrossRef title: `gonzalez-2016` ≡ `suarez-gonzalez-2016` (10.1111/mec.13539),
  `soolan-2009` ≡ `soolan-2017` (10.1111/j.1365-3040.2009.02042.x), `mckown-2014-gwas` ≡
  `mckown-2014-stromata` (10.1111/mec.12969). (`xie-2009`/`xie-2012` ARE distinct.)
  The handoff's "34 input PDFs" is wrong.
- `input_pdfs/gold_standard/` = **7 studies** with ISA-Tab ground truth + `<slug>_gold.json`:
  heuermann_2024, hobby_2025, knoch_2024, le_floch_2026, papoutsoglou_2020, schulthess_2022, shi_2025.
- `input_pdfs/files/<slug>/`: **24 of 35** slugs have staged files; **11 are empty** — chhatre-2018,
  dillon-2015, jill-2010, keller-2010, mckown-2014-gwas, mckown-2014-stromata, merimans-2017,
  soolan-2009, soolan-2017, xie-2009, xie-2012. Nine are Wiley (10.1111); xie-* are NRC Press (10.1139).
  **These 11 also pull zero files in discovery — this is the real scope of the Wiley workstream.**
- Volume is skewed: suarez-gonzalez-2016 2.8 GB / 27 files, geraldes-2015 251 MB / 21,
  mostert-o-neill-2020 142 MB / 2, geraldes-2014 138 MB / 3, geraldes-2011 91 MB / 3.

**Outputs — 24 GB, 565 run dirs with an ingest JSON, only 166 with a skeleton.**
Entire batches are ingest-only dead weight: `acquisition_batch_260531` 42/42 no skeleton,
`260423/task02_old` 35/35, `working-v1` 35/0, `ingest_manifests_260525` 11/0, `p2_compare` 18/0,
`p2_spot`+`p2_verify`+`p2_verify2` 11/0.

**`outputs/FINAL/` — the only current-pipeline skeletons (7 studies, 3.4 GB):**

| Study | BM | OU | samples | OVs | study_metadata filled | Notes |
|---|---|---|---|---|---|---|
| evans-2014_cc | 543 | 1047 | 1047 | 10 | 26–31/51 | file-enrichment BMs |
| geraldes-2013_cc | 72 | 72 | 72 | 1 | " | msid = None (cannot crash) |
| guerra-2019_cc | 1 | 2 | 1 | 20 | " | **honest-zero → crashes on rebuild** |
| le_floch_2026_cc | 9999 | 9999 | 9999 | 82 | " | 9999 = a truncation cap, not real |
| mckown-2013_cc | 461 | 461 | 461 | 60 | 29/51 | **best-quality skeleton** |
| nagle-2023-regeneration_cc | 1 | 2 | 2 | 13 | " | **honest-zero → crashes on rebuild** |
| suarez-gonzalez-2016_cc | 118 | 118 | 118 | 10 | " | 2.9 GB of copied staged zips |

Consistently null across all FINAL skeletons: BM latitude/longitude/altitude,
OV `traitCharacteristicAccessionNumber`, sample `sampleType`/`collectionMethod`/`storageMethod`.

**Extraction coverage by slug:** 7 studies have a FINAL skeleton; 9 more have May-26 `harness_test_v3`
skeletons (geraldes-2014, geraldes-2015, mckown-2017, mckown-2018, nagle-2023-rooting, zhang-2018,
heuermann_2024, hobby_2025, knoch_2024); the remaining **26 have only April-era `260426`/`260427-gold`
skeletons** (typically 0.0–0.2 MB) — effectively not extracted with the current pipeline.

**Pathological studies — exclude or fix before batching:**

| Study | Pathology | Evidence |
|---|---|---|
| knoch-2024 | NER never completes (rc=1 in both cc and codex); 51,272 harvested terms; 107.8 MB file_enrichment | `_pipeline_status.log` `[stage:ner_first] FAIL rc=1`; no `ner_*.json` |
| heuermann_2024_codex | 1,049,068 vector candidates / 458 MB `ner_vectors.json` | `find outputs -name '*_ner_vectors.json' -size +50M` |
| mckown-2018_codex | 313 MB vectors | " |
| evans-2014_codex | 145 MB vectors | " |
| mckown-2017_cc | 101 MB vectors | " |
| geraldes-2014_cc | 71 MB vectors | " |
| le_floch_2026 | **UNKNOWN, not clean.** The 211,870 B `ner_vectors.json` in FINAL is timestamped 2026-06-01 10:05, *hours before* its own inputs (entities 12:58, `ner_text.txt` 15:20) — a stale artifact. Its summary says 522 candidates; the "330" figure circulating belongs to a different batch. Also 40 MB entities / 37.7 MB phrases / 33 MB skeleton | `ls -la --time-style=long-iso outputs/FINAL/le_floch_2026_cc/` |
| guerra-2019 (260603) | 376 → 117,090 candidates regression; duplicate-archive member triplication | §4.3 |

**Best next-run candidates** (no modern skeleton, OA, clean discovery pull, no known NER pathology, small
staged footprint) — **inferred**, no run executed to confirm: `tuskan-2018` (PLOS ONE
10.1371/journal.pone.0202519; 7 pulled / 0 blocked / 0 manual; 7 staged, 9.8 MB), `wieghill-2018`
(Frontiers; 4/0/0; 1.6 MB), `piot-2020` (Frontiers; 6 pulled / 1 blocked; 3.5 MB), `zhang-2019` (GBE;
4 pulled; 3.6 MB), then `bezemer-2016` and `resende-2017` (Heredity, OA).

**Best gold-standard candidates for a scored run** (**inferred**): `schulthess_2022` (Sci Data, OA, 6
pulled, 15 staged / 34 MB) and `shi_2025` (Data in Brief, OA, 5 pulled, 8 staged / 109 MB) — both have
ISA-Tab ground truth and only April-era skeletons. Note the gold OV/OU scoring defects (#40, #41) cap
what a score can tell you.

**Do NOT use `jordan-2017` as the discovery e2e.** `CLI_RUNNER_STUDIES_HANDOFF_260603.md:127` picks it on
the stated grounds that it is "non-Wiley", but it is Molecular Ecology 10.1111/mec.14341 and
`unpaywall.is_oa=False` — discovery pulled 3 files with 3 manual-pull candidates and 6 blocked. It is
still fine as a `--use-staged-files` run (11 staged files).

---

## 7. Recommended next actions

Cost tags: **[local]** = no network, no spend. **[net]** = HTTP only. **[$]** = LLM/API spend.

1. **[local] Land the stash.** Highest value, ~30 min, and it is the only copy of the work.
   ```bash
   git stash branch skeleton-hardening stash@{0}
   # add the load_stage2 double-write fix (skeleton.py:321-327 vs :344-364) on top
   uv run pytest tests/ -q     # expect 482 passed / 1 known failure
   ```
   Then merge to `main`. Do not `git stash pop` — keep the entry until the commit is verified.

2. **[local] Recover the wasted guerra run.** All upstream stages are complete; this re-runs only the
   deterministic tail.
   ```bash
   uv run python harness/pipeline/cli.py -i outputs/guerra-2019_260603 --from skeleton --yolo
   ```
   Expect the 117,090-candidate NER vectors to already be on disk (NER succeeded), so this is pure CPU.

3. **[local] Add `--until`** per §4.2 (4 edits + 4 tests). This is the prerequisite for any scripted or
   background corpus run, and it is what the "light shell runner" ask actually needs.

4. **[local] Cap the NER term harvest** (`ner.py:1202-1204`) and hoist `term_docs` out of the per-chunk
   call (`ner.py:1590-1610`). Verify against knoch without re-running the pipeline:
   ```bash
   uv run python -c "
   from harness.pipeline import ner; from pathlib import Path
   d=Path('outputs/harness_test_v3_260525/knoch_2024_cc')
   # load_stage2_terms + load_file_enrichment_terms + merge_terms_by_label; assert the cap holds
   "
   ```
   Baseline to beat: knoch 51,272 terms, guerra-260603 447, mckown-2013 368.

5. **[local] Fix the resume-path bugs** in one pass: `cli.py:158` stem slugify/date-strip (#19),
   `--only harness` backend default (#20), reject `ingest` under `--only`/`--from` (#21),
   `file_merge.py:40` category derivation (#18). All four are in the same file pair and all four will bite
   the first real batch run.

6. **[local] Fix the stale test** (`tests/test_build_gold_from_isatab.py:66-88`) using the result-file
   mock pattern already correct in `tests/test_isatab_gold_review.py:28-38`, and strengthen the vacuous
   sibling assertion at `:75`. Stop carrying a permanent red.

7. **[local] Add the `environment` field** to `CombinedStudyLLMOutput` (`llm.py:1060-1082`) or stop
   advertising it as authoritative in the prompt, and align the closing STRICT JSON block (#9, #33).

8. **[$] First post-fix e2e**, once 1–5 land. Cheapest meaningful test is a staged run (no acquisition,
   no discovery risk):
   ```bash
   uv run python harness/pipeline/cli.py -i input_pdfs/jordan-2017.pdf --use-staged-files --claude-code --yolo
   ```
   Then a true discovery e2e on a genuinely-OA paper:
   ```bash
   uv run python harness/pipeline/cli.py -i input_pdfs/tuskan-2018.pdf --claude-code
   ```
   (interactive, so both checkpoints fire — inspect the C1 file manifest for duplicate archives before
   approving, per #15.)

9. **[local, then $] Gold/evaluation repair** (#38–#43). Fix `evaluate.py`'s `CONTENT_KEYS` for
   observation_units and the `'>'`-delimiter normalization first (local), then re-derive the gold
   `observed_variables` from the right ISA-Tab column family — the current ones are identical across four
   unrelated studies and score 0 by construction. Only after that is a scored run worth paying for.

10. **[local] Track the handoff docs and this file** (`git add harness/analysis/*.md`) so the repo's
    committed history reflects reality (#60), and append the SPEC M6 "fixes verified" section to
    `pipeline_quality_audit_260531.md` (#59).

11. **[local, low priority] Hygiene:** prune the 6 stale branches + abandoned worktree (#63), prune
    `outputs/` (#64 — 24 GB, ~399 disposable dirs), decide on `scripts/` (#52, #53).

Deferred and explicitly **not** recommended now: the Wiley TDM unlock (#12) — it is 0% implemented, gated
on an institutional credential the project may not have, and even with a token `is_wiley_tdm_url` would
not attach it to the `onlinelibrary.wiley.com` URLs where the supplements live. It is the largest
remaining acquisition gap (11 zero-file studies) but it is not on the critical path to a working corpus run.

---

## 8. Stale-doc warnings

| Doc | What is wrong | Correct picture |
|---|---|---|
| `harness/analysis/CLI_RUNNER_STUDIES_HANDOFF_260603.md:15` | Claims the skeleton blocker hits **6 of 7** studies (naming guerra, nagle, suarez, le_floch, geraldes, mckown) and that no corpus run can pass skeleton | **2 of 7** — guerra-2019 and nagle-2023-regeneration only. `geraldes-2013`, explicitly named, resolves `materialSourceId` to `NoneType` and provably cannot crash. The gate is that file-enrichment BMs run first. The stash's own test docstring repeats the wrong figure |
| `…CLI_RUNNER_STUDIES_HANDOFF_260603.md:127` | Picks `jordan-2017` as the discovery e2e "because non-Wiley" | It **is** Wiley (Mol Ecol 10.1111/mec.14341), `is_oa=False`, 3 pulled / 3 manual / 6 blocked. Use `tuskan-2018` or `wieghill-2018` |
| `…CLI_RUNNER_STUDIES_HANDOFF_260603.md:132` | Names only knoch-2024 and le_floch_2026 as NER-pathological | Wrong in both directions: 5 more runs exceed 50 MB vector files (heuermann_2024_codex 458 MB, mckown-2018_codex 313 MB, evans-2014_codex 145 MB, mckown-2017_cc 101 MB, geraldes-2014_cc 71 MB); le_floch's FINAL vectors artifact is **stale** (timestamped before its own inputs), so its status is unknown, not clean |
| `…CLI_RUNNER_STUDIES_HANDOFF_260603.md:135` and §2 | "34 input PDFs"; "29 runner tests (17 in test_runner.py)" | 35 PDFs / 32 unique papers; **27** runner tests (15 + 9 + 3) |
| `harness/analysis/SESSION_HANDOFF_260601.md` §0/§3/§4 | "THE ONE OPEN PROBLEM: `--task obsunits` silently fails at runtime" | **Never a bug.** It is `llm.py:1434-1437`'s deliberate skip-if-output-exists, hidden by `scripts/test_pipeline_changes.sh:72-73`'s grep filter. `git log -3 -- harness/pipeline/llm.py` shows the newest llm.py commit is `09ac989` (2026-06-01) — no fix was ever applied and none was needed. The **live** consequence the doc misses: `cli.py --force` and `--only obsunits` silently no-op |
| `harness/analysis/ingest_acquisition_HANDOFF.md` | "~120 acquisition tests"; cites `outputs/acquisition_batch_260531` alongside `p2_compare` as current evidence | 174 acquisition tests. `acquisition_batch_260531` **predates** the Dryad v2/OAuth + resolver merge (no `dryad_api_v2`/`sra_eutils`/`github_api` entries; 15 of 42 runs fetched zero files) — do not read it as current state. The 71% figure itself is correct against the frozen 90-file denominator; the shipped compare script now prints an inflated 74% |
| `harness/analysis/WILEY_UNLOCK_HANDOFF.md` | Frames the fix as "set the token" | Incomplete. `is_wiley_tdm_url` (`artifact.py:1836-1838`) only matches `api.wiley.com` + `/tdm`; the supplements live on `onlinelibrary.wiley.com` and would not receive the header. No JATS `<supplementary-material>` parser exists. 0% implemented — no `resolve_wiley_tdm`, no `is_wiley_supplement_url`, no `tests/test_wiley_tdm.py` |
| `harness/analysis/pipeline_quality_audit_260531.md` | Reads as if none of the 18 fixes happened | All 18 shipped (§3). SPEC M6's required "fixes verified" before/after section was never appended |
| `CLAUDE.md:75` | "the compact companion **stays under** 256 KB" | False. `outputs/FINAL/le_floch_2026_cc/le-floch-2026_file_evidence_compact.json` = 644,110 B (2.5×). The loop trims preview-row density only; no lever on table/sheet cardinality. Reword to "targets" |
| `CLAUDE.md:83` | Both Zenodo and Figshare record rejections in `_NON_DATA_REPO_RECORDS` | Only Zenodo (`artifact.py:1454`); the Figshare skip path returns `[]` without recording, and `record_signature_from_url` regexes zenodo.org only |
| `CLAUDE.md` Active Code Paths | Lists `harness/skills/study_extraction.md` and `miappe_output_review.md` as active | No code loads them (nor `file_evidence.md`). Only `obsunit_extraction.md`, `file_enrichment.md`, `isa_tab_gold_review.md` have callers |
| `CLAUDE.md` "Manual current flow" | `skeleton.py --input … --no-log` | Omits `--no-geocode`, and `build_miappe_skeleton`/`process_directory` both default `geocode_enabled=True` → following the docs makes **live Nominatim calls**. Only the `cli.py` path is network-safe by default |
| `CLAUDE.md` Commands / `scripts/pipeline_smoke.py` | Documented as the smoke-test entry point | It is a 6-line shim importing the **gitignored, untracked** `scripts/refactor_smoke.py`. Broken on a fresh clone |
| Memory `pipeline-audit-260531-verdicts` | "evaluate.py is structurally BROKEN → uniform 0.00; don't read as quality" | Stale — F11 fixed the global breakage; persons f1=0.516, investigation f1=0.250, study_metadata f1=0.186 reproduce today. But do not over-correct: `observation_units` still can never score (#40) and the gold `observed_variables` are template artifacts identical across 4 studies (#41). Rewrite the note, don't delete it |
| `docs/superpowers/{specs,plans}/*` | 0 of 92 / 0 of 80 / 0 of 103 / 0 of 38 checkboxes checked | **Checkbox state is unmaintained.** All four of those workstreams verifiably shipped. Never read these as an open-work signal |
| `docs/PLANS/{MASTER,ACTIONITEMS,plan}.md` | Describe the retired `code/` tree and pre-harness architecture | Superseded 2026-05-25 |
| Commit `099fd7d` "fix(cli): slugify merge stem" | Implies the stem bug is fixed | Fixed **half**: `git show 099fd7d -- harness/pipeline/cli.py` changed exactly one line, in the fresh-run branch (`cli.py:164`). The `--only`/`--from` branch at `cli.py:158` still reads `run_dir.name.replace("_cc","")…` |
| Any doc citing "508 passing tests" | Comes from bare `uv run pytest -q`, which collects `harness/archive/old/test_trait_patterns.py` (26 archived tests) | Project baseline is `uv run pytest tests/ -q` → **483 collected, 482 passed, 1 failed** |

---

*Generated 2026-08-06. `main` = `6f47d4f`. Test baseline `uv run pytest tests/ -q` = 1 failed / 482 passed
in 7.68s. `git stash list` = 1 entry (`stash@{0}`, the blocker fix — do not drop).*
