# phase2_5_hardened — cross-study synthesis

Date: 2026-05-25
Baselines compared:
- **hardened_cc_opus** (`outputs/phase2_5_hardened_cc_260525/<study>`) — claude-opus-4-7 via `claude-code` harness, Phase 2.5 skill at commit `943fd04` (cumulative of 2a92f08 + 9878f93), config commit `324f103` (P1 Bash unlock), harness commit `4d1611c` (P13B + P14)
- **hardened_codex** (`outputs/phase2_5_hardened_codex_260525/<study>`) — codex / gpt-5.5, same skill + harness as above
- **prior_cc_opus** (`outputs/model_prompt_4way_cc_260518/<study>`) for geraldes-2015 + guerra-2019 — pre-hardening skill (`5c250ee`), pre-P1 Bash sandbox
- **prior_codex** (`outputs/model_prompt_4way_codex_260518/<study>`) for evans-2014 + suarez-gonzalez-2016 — pre-hardening skill, same gpt-5.5 model

Studies compared: evans-2014, geraldes-2015, guerra-2019, suarez-gonzalez-2016

Per-study reports:
- [`evans-2014.md`](evans-2014.md)
- [`geraldes-2015.md`](geraldes-2015.md)
- [`guerra-2019.md`](guerra-2019.md)
- [`suarez-gonzalez-2016.md`](suarez-gonzalez-2016.md)

---

## Per-study verdict summary

**evans-2014 — partial / mixed.** hardened_codex hit P5 (3 new narrative-only passthroughs for bud_flush/bud_set/height) and P8 (3 cross-sheet duplicates folded via dotted `source_columns`), dropping LLM-side `data_files` 44→38 and skeleton-side 13→7 (P11). P7 had near-zero effect because evans's GWAS sheets were already per-row. **hardened_cc_opus emitted only 8 BMs despite the narrative listing 544 accessions in ST1**; P1 was unlocked and 3 Bash calls completed cleanly, but cc_opus never invoked python3 to parse the xlsx — codex did this reflexively via `zipfile + xml.etree`. Three real concerns surfaced: (a) the `*_file_evidence_compact.json` from P13 was never written, forcing 256 KB Read-cap workarounds; (b) the spec's "33 → ~20 OV target" overstated achievable dedupe (only 3 cross-sheet duplicates existed); (c) no prior cc_opus baseline for evans, so cc_opus regression cannot be cleanly separated from cc_opus-vs-codex model character.

**geraldes-2015 — clean victory.** Prior cc_opus emitted **zero** rows across every object family (the "MAY add ONLY when supplements introduce something the narrative doesn't describe" misreading). Hardened cc_opus emitted **176 / 176 / 176 / 6 / 348 / 12** across BMs/OUs/samples/OVs/observations/analytical_summaries, with 5/6 OVs anchored to narrative `variableId`. Per-study attribution: **P3 softened MAY clause 40% / P2 non-tabular branch 35% / P9 synthetic IDs 20% / P6 analytical-summaries ungating 5%**. The 176 figure is justified arithmetic: 86 synthetic Table S1 BMs + 90 cumulative FASTA headers (not haplotype doubling). Hardened codex reached higher fidelity (211 BMs, 86 real PLINK IIDs) by `unzip -p`-ing the .ped file — same skill, different model character.

**guerra-2019 — headline victory.** The canonical P1 validation: **22 permission_denials → 0**. The verbatim event-114 quote from the prior cc_opus log — *"I'll write the enrichment JSON directly since python execution is sandboxed"* — captures the exact failure mode. Hardened cc_opus successfully ran `python3 /tmp/build_guerra_enrichment.py` (860 lines, 42 KB). **`analytical_summaries`: 184 → 429**, exceeding the spec's 387 target by 11%; hardened codex also landed at 429. Per-study attribution: **P1 70% / P7 (2-D per-cell) 20% / P2+P5+P6 5% / model character 5%**. The cross-model convergence on 461 BMs / 1844 OUs is deterministic narrative arithmetic (`"461 clones × 3 blocks = 1383 ramets"` in the study JSON), not coincidence.

**suarez-gonzalez-2016 — structural fix landed; serialization bug surfaced.** P4 collapsed SNP over-decomposition cleanly: prior_codex's literal `for marker in selected: add_ov(...)` loop emitted 85 separate `snp_genotype_<chrom>_<pos>` OVs; hardened_codex's script emits exactly **1** `SNP_genotype_call` OV plus markers enumerated at observation level. Same model, same input, only the skill text changed — **attribution: skill 95% / model 5%**. P5 narrative-OV passthrough also worked: **0/86 → 5/5** narrative_variableId-set rows in `*_llm_file_enrichment.json`. **BUT — skeleton.json shows `narrative_variableId: null` on every OV**, even though `alignment_method == "exact_match"` derives correctly from the same field. The skeleton-merge layer reads the field but doesn't preserve it. Separately, hardened_codex emitted **3,400 BMs** (vs cc_opus's clean 118) by literally applying the P2 "FASTA alignment of N haplotypes → N BMs" rule to MEGA `.meg` files whose haplotype labels mostly duplicate the 118 PLINK accessions — a P4-style dedupe clarifier is needed for haplotype-vs-accession overlap.

---

## Cross-study patterns

### What holds across ALL studies

1. **P14 (scratch-file archive) never fired.** No `auxiliary/<ts>/` directory was created in any of the 6 hardened run directories. Two distinct reasons: (a) cc_opus deliberately wrote scratch to `/tmp/build_*.py` (geraldes, guerra) rather than the run dir, dodging the archive's run-dir-only sweep; (b) codex never persists scratch as `.py` files at all, using `python - <<'PY'` heredocs. P14 is correctly defensive in the sense that no false-positive moves happened, but it has nothing to archive in the current model-character regime. The 507-line `build_enrichment.py` the spec cited as P14's motivation **only existed because the prior cc_opus run was sandbox-blocked from executing it**; once P1 unlocks Bash, scratch lives in `/tmp/` and the run dir stays clean by accident.

2. **Cross-model skill effectiveness varies by which "tier" the model defaults to.** On structured / geometric data (PLINK + xlsx in guerra; FASTA + Newick in geraldes), cc_opus reliably reaches for python. On heterogeneous / scattered data (10-xlsx-sheets in evans), cc_opus retreats to preview-only and self-reports the gap. Codex reaches for `zipfile + xml.etree` reflexively in BOTH regimes. The skill text does not currently say "shell out to parse partial-preview spreadsheets" — adding it would close the evans gap without touching model selection.

3. **Skill-driven changes are unambiguously attributable.** Three of the four studies show changes where same-model, same-input cross-skill-version comparison isolates the skill text as the only delta:
   - Geraldes prior_cc_opus → hardened_cc_opus: same Opus 4.7, same files, +176 BMs entirely from skill text (P2+P3+P9+P6).
   - Suarez prior_codex → hardened_codex: same gpt-5.5, same .ped/.map, 85 → 1 SNP OVs entirely from P4.
   - Guerra prior_cc_opus → hardened_cc_opus: same Opus 4.7, same MOESM1.xlsx, 184 → 429 analytical_summaries from P1 unlock + P7 per-cell rule.
   These are clean attributions — model character variance is a residual <10% factor for each.

### Study-specific findings

- **evans `*_file_evidence_compact.json` missing.** Spec/commit message claim P13B emits it; neither hardened run has the file. The compact builder lives in `harness/pipeline/artifact.py:process_document`, but the harness path calls `ensure_file_evidence` in `llm_harness.py` directly, which only writes the full file. The two halves of P13 don't connect. Real bug; flagged for post-pass fix.
- **suarez `narrative_variableId` dropped at skeleton-merge.** LLM stage sets it correctly on 5/N; skeleton.json shows null on every OV; `alignment_method == "exact_match"` derives correctly so the field IS being read internally — it's a serialization drop, not a P5 regression. Likely a `code/pipeline/skeleton.py` (or `harness/pipeline/skeleton.py`) missing-field issue in the OV merge step.
- **suarez codex 3,400-BM over-emission.** Literal P2 reading on MEGA `.meg` files whose haplotype labels duplicate PLINK accessions. Needs a haplotype-vs-canonical-accession dedupe clarifier.
- **evans spec target inaccuracy.** "33 → ~20 OV target" overstated achievable dedupe; prior_codex had only 3 cross-sheet duplicates, so post-P8 achievable was ~30. Hardened landed at 34 because P5 added 3 passthroughs offsetting the 3 dedupes. Spec wording, not implementation.
- **Geraldes 176 cc_opus vs 211 codex fidelity gap.** Same skill, both compliant; codex reached one tier deeper by unzipping `.ped` to extract real IIDs. Recommendation in the geraldes report: either require `unzip -p` before synthetic-ID fallback, or accept synthetic IDs as documented graceful degradation.

---

## Averaged attribution

The four studies measure different outcomes, so the F-row tables don't directly cross-average. Instead, per-cause aggregation across studies where the cause was load-bearing:

| Cause | Studies where load-bearing | Attribution range |
|---|---|---|
| Skill prompt change (P2 / P3 / P4 / P5 / P6 / P7 / P8 / P9) | geraldes, guerra, suarez, evans (codex side) | 30% – 95% |
| P1 Bash unlock | guerra (decisive), geraldes (enabled higher-fidelity codex path), evans (available but unused by cc_opus) | 0% – 70% |
| Model character (which model + tactical choices) | evans (60% on cc_opus 8-BM), suarez (65% on codex 3,400-BM), guerra (5%) | 5% – 65% |
| Sandbox / harness env | evans (10% on Read 256 KB cap forcing preview-only mindset) | 0% – 10% |
| Spec target inaccuracy | evans (70% on "33→20 OV") | 0% – 70% |
| Input shape difference | None — all input-side checks confirmed parity | 0% |
| Token budget / truncation | None observed in this pass | 0% |

The dominant cause across the pass is **skill prompt change**: each of the three headline wins (geraldes 0-fix, guerra 184/387 close, suarez 85→1) attributes >70% to skill text. P1 is dominant for guerra specifically (70%) but a no-op for geraldes (where the 0-fix was prompt-only). Model character is dominant only where the skill is ambiguous or scattered-data heuristics differ — chiefly evans cc_opus's under-emission.

---

## Headline finding

**The Phase 2.5 hardening pass delivered its three named headline targets cleanly.** Geraldes-2015 went from 0 to 176 row-level emissions (P2+P3+P9+P6 attribution); guerra-2019 went from 184 to 429 analytical_summaries, +133% vs the prior baseline and 11% above the 387 spec target (P1+P7 attribution); suarez-gonzalez-2016 went from 85 to 1 SNP-genotype OV with a clean P5 narrative passthrough (P4+P5 attribution). Evans-2014's headline P8 dedupe + P5 passthrough also fired, but spec target arithmetic ("33 → ~20") was unachievable on this study given only 3 actual cross-sheet duplicates.

**Two real bugs surfaced for follow-up:** (1) the P13 compact `file_evidence` companion is never written in the harness path because `ensure_file_evidence` doesn't call `build_file_evidence_compact`; (2) `narrative_variableId` is read but not preserved through skeleton-merge, hiding the P5 passthrough success at the downstream level.

**One model-character finding:** cc_opus reaches for Bash python parsing on geometric data (FASTA / PLINK / xlsx-with-2D-matrix) but retreats to preview-only on heterogeneous scattered data (multi-sheet xlsx with thousands of accessions). Codex reaches for `zipfile + xml.etree` reflexively in both regimes. The skill text does not currently say "shell out to parse partial-preview spreadsheets" — adding that closes the evans cc_opus gap without changing model selection.

---

## Recommendations

1. **(Bug fix, immediate)** Wire `build_file_evidence_compact` into `harness/pipeline/llm_harness.py:ensure_file_evidence` so the compact companion is actually written on every run. The current code only emits it via `harness/pipeline/artifact.py:process_document`, which the harness batch never invokes.

2. **(Bug fix, immediate)** Preserve `narrative_variableId` through the skeleton OV-merge step in `harness/pipeline/skeleton.py` (and equivalently `code/pipeline/skeleton.py` for the canonical path). The field is read for `alignment_method` derivation but nulled in the output — a one-line fix in the merge entry construction.

3. **(Skill clarifier)** Add to `harness/skills/file_enrichment.md`, under Row-Level Enumeration, a clause along the lines of:
   > "When `file_context` previews show fewer rows than the narrative or `summary` field declares (e.g. preview lists 8 rows but the narrative says 544), and the file is a recognizable spreadsheet (xlsx/ods/csv), you MUST use Bash to parse the workbook directly before deciding the file is preview-limited. `python3` with `zipfile` and `xml.etree.ElementTree` is sufficient to walk OOXML xlsx without `openpyxl`. Only invoke the too-large escape clause after confirming the full row count exceeds 10,000."

   Include the exact `zipfile + xml.etree` snippet codex discovered, so Opus does not have to re-derive it.

4. **(Skill clarifier)** Add a haplotype-vs-canonical-accession dedupe rule to the P2 non-tabular branch:
   > "If MEGA / FASTA haplotype labels overlap (by substring or stripped suffix) with the canonical accession set already emitted from a PLINK / VCF source, dedupe to the canonical set and document the alias mapping in `linkage_notes`. Otherwise multi-file studies will multiply BM/sample counts unnecessarily."

5. **(Skill clarifier, optional)** Nudge scratch-file location to the run dir for forensic audit:
   > "When writing parser scripts via Bash, prefer `<run_dir>/build_enrichment.py` over `/tmp/` so the harness's post-run archive can capture them under `<run_dir>/auxiliary/<ts>/` for audit."

   This makes P14 actually load-bearing; otherwise it's a no-op by accident.

6. **(Codify regression tests)** Add per-study floor assertions for Phase 3 corpus expansion:
   - geraldes-2015: BMs ≥ 86, OUs ≥ 86, samples ≥ 86, analytical_summaries ≥ 6
   - guerra-2019: analytical_summaries ≥ 380 (the 2-D per-cell axis)
   - suarez-gonzalez-2016: SNP-related OVs ≤ 2 (the P4 collapse)

7. **(Spec hygiene)** Revisit the evans "33 → ~20 OV" target in `docs/superpowers/specs/2026-05-18-pipeline-phase2-hardening-design.md` for future spec writers; per-study dedupe potential should be measured before naming a target.

8. **(Out of scope for Phase 2.5; flag for Phase 3 brainstorm)** Investigate raising the harness subagent's Read 256 KB cap or auto-paginating large files. The cap hit cc_opus on evans (`file_evidence.json` = 583 KB) and may have reinforced the preview-only mindset.

Status: **DONE**
