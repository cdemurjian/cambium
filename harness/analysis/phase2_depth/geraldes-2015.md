# Phase 2 row-depth investigation — geraldes-2015

## A. Quantitative diff (v2 vs postD harness output)

| Section | v2 | postD | Δ |
|---|---:|---:|---:|
| biological_materials | 86 | 2 | -84 |
| observation_units | 86 | 1 | -85 |
| samples | 0 | 1 | +1 |
| observed_variables | 3 | 6 | +3 |
| data_files | 7 | 5 | -2 |
| observations | 86 | 0 | -86 |
| analytical_summaries | 4 | 5 | +1 |
| linkage_notes | 4 | 5 | +1 |
| unresolved_questions | 2 | 4 | +2 |

Row-level loss: ~99 % across biological_materials, observation_units, and observations. PostD never produced a single linked observation row.

## B. Behavioral diff from JSONL logs

The v2 run (Codex / gpt-5.4, 103 stream events, 36 shell command_executions) and the postD run (Claude Sonnet 4.6, 43 events, 12 turns) diverge sharply at the moment the agent confronts an empty `file_context.json`.

**v2 Codex** (event 10) reads `geraldes-2015_file_context.json` and sees `supplemental_tables: []`, `skipped_files: []`. It does not stop. Event 13 agent_message: *"The normalized file context is empty, so I'm switching to the underlying supplemental files and the prior study output to determine what can actually be populated from local evidence."* It then runs `rg --files .` (event 5), discovers `files/data/*.zip|.fas|.nwk`, and proceeds to: `unzip -l Association_SNPfiles_Plink.zip` (event 26), `unzip -p ... T52v2maf01gr09.ped | sed -n '1,5p'` (event 36), and a Python `zipfile.ZipFile(...)` walk that extracts 52 + 34 + 68 accessions and a sex Counter (event 56 output: *"T52v2maf01gr09.ped rows 52 sex {'2': 34, '1': 18}"*). Final agent_message (event 81): *"the output will keep the SNP matrices at the data_files level, emit accession-level materials/observation units plus sex observations from the PLINK metadata columns."* Event 90 confirms `biological_materials 86 / observation_units 86 / observations 86`. No token-budget warnings, no schema rejection.

**postD Claude** (event 5–8) reads the schema and target, then the empty `file_context.json` (event 15) and `file_evidence.json` (event 23). It tries to inspect the filesystem and is hard-blocked twice:

- Event 27 (Bash `ls .../files/`): *"ls in '/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/geraldes-2015_260429/files' was blocked. For security, Claude Code may only list files in the allowed working directories for this session."*
- Event 35 (Glob `**/*` in `files/`): *"Claude requested permissions to read from .../files, but you haven't granted it yet."*

The block is caused by the `files/` directory being a symlink that resolves outside Claude Code's per-session working-directory allowlist. After these two failures the thinking block at event 36 capitulates:

> *"For the JSON output, I'm settling on two biological material records for the two Populus species, a single observation unit representing the 86 accessions as a collective group since I can't enumerate them individually without Table S1, one sample record for the leaf tissue, and four observed variables pulled from the narrative."*

No `unzip`, no PLINK parse, no FASTA header inspection is attempted via any alternative tool (e.g., `python3 -c "import zipfile..."` was never run, even though Bash was available for non-`ls` commands). The agent then issues a single Write (event 38, content_len 32 355) and ends the turn (`result.subtype=success`, 12 turns, $0.71).

No token-budget warning, no schema rejection, no enumeration cap. The single cause of stopping was the inability to *see* the files plus the explicit framing in the same thinking block that the narrative's "four observed variables" were a complete inventory.

## C. Input-side analysis (study JSON difference)

The two runs received structurally different study JSONs:

- v2 study JSON top-level keys: `['document_id', 'study_metadata', 'taxonomyId']` — no structured `observed_variables` / `observation_units` / `samples` arrays.
- postD study JSON (the postC merged shape): `['document_id', 'study_metadata', 'experimental_design', 'experimental_factors', 'observation_units', 'samples', 'observed_variables', 'taxonomyId']`.

The postD merged study JSON contains:
- 2 `observation_units` entries (templates: "Individual Populus trees/accessions" and "Analytical population units T52/B34/BT68")
- 1 `samples` entry (template: "Leaf tissue from accessions, n=86")
- 4 `observed_variables`: `sex`, `SNP_genotype`, `sex_association_pvalue`, `LD_r2`

The postD agent's emitted output is a near-1-to-1 mirror of these templates: 2 BMs (one per species), 1 OU (`OU_accession_combined_n86`), 1 sample (`SAMPLE_leaf_dna_n86`), 4 narrative OVs + 2 supplemental OVs. Every emitted OV has `narrative_variableId` populated for the 4 anchors and null for the 2 additions. This is exactly the behaviour the new Alignment Trail asks for at the **definition** layer — but the agent transferred that template logic to the *row* layer as well, treating the 2 OU templates and 1 sample template as the complete OU/sample inventory rather than as anchor types to be expanded per-accession.

This wasn't possible in v2: with no structured OU/sample arrays in the v2 study JSON, Codex had nothing to mirror and was forced back to the supplemental files.

## D. Skill-side analysis (specific lines that drove postD behavior)

Three clauses in the postD skill (`harness/skills/file_enrichment.md`) plausibly drove the row-stop:

1. Lines 38–40: *"The study JSON's structured arrays (`observed_variables`, `observation_units`, `samples`, `experimental_design`) are anchors: use them as the canonical narrative description of what the paper claims to have measured."* — frames the structured arrays as canonical, which is correct for OVs but ambiguous for OUs/samples whose narrative form is a *template*, not an enumeration.

2. Lines 46–48: *"You MAY add new OVs / `observation_units` / `samples` ONLY when supplements introduce something the narrative doesn't describe — record this in `linkage_notes`."* — Strictly read, this gates *new* OUs/samples on supplement evidence that the narrative does not describe. When the agent cannot see supplements (event 27, 35 blocks), it has no licence to expand the narrative's 1 OU template into 86 accession-level OUs, because per-accession rows *aren't* something "the narrative doesn't describe" — the narrative describes them collectively as "86 accessions". The agent's thinking at event 36 directly invokes this: *"a single observation unit representing the 86 accessions as a collective group since I can't enumerate them individually without Table S1"*.

3. Lines 41–42: *"Supplemental files are the source of row-level evidence: measured values, identifiers, linkage between value and observation unit."* — implies row-level expansion is gated on supplemental evidence being readable. Without it, the agent defaults to the narrative-only templates.

The Alignment Trail (lines 133–154) only governs OV rows; it does not contain any clause requiring OU/sample enumeration when the narrative declares "n=86 accessions".

## E. Disentanglement verdict

| Cause | Attribution % | Evidence |
|---|---:|---|
| Claude Code working-dir sandbox blocking `files/` (symlink outside session allowlist) | 50 % | Events 27, 35 explicit "blocked" / "permission" messages; agent attempts no alternative path (no `python3 -c "import zipfile"` despite Bash being available). This is the proximate cause: v2 successfully ran `unzip -p` on the same files. |
| Merged study JSON (postC) presenting 2 OU + 1 sample templates as canonical | 30 % | Thinking-block event 36 explicitly enumerates the templates as the final emission plan before any attempt at row expansion. v2 had no such structured anchors and was forced to extract from PLINK. |
| Skill rewrite "MAY add new OUs/samples ONLY when supplements introduce something the narrative doesn't describe" clause | 15 % | Combined with point 1 it gave the agent a *defensible* reason to emit templates only; without this clause, even a sandbox-blocked agent might have enumerated 86 OUs from the `file_evidence.json` accession metadata or the `pd_study` narrative ("86 accessions"). |
| Claude vs Codex character / --effort medium | 5 % | The agent ran only 12 turns total vs Codex's 36 commands; some of that gap is reasoning-budget driven. But the decisive moment was the sandbox block, not a thinking-budget exhaustion — there are no token-budget warnings in the postD log. |
| Other | 0 % | No schema rejection, no rate-limit failure (3 rate_limit_events all "allowed"). |

Net: row-depth loss is **primarily a harness sandbox bug** (50 %) amplified by **input-shape semantics** (30 %) and **prompt phrasing** (15 %). The skill rewrite alone would not have caused the collapse if the agent could have read the PLINK files.

## F. Recommendation for Phase 3

Three coordinated fixes:

1. **Harness fix (highest priority): unblock `files/` reads.** Resolve symlinks before computing Claude Code's per-session working-directory allowlist, or pass `--add-dir <files/ realpath>` when launching `claude -p`. Without this, no prompt change will help on studies whose supplements are staged out-of-tree.

2. **Skill clause to add (after line 48):** make per-accession OU expansion explicit when the narrative declares a sample size. Suggested insertion:

> *"Row-level expansion rule: when the narrative anchors describe a population by count (e.g. `obsUnitDescription: 86 accessions`) and supplemental files expose stable per-accession IDs (FAM/PED rows, sample manifests, accession columns), enumerate one `observation_units` row per accession even though the narrative's structured `observation_units` array contains only a single template. Do the same for `biological_materials` when accession IDs are organism-level. Set `narrative_variableId` / `narrative_obsUnitId` to the template's identifier so the alignment trail is preserved. The narrative templates are the *type*, not the count."*

3. **Skill clause to add to "Work Pattern → Build observations":** require an explicit "rows-attempted-N" counter in `unresolved_questions` when the agent cannot read a supplemental file it has been told exists. This converts silent capitulation into a visible failure mode. Suggested wording:

> *"If a supplemental file listed in `file_evidence.json` or `file_context.json` is documented but cannot be opened from the run directory, emit an `unresolved_questions` entry with `scope: 'observations'`, `note: 'could not read <path>: <reason>'`, and an estimated row count if the file's structure (PED/FAM, accession list, TSV header) is known from the README. Do not silently fall back to template-level emission."*

These three together restore row-level enumeration (fix 1), justify it under anchor-and-align discipline (fix 2), and make sandbox-blocked depth-loss observable on the next regression run (fix 3).

Status: DONE
