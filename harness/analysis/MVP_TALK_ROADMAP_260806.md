# MVP + Talk Roadmap — 2026-08-06

**Goal:** get the pipeline to a presentable MVP — "here is what we can automatically extract, here
are the errors we hit" — and produce the artifacts a 20-slide talk/paper needs.

This document maps the planned deck slide-by-slide to what exists, what is missing, and what cannot
currently be claimed honestly. Companion docs: `REPO_STATUS_260806.md` (verified current state of the
codebase), `ASSESSMENT_RESULTS_260601.md` (the 7-study quality evidence).

---

## 1. TL;DR

- **Slides 1–16 are writing, not engineering.** The pipeline already does what the architecture
  slides describe. Two factual corrections needed (§4).
- **Four slides are gated on work that does not exist:** 17 (Outputs), 18 (Gold Standard Eval),
  19 (Curation handoff), 20 (Meta-analysis demo).
- **Slide 17 is unlocked by one thing: running the corpus.** 24 studies are staged and runnable
  today; only 7 have a current-pipeline skeleton.
- **Slide 18 cannot be made honestly right now** and is the main reputational risk in the deck. See §5.
- **Slide 20 is the strongest slide and has 0% of its code written.** No export of any kind exists.
- **~1 day of local, zero-cost fixes (Phase 0) stands between here and a working batch run.**
- **The tool has no name.** Slide 11 is literally `{final name of the tool}`. It is on the critical
  path for every diagram and reference in the deck.

---

## 2. Slide → gap matrix

| # | Title | Needs | Status |
|---|---|---|---|
| 1 | Intro | — | Writing |
| 2 | What is CartograPlant | Screenshots of CP | Writing |
| 3 | Why structured curation matters | A real meta-analysis example | Writing (needs a cited example) |
| 4 | Getting data into CartograPlant | Biocuration workflow diagram | Writing |
| 5 | What science are we curating (GxPxE) | Design-type diagram | Writing |
| 6 | Manual curation doesn't scale | Per-paper timing figures | Writing (needs real timing numbers) |
| 7 | When manual curation succeeds (GO/KEGG/AlphaFold) | Timeline diagram | Writing |
| 8 | FAIR data standards | — | Writing |
| 9 | MIAPPE | MIAPPE schema diagram | Writing |
| 10 | Why not just an LLM | A hallucination example | Writing — **use a real one from our runs, not a synthetic one** |
| 11 | *{tool name}* | **A NAME** + architecture map | **Blocked on naming decision** |
| 12 | Phase 1: Ingest | — | Accurate as described |
| 13 | Phase 2: LLM Extract | — | Accurate as described |
| 14 | Protecting from hallucinations | — | Accurate, but see §4b — truncation caps undercut it |
| 15 | Phase 3: NER | Ontology diagram | Accurate; **term count and one ontology name are wrong** (§4a) |
| 16 | Phase 4: Assembly | Field-provenance diagram | Accurate as described |
| 17 | **Outputs** | Summary stats across all processed studies | **GATED — needs the corpus run** |
| 18 | **Gold Standard Evaluation** | Precision/recall vs curated MIAPPE | **GATED — cannot be claimed honestly (§5)** |
| 19 | **Enhancing the curation process** | A curator handoff artifact | **GATED — artifact does not exist** |
| 20 | **Meta-analysis in action** | PDFs → samplesheet → nf-core run | **GATED — 0% built** |

---

## 3. What "no export exists" means

The pipeline terminates at `*_skeleton.json`. Nothing converts that into anything a consumer uses.

- **TPPS spreadsheet export** — specced as `TASK_12`, status `pending`, never built.
- **ISA-Tab / ISA-JSON export** — specced as `TASK_14`, status `pending`, never built.

Both specs live in an abandoned worktree (`.claude/worktrees/agent-a58836ef/PLANS/tasks/`) and
reference the `code/` tree retired 2026-05-25. In the live codebase, "TPPS" appears only as a prompt
label (`llm.py:437,466`) and a comment (`skeleton.py:111`); "ISA-Tab" appears only on the **input**
side, where `build_gold_from_isatab.py` reads ISA-Tab to construct gold standards.

What does exist: `scripts/export_skeleton_summary_xlsx.py` — a **statistics report** (percent of
fields populated), hardcoded to April-era run dirs (`outputs/260426`, `outputs/260427-gold`), so it
reports on a pipeline two generations old. Plus `harness/analysis/visualize.py` (HTML). Neither is a
data export.

**Slide 20 needs a samplesheet exporter. Slide 19 needs a curator handoff artifact. Both are new code.**

---

## 4. Factual corrections needed before presenting

### 4a. Slide 15's ontology numbers

The deck says *"39k ontology terms across ENVO, PATO, PO, CO, UO."* Neither number nor list is right.

What `ner.py` actually loads (`config.py:439-443`):

| Label | File | Terms |
|---|---|---|
| `ENV_TERM` | `envo_expanded.csv` | 13,060 |
| `PLANT_STRUCTURE` | `po_expanded.csv` | 7,028 |
| `CROP_TRAIT` | `crop_traits_simple.csv` | 6,289 |
| `TRAIT_QUALITY` | `pato_expanded.csv` | 2,804 |
| `UNIT` | `uo_expanded.csv` | 1,002 |
| | **Total loaded** | **30,183** |

(The full `ontologies/outputs/` tree holds 57,190 rows across all variants, but the pipeline loads
only the five `*_expanded` / `_simple` files above.)

**"CO" is likely wrong.** The crop-trait source is `ontologies/raw_ontologies/to.obo` — that is the
**Trait Ontology (TO)**, not Crop Ontology (CO). Verify before saying it on stage.

### 4b. Slide 14's hallucination claim holds — CORRECTED 2026-08-06

> **This section previously claimed the round-number caps were "truncated data presented as
> complete" and that they undercut slide 14. That was wrong. Investigated and corrected below.**

le_floch's `9999` biological materials / observation units / samples and mckown-2013's `10000`
observations are the documented **too-large escape clause**
(`harness/skills/file_enrichment.md:330-346`), which caps enumeration at 10,000 rows for one object
family. The clause *requires* the subagent to record the limitation — and it did. le_floch's
`linkage_notes`, preserved into the skeleton, read:

> "too-large escape clause applied: dataset_accessions.csv contains 43,300 biological material rows
> (all *Triticum* accessions in the dataset). 10,000 rows enumerated…"

plus the sampling strategy and a pointer to the `data_files` row holding the full source.

**Slide 14's claim stands, and this is arguably a better example than the ones planned** — it shows
the system declining to silently fabricate the 33,300 rows it could not enumerate, and writing down
exactly what it did instead.

The genuine gap was narrower and is now fixed: a reader of **counts** rather than notes saw `9999`
with no marker. `compute_review` now returns `truncated_sections`, and the REVIEW block marks those
lines `<-- TRUNCATED (capped enumeration, see linkage_notes)`. Detection keys on the linkage_notes,
not on a magic number — the model emits 9999 as readily as 10000, and a study could legitimately
have exactly 10,000 rows. Verified: le_floch flags three sections, mckown-2013 flags `observations`,
guerra-2019 and evans-2014 flag nothing.

**Consequence for slide 17:** any summary-stats table must exclude or asterisk capped sections.
Reporting le_floch as "9999 biological materials" next to mckown's real 461 would be a category
error — and it is the kind of thing this audience will catch.

### 4c. Corpus size

35 PDFs but only **32 unique papers** — three duplicate pairs share an identical DOI *and* CrossRef
title: `gonzalez-2016` ≡ `suarez-gonzalez-2016` (10.1111/mec.13539), `soolan-2009` ≡ `soolan-2017`
(10.1111/j.1365-3040.2009.02042.x), `mckown-2014-gwas` ≡ `mckown-2014-stromata` (10.1111/mec.12969).
(`xie-2009`/`xie-2012` ARE distinct.) Don't cite 35 as the study count.

---

## 5. Slide 18 — the integrity problem

The plan is to present precision/recall against manually curated MIAPPE studies, to an audience that
knows MIAPPE. Three things are true today:

1. **`observation_units` can never score.** `harness/analysis/evaluate.py:43-50` aligns rows on
   `('observationUnitName','observationUnitType')`. Those keys exist in **no gold row** — gold rows
   carry `['observationUnitId']` or `['factorValues','observationUnitId']`. With
   `ROW_ALIGN_THRESHOLD = 0.5` (`evaluate.py:53`) no row can ever align. The 0.000 is an evaluator
   bug, not a performance result.
2. **The gold `observed_variables` are template artifacts.** They are ISA-Tab *protocol parameters*,
   and they are **identical across four unrelated studies** — heuermann_2024, knoch_2024, hobby_2025
   and shi_2025 all yield the same 5 rows: `['Imaging time','Camera configuration','Camera sensor',
   'Camera view']`. 0.000 by construction; a gold-derivation defect, not an extraction defect.
3. **Zero curator sign-off.** All 7 gold files are `annotator: isa_tab_derived` — machine-generated
   from ISA-Tab, never reviewed by a human curator.

Note the stored memory claiming `evaluate.py` scores "uniform 0.00" is **stale** — F11 fixed the
global breakage and non-zero scores reproduce (persons f1=0.516, investigation f1=0.250,
study_metadata f1=0.186). But the three defects above are real and survive that fix.

**Two honest paths:**

- **(A) Fix it.** Correct `CONTENT_KEYS` for observation_units, re-derive gold `observed_variables`
  from the right ISA-Tab column family, and get a curator to sign off on even 2–3 studies. Better
  science, more work.
- **(B) Reframe it.** Present as "agreement analysis against auto-derived reference data" with the
  limitations stated on the slide. Defensible, much cheaper, and honest.

Presenting the raw numbers as "pipeline vs ground truth" without either fix is the kind of claim that
does not survive a sharp question.

---

## 6. The runnable corpus (24 studies)

Studies with staged supplemental files **and** a PDF — runnable today via `--use-staged-files`, no
acquisition risk:

| Study | Files | Size | Study | Files | Size |
|---|---|---|---|---|---|
| suarez-gonzalez-2016 | 27 | 2.8G | flores-renteria-2021 | 4 | 3.3M |
| geraldes-2015 | 21 | 251M | zhang-2018 | 3 | 3.1M |
| guerra-2019 | 17 | 12M | geraldes-2014 | 3 | 138M |
| evans-2014 | 16 | 58M | geraldes-2013 | 3 | 23M |
| mckown-2017 | 11 | 6.8M | geraldes-2011 | 3 | 91M |
| jordan-2017 | 11 | 19M | shu-2024 | 2 | 464K |
| nagle-2023-regeneration | 9 | 11M | mostert-o-neill-2020 | 2 | 142M |
| tuskan-2018 | 7 | 9.8M | mckown-2013 | 2 | 740K |
| resende-2017 | 7 | 39M | gonzalez-2016 | 2 | 68K |
| nagle-2023-rooting | 7 | 6.0M | | | |
| piot-2020 | 6 | 3.5M | | | |
| bezemer-2016 | 6 | 2.9M | | | |
| mckown-2018 | 5 | 2.3M | | | |
| zhang-2019 | 4 | 3.6M | | | |
| wieghill-2018 | 4 | 1.6M | | | |

Plus **7 gold-standard studies** with ISA-Tab ground truth: heuermann_2024, hobby_2025, knoch_2024,
le_floch_2026, papoutsoglou_2020, schulthess_2022, shi_2025.

**11 studies pull zero files** and are out of scope until Wiley TDM is solved (not on the critical
path): chhatre-2018, dillon-2015, jill-2010, keller-2010, mckown-2014-gwas, mckown-2014-stromata,
merimans-2017, soolan-2009, soolan-2017, xie-2009, xie-2012.

**Known-pathological — exclude or fix first:** knoch-2024 (NER has never completed, rc=1 both runs,
51,272 harvested terms), and anything that previously produced >50MB vector files
(heuermann_2024_codex 458MB, mckown-2018_codex 313MB, evans-2014_codex 145MB, mckown-2017_cc 101MB,
geraldes-2014_cc 71MB). le_floch_2026's vector status is **unknown**, not clean — its FINAL
`ner_vectors.json` is timestamped hours *before* its own inputs.

---

## 7. Model choice for the batch

`harness/pipeline/config.py:46` currently defaults the harness to **`claude-sonnet-4-6`** — stale.

| Model | ID | Input / output per MTok | Context |
|---|---|---|---|
| Opus 5 | `claude-opus-5` | $5 / $25 | 1M |
| **Sonnet 5** | `claude-sonnet-5` | **$2 / $10 intro through 2026-08-31**, then $3 / $15 | 1M |
| Haiku 4.5 | `claude-haiku-4-5` | $1 / $5 | 200K |

**Decision: Sonnet 5 for the corpus batch, Opus 5 for a 3-study spot-check.** Sonnet 5 is the direct
successor to what the harness already used and is near-Opus on agentic work; the intro pricing window
closes 2026-08-31. The Opus 5 spot-check doubles as a model-comparison data point for slide 17.

Reference: the guerra-2019 file-enrichment call took **331.3s** (`_pipeline_status.log`) — use that
to size wall-clock expectations for a 24-study batch.

---

## 8. Phased plan

### Phase 0 — unblock (local, zero spend, ~1 day) — ✅ ESSENTIALLY DONE 2026-08-06

Executed on branch `fix/skeleton-hardening` (off `main` @ `6f47d4f`), 7 commits, all TDD'd
red→green. Suite went 482 → **551 passed**, same single pre-existing failure. Items 1–5 below are
done; two additional defects were found during the work and fixed; one perf item was deferred.

| # | Item | Status |
|---|---|---|
| 1 | Stash landed + `load_stage2` root cause | ✅ `6d8e0d2`, `55677b6` |
| 2 | guerra run recovered | ✅ skeleton rc=0, `materialSourceId` is `str`, 0 wrapped-dict leaks |
| 3 | `--until` | ✅ `197a320` — verified a real bounded run appends exactly one stage |
| 4 | NER term harvest | ✅ `c02ed88` — knoch 241,754→2,007; le_floch 112,425→2,201 |
| 5 | Four resume-path bugs | ✅ `39a5bf4` |
| 6 | Truncation caps | ✅ Not a defect — see §4b. REVIEW marker added instead (`fd8c7a0`) |
| + | **`.env` never loaded by `skeleton.py`** | ✅ `764c664` — LLM OV aligner was silently dead on *every* run |
| + | **`str(None)` harvested as the term `"None"`** | ✅ folded into `c02ed88` — le_floch carried 9,999 of them |
| − | Hoist `term_docs` out of the per-chunk call | ⏸ Deferred — pure perf, no longer urgent once capped |

Original plan below, retained for reference.

1. **Land the skeleton-hardening stash.** `git stash branch skeleton-hardening stash@{0}` — branch,
   do **not** pop; it is the only copy (object `880d471`). Without it the batch dies at the skeleton
   stage on honest-zero studies (guerra, nagle confirmed). Also fix the root cause the stash misses:
   the `load_stage2` double-write at `skeleton.py:321-327` vs `:344-364`.
2. **Add `--until <stage>`** to `cli.py` / `runner.py`. A non-TTY caller currently has only `--yolo`,
   which skips *both* checkpoints — so a scripted batch cannot stop at C2.
3. **Cap the NER term harvest** (`ner.py:1202-1204`) and hoist `term_docs` out of the per-chunk call
   (`ner.py:1590-1610`). knoch = 51,272 terms and has never completed; guerra regressed 376 → 117,090
   candidates between runs.
4. **Fix the four resume-path bugs** — `cli.py:158` stem slugify/date-strip, `--only harness`
   silently defaulting to paid `claude -p`, `--from ingest` re-ingesting the run's own `ner_text.txt`,
   `file_merge.py:40` category derivation. All in the same file pair; all bite the first batch run.
5. **Fix the truncation caps** (§4b) so slide 14's claim holds.

### Phase 1 — the corpus run

24 staged studies on Sonnet 5, 3 on Opus 5, via the phased shell runner (which needs `--until` from
Phase 0). Produces slide 17 and the inputs for 19 and 20.

### Phase 2 — the exports (new code)

- **Samplesheet exporter** (slide 20): skeleton JSON → nf-core-compatible samplesheet across 5–10
  studies. The SRA runinfo threading already in `artifact.py` (`fetch_sra_runinfo`, run↔BioProject↔
  BioSample) is most of the accession plumbing this needs.
- **Curator handoff artifact** (slide 19): a labeled output directory / spreadsheet a biocurator
  starts from.

**These are pure post-processing over `*_skeleton.json`** — they do not need to precede the run and
nothing gets reprocessed.

### Phase 3 — evaluation

Path (A) or (B) from §5.

---

## 9. Open decisions (user's call)

1. **Tool name** — blocks slide 11 and every diagram.
2. **Slide 18 path** — fix the evaluator + get curator sign-off, or reframe as agreement analysis.
3. **Corpus scope** — all 24 staged studies, or a curated 10 done well? 32 mediocre extractions may
   be worth less than 10 verified ones.
4. **Who consumes the output** — TPPS submission spreadsheet, ISA-Tab, or the nf-core samplesheet
   only? Determines what Phase 2 actually builds.

---

*Written 2026-08-06. Verified against `main` = `6f47d4f`; test baseline
`uv run pytest tests/ -q` = 482 passed / 1 known failure.*
