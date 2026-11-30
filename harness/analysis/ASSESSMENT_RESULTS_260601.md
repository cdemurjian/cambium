# 7-Study Assessment Results — 2026-06-01

**Provenance note.** These results were produced on 2026-06-01 by a per-study comparison-subagent run
(new outputs vs `/tmp/pipeline_before/` snapshots) and were never written to disk — they existed only
in the session transcript. On 2026-08-06 the Claude Code default 30-day transcript retention pruned
22 of 25 project transcripts; this content was recovered from the one surviving file
(`b7c57204-3c4b-4ffa-b058-f32cd40cb409.jsonl`, which survived only because it had been resumed that
day) and is written here so it is not lost again.

**Why it matters:** this is the empirical evidence that the two skeleton-hardening fixes currently
sitting in `git stash@{0}` are correct. Nothing else on disk records it.

---

## 1. Bottom line

All 7 studies ran end-to-end with **zero crashes**. The two bugs found and fixed in that session were
verified correct across the corpus — no significant data loss, no fabrication, no dangling references
anywhere. Test suite at the time: 465 pass / 1 known-unrelated fail.

| Study | Chain | Verdict | Key evidence |
|---|---|---|---|
| guerra-2019 | fresh | **BETTER** | OU type `0/1 → 2/2`; materialSourceId dict→str (**the actual crash**) |
| nagle-2023-regeneration | fresh | **BETTER** | OU type `0/2 → 2/2`; dict→str |
| evans-2014 | fresh | **BETTER** | 9,423 observations preserved; **0 dangling** across 9423×1047×543 graph |
| suarez-gonzalez-2016 | fresh | SAME | Byte-identical; F9 balsamifera `73824` ✓, F10 ✓ |
| le_floch_2026 | fresh | verified | No crash, fixes present; NER vector stage killed (deliberate) |
| geraldes-2013 | stale | **BETTER** | F5b/F12a/F5-dates landed; OU `144→72` dedup; pop-gen drop defensible |
| mckown-2013 | stale | **BETTER** | F1 anti-bloat `5606→93`; dangling refs `82→3`; F3 `68→60` |

---

## 2. The two fixes (still in `stash@{0}`)

**1. Observation-unit field casing.** `skeleton.build_observation_units` read snake_case keys that the
obsunit model emits as camelCase → 5 fields silently null. Live witnesses: guerra `0/1 → 2/2` typed,
nagle `0/2 → 2/2`.

**2. `materialSourceId` dict/list crash.** `build_biological_materials` copied the study LLM's wrapped
`{"value": …}` form (and geraldes' *list* form) straight into a string field; F6a's relink then
crashed on it. Fixed at source (`_field_value()` unwrap) plus defense-in-depth `isinstance` guards in
relink. Witness: guerra's `{'value':'GreenWood Resources'}` → `'GreenWood Resources'`. Deep scan found
**0 non-string `materialSourceId`** across all 7 final skeletons post-fix.

Both shipped with **10 new tests** (TDD red→green) in `tests/test_skeleton_hardening.py`.

> **Scope correction (2026-08-06):** the handoffs claim this crash hits 6 of 7 studies. It hits
> **2 of 7** — guerra-2019 and nagle-2023-regeneration only. `build_biological_materials_from_file_enrichment`
> runs first, and the dict-producing narrative fallback is reached only when it yields zero BMs (the
> "honest-zero" studies). evans and geraldes resolve `materialSourceId` to `None`; le_floch, mckown
> and suarez to `str`. geraldes-2013, named explicitly as a crasher in
> `CLI_RUNNER_STUDIES_HANDOFF_260603.md:15`, provably cannot crash.

---

## 3. Per-study detail

### guerra-2019 — BETTER (high confidence)
Both fixes landed; the dict→string `materialSourceId` was the actual pre-fix crash trigger.

| Section | Before → After | Assessment |
|---|---|---|
| observation_units | 1 → 2 | improvement — 2nd ramet OU, both typed |
| observed_variables | 20 → 20 | neutral (cosmetic `Delta13C→Delta`) |
| observations | 0 → 0 | honest-zero (no per-individual rows) |
| biological_materials | 1 → 1 | materialSourceId now string |
| samples | 3 → 1 | re-run variance, links valid |
| analytical_summaries | 330 → 324 | re-run variance |
| data_files | 5 → 5 | now populates `dataFileLink` (F10) |

NER: 4,088 entities, 0.14 MB vectors. Follow-ups: 5 `data_files` all point at the same GitHub
Biopieces *software* repo (reclassify/dedupe); `Delta13C→Delta` truncation; weak sample↔BM linking.

### nagle-2023-regeneration — BETTER (high)
| Section | Before → After | Assessment |
|---|---|---|
| observation_units | 2 → 2 | both now typed |
| observed_variables | 15 → 13 | dropped 2 mis-parsed apparatus pseudo-vars (`V_*`) |
| observations | 0 → 0 | genuinely 0 |
| biological_materials | 1 → 1 | grounded; materialSourceId dict→str |
| samples | 2 → 2 | links valid |
| data_files | 0 → 0 | supplement is a mis-downloaded GNU Parallel tarball (known) |

NER: 2,220 entities, 0.13 MB vectors.

### evans-2014 — BETTER (high)
The F6a data-loss canary passed; skeleton byte-identical (content is supplement-driven, so it doesn't
exercise either fix — guerra/nagle are the better witnesses).

| Section | Before → After |
|---|---|
| observation_units | 1047 → 1047 |
| observed_variables | 10 → 10 |
| **observations** | **9423 → 9423 — canary PASSED** |
| biological_materials | 543 → 543 |
| samples | 1047 → 1047 |
| analytical_summaries | 1977 → 1977 |

Integrity: no data loss, no fabrication (all 543 real: 343 `BESC-*`, 92 `GW-*`), **0 dangling across
every link type** (OU→BM, sample→OU/BM, 9423 obs→OU/sample/BM/OV). NER: 44,255 entities, 38 MB vectors.

### suarez-gonzalez-2016 — SAME (high)
Byte-identical (the before-snapshot was already post-fix). 118 BM / 118 OU / 118 samples / 10 OVs /
184 analytical / 10 data_files. **F9: all 55 *P. balsamifera* = `73824`** (not 3691); 63 *trichocarpa*
= 3694. **F10: 0 self-referential** `materialSourceDoi`. NER: 4,062 entities, 1.48 MB vectors.
Follow-up: `data_files` links carry stray `<ucode>` ingest markup.

### le_floch_2026 — verified directly (baseline incomparable)
No crash (rc=0); `materialSourceId` 9999/9999 string; OU type 9999/9999. **`9999` is a pre-existing
per-section cap, not a real count** — le_floch has 43,293 accessions. The REVIEW's big deltas
(`64→9999`) are baseline mismatch (snapshot was a pre-enrichment partial build). NER killed:
**2.26M GEO vector candidates, ~10.5 GB RSS** — the candidate-count pathology F7 does not cap.
Compact file-evidence was 629 KB, over the documented 256 KB target.

### geraldes-2013 — BETTER (high)
Study-field fixes regenerated: F5b `None→3694`, F12a `None→72/72`, F5-dates editorial
`2012-07-20/2012-12-03→None`.

| Section | Before → After | Classification |
|---|---|---|
| biological_materials | 72 → 72 | equivalent (real accession codes) |
| **observation_units** | **144 → 72** | **anti-bloat dedup** (old doubled acc/plant; 72 expected) |
| samples | 72 → 72 | equivalent |
| **observed_variables** | **10 → 1** | mixed — 8 narrative-only pop-gen stat OVs dropped |
| observations | 10080 → 11736 | **grew** — raw genotype matrix intact, no cap |
| **analytical_summaries** | **10 → 0** | policy-correct F12b suppression |

Adjudication: the dropped items (MAF/Ho/FIS/FST/PCA/STRUCTURE-Q) were **narrative-only**
(`source_file=null`, "cited in narrative; not in files"); the Dryad deposit holds only the raw
genotype matrix, which is fully retained and grew. F12b's no-fabrication rule correctly suppressed
them — but see follow-up 1.

### mckown-2013 — BETTER (high)
F5b taxon 3694 ✓, F12a 461/2088 ✓, F5-counts 2088 ✓, F9=0 / F10=0, F-art 25→17 KB.
OU 461→461 (type 461/461), biological_materials 461, samples 461 — all stable.

- **`analytical_summaries 5606 → 93`** — F1 anti-bloat working (3321/1098/600 near-duplicate rows
  collapsed into stat-preserving roll-ups; 82 genuine heritability rows kept).
- **`observations 15863 → 10000`** — hit the documented 10,000 per-section cap. Not zero-loss, but a
  truncation worth noting (climate preserved as OVs + per-BM notes).
- `observed_variables 68 → 60` (F3 demoted 8). Referential integrity: dangling `82 → 3`.

---

## 4. Follow-ups filed (none are blockers; none caused by the two fixes)

These appear in **no other document** in the repo.

| # | Item | Note |
|---|---|---|
| 1 | **geraldes coverage gap** — narrative-only pop-gen summary stats (MAF/Ho/FIS/FST/PCA/STRUCTURE-Q) are now captured *nowhere* after F12b | Real gap; wants a study-stage narrative-grounded path distinct from file-enrichment |
| 2 | **le_floch NER vector pathology** — 2.26M GEO candidates, knoch-class | Needs a *candidate-count* cap; F7 only capped input chars |
| 3 | **F-art compact 629 KB > 256 KB** for le_floch | Compaction insufficient for 43k-accession studies; the harness `Read` cap can truncate |
| 4 | **mckown 10k observation cap is depth-first** → only 101/461 clones get trait observations | Breadth-first sampling or a higher cap (NER had headroom at 18.5 MB) |
| 5 | **mckown 3 orphan variableIds** (`S2_13cwood_2012`…) | Reconcile to canonical `d13C_wood` / `d15N` |
| 6 | **F3's mechanism is unverified** — `demote_environment_ovs` keys on `source_label=='ENV_VARIABLE'`, but `source_label` is `None` on every OV in nagle | mckown's `V_*` drop happened via some other path; genuine env params correctly live in `environment[]` |

---

## 5. Related

- `REPO_STATUS_260806.md` — current verified state of the codebase (supersedes the June handoffs)
- `MVP_TALK_ROADMAP_260806.md` — what this evidence is needed for
- `scripts/run_assessment_260601.sh` (untracked) — the script that drove this 7-study run
- `SESSION_HANDOFF_260601.md` §5 — the review-subagent recipe used to produce these comparisons
