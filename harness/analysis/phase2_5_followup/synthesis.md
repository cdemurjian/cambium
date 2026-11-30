# phase2_5_followup — cross-study synthesis

Date: 2026-05-25
Baselines compared:
- **hardened_cc** (`outputs/phase2_5_hardened_cc_260525/<study>`) — claude-opus-4-7 via claude-code, Phase 2.5 skill at commit `9878f93`, **PRE-F1-F12**
- **hardened_codex** (`outputs/phase2_5_hardened_codex_260525/<study>`) — codex / gpt-5.5, same skill, **PRE-F1-F12**
- **followup_cc** (`outputs/phase2_5_followup_cc_260525/<study>`) — claude-opus-4-7 via claude-code, Phase 2.5b skill at commit `b7f6937` (cumulative of `ce34df4` F1+F10a, `98de2dc` F2+F10b, `cd4634a` F3-F8+F11, `b821c4e` F7 follow-up), **POST-F1-F12**
- **followup_codex** (`outputs/phase2_5_followup_codex_260525/<study>`) — codex / gpt-5.5, same Phase 2.5b skill, **POST-F1-F12**

Studies: evans-2014, geraldes-2015, guerra-2019, suarez-gonzalez-2016.

Per-study reports:
- [`evans-2014.md`](evans-2014.md)
- [`geraldes-2015.md`](geraldes-2015.md)
- [`guerra-2019.md`](guerra-2019.md)
- [`suarez-gonzalez-2016.md`](suarez-gonzalez-2016.md)

---

## Per-study verdict summary

**evans-2014 — F3 headline win, F1 polish gap.** Hardened cc_opus emitted 8 BMs against a narrative of 544 in ST1 (the "pragmatic preview-only" retreat documented in msg[30]). Followup cc_opus emits **544 BMs**, with `auxiliary/20260525_143254/inspect_xlsx.py` on disk whose imports are a near-verbatim copy of the F3 skill snippet — the smoking gun. F2 lands on both sides (skeleton `narrative_variableId` 0→16 on cc, 0→22 on codex). Codex evans also benefits collaterally: P11 collapses data_files 38→5, F11 caps analytical_summaries at 23,881 (was 52,547), F6's 1:1 sample-per-OU pushes samples 544→1062. **One real gap:** the compact `*_file_evidence_compact.json` is 274 KB on evans — still over the 256 KB Read tool cap, so cc_opus had to offset-paginate (`offset=9000, limit=300` at msg[27]). F1 wired the builder correctly but the truncation (3 preview rows + drop `data_dictionary_lines`) isn't aggressive enough for evans's 15 supplemental files.

**geraldes-2015 — F5 partial, controller target stale.** Hardened cc_opus emitted 176 BMs (86 synthetic Table-S1 placeholders + 90 cumulative-per-file FASTA copies). Followup cc_opus emits **153 BMs**, decomposed as 86 *real* PLINK FID/IIDs from the T52+B34 PED files + 67 unique Sanger comparator individuals (X/Y haplotypes collapsed to one BM per individual). The 86-real-IDs swap (vs synthetic placeholders) is a bigger quality win than the −23 BM count suggests. Codex stayed at 211 because it treats `X_Tricho_10956` and `Y_Tricho_10956` as two distinct labels per a strict reading of F5's "ONE biological_material row per UNIQUE label" — the skill is genuinely ambiguous on the allele-vs-individual case. F7 nudged linkage_notes 6→12 on both sides with the new entries explicitly documenting the F5 dedupe decisions. F8 captured 848-line + 698-line `build_enrichment.py` scripts in `auxiliary/<ts>/` on both followup runs. **Target reassessment**: the controller's "~116" target assumed ~30 unique Sanger individuals; the actual comparator panel is 67, so 153 (cc) is defensible. Recommended floor: BMs ∈ [116, 160].

**guerra-2019 — F6 + F7 + F8 clean wins, cc_opus OU regression.** Codex samples went 0→1,383 with F6 phrasing (`<obsUnitId>_sample`, "1:1 sample-to-OU", "common-garden") echoed verbatim in the codex log. cc_opus linkage_notes hit the F7 ≥10 target precisely (4→11) with scope-tagged substantive decisions; codex consolidated 27→14 (quality up, count down). Both followup runs have `auxiliary/<ts>/build_enrichment.py` archived; zero `/tmp/` references in either log. F2 lands fully (32/32 OVs carry `narrative_variableId` in both followups, 0/32 in hardened). F1 produces a 17.6 KB compact (well under the cap). **One real regression**: hardened cc_opus emitted dual-level OUs (1,383 ramet + 461 clone-analytical = 1,844). Followup cc_opus collapsed to 1,383 ramet-only, losing the clone-level analytical layer that downstream GWAS-BLUP consumers want. Codex KEPT both levels. The collapse is model-side judgement, not skill-driven — F6 talks about samples, not OUs. Worth a skill clarifier in a future pass. Codex's analytical_summaries went 429→1,351 (used F3's xlsx-parser recipe to enumerate every non-zero cell across S1-S4); cc_opus went 429→325 (narrower interpretation). Same skill, different judgement.

**suarez-gonzalez-2016 — F4 worked on cc_opus, partially on codex, backfired on OU axis.** cc_opus stayed at 118 BMs / 118 OUs / 118 samples, the canonical-only behavior it already had in hardened — F4 now causes it to explicitly cite the rule in `linkage_notes` ("Canonical biological_materials source chosen as the PLINK PED file... .meg haplotype alignments alias the same individuals"). Codex went 3,400→3,162 BMs (−7%) by deduping the zip layer and dropping `NJ.zip`. **The residual 3,044 BMs are `SEQ_<haplotype>` rows from 5 MEGA `.meg` files** — codex added an escape clause via weak substring match (`canonical = next((x for x in canonical_ids if x in label or label.startswith(x)), None)`). PLINK IDs use `ALAA20-1_DNA121` form; MEG labels are bare codes with PHASE suffixes (`BGRA3a`/`BGRA3b`) — zero matches → all 3,044 emitted as `SEQ_*`. **F4 also backfired on the OU axis**: hardened codex OUs = 118; followup codex OUs = 3,162 because codex promoted every haplotype label to its own OU under the "sequence-only" branch. F1/F2/F8 all confirmed working. P4's single-SNP-OV collapse from Phase 2.5 still holds.

---

## Cross-study patterns

### What holds across ALL 4 studies

1. **F2 (skeleton `narrative_variableId` preservation) is 100% across the board.** Every followup skeleton emits the field non-null where the hardened skeleton emitted null. This is a deterministic code-change effect with no model variance.

2. **F8 (scratch-in-run-dir + P14 archive) is 100% across the board.** Every cc_opus followup run has `auxiliary/<timestamp>/build_enrichment.py` (geraldes + evans + guerra + suarez), and zero `/tmp/build_*.py` references appear in any followup JSONL. The Phase 2.5 cross-study pattern of "cc_opus dodges P14 by writing scratch to /tmp/" is fully closed.

3. **F1 (compact file_evidence emission) is wired correctly on 100% of runs.** Every followup directory has `*_file_evidence_compact.json`. Sizes range from 5 KB (geraldes) to 274 KB (evans).

4. **The Phase 2.5 cross-study `/tmp/` scratch pattern is closed.** This was a load-bearing finding from the hardened synthesis ("P14 archive never fired on ANY study"). F8 + the skill nudge to `{run_dir}` reversed it on every study.

### What lands on some studies but not all

5. **F4 (haplotype/MEGA dedupe) is model-asymmetric.** Cc_opus follows it cleanly (was already correct, now justifies the decision); codex finds escape clauses (substring match that fails on the naming-convention mismatch). Suarez is the canonical demonstration.

6. **F5 (FASTA-per-file dedupe) is model-asymmetric in a related way.** Cc_opus collapses X/Y haplotypes to one BM per individual; codex treats them as distinct. F5's "ONE biological_material row per UNIQUE label" is genuinely ambiguous on this case.

7. **Skill clauses sometimes generalize beyond their named study.** F3's xlsx-parser recipe (added for evans) was independently picked up by codex on guerra to enumerate every non-zero cell across Tables S1-S4. The skill text is informing model behavior in ways that exceed the F-item's nominal scope — generally a positive signal.

### Real concerns surfaced

8. **F1's compact builder under-truncates for many-sheet studies** (evans 274 KB > 256 KB cap). The current builder caps preview rows at 3 and drops one verbose field; for studies with ≥15 supplemental files this isn't enough.

9. **cc_opus lost dual-level OUs on guerra** (1,844 → 1,383). The skill text doesn't currently cover the clone × ramet dual-level case for clonal common-garden designs.

10. **F4 backfired on the OU axis for codex suarez** (118 → 3,162 OUs). The fix to BM emission didn't propagate to OU emission; codex promoted haplotypes to OUs under the "sequence-only" branch.

---

## Averaged attribution

Per-metric attribution, aggregated across the 4 reports:

| F-item | Studies where load-bearing | Status |
|---|---|---|
| **F1** compact file_evidence wiring | all 4 | wired ✅ / evans size gap |
| **F2** skeleton narrative_variableId propagation | all 4 | ✅ universally |
| **F3** partial-preview parse REQUIRED | evans cc, generalized to guerra codex | ✅ |
| **F4** haplotype/MEGA dedupe | suarez (esp. codex) | partial (cc ✅, codex 7%) |
| **F5** FASTA-per-file dedupe | geraldes cc | partial (153 vs 176; ambiguity on X/Y) |
| **F6** samples-per-OU for clonal | guerra codex | ✅ (0 → 1,383) |
| **F7** linkage_notes density | guerra cc + others | ✅ (cc 4→11; codex consolidates) |
| **F8** scratch in run_dir + P14 archive | all 4 (cc side) | ✅ universally |
| **F11** codex 10K cap clarifier | evans codex | ✅ (52K → 24K) |
| **F12** corrigendum | n/a | docs-only |

---

## Headline finding

**The Phase 2.5b follow-up delivered its two real bug fixes (F1 wiring, F2 propagation) on 100% of studies, plus the named skill clarifiers landed cleanly with two notable exceptions:** F4 only partially landed on codex (substring-match escape clause leaked 3,044 sequence BMs through), and F5 left an allele-vs-individual ambiguity that cc_opus and codex resolved differently on the same input. F3 was a clean headline win for cc_opus on evans (8 → 544 BMs, the gap the synthesis named in the prior pass).

**One real regression surfaced:** cc_opus on guerra lost dual-level OU emission (1,844 → 1,383), keeping only the ramet level and dropping the clone-analytical layer that hardened cc_opus had emitted. F6 only addressed samples-per-OU, not the OU level itself.

**One quality issue persists:** F1's compact builder is correctly wired but produces a 274 KB output for evans — over the 256 KB Read cap that motivated F1's existence. The wiring works; the truncation aggressiveness needs tightening for many-sheet studies.

---

## Recommendations (potential Phase 2.5c items)

1. **F13 — tighten F1's compact builder.** Make `build_file_evidence_compact` dynamically target < 200 KB: progressively drop preview rows (3 → 2 → 1), then drop additional verbose fields, until under threshold. Add an assertion that the emitted compact is under 256 KB or log a warning. Closes the evans-274-KB gap.

2. **F14 — tighten F4 wording.** Replace "labels overlap with the canonical accessions" with stronger language anticipating naming-mismatch: *"You MUST NOT emit per-haplotype BMs from MEGA/FASTA files when a PLINK/VCF source exists in the same study, regardless of whether the haplotype labels textually match canonical IDs. If you cannot map a haplotype label to a canonical ID, emit it as an `analytical_summaries` row, not a `biological_materials` row. Same rule applies to `observation_units`."* The OU-axis backfire on suarez codex needs explicit coverage.

3. **F15 — skeleton-level haplotype/canonical dedupe (defense-in-depth).** Add a post-LLM step in `harness/pipeline/skeleton.py`: when `data_files` includes both a PLINK source and a MEGA/FASTA/Newick source in the same study, demote the latter's BM + OU rows to `analytical_summaries`. Regression guardrail against future models that invent escape clauses.

4. **F16 — explicit allele-vs-individual rule in F5.** Add to the non-tabular branch: *"When a FASTA label encodes haplotype/allele information via a prefix (e.g. `X_<individual>`, `Y_<individual>` for sex chromosomes, `_h1`/`_h2` for phased diploids), emit ONE `biological_materials` row per `<individual>`, NOT per allele. Record the allele labels in `biologicalMaterialExtId`."* Closes the geraldes 153-vs-211 cc/codex split.

5. **F17 — dual-level OU clarifier for clonal designs.** Add to the F6 location: *"For clonal common-garden designs where the paper's analysis uses BOTH per-ramet phenotypes AND per-clone analytical means (e.g. BLUPs for GWAS), emit OUs at BOTH levels: one ramet-level OU per planted ramet (type=plant), AND one clone-level OU per genotype (type=accession). Link the clone-level OU's `linkedSampleIds` to the analytical sample (mean BLUP)."* Restores cc_opus guerra's hardened behavior.

6. **Codify regression tests with current floors:**
   - geraldes: BMs ∈ [116, 160] (was [86, ∞), updated)
   - guerra: samples ≥ 1,300 AND analytical_summaries ≥ 380
   - suarez: BMs ≤ 200 (after F14 + F15 close codex's escape clause)
   - evans: BMs ≥ 500 (the F3 floor)
   - All: every study should emit non-zero `narrative_variableId` on skeleton OVs

7. **Minor cosmetic** — the `build_enrichment.py` scripts in the followup `auxiliary/` directories still reference `harness_test_v2_followup_*` paths (the pre-rename name). Content is intact; only path strings are historical. No fix needed unless forensic reproducibility requires it.

Status: **DONE**
