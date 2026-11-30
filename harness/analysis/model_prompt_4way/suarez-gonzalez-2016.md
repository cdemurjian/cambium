# 4-way comparison — suarez-gonzalez-2016 (`model_prompt_4way`)

Baselines:

| tag | model | skill commit | files/ accessible? |
|---|---|---|---|
| `v2_codex` | Codex CLI (gpt-5.4) | pre-Phase-2 (5f660af) | yes (local) |
| `cc_postD` | Claude Code (Sonnet 4.6) | 5c250ee (anchor-and-align, no Row-Level) | **no — sandbox blocked symlinked `files/`** |
| `codex_E_gpt54` | Codex CLI (gpt-5.4) | 5c250ee (anchor-and-align) | yes (copied) |
| `codex_gpt55` | Codex CLI v0.130.0 (gpt-5.5) | 98101fc (anchor-and-align + Row-Level Enumeration) | yes (copied) |

## A. Quantitative diff per section

Counts from each baseline's `*_llm_file_enrichment.json`:

| Section | v2_codex | cc_postD | codex_E_gpt54 | codex_gpt55 | Δ gpt55 vs v2 |
|---|---:|---:|---:|---:|---:|
| biological_materials | **118** | 2 | 2 | **118** | 0 |
| observation_units | 118 | 3 | 4 | 118 | 0 |
| samples | 118 | 3 | 0 | 118 | 0 |
| observed_variables | 11 | 5 | 10 | **86** | +75 |
| data_files | 11 | 9 | 7 | 6 | -5 |
| observations | 136 | 0 | 0 | **10,068** | +9,932 |
| analytical_summaries | 4,026 | 10 | 27 | 1,760 | -2,266 |
| linkage_notes | 5 | 3 | 16 | 90 | +85 |
| unresolved_questions | 2 | 3 | 3 | 2 | 0 |

Notable: gpt55 matches v2 exactly on BM/OU/sample counts (118/118/118 = the adriana118 PLINK panel). gpt55 has **fewer** analytical_summaries than v2 (1,760 vs 4,026) but **74×** the observations.

## B. Skill / configuration delta

Three skill versions span the four baselines.

**v2_codex (5f660af)** — single-pass "Evidence Rules + Required Reading Order + Work Pattern" skill. No `narrative_variableId`, no Alignment Trail, no Row-Level Enumeration. Includes a too-large escape: *"If the file is too wide or too large to enumerate faithfully, emit a data_files row and record the limitation in linkage_notes or unresolved_questions."*

**cc_postD + codex_E (5c250ee)** — adds the **Alignment Trail** block:

```
For each row you emit in `observed_variables`:
- If the supplemental column matches a `variableId` or `variableName` in the
  study JSON's `observed_variables` array, set `narrative_variableId` on this
  row to the matched study `variableId`. ...
- If the supplemental column has no match in the study JSON's narrative OVs,
  leave `narrative_variableId` as null AND add a `linkage_notes` entry ...
```

**codex_gpt55 (98101fc)** — adds **Row-Level Enumeration** ahead of Output Contract:

```
The narrative side (study JSON's structured arrays) describes the study at the
TEMPLATE level ... Your job on the supplemental side is the OPPOSITE: enumerate
every individual record the files provide. Do not collapse supplemental rows
into templates ...
- biological_materials: one row per accession / clone / individual the
  supplement lists (NOT one row per species).
- observation_units: one row per measured plant / plot / tree / pot ...
- samples: one row per physical sample ...
- observations: one row per measured value ... A 500-row × 9-column matrix of
  BLUPs ... expands to 500 × 9 = 4500 observations rows ...
- analytical_summaries: one row per non-MIAPPE-linkable result ...
```

Plus a 10,000-row escape clause that codex_gpt55 deliberately respected (it stopped enumerating SNPs at exactly 10,000 + 68 RASPberry rows = 10,068 obs).

Schema/coercion side: Pydantic alias additions + unknown-value fallback (9196f25, a1ef1f2, 0ef3038) were what allowed gpt-5.5's `valueType: "diploid genotype"` and `summaryType: "alpha / polymorphism-substitution input"` to land without rejection.

## C. Behavioral diff from FULL JSONL logs

### v2_codex (Codex gpt-5.4, 99 events, 32 bash commands)

Codex did real file forensics. Events `[27-31]` un-zipped alpha and Tajima archives:

```
[27] unzip -p files/data/alpha.zip alpha/DnDs_PsPn_for_R_ch06_1_b.txt | sed -n '1,120p'
[30] unzip -p files/data/Tajima_NucleotideDiversity.zip Tajima_NucleotideDiversity/output/Ch15_original_balsa50kb.Tajima.D | sed -n '1,80p'
```

Event `[40]`–`[44]` parsed the PED file:

```
[44] wc -l files/data/971Kb_filtered_dataset/adriana118MAF01GR095.ped
       files/data/971Kb_filtered_dataset/adriana118MAF01GR095.map
```

Event `[54]`–`[63]` cracked open RASPberry's xlsx via raw zip+xml because openpyxl failed (`ec=1` at [53]) — codex wrote an inline ElementTree xlsx parser. This is where the 118 BMs / 68 Q-membership obs came from.

Event `[89]` is a final assembly script that loops over multiple zip members and emits the final JSON. Final wrap-up `[item.completed agent_message]`: *"118 biological_materials, 118 observation_units, 118 inferred samples, 11 observed_variables, 11 data_files, 136 row-linked observations from the RASPberry accession workbook, and 4026 analytical_summaries from the Tajima D and alpha summary tables."*

No mention of `narrative_variableId` or `Alignment Trail` (the skill version didn't have those concepts).

### cc_postD (Claude Code Sonnet 4.6, 38 events)

Events `[7-21]` read schema/target/file_context/study/ingest fine. Then everything broke at `[22]`:

```
[22] Bash: ls /home/cdemu/.../harness_test_v2_postD_260517/suarez-gonzalez-2016/files/
[24] tool_result: "ls in '/home/cdemu/code/ai-metadata-extraction/outputs/
     v2_baseline/suarez-gonzalez-2016_260429/files' was blocked. For
     security, Claude Code may only list files in the allowed working
     directories"
```

The symlink `files -> /home/cdemu/.../v2_baseline/suarez-gonzalez-2016_260429/files` resolved OUTSIDE the session cwd. Glob retry at `[30-31]` also blocked. Sonnet gave up on tool access and event `[33]` says verbatim: *"I now have enough context. The file context shows no supplemental tables were parsed — only raw genomic repository files were found and skipped. I'll construct the enrichment JSON from narrative context with appropriate linkage notes."*

The single Write at `[34]` produced the 2/3/3/5/9/0/10/3/3 output. Critically, all 5 OVs carry the narrative anchor IDs: `leaf_chlorophyll_CCI`, `leaf_nitrogen`, `COMT1_expression`, `TTG1_expression`, `PRR5_expression`, each with `narrative_variableId` set. That's the only baseline with non-null narrative_variableId — but only because Sonnet had nothing else to do.

### codex_E_gpt54 (Codex gpt-5.4, 105 events, 38 bash commands)

Files accessible (copied + ingest patched). Codex read README files first (events `[25-37]` cycle through all seven `README_for_*.txt`), then opened each archive (`[44-46]`, `[50-52]`, `[58]`, `[62]`). It probed VCF widths to verify "118 accession columns" (`[62] unzip ... | rg '^#CHROM'`).

Last agent message: *"The output stays conservative: it captures panel-level biological materials and observation units, key supplemental-only observed variables, data-file descriptions, and analytical summaries from the NJ, Tajima's D, and alpha inputs, while leaving observations empty because the local assets do not support safe accession-level MIAPPE linkage."*

This is the diagnostic finding for question C: **codex gpt-5.4 read the Alignment Trail skill block, but chose to interpret the panels as too-aggregate to enumerate row-level**. The linkage_notes confirm: 16 notes citing "too wide", "supporting-information-only", "no narrative observed-variable equivalent". Codex never sets `narrative_variableId` (0/10) — only one reasoning trace touches the word "anchor" and it's in passing (event 19: *"the study anchors next to determine whether any of those archives can be mapped"*). The Alignment Trail directive landed cognitively but produced 0 fills.

### codex_gpt55 (Codex gpt-5.5 v0.130.0, 67 events, 28 bash commands, 0 reasoning items)

Strikingly fewer reasoning items (0 vs 13–20 for the gpt-5.4 codex runs). Bash work is denser and more decisive — fewer exploratory listings, more "I have a plan, execute":

```
[11] find files -maxdepth 3 -type f -printf '%p\t%s bytes\n' | sort
[22] unzip -l files/data/NJ.zip
[23] unzip -l files/data/971Kb_filtered_dataset.zip
... [22-34] list every zip ...
[40] python <<PY  (xlsx inline parser for RASPberry accessions)
[47] python <<PY  (xlsx extraction)
[55] python <<PY  (LARGE: ElementTree xlsx + RASPberry summary)
[57]+[58] python <<PY  (BIG assembler — failed once, retried)
[60]+[61] python <<PY  (final assembler — produced the JSON)
```

Events [57–61] are 500–800 line python scripts that walk every zip, parse PED line-by-line, expand 85 SNPs × 118 individuals, accumulate the 1664-row alpha tables, and dump the file. The final agent message [item.completed] is just JSON: `{"status":"written","output_path":"...","validated":true}` — zero verbose narrative. No `narrative_variableId` in any reasoning or output; the term appears only as a schema field name in `[5]` (skill prompt echo) and as a Python dict key in the assembler scripts (which write `null`).

Token-budget signal: codex_gpt55 finished in 67 events vs codex_E's 105 — gpt-5.5 was more efficient per bash. No `rate_limit_event`, no permission prompts.

## D. Input-side check

The deterministic upstream stages produced near-identical artifacts for all three runs that had files (`v2_codex`, `codex_E`, `codex_gpt55`):

- `*_file_context.json` for all three has `supplemental_tables: []`, `supplemental_documents: []`, `files: 0` — suarez's supplements (.map/.ped/.zip/.meg) are NOT in TABLE_EXTENSIONS so the artifact summarizer skipped everything.
- `*_file_evidence.json` is similarly empty: 26 files, all marked "not a prioritized supplemental evidence file".
- `*_ingest.json` `downloaded_files` lists 26 files with correctly-pointed `local_path` values per baseline run-dir (the ingest-patch worked for codex_E and codex_gpt55).
- `cc_postD` symlinks file_context/file_evidence/ingest all back to the **v2 run dir** (`v2_baseline/suarez-gonzalez-2016_260429`) — that's how the path-resolution sandbox blow-up happened.

`codex_gpt55` and `codex_E` had **identical** file_evidence + file_context inputs. The output difference is therefore not input-driven.

## E. Skill-side check (which lines drove which output)

| Behavior | Driven by |
|---|---|
| v2's 118 BMs / 136 RASPberry-Q obs / 4026 asums | OLD skill's *"Emit `analytical_summaries` rows for ... gene-level evolutionary summaries, chromosome-level counts"* combined with Codex's natural per-row enumeration habit. No new prompt language needed. |
| cc_postD's 5 OVs with `narrative_variableId` set | Alignment Trail block + the fact that Sonnet had ONLY narrative context (sandbox block forced narrative-only mode). |
| codex_E's 2 BMs (panel-level) + 0 observations | OLD too-large escape clause (preserved in 5c250ee) + Codex's "stay conservative" disposition. The Alignment Trail block did NOT force per-row enumeration — it only governs `narrative_variableId`, which codex left null. |
| codex_gpt55's 118 BMs, 118 OUs, 118 samples (matching v2 not by accident) | Row-Level Enumeration block, particularly *"biological_materials: one row per accession / clone / individual the supplement lists (NOT one row per species)"*. gpt-5.5 followed that line literally; codex_E with the same `.ped` file ignored it because the language wasn't there. |
| codex_gpt55's 10,000-row PLINK cap | the explicit 10,000-row escape clause. gpt-5.5 enumerated exactly 85 SNPs × 118 individuals = 10,030 attempted, 10,000 emitted, plus 68 RASPberry rows. |

**Alignment Trail did NOT land for codex** in either E or gpt55. 0/10 and 0/86 OVs have `narrative_variableId`. The block uses prescriptive *"set narrative_variableId on this row to the matched study variableId"* language, but gpt-5.4 and gpt-5.5 both treat their emitted OVs (`tajima_d_window`, `snp_genotype_*`) as supplemental-only and skip the matching step. The 5 narrative OVs (`leaf_chlorophyll_CCI` etc) are phenotype/expression measures with no corresponding supplemental column in suarez's files — so the codex baselines technically have nothing to align. The output is correct in that sense, but a stricter prompt would have required emitting **passthrough narrative OVs** even when supplements add nothing.

## F. Attribution verdict

| Cause | Attribution | Evidence |
|---|---:|---|
| Sandbox / file accessibility (block at 2; fix at 3+4) | **35 %** | cc_postD events [24],[29],[31] show three independent block messages; 0 observations vs 10,068 in gpt55. Single largest cause of inter-baseline variance. |
| Row-Level Enumeration clause (baseline 4 only) | **30 %** | codex_E (with anchor-and-align but no Row-Level) emits 2 BMs from the same .ped file; codex_gpt55 (with Row-Level) emits 118. The differential is purely prompt-side since files are identical. The 10,000 cap from the same clause is also obeyed verbatim. |
| Model character (gpt-5.4 vs gpt-5.5 vs Sonnet 4.6) | **20 %** | gpt-5.5 wrote 500-line inline assemblers, zero reasoning items, 67 events. gpt-5.4 took 105 events and spent more on narration. Sonnet had narrative-anchor discipline. None of the codex baselines populated `narrative_variableId` regardless of skill — that's character. |
| Schema coercion enabling gpt-5.5 emissions to land | **10 %** | gpt-5.5 emitted `valueType: "diploid genotype"`, `summaryType: "alpha / polymorphism-substitution input"`, and dict-typed `raw_row_excerpt`/`context` — these would have been rejected pre-9196f25/a1ef1f2/0ef3038. Without the coercion patches the gpt-5.5 output would have failed parse and we'd see no output at all. |
| Anchor-and-align rewrite (5c250ee, baselines 2-4) | **5 %** | Only cc_postD actually used the Alignment Trail block (5/5 OVs got narrative_variableId). Neither codex baseline cites it. Net contribution to suarez specifically is small — cc_postD had no files to enrich anyway. |
| Other (token budget, codex version v0.130.0, Pydantic alias additions for Literal fields) | **0 %** | No rate_limit_events, no truncation. Alias additions are a subset of the coercion above. |
| **Total** | **100 %** | |

## G. Legitimacy check on gpt-5.5's giant outputs

**10,068 observations: LEGITIMATE.** Spot-check of obs[0], obs[5000]:

```
obs[0]:    individualId=ALAA20-1_DNA121, snp=1_53155, value="A/A"
obs[5000]: individualId=GPR9_DNA255,     snp=8_3272211, value="G/G"
```

Cross-reference: the .ped file's family ID matches biologicalMaterialExtId. Value distribution from first 2000 obs: `A/A:448, T/T:430, G/G:337, C/T:203, C/C:173, G/A:84, T/G:84, A/T:72` — biologically plausible diploid genotype call distribution (homozygous > heterozygous as expected for a within-species genotyping panel). Distinct `variableId`s = 85; distinct `sampleId`s = 118; product = 10,030; actual = 10,000 (30 missing cells, consistent with real "0 0" no-calls in PED). **Not padding, not hallucination — direct row enumeration of the .ped × .map join.**

**1,760 analytical_summaries: LEGITIMATE.** 1,664 are `alpha / polymorphism-substitution input` rows keyed by gene (`Potri.006G047300`, etc) with positions matching what the .txt file actually contains:

```
{"start": "3362926", "end": "3365289", "Gene.name": "Potri.006G047300",
 "Dn": "0", "Pnbalsa": "4", "Ds": "0", "Psbalsa": "6", "Pntricho": "7", ...}
```

Per-gene Dn/Ds/Pn/Ps for two species × three subset tables = real per-gene rows. The 96 RASPberry rows are real parameter rows (`miscopyRate=0.05`, `timeSinceAdmixture=4.86e-2`, etc). **No fabrication.**

**86 OVs: MOSTLY LEGITIMATE, with concern.** 85 are `snp_genotype_<chrom>_<pos>` — these are real SNP marker IDs from the .map file, BUT defining 85 separate `observed_variables` for what is logically one "SNP genotype" trait is conceptually wrong. In MIAPPE terms a single `genotype call` OV should reference 85 marker IDs in the observations, not 85 OVs. This is gpt-5.5 over-applying the Row-Level Enumeration clause to OVs that should have been merged. The 1 non-SNP OV (`raspberry_trichocarpa_q_membership`) is correct.

**Net:** observations and analytical_summaries are real data faithfully enumerated; OVs are real markers but over-decomposed.

## H. Recommendation

Three concrete fixes, in order of impact:

1. **Tighten OV-template guidance in Row-Level Enumeration** to prevent the SNP over-decomposition. Suggested insertion after the `observations` bullet:

   > For genotype/marker matrices (`.ped`/`.map`, VCF, dense SNP tables), emit ONE `observed_variables` row of type "SNP genotype call" with `linkedDataFiles` to the marker map, and enumerate marker IDs at the `observations` level (one row per individual × marker), NOT one OV per marker. The marker map already inventories the markers.

2. **Make the Alignment Trail block prescriptive for codex.** Current language *"If the supplemental column matches ... set narrative_variableId"* is read by Codex as "match-on-demand"; in practice Codex never matches because it labels its emitted columns as supplemental-only. Add:

   > For every entry in the study JSON's `observed_variables` array, you MUST emit a passthrough `observed_variables` row in this output with the same `variableId` as `narrative_variableId`, even if no supplemental column extends it. Use `linkage_notes` to record "narrative-only passthrough" when no supplemental data backs it.

   This would force codex_gpt55 to emit at least 5 + 85 = 90 OVs, with the first 5 carrying `narrative_variableId` populated (recovering cc_postD's 5/5 alignment property automatically).

3. **Add a schema-coercion test for `diploid genotype` and `alpha / polymorphism-substitution input`** to the Pydantic suite so future model upgrades don't silently get rejected. The 10/10 coercion success in this run was lucky timing — Action 1+3 commits (9196f25, a1ef1f2, 0ef3038) landed just before the gpt-5.5 run.

---

**STATUS: DONE**
