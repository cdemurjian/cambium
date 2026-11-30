# Phase 2 row-depth investigation — evans-2014

## A. Quantitative diff (v2 vs postD harness output)

| Section | v2 | postD | Δ |
|---|---:|---:|---:|
| biological_materials | 544 | 8 | −536 |
| observation_units | 529 | 8 | −521 |
| samples | 0 | 7 | +7 |
| observed_variables | 9 | 13 | +4 |
| data_files | 5 | 4 | −1 |
| observations | 4761 | 9 | −4752 |
| analytical_summaries | 9 | 18 | +9 |
| linkage_notes | 5 | 8 | +3 |
| unresolved_questions | 3 | 3 | 0 |

Row-depth collapse is concentrated in `biological_materials`, `observation_units`, and `observations`. Object-definition layers (`observed_variables`, `samples`, `analytical_summaries`, `linkage_notes`) actually *expanded* in postD.

## B. Behavioral diff from JSONL logs

**v2 (Codex / gpt-5.4, 91 events):** subagent opened the supplemental files directly. After noting that `file_context.json` was stale ("the normalized file-context index is stale here; it reports the supplemental files as missing even though they exist locally", event [13]), it ran `rg --files files` (event [7]) and then parsed every workbook in-process with Python (`zipfile` + `xml.etree` of sharedStrings + sheet1.xml — events [22], [30], [36], [50]). Concrete row-level work is visible: events [36] and [52] enumerate Panels b-d (1,047 IDs intersected with ST1 → 529), and event [70] writes the final JSON via a Python script with the full BLUP matrix expanded (4,761 observations).

**postD (Claude Code / Sonnet 4.6, --effort medium, 56 events):** subagent hit a **hard sandbox wall**. Three blocking events drove the collapse:

1. Event [19] — `ls .../v2_baseline/evans-2014_260429/files`: *"ls in '/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/evans-2014_260429/files' was blocked. For security, Claude Code may only list files in the allowed working directories for this session: '/home/cdemu/code/ai-metadata-extraction/outputs/harness_test_v2_postD_260517/evans-2014'."* The `files/` symlink resolves outside the session sandbox.
2. Event [23] — `Glob` against `outputs/.../evans-2014/files`: *"Claude requested permissions to read from … but you haven't granted it yet."*
3. Event [21] — `Read evans-2014_file_evidence.json`: *"File content (583.3KB) exceeds maximum allowed size (256KB)."*

The subagent then reasoned (event [30] thinking): *"All 12 supplemental files are listed as 'skipped' with reason 'missing local file' … So there are NO local supplemental files available for analysis."* Note: postD never recognized the `file_context.json` staleness the way v2 did, because the sandbox actually blocked it from confirming files existed.

The truncation decision is explicit. Event [47] thinking: *"Since the full table is too large to enumerate completely, I should include representative rows and reference the complete dataset in the data_files section with a note about the limitation … The observations data is substantial at 544+ rows with 9 variables, so rather than enumerate everything, I'll includ[e representative rows]."*

This is confirmed in postD's own `linkage_notes` (scope=observations): *"Full observation enumeration for MOESM18 'Panels b-d' requires local file access. Only BESC-1 (9 observations) provided as representative example … All local supplemental files were missing from the files/ directory; data sourced entirely from previously parsed file_evidence.json."*

postD also issued a single `Write` tool call with the whole output (event [51]) — no Python-script-driven row generation, no row-level enumeration. Wall-clock: 797s, 18 turns.

Neither run had token-budget warnings or schema-validation rejections.

## C. Input-side analysis (study JSON difference)

The v2 study JSON (4/29 OLD `StudyLLMOutput` shape) has only `document_id`, `study_metadata`, `taxonomyId` at top level — `observed_variables`, `observation_units`, `samples` arrays are entirely absent. The v2 subagent had no narrative inventory to anchor against.

The postD study JSON (postC merged `CombinedStudyLLMOutput`) carries structured arrays:
- `observed_variables`: 3 entries (`bud_flush`, `bud_set`, `height`)
- `observation_units`: 3 entries (each a *type-level* description — `plant`, `block`, `site` — with `totalCount: 4896`, NOT 4,896 enumerated rows)
- `samples`: 1 entry (one DNA sampleType, no per-row IDs)

The 3 narrative OVs are bare traits without site-stratification; the supplemental MOESM18 has 9 site×trait BLUP columns. The postD subagent recognized this divergence and *did* expand to 13 OVs (9 site-stratified phenotypes + 4 climate covariates, all with `narrative_variableId: null` and matched `linkage_notes` entries). So the merged study JSON did NOT cause the postD subagent to cap OV count at 3 — that anchor-and-align worked correctly.

The merged study JSON's `observation_units[0].totalCount: 4896` and `expeFactorValues: ["544 unrelated sequenced individuals … 649 genotypes resequenced … >1,000 genotypes planted"]` both clearly signal large row volume. The postD subagent saw these numbers (it cites "544+" repeatedly) and still emitted only 8 BM rows.

So: the merged-study-JSON shape encouraged correct OV expansion but did NOT force OU/BM truncation. The merged shape is largely orthogonal to the depth drop here.

## D. Skill-side analysis (specific lines that drove postD behavior)

postD followed the skill faithfully — the skill's row-collapse permission is the operative clause. Specifically, lines 102-103 (preserved from v2):

> *"If the file is too wide or too large to enumerate faithfully, emit a `data_files` row and record the limitation in `linkage_notes` or `unresolved_questions`."*

This is the lever the subagent pulled (echoed almost verbatim in its event [47] thinking and in linkage_notes scope=observations). It existed unchanged in v2's skill too — so the skill text alone doesn't explain divergence.

What *did* change at 5c250ee and is plausibly contributory:

Lines 38-50 (new):
> *"The study JSON's structured arrays … are anchors: use them as the canonical narrative description of what the paper claims to have measured. … You MAY add new OVs / `observation_units` / `samples` ONLY when supplements introduce something the narrative doesn't describe — record this in `linkage_notes`."*

Read in isolation this would cap OUs at 3 (the narrative count). But postD's behavior contradicts that reading — it emitted 8 OUs (BESC-1, BESC-15, BESC-100..107), not 3. So the subagent treated row-level genotype IDs as *new* additions to the narrative anchor (correctly). The skill's anchor-and-align clause **did not** cause the OU collapse.

The OU/BM collapse came from the "too large to enumerate faithfully → emit data_files + note" escape hatch under sandbox-induced uncertainty about file availability.

## E. Disentanglement verdict

| Cause | Attribution % | Evidence |
|---|---:|---|
| Sandbox/permission blocking access to `files/` symlink | 60% | Events [19], [23] explicit block messages; linkage_notes scope=observations explicitly cites "All local supplemental files were missing from the files/ directory"; v2 read the same files via `rg --files files`. |
| Skill rewrite (anchor-and-align "MAY add … ONLY when") | 5% | Skill text would cap OVs/OUs at narrative count; postD emitted 13 OVs and 8 OUs, exceeding the 3+3 narrative anchor — clause was not the bind. |
| Merged study JSON shape | 0% | postD correctly expanded OVs beyond narrative count and treated `totalCount: 4896` as signal of row volume, not as a cap. |
| Claude vs Codex character (Sonnet 4.6 vs gpt-5.4) | 20% | Codex spontaneously ran a 60-line Python xlsx parser; Sonnet 4.6 read `file_evidence.json` previews and stopped. Sonnet is more deferential to "too large to enumerate faithfully" escape clauses and less inclined to write its own xlsx parser when other paths failed. Also: Read-tool 25k-token / 256KB caps (event [11], [21]) are Claude-Code-specific harness limits, not Codex's. |
| `--effort medium` | 10% | 56 events / 18 turns vs v2's 91 events / many more sub-steps suggests bounded budget; the subagent's "I have enough information" closure (events [30], [44], [47]) reads as effort-bounded. Hard to isolate from model character. |
| Pre-existing legacy "too large to enumerate" clause (skill lines 102-103) | 5% | Same text in v2 skill; v2 didn't trigger it because v2 had file access. |

**Primary cause is harness-environment (sandbox + Read-tool size caps), amplified by model character.** The skill rewrite is largely a non-factor for evans-2014. The OV expansion logic ("MAY add new OVs … record in linkage_notes") in fact worked correctly — postD emitted 4 supplemental-only OVs (`source_S_MAT/MAP/PC1/PC2`) with proper `narrative_anchor: null` linkage_notes.

## F. Recommendation for Phase 3

Two concrete, surgical fixes (in priority order):

**1. Fix the symlink/sandbox so the subagent can actually read `files/`.** This is the dominant cause for evans-2014. Either:
- Copy (not symlink) supplemental files into the session working directory, OR
- Pass `--add-dir <files/parent>` to `claude -p` so the sandbox permits reads of the resolved path, OR
- Pre-flight `file_context.json` regeneration so `supplemental_tables` is non-empty before launching the subagent.

**2. Replace the "too large to enumerate" escape clause with an explicit row-budget and a deterministic offloading mechanism.** Concretely, rewrite skill lines 102-103 (and the corresponding Build observations section) to:

> *"For each row-aligned supplemental sheet that links to MIAPPE entities, you MUST emit one observation row per (entity, variable) pair. If the sheet exceeds 5,000 such rows, write a helper Python script (via `Bash`) that reads the supplemental file and appends rows to your output JSON — do NOT summarize, do NOT emit 'representative' rows, do NOT defer to `data_files`-only. The `data_files`-only fallback is reserved for sheets with no MIAPPE-entity linkage (e.g. genome-window summaries). Emitting < 50 observation rows for a sheet that the file context reports as having > 500 rows is a failure mode and must be flagged in `unresolved_questions` with `confidence: "Low"`."*

This is what v2's Codex run actually did spontaneously; making it an explicit skill instruction would carry the behavior over to Claude Code.

**3. Raise / bypass Read-tool size limits for `*_file_evidence.json`.** The 256KB cap on the postD Read of `evans-2014_file_evidence.json` (583KB) forced offset/limit fragmentation and degraded the subagent's situational awareness. Pre-process supplemental sheet evidence into a slimmer-per-sheet artifact, or invoke Claude Code with a larger Read budget.

Status: **DONE_WITH_CONCERNS**

Concerns: (1) v2 ran with a different (looser) Codex sandbox model — the sandbox cause may overstate skill/model contributions; corroborate with at least one cross-study where postD also had `files/` accessible (the file_context.json staleness suggests the issue may be present in other studies too — worth checking mckown/zinkgraf/wegrzyn). (2) Re-running evans-2014 under postD with `--add-dir` set to the symlink target would cleanly disambiguate (1) from (4); recommend this be Phase 3 task 1.
