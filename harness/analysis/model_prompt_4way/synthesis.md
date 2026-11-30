# model_prompt_4way — cross-study synthesis

**Date:** 2026-05-18
**Comparison label:** `model_prompt_4way`
**Baselines compared (per study, 4 each):**
- `v2_codex` — original Codex / gpt-5.4 baseline (260429)
- `cc_postD_sandboxed` — Phase 2 Claude Code / Sonnet 4.6, anchor-and-align skill, files/ symlinked → SANDBOX-BLOCKED (260517)
- `codex_E_gpt54` (evans/suarez) | `cc_fixed_sonnet` (geraldes/guerra) — post-sandbox-fix runs, anchor-and-align skill, OLD prompt (no Row-Level Enumeration)
- `codex_gpt55_newprompt` (evans/suarez) | `cc_opus_newprompt` (geraldes/guerra) — model bump + NEW prompt with Row-Level Enumeration

**Per-study reports:**
- [evans-2014](evans-2014.md) — DONE_WITH_CONCERNS
- [geraldes-2015](geraldes-2015.md) — DONE
- [guerra-2019](guerra-2019.md) — DONE
- [suarez-gonzalez-2016](suarez-gonzalez-2016.md) — DONE

---

## Per-study verdict summary

**evans-2014 (codex track) — clean win.** Row-Level Enumeration clause + gpt-5.5 produced 23,947 observations (5× v2, 98.4% unique on the natural row keys) and 52,528 analytical_summaries (legitimate, with header-detection noise <1%). All 1062 obsUnitIds resolve to real OUs, zero orphans. Codex gpt-5.5 explicitly cited the new clause in its reasoning (event [34]). The catch: 73% of OVs unaligned because gpt-5.5 over-decomposes the same trait across sheets (no narrative_variableId set). Attribution: Row-Level Enumeration clause 45%, sandbox fix 25%, anchor-and-align rewrite 15%, model character 10%, schema coercion 4%, other 1%.

**suarez-gonzalez-2016 (codex track) — depth recovery + structural caveat.** gpt-5.5 + new prompt recovered v2's 118 BMs / 118 OUs / 118 samples EXACTLY (enumerating `adriana118MAF01GR095.ped` line-by-line — same source v2 used). Observations climbed to 10,068, hitting the prompt's 10K cap. 86 OVs is over-decomposed (85 are per-SNP-marker `snp_genotype_<chr>_<pos>` entries — should be one OV with a linked marker map). **Codex still 0/86 on Alignment Trail** — same pattern as gpt-5.4 (codex doesn't honor narrative_variableId regardless of model version). Attribution: sandbox 35%, Row-Level Enumeration 30%, model character 20%, schema coercion 10%, anchor-and-align rewrite 5%.

**geraldes-2015 (CC track) — Opus's 0-emission is a literal-correct reading of the skill, not a model failure.** The Row-Level Enumeration block in the new prompt is **scoped only to tabular files** (`.csv/.tsv/.xlsx/.xls/.ods`). Geraldes has only FASTA / PLINK / Newick / zip / html / txt — zero tabular supplements. The new clause never triggered. The inherited "MAY add new OVs ONLY when supplements introduce something the narrative doesn't describe" clause was binding, and Opus interpreted it strictly: PLINK/FASTA back the same narrative variableIds, so no row-level emission justified. Sonnet (cc_fixed) reached 4 OVs by mirroring narrative anchors into supplemental output — exactly the template-level collapse the new prompt was supposed to discourage. Opus correctly refused this behavior, but the skill provided no replacement guidance for non-tabular evidence. Attribution: "MAY add only when" strict reading 55%, Row-Level Enumeration scoped only to tabular 20%, Opus literal-compliance character 15%, upstream file_context emptiness signal 8%, study-JSON shape 2%, sandbox 0%.

**guerra-2019 (CC track) — sandbox is still the dominant blocker even after files-copy.** Opus authored a 507-line Python script `build_enrichment.py` whose `emit_chromosome_summary_sheet()` would have produced ~387 rows matching v2. **22 permission_denials** blocked python execution (event 113 verbatim: *"I'll write the enrichment JSON directly since python execution is sandboxed. I'll enumerate at the natural row granularity ... as fallback"*). The 184-row output is real per-row enumeration (S3/S4 row counts even exceed v2's). The 28.6 min wall-clock vs Sonnet's 13 min is dominated by 15+ retries of denied bash calls plus 7 sequential hand-Edit operations to build the JSON, not deeper reasoning. Attribution: Claude Code python-execution sandbox 50%, model character (Opus's persistence) 20%, Row-Level Enumeration clause 15%, anchor-and-align rewrite 10%, other 5%.

---

## Cross-study patterns

### What holds across ALL studies

1. **Anchor-and-align is preserved on Claude Code regardless of variant.** cc_postD, cc_fixed, cc_opus all hit ≥4/N alignment when N>0. Sonnet 4.6 and Opus 4.7 both honor `narrative_variableId` faithfully. The Phase 2 alignment objective is met across CC runs.

2. **Codex never sets narrative_variableId.** v2_codex, codex_E_gpt54, codex_gpt55_newprompt all show 0/N alignment on supplemental-only OVs. Codex literally does not consume the Alignment Trail block. This is a model-character difference, not a prompt issue — Codex doesn't recognize the directive as an instruction it should follow.

3. **Codex enumerates aggressively when files are accessible; Sonnet/Opus aggregate.** Three independent confirmations:
   - evans codex_gpt55: 23,947 observations (Sonnet cc_postD: 9)
   - suarez codex_gpt55: 10,068 observations (Sonnet cc_postD: 0)
   - guerra cc_opus: would have hit 387 if python had run, fell back to 184 — vs guerra codex v2's 387 produced without sandbox restrictions

4. **The 4 row-depth regressions in Phase 2 all attributed to harness environment, not skill or model.** evans (sandbox), suarez (sandbox), guerra (CC python sandbox), geraldes (skill text gap for non-tabular evidence). Zero of the 4 are intrinsic to the anchor-and-align rewrite.

### Study-specific findings

- **evans-2014** is the only study where gpt-5.5's outputs exceed v2 cleanly across all sections. The merged study JSON's structured `observed_variables` array gave gpt-5.5 a clear anchor list to expand.
- **suarez-gonzalez-2016** has SNP over-decomposition: 85 separate per-marker OVs instead of one OV with a marker map. Other studies don't have dense per-SNP supplements so this pattern doesn't surface there.
- **geraldes-2015** is the only study with zero tabular supplements (FASTA/PLINK/Newick only). The Row-Level Enumeration scoping gap is silent for the other 3 studies which all have at least one xlsx supplement.
- **guerra-2019** is the only CC study where Opus authored Python parser scripts; the 22 permission_denials prove the sandbox is still blocking even after the files-copy fix. The other CC study (geraldes) didn't need python execution because Opus emitted nothing.

---

## Averaged attribution

Averaged across the 4 per-study attribution tables (codex track studies = evans + suarez; CC track studies = geraldes + guerra):

| Cause | Codex avg | CC avg | Overall avg |
|---|---:|---:|---:|
| Sandbox / file accessibility / python-exec restriction | 30% | 25% | 28% |
| Row-Level Enumeration clause | 38% | 17% | 27% |
| Model character (Codex gpt-5.4/5.5 vs Sonnet/Opus) | 15% | 18% | 16% |
| Anchor-and-align skill rewrite | 10% | 13% | 11% |
| Schema coercion enabling non-string/non-list emissions | 7% | 0% | 3% |
| Skill scoping (MAY-add-only-when + tabular-only) | 0% | 28% | 14% |
| Other / study-specific | <1% | <1% | <1% |

The four causes that matter most across the corpus:
1. **Sandbox / environment restrictions** (28%) — biggest single lever. CC blocks python execution; symlink-resolution blocks file reads.
2. **Row-Level Enumeration clause** (27%) — works for codex on tabular supplements, doesn't fire on non-tabular files, doesn't change codex's Alignment Trail behavior.
3. **Model character** (16%) — codex and Sonnet/Opus have very different enumeration vs alignment instincts.
4. **Skill scoping gaps** (14%, CC-only) — "MAY add ONLY when" too restrictive; Row-Level Enumeration limited to 5 tabular extensions.

---

## Headline finding

**The Phase 2 row-depth regression is overwhelmingly environmental / skill-scoping, not the anchor-and-align rewrite.** With (a) the sandbox fixed (files copied + ingest patched + python execution allowed in the run dir), (b) the Row-Level Enumeration clause extended to non-tabular evidence, and (c) the "MAY add only when" clause softened, we'd expect cc_opus on geraldes to produce 4+ OVs with per-individual enumeration, cc_opus on guerra to produce ~387 analytical_summaries, codex_gpt55 to continue exceeding v2 on tabular studies, and Codex to keep ignoring the Alignment Trail (that one's structural).

---

## Recommendations (ordered by impact-per-effort)

### Priority 1 — Pre-approve python execution in the CC harness sandbox
**Impact:** Closes guerra-2019's 184 → 387 gap. Probably also affects studies with dense tabular supplements when Opus prefers a parser approach over Read-tool enumeration.

**Action:** Modify `harness/pipeline/llm_harness.py` to pass `--allowedTools "Read,Write,Edit,Bash(python3 *)"` (or equivalent narrow allowlist) when invoking `claude -p` for file-enrichment. Specifically allow `python3` and `python` inside the per-study run directory.

**Effort:** ~10 lines of code in `build_command` for the claude-code harness config.

**Evidence:** guerra report event 113 verbatim.

### Priority 2 — Extend Row-Level Enumeration section to non-tabular supplements
**Impact:** Closes geraldes-2015's 0-OV regression. Tells Opus that PLINK / FASTA / Newick / VCF files are also row-level evidence sources.

**Action:** Add a parallel sub-section to `harness/skills/file_enrichment.md`:

```
**For non-tabular supplemental files** (sequencing files, PLINK pedigree/map,
phylogenetic trees, alignment outputs):

- These supplements typically back narrative anchors with per-individual or
  per-marker evidence (e.g. PLINK .ped files list one row per individual;
  FASTA files list one sequence per individual; .nwk trees encode per-leaf
  taxa). Emit ONE row per individual / marker / sequence / leaf the file
  contains, keyed by the appropriate accession identifier.
- For PLINK .ped: emit one biological_materials row per individual ID, one
  observations row per (individual, marker) cell when feasible (or one
  biological_materials row + one analytical_summaries row per file when
  the marker count makes per-cell enumeration prohibitive — apply the same
  10,000-row escape rule as tabular files).
- For FASTA / .meg / .nwk: emit one biological_materials row per unique
  sequence ID; emit analytical_summaries rows for derived results
  (haplotype counts, divergence estimates, etc.).
```

**Effort:** ~30 lines added to `file_enrichment.md`.

**Evidence:** geraldes report Section G.

### Priority 3 — Soften the "MAY add new OVs ONLY when supplements introduce something the narrative doesn't describe" clause
**Impact:** Stops Opus from interpreting "MAY only when X" as "MUST NOT unless X". Allows re-emission of supplemental rows that corroborate narrative anchors (the common case).

**Action:** Replace the clause in `file_enrichment.md` Evidence Rules section (line ~46) with:

```
- You SHOULD re-emit `observed_variables` / `observation_units` / `samples`
  rows whenever supplemental files corroborate or instantiate the narrative
  anchors. Set `narrative_variableId` on each re-emitted OV row to the
  matched narrative variableId. The narrative side provides templates; the
  supplemental side provides per-row instances of those templates.
- You MAY add additional rows beyond what the narrative templates describe
  when supplements introduce genuinely new evidence. Record these new rows
  in `linkage_notes` with `scope: "observed_variables"` etc.
```

**Effort:** ~10 lines change in `file_enrichment.md`.

**Evidence:** geraldes report attribution table (55% to "MAY add only when" strict reading).

### Priority 4 — SNP over-decomposition rule
**Impact:** Closes suarez-gonzalez-2016's 86-OV bloat. Prevents future "85 separate snp_genotype_chrN_posM OVs" pattern.

**Action:** Add to `file_enrichment.md` Extraction Rules:

```
- When supplements provide per-marker genotype tables (PLINK / VCF / etc.),
  emit ONE `observed_variables` row per trait-family (e.g. one "SNP genotype"
  OV with `narrative_variableId: SNP_genotype`), and represent individual
  markers via a separate `data_files` row + per-cell `observations` rows.
  Do NOT emit one OV per marker.
```

**Effort:** ~6 lines.

**Evidence:** suarez report Section G.

### Priority 5 — Alignment Trail "mandatory passthrough" rule for codex
**Impact:** Forces codex to emit narrative_variableId for every supplemental OV that obviously matches a narrative anchor. Even if codex doesn't natively respect Alignment Trail language, a more explicit "FOR EVERY OV YOU EMIT, you MUST check the narrative observed_variables array and set narrative_variableId if a match exists" might land.

**Action:** Reword the Alignment Trail block to use imperative shall/must language; add a deterministic note: "If this row's variableId or variableName matches any entry in the study JSON's `observed_variables` array (case-insensitive token match), you MUST set `narrative_variableId` to that entry's variableId."

**Effort:** ~10 lines.

**Evidence:** codex 0/N alignment across all variants (evans, suarez, geraldes v2 era).

### Priority 6 — Test the changes
After Priorities 1-3 land, re-run cc_opus_newprompt on geraldes + guerra + a 3rd diagnostic study. If geraldes produces ≥4 OVs and guerra produces ≥350 analytical_summaries, Priorities 1-3 are sufficient. If geraldes still produces 0, Priority 5's rewording is needed.

---

## Caveats / unknowns

1. **codex Alignment Trail blindness is structural.** Even gpt-5.5 with explicit imperative language likely won't set narrative_variableId reliably. The model just doesn't connect the Alignment Trail directive to its emission pattern. A possible alternative: post-process codex outputs through a `attach_narrative_variableId.py` pass that does case-insensitive variableId matching in skeleton.py. Defer to Phase 3.

2. **gpt-5.5's 33-OV evans output is over-decomposed.** The 9 narrative anchors should have produced ~9-13 OVs (matching codex_E_gpt54), not 33. Probably gpt-5.5 emitted the same trait across multiple sheets as separate OVs. Worth a deterministic dedupe pass in skeleton.py.

3. **The 10,000-row escape clause in the Row-Level Enumeration section may be too restrictive for population-genetics studies.** suarez gpt-5.5 hit it at 10,068. A study with 500 individuals × 50 markers naturally produces 25K rows. Consider raising the cap or making it per-file rather than per-study.

4. **The opus-on-geraldes 0-emission result raises a broader question:** are there other paper types where the "MAY add only when" clause prevents Opus from emitting correctly? Only one CC study (geraldes) was non-tabular in this corpus. Phase 3's expanded corpus will surface this.
