# Gold-standard scores — after the F11 evaluator fix (260531)

Follow-up to `pipeline_quality_audit_260531.md` §Gold-standard scoring. The audit
showed `evaluate.py` returned a uniform 0.00 for `biological_materials`,
`observation_units`, `samples`, `observed_variables`, `environment`, and
`experimental_design` across all four gold studies — an **evaluator artifact**,
not a quality signal. M-EVAL (fix F11) addressed three root causes:

- **E1** — list sections were joined by exact `*Id`; the pipeline mints synthetic
  IDs (`knoch-2024_BM_0001`) while gold uses semantic slugs → 0 key overlap.
  Now aligned by per-section **content** keys (greedy bipartite), with exact-ID
  match preserved when the primary key is shared. **Biological-material keys are
  identity-only (`infraspecificName`, `biologicalMaterialName`) — genus/species are
  deliberately excluded** because they are study-level constants and would let
  different cultivars match on taxonomy alone (an over-credit caught in review:
  see below).
- **E2** — scalar sections (`experimental_design`) compared key-by-key, but gold
  is camelCase and skeleton snake_case → 0 shared keys. Now compared on a
  canonical (underscore-stripped, lowercased) key.
- **E3** — the evaluator looked for `<study>/<study>_skeleton.json`; real runs are
  `<study>_cc/<study-with-hyphens>_skeleton.json`. Added a path resolver.

## Before → after (verified run, Tier 1, no LLM)

Numbers below are the actual `_gold_corpus_rollup.tsv` from the post-fix run.

| study | pre macro-F1 | **post macro-F1** | what moved (recall r / precision p / f1) |
|---|---|---|---|
| heuermann_2024 | 0.100 | **0.106** | environment f1 0→0.05; persons f1 0.52; BM/OU/samples/OV still 0 |
| knoch_2024 | 0.089 | **0.088** | study_metadata f1 0.27; persons f1 0.31; BM honestly 0.00 (see note) |
| hobby_2025 | 0.034 | **0.046** | persons f1 0.06→0.17; BM/OU/samples/OV 0 |
| le_floch_2026 | 0.010 | **0.010** | unchanged — gold stub has OU/samples/env/design empty |

The macro-F1 movement is small. **That is the honest result** — the evaluator fix
removed a *structural* artifact (uniform 0.00 from ID/casing/path mismatches), but
the underlying extraction genuinely does not yet capture per-row identity for
biological_materials / observation_units / samples / observed_variables in these
four studies, so those sections remain ~0 for real reasons (not evaluator bugs).
The gains that survive are in the sections the pipeline actually populates:
persons (0.17–0.52), study_metadata (knoch 0.27), environment (heuermann 0.05).

Run:
```bash
uv run python harness/analysis/evaluate.py \
  --gold input_pdfs/gold_standard \
  --predictions outputs/harness_test_v3_260525 \
  --studies heuermann_2024 hobby_2025 knoch_2024 le_floch_2026
```

## How to read these now (honest interpretation)

The fix removed the *structural* zero (the uniform 0.00 from ID-join / casing /
path mismatches). It did **not** invent quality where there is none.

- **The genus/species over-credit (caught in review, now fixed).** An earlier draft
  of this fix reported knoch BM f1 0.00 → 0.31. That was **fake**: knoch emits 481
  BM rows whose `infraspecificName` is the synthetic placeholder
  `"spring-type breeding line"`, while gold carries real cultivars (`"Poll 027"`,
  `"Campino"`). All 481 pairs matched on `genus`+`species` (`Brassica`/`napus`)
  alone — **0 of 481 had a real cultivar-identity match.** Because genus/species are
  study-level constants, they were manufacturing credit. BM content keys are now
  identity-only, so knoch BM is honestly **0.000**. (Verified: with identity-only
  keys every gold study's BM recall is 0.000, confirming the skeleton extracts no
  real per-cultivar BM identity in these four — the §5a / synthetic-placeholder
  reality. M0/M1 fixes F1/F3/F9 target the over-emission behind this.)
- **heuermann / hobby / le_floch BM recall = 0** is **correct**, not an evaluator
  bug: heuermann skel BM=1 (a narrative blob), hobby BM=2, le_floch BM=104 with
  empty `infraspecificName`. There is essentially no per-cultivar identity to align
  against gold's full panel — the §5a story (panel not in retrieved supplements),
  not "the evaluator is broken."
- **le_floch unchanged (0.010)**: its gold stub has `observation_units`, `samples`,
  `environment`, `experimental_design` empty, so those 0.00s are **gold gaps**, not
  extraction misses.
- **Precision stays low generally** because the skeleton emits far more rows than
  the thin gold stubs (gold OV rows carry only `{variableId, variableName}`).

**Bottom line:** the gold suite is now a usable *relative* regression metric — re-run
after each fix and watch recall/precision move in the right direction. It is **not**
yet a clean absolute quality score until the stubs get curator sign-off.

## Curator sign-off still needed

All four scored gold files are `annotator:"isa_tab_derived"` (auto-derived, not
human-verified) and are **thin**, so precision is capped by gold population even
after the alignment fix. Specifically:
- `le_floch_2026` — gold `observation_units`, `samples`, `environment`,
  `experimental_design` empty → those 0.00s are gold gaps.
- `hobby_2025` — gold `study_metadata` empty (scores 0.00).
- Beyond these four, `papoutsoglou_2020` (multi_substudy) and `schulthess_2022`
  (packed_isatab) have bm/ov/env empty and are not yet scoreable.
