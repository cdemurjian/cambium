# Phase 2.5b Follow-up Review — geraldes-2015

**Comparison label:** `phase2_5_followup`
**Baselines:** `hardened_cc` (claude-opus-4-7, 260525, commit `9878f93`) / `hardened_codex` (gpt-5.5, 260525) / `followup_cc` (claude-opus-4-7, 260525, commit `b7f6937`) / `followup_codex` (gpt-5.5, 260525). All four runs read byte-identical `geraldes-2015_llm_study.json` (md5 `63595d4b…`) and the same `input_pdfs/files/geraldes-2015/` Dryad mirror.

## A. Quantitative diff per section

`geraldes-2015_llm_file_enrichment.json` top-level array counts:

| Section | hardened_cc | hardened_codex | followup_cc | followup_codex |
|---|---:|---:|---:|---:|
| biological_materials | 176 | 211 | **153** | 211 |
| observation_units    | 176 | 86  | **86**  | 86  |
| samples              | 176 | 455 | **86**  | 211 |
| observed_variables   | 6   | 5   | 6   | 5   |
| observations         | 348 | 10,519 | 10,082 | 10,211 |
| analytical_summaries | 12  | 10,005 | 7   | 10,006 |
| data_files           | 20  | 17  | 20  | 24  |
| linkage_notes        | 6   | 6   | **12**  | **12**  |
| unresolved_questions | 4   | 2   | 4   | 3   |

Skeleton carry-through (`*_skeleton.json`):

| Section | hardened_cc | hardened_codex | followup_cc | followup_codex |
|---|---:|---:|---:|---:|
| biological_materials | 176 | 211 | 153 | 211 |
| observation_units    | 176 | 86  | 86  | 86  |
| samples              | 176 | 455 | 86  | 211 |
| observed_variables (with `narrative_variableId` set) | 9 (**0**) | 8 (**0**) | 9 (**7**) | 8 (**7**) |

The skeleton OV count is stable (9 for cc, 8 for codex) but the F2 enrichment is dramatic: hardened runs lost all `narrative_variableId` linkage in the merge step; followup runs preserve 7 of the 7 supplemental-anchored OVs in both cc and codex.

## B. Skill / configuration delta

The F5 FASTA-per-file dedupe clause (commit `cd4634a`, `harness/skills/file_enrichment.md` lines 306-312, inside the non-tabular branch of Row-Level Enumeration):

> "When the same accession label appears in multiple files of the same type (e.g. `Tricho_10956` appears in 5 of 8 FASTA alignments), emit ONE `biological_materials` row per UNIQUE label and use `linkedDataFiles` to enumerate every source file the label appears in. Do NOT emit per-file copies of the same accession — the per-file enumeration is captured by `linkedDataFiles`, not by row duplication."

The canonical-vs-derived clause (lines 294-305) is also load-bearing for geraldes — it tells the agent to emit BMs ONLY from PLINK/PED canonical and alias FASTA-derived labels via `linkedDataFiles`:

> "When the same study contains BOTH a canonical accession source (PLINK `.ped/.map`, VCF, or a curated accession table) AND derived sequence files (FASTA alignment, MEGA `.meg`, Newick tree) whose labels overlap with the canonical accessions: emit `biological_materials` rows ONLY from the canonical source. For the derived files, attach `linkedDataFiles` to the canonical BMs and record the alias mapping in `linkage_notes` … This prevents multi-file studies from tripling BM/sample counts when the same underlying individual is sequenced + genotyped under different naming conventions."

F1 (compact file_evidence wiring), lines 39:

> "**File evidence JSON**: `{file_evidence_path}` — compact preview index. For full preview rows (rare need), open the sibling `*_file_evidence.json` (uncompacted) in the same run directory directly."

F2 (Narrative-OV passthrough REQUIRED), lines 354-364:

> "**Narrative-OV passthrough (REQUIRED):** for every entry in the study JSON's `observed_variables` array, you MUST emit at least one corresponding row in your output's `observed_variables` with `narrative_variableId` set to that entry's `variableId`. … emit a single passthrough row with `narrative_variableId` set, the same `variableId` and `variableName` as the narrative anchor …"

F8 (scratch in run_dir), lines 26-31:

> "**Scratch directory for parser scripts**: when you write a Python parser via Bash (e.g. `build_enrichment.py`, `inspect_xlsx.py`, one-off analysis scripts), write them into `{run_dir}` rather than `/tmp/`. The harness post-run archive moves them into `{run_dir}/auxiliary/<timestamp>/` for forensic audit. Scratch written outside `{run_dir}` is invisible to the audit trail."

## C. Behavioral diff from JSONL logs

**followup_cc** (58 events, 32 assistant turns). Used Read + Bash (ls, unzip -l, head, wc) + Write + executable Python parser at `outputs/<run>/build_enrichment.py` (later archived to `auxiliary/20260525_143848/build_enrichment.py`, 848 lines). The parser reads PLINK PED files via `zipfile`, classifies Sanger FASTA labels, dedupes per-individual, and collapses X/Y haplotypes into a single individual. Smoking-gun wrap-up (verbatim assistant#56):

> "biological_materials: 153 rows (86 canonical GWAS accessions from T52/B34 PED files + 67 Sanger-only individuals across P. trichocarpa, balsamifera, deltoides, nigra, tremuloides; **X/Y haplotypes deduped per individual**) … linkage_notes: 12 documenting canonical-source choice, cross-file dedupe, X/Y haplotype collapse, sample 1:1 derivation, synthetic-ID scheme, too-large escape clause invocation, and Sanger sequence enumeration deferral"

Three new linkage_notes drive the dedupe:

> #2 [biological_materials]: "**Per-file FASTA dedupe**: when the same haplotype-label individual (e.g. Tricho_11081) appears in multiple Sanger FASTA files, one biological_material …"
> #3 [biological_materials]: "**X_/Y_ haplotype labels** (e.g. X_Tricho_11081 vs Y_Tricho_11081) **collapsed into ONE biological_material per individual** …"
> #0 [biological_materials]: "**Canonical accession source for biological_materials chosen as the T52 + B34 PED files** (52 P. trichocarpa + 34 P. balsamifera = 86 individuals) …"

Hardened_cc had NONE of these three notes — it emitted 86 synthetic Table-S1 placeholders + 90 cumulative per-file FASTA copies (e.g. `Tricho_10956` appeared as 5 separate BMs).

**followup_codex** (65 events, 7 agent_message + 27 command_execution items). Ran inspection scripts (`inspect_supplementals.py`, `inspect_pairwise_ld.py`) before the 698-line `build_enrichment.py`. The codex parser ALSO implements FASTA dedupe (line 326-330):

```python
fasta_seen = OrderedDict()
for path in sorted(DATA.glob("*.fas")):
    for row_no, (hdr, seq) in enumerate(fasta_records(path), 1):
        fasta_seen.setdefault(hdr, {"files": [], "first_file": path.name, …})
        fasta_seen[hdr]["files"].append(path.name)
```

Smoking-gun agent message (#44, verbatim):

> "I'm writing the enrichment generator now. It will emit canonical PLINK accessions and derived leaf DNA samples, **de-duplicated FASTA sequence records**, capped genotype observations, capped LD summaries, and tree topology summaries."

But codex's BM count did not drop, because codex treats `X_Tricho_10956` and `Y_Tricho_10956` as TWO distinct headers and emits one BM per haplotype label. Verified: among 211 BMs, every ID is unique, but the `Tricho_10956` individual appears as two rows (X_/Y_) keyed by haplotype. So codex's 86 PLINK + 125 unique haplotype labels = 211. Codex DID apply F5 (no per-file duplication; `Tricho_10956` appears in 5 of 8 FAS files but only 2 BMs total), but it did NOT apply the cross-source canonical-vs-derived clause that cc followed (codex still emits FASTA-derived BMs for haplotypes that may exist as PLINK individuals too, e.g. `X_Tricho_11055` paired with PLINK `STHA21_5_DNA31`-style IIDs).

Note: codex's 211 represents the **per-haplotype-label** unique count, not per-file. The hardened_codex 211 was numerically identical but for a different reason (it appears codex was already deduping correctly in hardened too; the count is coincidental).

## D. Input-side check

| Artifact | Identical? | Evidence |
|---|---|---|
| `geraldes-2015_llm_study.json` | YES — byte-identical | md5 `63595d4b9813f8c0ddfacd11f8f1077b` across all 4 runs |
| `geraldes-2015_file_evidence.json` | Structurally identical (~5 KB) | All 4 report no prioritized tabular previews; geraldes has no `.xlsx`/`.csv` supplements |
| `*_file_evidence_compact.json` | F1 artifact present in both followup runs only | sizes 4998 B (cc) / 5058 B (codex) — small because no tabular previews to truncate |
| `input_pdfs/files/geraldes-2015/data/` | Same Dryad mirror | 8 `.fas`, 5 `.nwk`, 3 `.zip`, 2 `README*.txt`, 1 `.html`, plus `chr19*` extras |

Inputs are equivalent. All BM-count differences are downstream of the skill text + agent behavior.

## E. Skill-side check

Followup runs read the 387-line skill (commit `b7f6937`); hardened runs read the 304-line skill (commit `9878f93`). The decisive new lines for cc were the canonical-vs-derived clause (lines 294-305) and the FASTA-per-file dedupe clause (lines 306-312). cc's linkage_notes echo this verbiage almost verbatim, confirming the agent read and applied the new text. Codex's parser comment (`"Unique FASTA sequence label emitted once and linked to all FASTA files where the label appears."`) shows codex also read the F5 clause, but interpreted "unique label" at the haplotype-label level rather than the individual level.

F8 verification: followup_cc's `auxiliary/20260525_143848/build_enrichment.py` (848 lines) and followup_codex's `auxiliary/20260525_143738/{build_enrichment.py, inspect_pairwise_ld.py, inspect_supplementals.py}` (847 lines combined) confirm scratch went to `{run_dir}` and was archived post-run. JSONL grep: 0 `/tmp/` mentions in either followup log (vs 5 in hardened_cc).

## F. Attribution verdict

cc_opus 176 → 153 BM change (-23):

| Driver | Share | Evidence |
|---|---:|---|
| F5 FASTA-per-file dedupe + canonical-vs-derived clause | 80% | linkage_notes #0, #2, #3, #4 all reference the new clauses verbatim; hardened_cc emitted 90 FAS BMs cumulative-per-file → followup_cc emitted 67 FAS BMs deduped-per-individual (saved 23 BMs) |
| Model character (cc opus's preference for "individual" over "haplotype" granularity) | 20% | cc collapsed X_ + Y_ haplotypes into one BM (67 individuals), while codex with the same skill text emitted 125 haplotype BMs. The skill does not mandate X/Y collapse — that's cc inference |
| Cross-source canonical-vs-derived (was-Table-S1, now-PED) | (large quality win, ~0 BM delta) | hardened_cc used 86 synthetic `geraldes-2015_BM_0001..0086` placeholders for the Table S1 individuals; followup_cc replaced these with 86 real PLINK FID/IID rows (`ALAA20-2_DNA55` etc.) parsed from the T52+B34 PED files. Net BM count: same 86, but provenance jumps from synthetic to real |

codex 211 unchanged:

| Driver | Share | Evidence |
|---|---:|---|
| F5 ALREADY applied in hardened codex | ~100% | hardened_codex agent message did not log it explicitly, but the BM ID set in hardened (211, all unique, 86 PLINK + 125 haplotype) matches followup (211, all unique, same breakdown) — codex was already deduping per unique header |
| Different interpretation of "unique label" | (no BM delta, but accounts for codex's higher count vs cc) | Codex treats `X_Tricho_10956` and `Y_Tricho_10956` as two distinct labels; cc collapses them. Skill F5 is ambiguous on this — it says "ONE biological_material row per UNIQUE label" without defining whether allele-suffixed labels are one individual or two |

F1 (compact file_evidence): nominal win, no BM impact for geraldes (no tabular previews to truncate; 5 KB compact ≈ 5 KB full).

F2 (narrative_variableId preservation): clean win — 0 → 7 OVs with narrative anchors carried through skeleton merge, in BOTH cc and codex followup. Hardened skeletons dropped every `narrative_variableId` field (likely because skeleton merge re-keyed on `variableId` and lost the side annotation).

F7 (linkage_notes density): 6 → 12 in both followup runs (+6 in cc, +6 in codex). The new notes are exactly the documentation the F5 dedupe rule asks for.

F8 (scratch archival): clean win — `auxiliary/<ts>/build_enrichment.py` present in both followup runs; 0 `/tmp/` mentions in followup JSONLs (vs 5 in hardened_cc).

## G. Recommendation

**F5 partial win, F1/F2/F8 clean wins.** cc_opus went 176 → 153 (−23, ~14% reduction). Target was ~116 (one BM per truly unique haplotype individual). Codex stayed at 211. The remaining gap is the X/Y haplotype interpretation: cc collapses, codex does not.

**Verdict on the 153 figure:** I argue 153 is defensible and arguably **correct** for cc:
- 86 BMs = 86 real PLINK individuals (T52 + B34, exact match to the narrative's "86 accessions") — strictly better than the hardened 86 synthetic placeholders.
- 67 BMs = 67 Sanger-only individuals not in the PLINK set (Balsam, Nigra, Deltoides, Tremuloides), each with X/Y haplotype labels collapsed to one BM per individual.
- Total 153 reflects the population genetics reality: 86 GWAS panel + 67 outgroup/comparator samples, ALL deduped per individual, ALL using real labels.

**The 116 target the controller cited is too aggressive** if it assumes only 86 PLINK + ~30 unique Sanger individuals — geraldes's Sanger comparator panel is genuinely 67 individuals across the genus (sum of unique `<species>_<individual>` keys across all 8 FASTA files), not 30.

**Concrete skill clarifications to close the codex/cc gap:**

1. **Add an explicit allele-vs-individual rule to F5.** Suggested addition to the non-tabular branch: "When a FASTA label encodes haplotype/allele information via a prefix (e.g. `X_<individual>` and `Y_<individual>` for sex chromosomes, `_h1`/`_h2` for phased diploids), treat the prefix as allele-level metadata and emit ONE `biological_materials` row per `<individual>`, NOT per allele. Use `biologicalMaterialExtId` to record both allele labels and an `observations` row keyed on `variableId: "Sanger_haplotype_sequence"` for each allele." This would collapse codex's 125 → ~67 and bring codex's BM count down to ~153 to match cc.

2. **Promote the canonical-vs-derived clause.** cc applied it perfectly (86 real PLINK FID/IIDs); codex partially applied it (still emits some FASTA BMs that overlap PLINK individuals via the `Tricho_<digits>` pattern). Add: "Before emitting a FASTA-derived BM, check whether the FASTA header pattern aliases a PLINK FID/IID (e.g. by genus/species prefix + digit match). If so, attach `linkedDataFiles` to the existing PLINK BM and do NOT emit a duplicate."

3. **Add geraldes-2015 to the regression suite** with a tighter floor than the hardened report suggested: `BMs ∈ [116, 160]`, with the upper bound catching cumulative-per-file regressions and the lower bound catching over-aggressive collapse.

4. **Confirm F2 backfill in skeleton.py is committed.** The 0 → 7 jump in narrative_variableId carry-through is a major audit-trail win; verify the post-merge backfill logic (commit `802d73d` + `98de2dc`) covers all object families, not just OVs.

**Status: DONE_WITH_CONCERNS**

Concerns: (a) F5 wording remains ambiguous on the X/Y haplotype case — codex and cc applied the skill differently with the same input, indicating the spec under-determines the answer. (b) The "target ~116" expectation in the controller brief may be stale — 153 looks correct given the actual Sanger comparator panel size; recommend updating the regression-suite floor accordingly.
