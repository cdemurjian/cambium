# Phase 2 row-depth investigation — suarez-gonzalez-2016

## A. Quantitative diff (v2 vs postD harness output)

| Section | v2 | postD | Δ |
|---|---:|---:|---:|
| biological_materials | 118 | 2 | -116 |
| observation_units | 118 | 3 | -115 |
| samples | 118 | 3 | -115 |
| observed_variables | 11 | 5 | -6 |
| data_files | 11 | 9 | -2 |
| observations | 136 | 0 | -136 |
| analytical_summaries | 4026 | 10 | -4016 |
| linkage_notes | 5 | 3 | -2 |
| unresolved_questions | 2 | 3 | +1 |

JSONL stream length: v2 = 99 events / 32 item-starts / 64 command_executions / 11 turns through completion; postD = 38 events / 11 turns / 1 successful Write. postD wall time = 225 s, cost = $0.56.

## B. Behavioral diff from JSONL logs

**v2 (Codex / gpt-5.4) behavior — actively enumerated supplementals.**

Codex made 64 `command_execution` calls. The progression: read schema/target/file_context (lines 8–10), `rg --files files` to list supplementals (line 11), then opened the actual data files: `unzip -p files/data/alpha.zip alpha/DnDs_PsPn_for_R_ch06_1_b.txt` (line 27), `Tajima_NucleotideDiversity/output/Ch15_original_balsa50kb.Tajima.D` (line 30), parsed `adriana118MAF01GR095.ped` with awk (line 40) — "118 files/data/971Kb_filtered_dataset/adriana118MAF01GR095.ped" — that 118 count seeded all three 118-row arrays. It then wrote a multi-hundred-line Python script (item_50) that programmatically iterated every row of three alpha files and six Tajima.D files, plus a 68-row Q-membership workbook parsed from RASPberry.zip via XML reflection (item_36, item_38). After a header-name typo failure (`KeyError: 'PnPs1tricho'` due to `\r`), it patched the parser (item_57) and emitted: `118 118 118 11 11 136 4026`. v2 explicitly confirms in its plan message (L68): "*Use the 118-row PED dataset as the primary identifier backbone … emit non-linkable rows from Tajima/alpha outputs as `analytical_summaries`*." v2 reasoning at L67 explicitly contemplates: "*it could be that I only need one variable per stat type, but if I include many analytical summary rows, the output could be large … Tajima D with six files, roughly 1000 rows total, and alpha with two larger files plus one subset that has 14 rows.*" L76: "*That would mean doing one row for each numeric field, which could end up being around 4000 or more rows. But that's fine!*"

**postD (Claude Sonnet 4.6, --effort medium) behavior — could NOT open supplementals.**

postD made 11 turns and never opened a single supplemental file. The decisive failure was a permissions error at event L24:

> `ls in '/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/suarez-gonzalez-2016_260429/files' was blocked. For security, Claude Code may only list files in the allowed working directories for this session: '/home/cdemu/code/ai-metadata-extraction/outputs/harness_test_v2_postD_260517/suarez-gonzalez-2016'.`

The `files/` entry in postD's run dir is a symlink to v2's directory (`readlink` confirms target = `outputs/v2_baseline/suarez-gonzalez-2016_260429/files`). Claude Code's sandbox enforces cwd containment by resolved real path, so `ls files/`, `ls files/` again at L28, and `Glob path=files` at L30 all failed (the Glob attempt at L31 returned: "*Claude requested permissions to read from … /files, but you haven't granted it yet.*"). The subagent never re-asked or attempted `Read` on individual files inside the symlink target.

Additionally, `file_enrichment_target.json` Read returned error L11: "*File content (29564 tokens) exceeds maximum allowed tokens (25000).*" — fixed with `limit: 200` at L16.

The 4371-char thinking block at L32 is the smoking gun for postD's mental model: "*Given the file_context.json clearly says `supplemental_tables: []` and `supplemental_documents: []`, and the file_evidence.json lists all the skipped files (from a previous run path), I have enough information to write the output. The current run's files directory is either empty or not accessible. Either way, there are no supplemental tables to process.*" It then designs the 10 analytical_summaries as **summary templates** (one per analysis type — `Tajima's D analysis`, `local_ancestry_estimate`, `MK-alpha`), not per-window rows. The L36 final text confirms: "*`observations`: Empty — no parsed tabular files; `analytical_summaries` (10): Population-genetic statistics … and phenotypic/expression group comparisons.*"

No token-budget warning fired on postD; no schema rejection; no thinking-block reasoning that "we should stop enumerating." postD simply never had read access.

## C. Input-side analysis (study JSON difference)

The two runs DID see different study JSON shapes. v2 study JSON top keys = `['document_id','study_metadata','taxonomyId']` — flat StudyLLMOutput, no structured arrays. postD study JSON = `['document_id','study_metadata','experimental_design','experimental_factors','observation_units','samples','observed_variables','taxonomyId']` with 5 OVs, 3 observation_units, 3 samples already populated by Phase 1's CombinedStudyLLMOutput merge.

postD's 5 emitted `observed_variables` map 1:1 to the study JSON's 5 narrative OVs (`leaf_chlorophyll_CCI`, `leaf_nitrogen`, `COMT1_expression`, `TTG1_expression`, `PRR5_expression`), each with `narrative_variableId` set exactly to the study `variableId`. Its 3 emitted observation_units and 3 samples mirror the study JSON's narrative arrays (UBC common garden trees, wild genomic individuals, analytical accession units; DNA leaf / xylem RNA / leaf RNA). This pattern *would* be consistent with "treat narrative arrays as a complete inventory" — but the L32 thinking shows the proximate cause was lack of supplemental access, not over-reliance on study JSON. The narrative arrays became the fallback because that was the only evidence available.

Importantly, v2 had no narrative observed_variables array to anchor against, so it grew OVs out of supplemental column headers (TajimaD, PI, Dn, Pn, Ds, Ps, PnPs1, q_membership_trichocarpa, …) → 11 OVs.

## D. Skill-side analysis (specific lines that drove postD behavior)

Two clauses in the postD skill (lines 38–50, 133–147) plausibly amplified the loss:

> "*The study JSON's structured arrays (`observed_variables`, `observation_units`, `samples`, `experimental_design`) are **anchors**: use them as the canonical narrative description of what the paper claims to have measured.*"
>
> "*You MAY add new OVs / `observation_units` / `samples` **ONLY when supplements introduce something the narrative doesn't describe** — record this in `linkage_notes`.*"

And the Alignment Trail clause (L133–147):

> "*For each row you emit in `observed_variables`: If the supplemental column matches a `variableId` or `variableName` in the study JSON's `observed_variables` array, set `narrative_variableId` on this row to the matched study `variableId`.*"

These clauses set an alignment-first stance. For the four MIAPPE row families (OV / obsUnit / sample / biomat) they implicitly cap the count near narrative arity unless the agent expends effort to justify each excess row. The skill says nothing about `analytical_summaries` row-level enumeration — and the v2 skill explicitly defined analytical_summaries as "*GWAS summaries, Qst/CI tables, gene-level evolutionary summaries, chromosome-level counts, or other meaningful outputs that do not expose MIAPPE observation-unit/sample IDs*" (lines 76–78 of both v2 and postD skill — text retained). postD's L32 thinking, however, *treats analytical_summaries as a description-of-analysis category*, not a row-level dump: "*analytical_summaries describing the skipped datasets*."

The skill's anchor-and-align framing is **mis-applied to analytical_summaries** in postD because the postD agent never got to test it against actual table contents. Even if it had, the absence of explicit "enumerate per-window/per-gene rows" guidance leaves room for the templated interpretation.

## E. Disentanglement verdict

| Cause | Attribution % | Evidence |
|---|---:|---|
| Harness/sandbox blocking `files/` symlink | 70% | L24/L29/L31 Bash + Glob errors; agent never opened ANY supplemental file; v2 made 16+ `unzip -p`/`awk` calls into the same path. This dwarfs every other cause: without read access, no enumeration is possible regardless of skill or model. |
| Skill rewrite (anchor-and-align + missing analytical_summaries enumeration guidance) | 15% | postD's L32 thinking explicitly leans on the narrative arrays as "anchors" (matches skill lines 38–50). Its 10 analytical_summaries are templated, not row-level — the skill never instructs "if a supplemental file has N rows of population-genetic statistics, emit N analytical_summaries rows." Even with read access, this clause would likely have produced fewer rows than v2's 4026. |
| Merged study JSON shape (Phase 1 structured arrays) | 10% | postD OV count = exactly 5 = narrative OV count; obsUnit/sample = 3 = narrative count. The narrative inventory became a *de facto ceiling* once supplementals were unreadable. But this is downstream of (1); had supplementals been readable, the skill says "MAY add new OVs" which could have pushed past 5. |
| Claude Sonnet 4.6 vs Codex gpt-5.4 character | 3% | postD did exactly 11 turns and bailed at first sandbox refusal without trying `Read` on specific files inside `files/` (which often succeeds even when `ls` is blocked). Codex's pattern of running `python - <<'PY' …` to enumerate is partly model character. But quantifying this without a same-sandbox A/B is impossible. |
| --effort medium | 2% | 4371-char thinking block at L32 shows substantial reasoning; effort didn't cap thinking. No evidence effort caused early termination. |

Net: this is **predominantly an infrastructure regression** (sandbox containment broke the symlink-based file sharing), with secondary contribution from the skill rewrite's missing guidance on how analytical_summaries should be enumerated.

## F. Recommendation for Phase 3

**Primary fix — harness/permissions (must do):**

1. Stop using cross-directory symlinks for `files/`. Either copy/bind-mount the supplemental directory into the run dir, OR launch `claude -p` with `--add-dir /home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/<study>_260429/files` (or whichever real path the symlink points to). Verify in the batch script that `ls files/` succeeds before kicking off the subagent.
2. Pre-flight check in `scripts/phase2_harness_batch.py`: assert `os.access(real_files_path, os.R_OK)` and run `ls real_files_path` from inside the subprocess env; fail loudly if blocked.

**Secondary fix — skill clause to restore row-level enumeration while keeping anchor-and-align discipline.**

Add a new sub-section after "3. Build observations" in `harness/skills/file_enrichment.md`:

```
### Row-level enumeration for non-MIAPPE summary files

When a supplemental file contains population-genetic, per-window, per-gene, or
per-marker statistics (Tajima.D, FST, dN/dS, pi, iHS, XP-EHH, allele frequencies,
admixture proportions, LD, etc.), emit ONE `analytical_summaries` row per data
row in the source file. Use `source_file`, `source_sheet`, and `row_number` to
preserve traceability. Do not collapse multiple rows into a single template
"this file contains FST analysis" summary — that loses the row-level evidence
the file actually contains. The anchor-and-align rule applies to MIAPPE row
families (biological_materials, observation_units, samples, observed_variables)
but NOT to analytical_summaries: analytical_summaries are exactly the place to
spill supplemental row depth that doesn't link back to a MIAPPE entity.

If the file is wider than ~50 columns or longer than ~50000 rows, emit a
`data_files` row instead and note the size limit in `linkage_notes`.
```

And clarify the anchor-and-align clause at lines 46–48:

```
- You MAY add new OVs / observation_units / samples ONLY when supplements
  introduce something the narrative doesn't describe — record this in
  linkage_notes. This restriction DOES NOT apply to `observations` or
  `analytical_summaries`, which should enumerate every row of measured or
  computed values found in supplemental files, regardless of whether the
  narrative mentions them.
```

This restores ~4000 analytical_summaries for suarez-gonzalez-2016 without weakening the alignment guarantee on the four MIAPPE row families.

**Tertiary fix — config:** consider running Codex-style enumeration as a sanity-check baseline on one study per Phase 3 cycle; Claude Sonnet's "11 turns and done" pattern needs a forcing function (e.g., a pre-write checklist: "Did you enumerate every supplemental data row? Did `analytical_summaries` count match supplemental row counts?").

---

Report status: **DONE**
