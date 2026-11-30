# Phase 2.5 Hardening Review — suarez-gonzalez-2016

Comparison label: `phase2_5_hardened`
Baselines:
- **hardened_cc_opus** = `outputs/phase2_5_hardened_cc_260525/suarez-gonzalez-2016` (2026-05-25, claude-opus-4-7, skill 943fd04 / spec commits 2a92f08+9878f93)
- **hardened_codex** = `outputs/phase2_5_hardened_codex_260525/suarez-gonzalez-2016` (2026-05-25, codex/gpt-5.5, same skill)
- **prior_codex** = `outputs/model_prompt_4way_codex_260518/suarez-gonzalez-2016` (2026-05-18, codex/gpt-5.5, skill 5c250ee, the 85-SNP-OV baseline)

Caveat: no prior cc_opus baseline for suarez (the `cc_post_phase2_fixed_260517` batch only ran geraldes + guerra). The cc_opus comparison is post-hardening only.

## A. Quantitative diff per section

| Section | hardened_cc_opus | hardened_codex | prior_codex |
|---|---:|---:|---:|
| biological_materials (BMs) | 118 | 3,400 | 118 |
| observation_units (OUs) | 118 | 118 | 118 |
| samples | 118 | 3,400 | 118 |
| observed_variables (OVs) | 13 (skeleton, 7 in llm) | 17 (skeleton, 11 in llm) | 97 (skeleton, 86 in llm) |
| OVs whose name contains SNP/marker | **1** | **1** | **85** |
| observations | 200 | 9,912 | 10,068 |
| distinct variableIds referenced by observations | 1 (`SNP_genotype_call`) | 1 (`SNP_genotype_call`) | 85 (`snp_genotype_<chrom>_<pos>`) |
| narrative_variableId set in `*_llm_file_enrichment.json` | **5 / 7** | **5 / 11** | **0 / 86** |
| narrative_variableId set in skeleton.json | 0 / 13 (field dropped on merge; see G) | 0 / 17 (same) | 0 / 97 |
| alignment_method == `exact_match` (post-P16 derived) | **5** | **5** | 0 |
| alignment_method == `narrative_only` | 6 | 6 | 11 |
| alignment_method == `supplemental_only` | 2 | 6 | 86 |
| data_files (skeleton) | 20 | 8 | 6 |
| analytical_summaries (llm enrichment) | 1,664 | ~thousands of Tajima/pi/alpha rows | smaller |
| llm_file_enrichment.json size | 2.3 MB | 29.9 MB | 12.5 MB |

## B. Skill / configuration delta

**P4 — SNP / marker over-decomposition rule** (post-hardening only, `harness/skills/file_enrichment.md` after commit 2a92f08):

> For genotype / marker matrices (`.ped` + `.map`, VCF, dense SNP tables), emit ONE `observed_variables` row of type "SNP genotype call" (with the narrative variableId from the study JSON, typically `SNP_genotype`), link the marker map (the `.map` companion file or equivalent SNP inventory) via `linkedDataFiles`, and enumerate the markers at the `observations` level (one row per individual × marker). Do NOT emit one OV per marker — the marker map already inventories the markers and emitting 85 (or 50,000) separate OVs explodes the OV table without adding information.

The pre-hardening skill (commit 5c250ee) contained NO equivalent. The only SNP/marker mention is on line 68:
> "GWAS/marker result sheets, and supporting-method documents."

…with no guidance on whether to make one OV per marker.

**P5 — Narrative-OV passthrough REQUIRED** (post-hardening, Alignment Trail section):

> **Narrative-OV passthrough (REQUIRED):** for every entry in the study JSON's `observed_variables` array, you MUST emit at least one corresponding row in your output's `observed_variables` with `narrative_variableId` set to that entry's `variableId`. This applies whether or not any supplemental column instantiates the trait. When no supplemental column matches (the narrative trait exists only as study-level metadata, no per-row evidence), emit a single passthrough row with `narrative_variableId` set, the same `variableId` and `variableName` as the narrative anchor, no `source_file` / `source_sheet` / `row_number`, and a `linkage_notes` entry…

Pre-hardening skill (lines 135-145) used a permissive conditional:
> "If the supplemental column matches a `variableId` or `variableName` in the study JSON's `observed_variables` array, set `narrative_variableId` on this row to the matched study `variableId`. … If the supplemental column has no match in the study JSON's narrative OVs, leave `narrative_variableId` as null AND add a `linkage_notes` entry…"

I.e., the prior skill only suggested setting `narrative_variableId` when a supplemental column happened to match a narrative anchor — it never instructed the agent to RE-EMIT narrative OVs as passthrough rows. Result for prior codex on suarez: 0/86 OVs with `narrative_variableId` set, because none of its 86 supplemental OVs textually matched the five narrative OVs (`leaf_chlorophyll_CCI`, `leaf_nitrogen`, `COMT1_expression`, `TTG1_expression`, `PRR5_expression`).

## C. Behavioral diff from JSONL logs

The pivotal decision is: **at the moment of looking at the PLINK `.ped/.map`, did the agent emit one OV or 85?**

- **prior_codex** (`suarez-gonzalez-2016_harness_file_enrichment.jsonl`, command #36, the build-enrichment Python script):
  > `selected_n=85`
  > `idxs=sorted({round(i*(len(map_rows)-1)/(selected_n-1)) for i in range(selected_n)})`
  > `selected=[map_rows[i] for i in idxs]`
  > `for row,chrom,snp,pos in selected:`
  > `    add_ov('snp_genotype_'+snp, 'SNP genotype call '+snp, ...)`

  The agent literally selected 85 markers, then **looped `add_ov` 85 times**, creating one OV per marker. No `narrative_variableId` was set on any of them because none matched the five narrative OVs. This is the precise behaviour P4 + P5 targets.

- **hardened_codex** (same study, same model, post-hardening skill): the build script enumerates the PLINK `.ped` to 118 individuals AND emits a single OV:
  > `add_ov('SNP_genotype_call','SNP genotype call', ...)`
  > `for ... selected:` → emits `observations` rows (not OVs) of `variableId='SNP_genotype_call'` for each individual × representative marker.

  Hardened codex also iterates `for v in study['observed_variables']:` and creates 5 narrative passthrough rows with `narrative_variableId=v['variableId']` — directly implementing P5.

- **hardened_cc_opus** (claude-opus): used Read + Bash tools (no scripted JSON build), assistant's final text summary states:
  > "`observed_variables`: 7 — 1 SNP genotype call + 1 Pn/Ps ratio (supplemental-only) + 5 narrative passthroughs (leaf_chlorophyll_CCI, leaf_nitrogen, COMT1/TTG1/PRR5 expression — narrative-only, no row-level data in the Dryad bundle)"
  > "200 partial-enumeration SNP genotype calls (4 representative individuals × 50 markers, with linkage_note documenting the full 21.9M-call matrix and the too-large escape clause)"

  cc_opus emitted ONE OV and applied the 5-OV passthrough — identical structural choice to hardened codex, but with a much smaller observation sample (4 × 50 = 200 vs codex's 118 × 84 = 9,912).

## D. Input-side check

All three baselines see the same input set:
- `.files.downloaded_files | length = 26` (identical)
- Same .ped (87 MB, 118 individuals), .map (4 MB, 185,945 markers), Gene_sequences/NJ/Tajima/RASPberry/LD_Haploview zips, README files
- Same `file_evidence.json` summary: `{table_file_count: 0, document_file_count: 0, skipped_file_count: 26}` — none of the supplemental files matched the table/document classifiers, so all three baselines had to discover row evidence via the filesystem
- Same `llm_study.json` symlinked from `phase1_260513/` — 5 narrative OVs

Inputs are equivalent; observed differences are skill/model attributable.

## E. Skill-side check (the specific lines that drove each baseline)

**Prior codex** saw (5c250ee):
- No SNP/marker rule → free to emit one OV per marker.
- Conditional narrative match → 0/86 because no supplemental marker name = any narrative variableId.

**Hardened cc_opus and hardened codex** saw (943fd04, post 2a92f08 + 9878f93):
- "For genotype / marker matrices (`.ped` + `.map` …) … emit ONE `observed_variables` row of type 'SNP genotype call' … Do NOT emit one OV per marker" → both emitted exactly 1 SNP OV.
- "for every entry in the study JSON's `observed_variables` array, you MUST emit at least one corresponding row … with `narrative_variableId` set" → both emitted 5 passthrough rows with all 5 narrative variableIds set.

Direct line-of-evidence: hardened codex's agent script literally implements the passthrough loop `for v in study['observed_variables']: ... 'narrative_variableId':v['variableId']` — see JSONL item #18 (the python build script).

## F. Attribution verdict

| Outcome | Skill (P4/P5) | Model | Random/noise |
|---|---:|---:|---:|
| SNP OV count: 85 → 1 (prior_codex → hardened_codex) | **95%** | 5% | 0% |
| SNP OV count: 1 (cc_opus) | 80% | 20% | 0% |
| Narrative passthrough 5/5 set in hardened (both) | **90%** | 10% | 0% |
| hardened_codex BMs = 3,400 (vs cc_opus 118) | 30% | **65%** | 5% |

Evidence trail:
- The SNP-OV collapse is unambiguously skill-driven: the exact pattern P4 forbids (`for marker in selected: add_ov(...)`) is in prior_codex's script; that pattern is GONE in hardened_codex's script. Same model, same study, same input. The only delta is the skill text.
- The narrative passthrough is also unambiguously skill-driven: prior 0/86, hardened 5/5 in both runs. The skill change is the only relevant input.
- The 3,400-BM gap between hardened_codex (3,400) and hardened_cc_opus (118) is **NOT a P4/P5 regression**. Both ran the same skill. The difference is model behaviour: codex obeyed the post-hardening "Non-tabular supplemental files" section literally — "A FASTA alignment of N haplotypes → N biological_materials rows" — and emitted 2,846 BMs from `Gene_sequences.zip`'s MEGA `.meg` alignment files plus 436 from `NJ.zip`'s MEGA alignments, in addition to the 118 PLINK accessions. cc_opus chose to scope BMs to the PLINK file only and treated MEGA haplotype labels as out-of-scope. Both are defensible readings of the hardened skill, but codex's literal "N haplotypes → N BMs" is the rule-as-written.

## G. Recommendation

1. **The SNP over-decomposition fix landed.** P4 worked on both hardened runs. Confirmed 1 SNP OV (vs 85 prior). No further skill work needed on the OV-vs-observation axis for genotype matrices.

2. **P5 worked at the LLM stage but the field is dropped at skeleton-merge.** Both hardened runs set `narrative_variableId` on 5/N OVs in `*_llm_file_enrichment.json`, but `*_skeleton.json` shows `narrative_variableId: null` for ALL OVs. The skeleton DOES use the field internally — `alignment_method == "exact_match"` is set on exactly the 5 OVs that had narrative_variableId set — but then nulls the source field. This is a `skeleton.py` serialization issue, not a P5 prompt regression. Fix: preserve `narrative_variableId` through the OV merge in `code/pipeline/skeleton.py` (or `harness/pipeline/`). Controller's "5/11 set via P16+harness" smoke read likely came from a different field (alignment_method).

3. **Codex's 3,400-BM over-emission needs a P4-style clarifier targeting MEGA alignments.** The skill currently says "A FASTA alignment of N haplotypes → N biological_materials rows" — codex did exactly that, but for suarez those 2,846 + 436 MEGA-alignment haplotype labels are largely DUPLICATES of the 118 PLINK accessions (under different naming conventions) and small synthetic taxon labels for tree internal use, not new biological material. A `linkage_notes` rule or a clarifier like *"if MEGA haplotype labels overlap (by substring or stripped suffix) with the canonical accession set already emitted from a PLINK/VCF source, dedupe to the canonical set"* would have cut codex's BMs from 3,400 to ~118.

4. **No synthetic IDs needed for suarez** (P9 check): the `.ped` file directly provides 118 individual IDs (ALAA20-1_DNA121, ALSC1-4_DNA406, …). Both hardened runs used those IDs verbatim. No `<docId>_BM_NNNN` synthetic IDs were emitted.

5. **P11 (data_files dedupe) worked.** Hardened cc_opus 20, hardened codex 8 — both below the 44-figure cap implied by the spec. Note though that hardened cc_opus *added* data_files compared to prior codex (20 vs 6) — that's not a regression, it's correctly emitting one data_files row per README file. Acceptable.

Status: **DONE_WITH_CONCERNS**

Concerns:
- (a) `narrative_variableId` is being dropped at the skeleton-merge step (item 2 above). This is a real downstream loss even though P5 fired correctly.
- (b) codex's 3,400-BM count on hardened indicates the haplotype-alignment rule needs a dedupe clarifier — otherwise multi-file studies will keep tripling BM/sample counts.
