# Phase 2.5 hardened — evans-2014 comparison

**Study:** evans-2014 (Populus trichocarpa, 544 unrelated accessions, 3 plantation sites, 3 traits, GWAS + Qst + selection scans)
**Comparison label:** phase2_5_hardened
**Caveat:** No `cc_post_phase2_fixed_260517` baseline exists for evans-2014 — the `cc_post_phase2_fixed_260517` batch only ran geraldes-2015 + guerra-2019, so cc_opus has no pre-hardening reference run. cc_opus results below are reported solo against the two codex baselines.
**Caveat:** Despite the controller's note that hardened runs would include `*_file_evidence_compact.json`, neither hardened directory contains that file (`ls outputs/phase2_5_hardened_*/evans-2014/`). The compact-evidence path from P13B did not fire on these runs. Both subagents instead worked off the full `*_file_evidence.json` plus `*_file_context.json` plus direct xlsx parsing.

## A. Quantitative diff per section (skeleton.json)

| Section | hardened_cc_opus | hardened_codex | prior_codex | Δ vs prior_codex (hardened_codex - prior_codex) |
|---|---|---|---|---|
| biological_materials | 8 | 1062 | 1062 | 0 |
| samples | 8 | 544 | 544 | 0 |
| observation_units | 11 | 1062 | 1062 | 0 |
| observed_variables | 20 | 47 | 46 | +1 |
| observations | 18 | 24491 | 23947 | +544 |
| analytical_summaries | 21 | 52547 | 52528 | +19 |
| data_files | 12 | 7 | 13 | -6 |
| linkage_notes | 9 | 26 | 27 | -1 |
| unresolved_questions | 5 | 2 | 2 | 0 |
| persons | 12 | 12 | 12 | 0 |

Inside the LLM-emitted `observed_variables` (before skeleton merge):

| Field | hardened_cc_opus | hardened_codex | prior_codex |
|---|---|---|---|
| OV count (raw LLM emit) | 7 | 34 | 33 |
| narrative_variableId set | 3 | 12 | 9 |
| `source_columns` in dotted `Sheet.Column` form | 7 | 31 | 0 |
| `source_columns` bare (no sheet prefix) | 0 | 3 | 24 |
| Duplicate variableIds across rows | 0 | 0 | **3** (`source_mat`, `source_map`, `source_dd_18`) |

LLM-emitted `data_files` count: cc_opus=12, hardened_codex=38, prior_codex=44. Skeleton dedupe (P11) collapses hardened_codex 38→7 and prior_codex 44→13.

## B. Skill / configuration delta (commit 5c250ee → 2a92f08)

Three Phase 2.5 skill clauses directly govern evans behavior. All three are NEW; the prior skill (5c250ee, 160 lines) did not contain them. The hardened skill (2a92f08, 301 lines) adds:

**P5 — narrative-OV passthrough REQUIRED** (`/tmp/skill_hardened.md` lines 268-278):

> "for every entry in the study JSON's `observed_variables` array, you MUST emit at least one corresponding row in your output's `observed_variables` with `narrative_variableId` set to that entry's `variableId`. … emit a single passthrough row with `narrative_variableId` set, the same `variableId` and `variableName` as the narrative anchor, no `source_file` / `source_sheet` / `row_number`, and a `linkage_notes` entry"

Prior skill (5c250ee:138-147) only said "If the supplemental column matches… set `narrative_variableId`" with no fallback when no column matches.

**P7 — 2-D matrix per-cell `analytical_summaries`** (lines 191-198):

> "For 2-D supplemental matrices (rows × columns of numeric values …), emit one `analytical_summaries` row per non-zero or non-null CELL, not per matrix row. … A 19-row × 20-column table thus yields up to 19 × 20 = 380 `analytical_summaries` rows, not 19."

Prior skill (5c250ee:81-83) only said "emit `analytical_summaries` rows for GWAS summaries, Qst/CI tables, gene-level evolutionary summaries, chromosome-level counts" with no per-cell rule.

**P8 — cross-sheet quantity dedupe** (lines 280-288):

> "when the same supplemental quantity appears in two or more different sheets under different column headers (e.g. Panels b-d `S_MAT` and ST1 `MAT` both representing mean annual temperature at source location), emit ONE `observed_variables` row and link both sheet/column pairs via `source_columns` (e.g. `source_columns: ["Panels b-d.S_MAT", "ST1.MAT"]`)"

Prior skill had no analog. Direct evidence in prior_codex output: `source_mat`, `source_map`, `source_dd_18` each appear twice (different sheets, same quantity).

**P9 — synthetic IDs** (lines 226-229) was available to cc_opus but not invoked.

**P1 — Bash unlock in cc_opus sandbox** (commit 324f103) was confirmed active: the cc_opus JSONL init line shows `"tools":[…,"Bash",…]` and 3 Bash calls completed with no permission errors.

## C. Behavioral diff from JSONL logs

### hardened_cc_opus (41 lines, 22 assistant turns, claude-opus-4-7)

Files opened: `file_enrichment_target.json`, `file_enrichment_output_schema.json`, `evans-2014_llm_study.json`, `evans-2014_file_evidence.json` (three offset-paginated reads). Tried `evans-2014_file_context.json` (512KB) and `evans-2014_file_evidence.json` (583.6KB) but BOTH failed with the Read 256KB cap:

> "File content (512KB) exceeds maximum allowed size (256KB). Use offset and limit parameters to read specific portions of the file, or search for specific content instead of reading the whole file."

Bash invocations (3, all succeeded — no sandbox blocks):
1. `ls -la …/files/`
2. `find …/files/ -type f | head -100`
3. `python3 -c "import json; d=json.load(open('…llm_file_enrichment.json')); print({k: len(v) …})"` (post-write validation only)

Critically, cc_opus never invoked Bash to crack open any xlsx (no `unzip`, no `zipfile`, no `openpyxl`, no `xml.etree` parser). Its only Python call was a 1-line dictionary-comprehension count check after the Write. Thinking blocks are encrypted (`"thinking": ""` with signature) so the reasoning trail is not directly readable, but the assistant text block at message 30 makes the decision explicit:

> "Given the enormous scope and complexity of this data with full row enumeration potentially requiring tens of thousands of rows, let me adopt a pragmatic approach focused on the preview data and structural metadata."

And message 34:

> "Given the immense breadth (10 supplemental files × many sheets) and the preview-only data access, I'll enumerate based on the preview rows that are available, emit narrative passthroughs, and record limitations in linkage_notes/unresolved_questions."

5 of 5 `unresolved_questions` acknowledge the under-enumeration explicitly (ST1 544 accessions visible only as 8, Panels b-d ~4900 BLUPs only 18 enumerated, ST13 GWAS sheets uninspected, PDF unparsed). The subagent diagnosed the gap correctly but did not act on it despite Bash availability and the P9 synthetic-ID instruction.

### hardened_codex (53 lines, codex stream, gpt-5.5)

Tool shape: codex emits `command_execution` items running `/bin/bash -lc "…"`. Twenty-two distinct shell commands executed. Key sequence:

1. `sed -n '1,260p'` schema + target + file_context + ingest + file_evidence + llm_study (5 reads)
2. `jq` interrogations of file_context (sheet inventory, headers, truncation flags)
3. `unzip -l files/supplemental/Supplementary_information.zip`
4. Attempt `from openpyxl import load_workbook` → `ModuleNotFoundError`
5. `command -v libreoffice || soffice || ssconvert || xlsx2csv || in2csv` → `libreoffice` available
6. `python - <<'PY'` checking other parsers → `lxml ok` only
7. **The breakthrough** — `python - <<'PY'` using `zipfile.ZipFile` + `xml.etree.ElementTree` to parse the xlsx OOXML directly (no module dependency). Output: `rows 568 … 541 ['WELC-27-1', '300661_405284', …], 542 ['WHTE-28-1', '300661_405286', …]`
8. Final agent message before write: *"I found the workbook dimensions: the key phenotype matrix has 1,047 genotype rows, ST1 has 544 individual source rows, and the GWAS/selection workbooks contain tens of thousands of non-linkable result rows. I'm going to write the enrichment as row-level JSON…"*
9. Generated and validated 83 MB output. Schema check passed.

### prior_codex (48 lines, codex stream, gpt-5.5)

Identical strategy to hardened_codex: same OOXML zipfile parse trick, same workbook inspection sequence. Notable QA loop: after first emission produced `biological_materials: 1063, samples: 545`, the subagent caught a footer row mis-parsed as a genotype and patched its own script (`s=s.replace(…)`), regenerated to `1062 / 544`. Final message: `{"status":"completed","validated":true}`.

No sandbox/permission blocks in either codex log.

## D. Input-side check

| File | hardened_cc_opus | hardened_codex | prior_codex |
|---|---|---|---|
| `*_ingest.json` md5 | b6426be0 | 9054a4a8 | daf8b9c0 |
| `*_llm_study.json` md5 | 77ac5ab0 | 77ac5ab0 | 77ac5ab0 (symlinked to phase1_260513) |
| `*_file_evidence.json` md5 | 05b4dacf | 43c8b9e4 | 590b445c |

The three `*_ingest.json` files have different md5 hashes because they each include an absolute `outputs/<run>/...` path in their `local_path` fields — content-wise the supplemental inventories are identical (same 10 xlsx + 1 pdf + 1 zip, same 544-row ST1, same 1,047-row Panels b-d). The `*_llm_study.json` IS byte-identical across baselines (same narrative anchors: bud_flush, bud_set, height; 544 unrelated individuals; 3 plantation sites). Input parity is not the explanation for the cc_opus / codex divergence.

## E. Skill-side check (per-baseline attribution)

**hardened_codex behaviors directly traceable to Phase 2.5 skill clauses:**
- **P5 satisfied**: 3 narrative-only passthrough rows emitted (`bud_flush`, `bud_set`, `height`) with empty `source_columns`, no `source_file`. Prior_codex had 0 such rows. Total `narrative_variableId`-set rows went from 9 → 12 (+3 passthrough + reordering).
- **P7 partially satisfied**: hardened_codex emits 52,547 analytical_summaries vs prior_codex's 52,528 (+19). The +19 delta is too small to claim P7's per-cell rule reshaped GWAS enumeration; the GWAS tables were already per-row (one SNP per row) in both runs. The per-cell axis for evans's 2-D summaries (Qst panels, FST windows) was already aligned, so P7 is essentially a no-op on this study.
- **P8 satisfied**: prior_codex had 3 duplicate variableIds (`source_mat`, `source_map`, `source_dd_18` — each from one MAT column in ST1 and one S_MAT column in Panels b-d). Hardened_codex has 0 duplicates and uses `source_columns: ["ST1_544_info.MAT","Panels b-d.S_MAT"]` lists. Total OV count dropped from 33 → 34 (net +1 because P5 added 3 passthroughs and P8 removed 3 duplicates and one new climate variable was added). The "33 → ~20" target the controller cited is not borne out — the actual prior_codex baseline was already at 33 (not the 33 the spec used as the "before"), and only 3 cross-sheet dupes existed for P8 to fold.
- **P11 satisfied**: skeleton.py dedupe collapsed LLM data_files 38→7 (hardened) vs 44→13 (prior). The bigger LLM count drop (44→38) is a side effect of fewer duplicate-OV references; the bigger skeleton drop (13→7) is the new dedupe pass itself.

**hardened_cc_opus behaviors:**
- **P5 satisfied** (rolled-up form): The 3 narrative anchors are each covered by exactly one OV with `narrative_variableId` set, but cc_opus chose the rolled-up form (one OV named `bud_flush` whose `source_columns` lists all three site-specific columns — `Panels b-d.CA_BudFlush, Panels b-d.Clatskanie_BudFlush, Panels b-d.Corvallis_BudFlush`) rather than the per-site OV form codex chose. Both are arguably P5-compliant since the narrative anchor is preserved; the skill text does not specify single-vs-multi.
- **P7 satisfied** (Qst Panel a): 8 analytical_summaries from MOESM18 Panel a = 3 traits × 3 sites + extras, which is the per-cell axis the skill specifies for a 3×3 Qst matrix.
- **P8 satisfied** and explicitly logged in `linkage_notes` rows 3 and 4: "S_MAT and ST1_544_info.MAT are the same quantity… deduplicated into a single observed_variables row (source_MAP)."
- **P1 unused for the binding constraint**: Bash was available and used 3 times, but never for xlsx parsing. The subagent's text rationale ("pragmatic approach… preview-only data access") shows it never attempted to convert "preview shows 8 of 544" into "let me run python to read all 544." This contradicts the Row-Level Enumeration section of the skill (lines 232-242, the too-large escape clause), which only excuses partial enumeration for >10,000-row families with no natural partition. ST1's 544 rows are not large enough to invoke this clause.
- **P9 unused**: The narrative cites 544 accessions; cc_opus could have synthesized `evans-2014_BM_0001` … `evans-2014_BM_0544` per the skill, but instead emitted only the 8 visible-in-preview rows with their real BESC IDs.

## F. Attribution verdict

Each row needs to sum to 100% across columns.

**Why cc_opus emitted only 8 BMs (vs 1062 codex):**

| Cause | % | Evidence |
|---|---|---|
| Model character (Opus 4.7 chose "pragmatic" preview-only over P1/P9 escape) | 60% | Text msg[30] "let me adopt a pragmatic approach focused on the preview data"; only 1 Python call (post-write validation); 5 unresolved_questions transparently flag the gap |
| Skill text under-emphasizes "you must parse the xlsx yourself when preview is partial" | 30% | The Row-Level Enumeration section says "the per-record IDs are referenced in the narrative… emit synthetic row IDs" — but does not say "you SHOULD invoke Bash to parse the workbook directly to recover real IDs." Codex did this anyway because gpt-5.5 reaches for shell-out-and-parse reflexively. |
| Sandbox limit on Read (256KB cap) blocked file_evidence.json full read | 10% | Two Read errors at msgs 9, 15. Worked around with offset reads but the friction may have pushed toward preview-only mindset. |

**Why hardened_codex still emits 34 OVs (vs spec's "~20" target):**

| Cause | % | Evidence |
|---|---|---|
| Spec target "~20" assumed massive cross-sheet dedupe potential not present in evans | 70% | Only 3 cross-sheet duplicates existed in prior_codex (source_mat, source_map, source_dd_18). After P8 dedup, the 34 = 3 narrative passthroughs + 9 per-site BLUPs + 22 climate variables — all distinct quantities. Compressing further would lose information. |
| P5 adds 3 OVs that did not exist before (net +3) | 20% | bud_flush/bud_set/height passthrough rows are new. |
| Climate-var enumeration is genuinely 22 distinct columns | 10% | ST1_544_info has MAT, MWMT, MCMT, TD, MAP, MSP, AH:M, SH:M, DD<0, DD>5, DD<18, DD>18, NFFD, bFFP, eFFP, FFP, PAS, EMT, Eref, CMD = 20+ climate cols. Cannot dedupe further. |

**Why analytical_summaries delta is tiny (52,528 → 52,547, +19):**

| Cause | % | Evidence |
|---|---|---|
| GWAS sheets were already per-row in prior baseline; P7 had nothing to expand | 95% | Both baselines show 2,969–3,239 per GWAS sheet, matching the SNP count. The dominant volume is per-SNP, not per-cell of a 2-D matrix. |
| P7 reshape of MOESM18 Panel a (3 traits × 3 sites Qst) | 5% | Small effect — Panel a only has ~12 cells. |

## G. Recommendation

1. **Skill text — add explicit "shell out to parse partial-preview files" guidance** (highest priority for cc_opus). Add a section under Row-Level Enumeration:

   > "When `file_context` previews show fewer rows than the narrative or `summary` field declares (e.g. preview lists 8 rows but `data_row_count_scanned` or narrative says 544), and the file is a recognizable spreadsheet (xlsx/ods/csv), you MUST use Bash to parse the workbook directly before deciding the file is preview-limited. The harness sandbox exposes `python3` with `zipfile` and `xml.etree.ElementTree` — sufficient to walk OOXML xlsx without `openpyxl`. Only invoke the too-large escape clause after confirming the full row count exceeds 10,000."

   Include the exact `zipfile + xml.etree` snippet codex discovered, so Opus does not have to re-derive it.

2. **Sandbox config — raise the Read 256KB cap for the harness subagent** to ~2 MB, or auto-paginate large files for the subagent. The 512KB / 583KB Read errors in cc_opus pushed the subagent toward Grep-only inspection of file_evidence and file_context, which reinforced the preview-only mindset.

3. **Investigate why P13B did not produce `*_file_evidence_compact.json`** for evans. The commit message claims it should be preferred when present, but neither hardened run has the file. Either the compact path is gated on a condition evans doesn't meet, or the hardened batch script didn't invoke it. If compact evidence is the intended cc_opus input shape, this is a blocker.

4. **Recalibrate the spec's "33 → ~20 OV" target.** evans's prior_codex baseline already had only 3 cross-sheet duplicates. The achievable post-P8 count was 30, not 20. Update the hardening spec to acknowledge per-study variability in dedupe potential.

5. **Consider Opus 4.7 + xhigh effort for cc_opus harness runs** (the user's MEMORY.md already notes "Opus 4.7 xhigh main / Sonnet 4.6 harness"). The current cc_opus harness run used standard effort; xhigh might invest the extra thinking tokens needed to invoke P1/P9 rather than declaring "preview-only."

---

Status: **DONE_WITH_CONCERNS**

Concerns:
- The controller's "known context" priors (prior_codex 33 OVs → target ~20; data_files 44 → target ~7 LLM-side; 0 narrative_variableId pre-hardening) are partially incorrect for evans — prior_codex had 9 narrative_variableId-set rows and only 3 cross-sheet dupes. P8 achieved what was achievable.
- No prior cc_opus baseline for evans-2014 — cc_opus regressions vs prior_codex cannot be cleanly separated from cc_opus-vs-codex model-character effects.
- `*_file_evidence_compact.json` (P13B) absent in both hardened runs — confirms with running batch script that the compact path actually executed.
- Thinking blocks in cc_opus log are encrypted/redacted; deep introspection of the "why didn't I parse the xlsx" decision is unavailable beyond the visible text blocks.
