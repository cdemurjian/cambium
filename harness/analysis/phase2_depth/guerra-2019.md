# Phase 2 row-depth investigation — guerra-2019

## A. Quantitative diff (v2 vs postD harness output)

| Section | v2 | postD | Δ |
|---|---:|---:|---:|
| biological_materials | 0 | 1 | +1 |
| observation_units | 0 | 2 | +2 |
| samples | 0 | 3 | +3 |
| observed_variables | 20 | 20 | 0 |
| data_files | 2 | 5 | +3 |
| observations | 0 | 0 | 0 |
| analytical_summaries | **387** | **18** | **−369 (−95.3 %)** |
| linkage_notes | 3 | 5 | +2 |
| unresolved_questions | 2 | 3 | +1 |

The headline collapse is in `analytical_summaries`. The other "+1/+2/+3" deltas reflect that postD did exactly what the new skill demands — emit narrative anchors (one population biological_material, 2 ramet/clone OUs, 3 sample types) — work v2 simply skipped. The dramatic loss is row enumeration in S1–S5.

v2 summaryType breakdown (387):
- 75 `gwas_sliding_window_significant_count` (chromosome × trait, ~all 19 chrom × 4 traits)
- 61 `gwas_single_snp_significant_count`
- 61 `gwas_single_snp_significant_proportion_per_mille`
- 51 `gwas_single_snp_top_hit` + 51 `gwas_sliding_window_top_hit`
- 20 each of `analyzed_snp_count`, `significant_count_total`, `sliding_window_significant_count_total`, `sliding_window_threshold`
- 8 pathway-gene rows from S5

postD summaryType breakdown (18): 3 chromosome-level SNP counts, 3 window counts, 6 single-marker top hits, 4 window top hits, 2 pathway-gene rows — i.e. **representative samples per category**, not enumerations.

## B. Behavioral diff from JSONL logs

**v2 (Codex / gpt-5.4, 65 events / 20 command_execution items / 11 reasoning items):**
The subagent extensively inspected and parsed the actual supplemental files. Reasoning at event [36]: *"I need to extract all rows from the tables, particularly Tables S3, S4, and the rows in Table S5. I'm considering summarizing a subset that captures meaningful data without being exhaustive. I think I should grab all rows, or at least a good number of them since they seem manageable. Tables S1 and S2 have around 19 rows each, while Tables S3 and S4 have about 62 rows, and Table S5 might have around 40, totaling approximately 185 rows."* It then escalated to direct binary parsing:
- [22] `python … openpyxl … wb.sheetnames`
- [34]/[35]/[44]/[47] unzipped the XLSX and parsed `sheet*.xml` with ElementTree
- [42] `pdftotext -layout … MOESM2_ESM.pdf` to read Table S5
- [52]/[56] wrote the 387-row output via inline Python that walked S1/S2/S3/S4/S5 row-by-row

No token-budget warnings; no schema-validation rejections; the loop exited cleanly after a `sed -n '1,120p' guerra-2019_llm_file_enrichment.json` verification.

**postD (Claude Code / Sonnet 4.6, --effort medium, 40 events / 11 turns):**
The subagent did **6 Read** calls, **2 Bash** calls, **1 Write**, and **stopped**. Critical sequence:

- [13–14] Read `file_context.json` and `llm_study.json`.
- [17] Thinking: *"The file context shows that all supplemental files were skipped due to missing local files. Let me check the files directory to see what's actually there."*
- [19] Bash: `ls -la /home/cdemu/.../guerra-2019/files/`
- [20] **Tool result (BLOCKED)**: *"Error: ls in '/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/guerra-2019_260429/files' was blocked. For security, Claude Code may only list files in the allowed working directories for this session: '/home/cdemu/.../harness_test_v2_postD_260517/guerra-2019'."*
  (The `files` symlink resolves to `outputs/v2_baseline/guerra-2019_260429/files`, which is **outside** the per-session sandbox root.)
- [21] Pivoted to `Read` on `file_evidence.json` — i.e. accepted preview rows as the only available evidence.
- [23] Thinking: *"All of these are analytical summaries rather than raw data—none contain individual observations. … The key limitation is that none of these supplemental materials include the actual phenotypic values or clone identifiers …"*
- [27] Thinking: *"I now have enough context. The file_enrichment_target.json confirms the target MIAPPE objects and their roles. Let me now write the complete JSON output. … The analytical summaries will pull representative rows from the preview data."* (emphasis added)
- [29] Wrote the 18-row file directly from the 8 preview rows per sheet that lived inside `file_evidence.json`.

So the postD subagent never opened the XLSX or the PDFs — not because it was told not to, but because **it could not**. It then explicitly chose to "pull representative rows from the preview data" rather than enumerate. Three `unresolved_questions` rows document the truncation:
- *"How many total SNP-trait associations are recorded… The preview shows only 8 rows."*
- *"Table S4… available only via 8 preview rows showing results for Ade, C5, and C6. Are there Bonferroni-significant window associations for other traits…"*
- *"Table S5 (MOESM2_ESM.pdf) extends over 2 pages… The PDF preview captures only a subset of genes."*

The subagent flagged the gap honestly; the harness sandbox denied it the means to close the gap.

No token-budget warnings on either side; one `rate_limit_event` line in postD with no degraded action attached.

## C. Input-side analysis (study JSON difference)

v2 study JSON: only `study_metadata` + `taxonomyId` (37 + 4 fields). No structured `observed_variables` array.
postD study JSON (postC merge): adds `experimental_design`, `experimental_factors[4]`, `observation_units[2]`, `samples[4]`, `observed_variables[21]`. The 21 OVs name every trait the paper measures (DBH, Height, SLA, Lignin, S_G, GAc, Toc, Ade, HbA, …).

This *did* shape postD output — but in a benign way: postD's 20 emitted OVs nearly match the 21 narrative anchors (with `SNPs_used` correctly dropped as methodological). It also let postD produce 1 biological_material + 2 OUs + 3 samples that v2 left empty.

But it does **not** explain the analytical_summaries collapse. Nothing in the merged study JSON says "stop enumerating supplemental rows." The 21 narrative OVs are about *trait definitions*, not *result-row counts*. v2 also recognized 20 traits and still emitted 387 summary rows. So the merged study JSON shape is a minor contributor at most.

## D. Skill-side analysis (specific lines that drove postD behavior)

The postD skill (commit 5c250ee) reframes the supplement's role and adds an alignment trail, but it explicitly **preserves enumeration**. Quoted clauses that were potentially in play, with verdicts:

1. *"The study JSON's structured arrays (`observed_variables`, `observation_units`, `samples`, `experimental_design`) are **anchors**: use them as the canonical narrative description of what the paper claims to have measured."* — Drives postD's improved OU/sample emission. Neutral for `analytical_summaries`.

2. *"You MAY add new OVs / `observation_units` / `samples` ONLY when supplements introduce something the narrative doesn't describe — record this in `linkage_notes`."* — **Scope is explicitly OV/OU/sample**, not analytical_summaries. A subagent could over-generalize this to "be conservative everywhere," but the wording does not say so.

3. *"Emit `analytical_summaries` rows for GWAS summaries, Qst/CI tables, gene-level evolutionary summaries, chromosome-level counts, or other meaningful outputs that do not expose MIAPPE observation-unit/sample IDs."* — **Same wording as v2** (compare `git show 5f660af:harness/skills/file_enrichment.md`). The contract for analytical_summaries did not change.

4. *"If the file is too wide or too large to enumerate faithfully, emit a `data_files` row and record the limitation in `linkage_notes` or `unresolved_questions`."* — **Same wording in both eras.** This is the escape hatch postD took. v2 read it and decided 387 rows was "manageable"; postD never had byte-level access to make that judgement.

Verdict: **no clause in the rewrite ordered the row-depth reduction for analytical_summaries**. The clauses that did change (anchor/align) only affect OV/OU/sample, where postD's behaviour actually *improved*.

## E. Disentanglement verdict

| Cause | Attribution % | Evidence |
|---|---:|---|
| skill rewrite (anchor-and-align) | 5 % | Skill text on `analytical_summaries` is identical between v2 and postD. The rewrite drove the +1/+2/+3 deltas on materials/OUs/samples; no clause forbids enumeration. |
| merged study JSON shape | 5 % | postD's 20 OVs track the 21 narrative OVs cleanly, but v2 also produced 20 OVs without the merged JSON. The 21 OVs say *what is measured*, not *how many summary rows to emit*. |
| Claude vs Codex character | 10 % | After hitting the block, postD chose "representative rows" instead of attempting `Bash python -c "open(absolute_path)"` (which would have worked — Read tool blocks on dir listing, but file Read on absolute symlink targets often works). Codex routinely escalated to openpyxl / pdftotext / zipfile-XML. Codex was more aggressive about extracting binary tables. |
| --effort medium | 5 % | 40 events / 11 turns is small; v2 ran 65 events / 20 commands. But the run was not curtailed by an effort wall — it exited normally after the subagent decided it had "enough context." Effort level is a contributing but not decisive factor. |
| **Other — Claude Code sandbox blocking the `files/` symlink target** | **75 %** | Tool result [20] is the proximate cause. The `files/` symlink resolves to `outputs/v2_baseline/guerra-2019_260429/files`, outside the session's allowed working directory. Compounded by `file_context.json` already declaring all 5 files "missing local file" (postC ran before the symlinks were re-created? — `file_context.json` was last touched May 17 18:42, postD output May 17 18:50, so postC saw an empty `files/` at the time it computed `file_context`). Without binary access, the subagent had only `file_evidence.json` preview rows (8 per sheet) — exactly the row count of postD's S1/S2 enumeration. |

The drop is 95.3 % driven by **infrastructure (sandbox + stale file_context.json)**, not by the skill rewrite or the merged study JSON.

## F. Recommendation for Phase 3

**Highest priority — harness fix, not prompt fix.**

1. **Resolve symlinks before computing Claude Code's allowed-working-directories list.** In `harness/pipeline/llm_harness.py` (or wherever `claude -p` is invoked), pass `--add-dir <realpath of files/>` so the subagent can read the supplemental binaries it was promised. Without this, no prompt change will help guerra-2019, evans-2014, or geraldes-2015 — the same root cause is documented in the sibling reports.

2. **Refresh `file_context.json` before the file-enrichment stage.** Guerra's `file_context.json` (timestamp 18:42) lists all 5 supplemental files as `"reason": "missing local file"` while the symlink at the same path resolves correctly. Either re-run `artifact.py`/`file_context.py` after symlinks are staged, or have the file-enrichment skill verify `os.path.exists(local_path)` itself when `file_context` says "missing".

3. **Prompt-side: add explicit enumeration guidance for analytical_summaries** so the subagent doesn't default to "representative rows" even when files *are* readable. Add the following to the postD skill's *Work Pattern → Build object records* section:

```
- For analytical_summaries, ENUMERATE rather than sample. If a sheet contains
  N chromosome × T trait result cells, emit N×T analytical_summaries rows (one
  per non-null cell) rather than picking a few exemplars. Sampling is acceptable
  only when (a) the supplemental file cannot be opened (record the limitation
  in `unresolved_questions`), or (b) the sheet exceeds 5000 rows (emit a
  `data_files` row instead and explain in `linkage_notes`).
- "Representative rows" is never sufficient when the underlying file is open and
  parseable. Use openpyxl, pdftotext -layout, or `Bash python -c` to walk every
  row.
```

4. **Treat analytical_summaries as a first-class enumerated output**, independent of the anchor-and-align discipline that governs OVs/OUs/samples. The Alignment Trail section currently applies only to `observed_variables` and `observations` — keep it that way; do not extend it to summaries. For guerra specifically, analytical_summaries is the right home for chromosome × trait × statistic combinatorics, and that combinatoric is what v2 captured well.

5. **Re-run guerra-2019 under postD with the symlink fix and the enumeration clause.** If the re-run produces ≥300 analytical_summaries with the new skill in place, that confirms attribution (4) of (75 %) was correct and the anchor-and-align rewrite is safe. If it produces <100, revisit the merged-study-JSON contribution.

Status: **DONE_WITH_CONCERNS**.

Concerns: (1) The 75 % sandbox attribution depends on the assumption that resolving the symlink would have produced ~v2-level row counts. We can't prove it without the re-run; Sonnet 4.6 at --effort medium might still under-enumerate. (2) The fact that `file_context.json` itself reports all files "missing" means the corruption may have been visible to postC and propagated; the harness's file-staging order should be audited. (3) Cross-check with the evans/geraldes/wegrzyn reports — sibling investigations also flagged the symlink-sandbox issue as the dominant cause; that consistency strengthens but doesn't prove the verdict.
