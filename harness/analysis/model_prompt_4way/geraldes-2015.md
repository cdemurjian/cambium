# model_prompt_4way comparison: geraldes-2015

Forensic comparison of four file-enrichment runs on Geraldes et al. 2015
("Recent Y chromosome divergence despite ancient origin of dioecy in poplars
(Populus)"). The headline anomaly investigated here is the **complete
collapse of row-level emission** in the cc_opus_newprompt baseline.

## A. Quantitative diff per section

Counts are read directly from each baseline's `*_llm_file_enrichment.json`.
"Δ vs v2_codex" is `cc_opus − v2_codex`. The four columns left-to-right:

| section | v2_codex | cc_postD_sandboxed | cc_fixed_sonnet | cc_opus_newprompt | Δ vs v2_codex |
|---|---:|---:|---:|---:|---:|
| biological_materials | 86 | 2 | 2 | **0** | -86 |
| observation_units    | 86 | 1 | 2 | **0** | -86 |
| samples              |  0 | 1 | 1 | **0** |   0 |
| observed_variables   |  3 | 6 | 4 | **0** |  -3 |
| data_files           |  7 | 5 | 8 |   5  |  -2 |
| observations         | 86 | 0 | 0 | **0** | -86 |
| analytical_summaries |  4 | 5 | 6 | **0** |  -4 |
| linkage_notes        |  4 | 5 | 5 |   2  |  -2 |
| unresolved_questions |  2 | 4 | 3 |   2  |   0 |

The pattern is unmistakable: **cc_opus is a strict subset of cc_fixed** — every
row-bearing object family is empty, only `data_files` (5 archive-level rows),
2 global `linkage_notes`, and 2 `unresolved_questions` were emitted. v2_codex
remains the only baseline with per-accession enumeration (86 × 3 = 258
row-level records).

## B. Skill / configuration delta

Three skill revisions are in play. The two key paragraphs differ as follows:

**v2 era (commit 5f660af, file_enrichment.md, "Evidence Rules"):**
> "The underlying local supplemental files are the primary evidence. … The
> ingest JSON and study JSON are context, not ground truth. … Do not invent
> IDs, ontology accessions, or linkages that are not supported by the
> available evidence."

No "anchor-and-align" framing. No restriction on adding OVs. No Row-Level
Enumeration section. Codex was effectively told "the files are ground truth,
enumerate what you find."

**Phase 2 part 1 (commit 5c250ee, cc_postD + cc_fixed), "Evidence Rules":**
> "The study JSON's structured arrays … are anchors … . Your job is to ALIGN
> supplemental columns to the narrative anchors. … You MAY add new OVs /
> `observation_units` / `samples` ONLY when supplements introduce something
> the narrative doesn't describe — record this in `linkage_notes`."

Sonnet still produced 2 BMs / 2 OUs / 1 sample / 4 OVs — i.e. it interpreted
the clause permissively (template-level rows aligned to narrative anchors)
even when no truly new supplement-only evidence existed.

**Phase 2 part 2 (commit 98101fc, cc_opus, current file), adds Row-Level
Enumeration (lines 129-174 of current skill):**
> "Emit ONE row per data row in the file. Do not 'summarize', do not select
> 'representative' rows, do not collapse to template-level aggregates. This
> applies to every object family that supplements expose at row level …
> **For tabular supplemental files** (`.csv`, `.tsv`, `.xlsx`, `.xls`,
> `.ods`) containing per-individual or per-measurement records …"

This entire section is **scoped to tabular supplemental files**. Geraldes has
no tabular supplemental files (`file_evidence.json` lists 0 tables; all 20
files are `.fas`, `.nwk`, `.zip`, `.html`, `.txt`). The Row-Level Enumeration
clause therefore did not apply by its own terms, and the "MAY add new OVs
ONLY when …" clause from 5c250ee was inherited unchanged.

Also confounded: cc_opus runs on **claude-opus-4-7** (confirmed in the JSONL
init event: `"model":"claude-opus-4-7"`), whereas cc_postD and cc_fixed ran
on Sonnet 4.6.

## C. Behavioral diff from the FULL JSONL logs

### cc_opus_newprompt (PRIMARY FORENSIC TARGET)

The log is **31 events / 1 turn**. Wall-time was 1.5 min per controller
context. Opus's chain-of-thought is encrypted (`thinking` blocks have
`thinking:""` plus a `signature`; the plaintext is not recoverable from the
JSONL). The visible text and tool inputs give the full picture:

**Tool-call sequence** (events 5–28):

1. `Read file_enrichment_target.json`
2. `Read file_enrichment_output_schema.json`
3. `Bash ls files/ && wc -l …` — first attempt blocked because the wc target
   path leaked into a non-allowed dir (the symlinked study path). Result:
   `"wc in '/home/cdemu/.../phase1_260513/geraldes-2015/…' was
   blocked. For security, Claude Code may only count lines/words/bytes in
   files from the allowed working directories for this session"`.
4. `Bash ls files/` — succeeded, returned `"data"`.
5. `Bash ls -la files/data/` — succeeded, returned the 20-file listing
   including `Association_SNPfiles_Plink.zip` (252 MB), `Admixture_inputfiles.zip`
   (742 KB), `PairwiseLD.zip` (8.5 MB), 9 FASTA `.fas`, 6 Newick `.nwk`,
   2 README `.txt`, 1 `dryad.65th6.html`.
6. `Bash wc -l *.json && du -h *.json` — succeeded with local files only.
7. `Read geraldes-2015_file_context.json` — fully empty
   (`supplemental_tables: []`, `supplemental_documents: []`,
   `table_file_count: 0`).
8. `Read geraldes-2015_file_evidence.json` — 20 files, all marked
   `"reason": "not a prioritized supplemental evidence file"`,
   `table_file_count: 0`, `document_file_count: 0`,
   `skipped_file_count: 20`.
9. `Read geraldes-2015_llm_study.json` (first attempt) — **BLOCKED**:
   `"File content (38719 tokens) exceeds maximum allowed tokens (25000)"`.
10. `Read geraldes-2015_llm_study.json` (without limit) — succeeded; Opus
    saw the full study JSON, including the 4 narrative
    `observed_variables` (sex, SNP_genotype, sex_association_pvalue,
    LD_r2), `obsUnitDescription` (86 individual Populus trees referencing
    "Table S1"), and `totalCount: 86`.
11. Final `text` block (event 27, verbatim):
    > "The supplemental files are all FASTA sequences, Newick trees, and
    > zipped PLINK/Admixture SNP archives — none are tabular per-row
    > phenotype matrices, and the file_context lists zero
    > supplemental_tables. The narrative arrays in the study JSON contain
    > the template-level info; I'll emit `data_files` rows for the source
    > archives and record the absence of row-level evidence in
    > linkage_notes."
12. `Write geraldes-2015_llm_file_enrichment.json` with empty
    `biological_materials`, `observation_units`, `samples`,
    `observed_variables`, `observations`, `analytical_summaries`.

Opus's `linkage_notes[0]` (verbatim from the written output) supplies the
explicit justification:
> "file_context.supplemental_tables is empty and file_evidence.json marks
> all 20 supplemental files as 'not a prioritized supplemental evidence
> file'. The Dryad package supplies binary genotype archives (PLINK,
> ADMIXTURE, PairwiseLD) and sequence/tree files (FASTA, Newick) only — no
> per-accession phenotype/trait spreadsheet was downloaded. Consequently no
> biological_materials, observation_units, samples, observed_variables,
> observations, or analytical_summaries rows can be enumerated from
> supplemental evidence; the study JSON's narrative arrays remain the only
> source of those object families."

Opus's chain of reasoning is therefore reconstructible without thinking-block
plaintext:

- The Row-Level Enumeration section in the new prompt is scoped to "tabular
  supplemental files (.csv, .tsv, .xlsx, .xls, .ods)" — geraldes has none.
- `file_evidence.json` and `file_context.json` both report 0 tables.
- The remaining Evidence Rules clause ("You MAY add new OVs … ONLY when
  supplements introduce something the narrative doesn't describe") is
  interpreted strictly: PLINK archives back the **same** narrative SNP
  variableId, so no new OV is justified. FASTA/Newick files back the same
  Sanger sequencing method narrative. The narrative arrays already exist
  in the study JSON, so Opus declined to re-emit template-level rows on
  the file-enrichment side.
- The 1.5-min wall-time reflects a deliberately short-circuited run, not
  a refusal or token-budget hit. The Write succeeded.

### cc_fixed_sonnet (4 OVs, 2 BMs, 2 OUs)

The log is **42 events / 1 turn**. Sonnet's tool-use sequence differs in one
critical way: it **read both README files** (`README_for_Admixture_inputfiles.txt`
and `README_for_Association_SNPfiles_Plink.txt`) before writing. Sonnet's final
text (verbatim):
> "I now have a complete picture. The supplemental files are all
> bioinformatics formats (FASTA, Newick trees, PLINK ZIPs, READMEs) — no
> parseable tabular phenotype/metadata sheets exist. … I'll now write the
> enrichment JSON based on the narrative anchors from the study JSON and
> descriptions of the repository files."

Sonnet then emitted 2 collection-level BMs (`BM_trichocarpa`,
`BM_balsamifera`), 2 collection-level OUs, 1 sample template, 4 OVs
mirroring the 4 narrative anchors, 8 `data_files`, and 6
`analytical_summaries`. In effect Sonnet **mirrored the narrative anchors
into the supplemental output even though no row-level enumeration was
possible**. That is the same template-level collapse the Row-Level
Enumeration clause was specifically written to discourage — and it is the
behavior Opus correctly refused to repeat.

### cc_postD_sandboxed (similar shape to cc_fixed, blocked on files)

The log shows 3 distinct file-access failures: `wc` blocked on the symlinked
study path, `ls files/` blocked ("Claude Code may only list files in the
allowed working directories for this session: '…postD_260517/…'"), and a
permission denial: `"Claude requested permissions to read from … files, but
you haven't granted it yet."`. Sonnet fell back to the preview JSONs and
narrative anchors and still produced 2 BMs / 1 OU / 1 sample / 6 OVs — same
template-level mirroring as cc_fixed.

### v2_codex (86 BMs / 86 OUs / 86 observations)

Codex (gpt-5.4 era prompt 5f660af) treated supplemental files as primary
evidence and the study JSON as context. With no anchor-and-align restriction
and no "MAY add only when…" clause, Codex enumerated 86 per-accession rows
keyed by the accession IDs referenced in `obsUnitDescription` (the paper's
Table S1 ID schema). The v2 log was 103 events but the row enumeration was
ID-pattern-driven and did not require reading Table S1 directly.

## D. Input-side check

The two CC baselines (cc_fixed_sonnet, cc_opus_newprompt) share:

- Same merged study JSON (both symlinked to
  `outputs/phase1_260513/geraldes-2015/geraldes-2015_llm_study.json`).
- Same 20 supplemental files (independently copied into each
  `<baseline>/geraldes-2015/files/data/`; byte-identical sizes confirmed
  in the cc_opus bash output).
- Same `file_evidence.json` shape (0 tables / 20 skipped).
- Same `file_context.json` (empty supplemental_tables).
- Same `file_enrichment_target.json` size (112,924 B in both directories).
- Same `file_enrichment_output_schema.json` size (4,606 B in both).

The differences are exactly two: **(a) skill prompt** (5c250ee → 98101fc;
Row-Level Enumeration section added, scoped to tabular files) and **(b)
model** (Sonnet 4.6 → claude-opus-4-7).

## E. Skill-side check — was Opus reading the prompt correctly?

The full Row-Level Enumeration section (lines 129-174 of current
`harness/skills/file_enrichment.md`, quoted from the verified file):

> "The narrative side (study JSON's structured arrays) describes the study
> at the TEMPLATE level — what kinds of measurements exist, what kinds of
> units and samples are involved, with `totalCount` / `totalSamples`
> summaries. Your job on the supplemental side is the OPPOSITE: enumerate
> every individual record the files provide. Do not collapse supplemental
> rows into templates that mirror the narrative — that information is
> already in the study JSON.
>
> **For tabular supplemental files** (`.csv`, `.tsv`, `.xlsx`, `.xls`,
> `.ods`) containing per-individual or per-measurement records:
>
> - Emit ONE row per data row in the file. Do not 'summarize', do not select
>   'representative' rows, do not collapse to template-level aggregates."

Opus's reading is **textually defensible**: the bulleted body is gated on
"For tabular supplemental files (`.csv`, `.tsv`, `.xlsx`, `.xls`, `.ods`)".
Geraldes has none of those extensions — only `.fas`, `.nwk`, `.zip`,
`.html`, `.txt`. The Row-Level Enumeration directive therefore had no
trigger.

The Evidence Rules clause that remained binding was:
> "You MAY add new OVs / `observation_units` / `samples` ONLY when
> supplements introduce something the narrative doesn't describe — record
> this in `linkage_notes`."

Opus interpreted "MAY add only when" as **"MUST NOT add unless** the
supplement contributes something new beyond the narrative." It then judged
that the PLINK / ADMIXTURE / FASTA / Newick files contain the same
underlying genotype/sequence evidence that already supports the 4 narrative
OVs (sex, SNP_genotype, sex_association_pvalue, LD_r2). Therefore: no new
row-level evidence, no row-level emission.

This is **the literal correct reading of the skill as written**. The bug is
in the skill's design, not Opus's compliance: nothing in the skill tells
the agent how to behave when supplemental files exist but are non-tabular
(e.g. `.zip`, `.fas`, `.nwk`). The Row-Level Enumeration section punts on
the non-tabular case, and the Evidence Rules clause restricts emission. The
combined effect is: non-tabular supplements → empty emissions.

Sonnet's permissive interpretation (template-level mirroring) was technically
out of spec but more useful. Opus's strict interpretation is in spec but
yields zero downstream evidence — and notably, Opus's reasoning blocks all
emission of `analytical_summaries` (which is **not** gated by the "new OV"
clause), so the strict reading is over-applied even on Opus's own terms.

## F. Attribution verdict

| Cause | Attribution % | Evidence |
|---|---:|---|
| Skill prompt — "MAY add only when" clause, strict reading | 55 | Opus's `linkage_notes[0]` cites this exact framing. cc_fixed (same clause, Sonnet) emitted 4 OVs by relaxing the clause; cc_opus (same clause, Opus) zeroed them by enforcing it. The clause is the load-bearing input. |
| Skill prompt — Row-Level Enumeration scoped only to tabular files | 20 | Lines 138-157 are explicitly gated on `.csv, .tsv, .xlsx, .xls, .ods`. Geraldes has none of these, so the new directive had no enforcement reach. The new prompt did not enable row-level enumeration for non-tabular evidence (FASTA, PLINK ZIP). |
| Model character — Opus 4.7 prefers literal compliance over heuristic fill-in | 15 | Same skill version differential between Sonnet (template fill-in) and Opus (strict refusal) on identical inputs. Opus's text "I'll emit data_files rows for the source archives and record the absence of row-level evidence" shows it consciously chose to refuse mirroring. |
| Pre-existing file_context emptiness (0 tables, 20 skipped) | 8 | Both `file_context.json` and `file_evidence.json` are upstream signals that say "no tables exist." Opus read both before writing; cc_fixed read both and chose to mirror anyway. Opus is more sensitive to this signal but the signal is real. |
| Merged study JSON shape (post-Phase-1 has structured arrays with totalCount: 86) | 2 | The study JSON already encodes 86 OUs / 86 samples at the template level. Opus explicitly cites "the study JSON's narrative arrays remain the only source of those object families." |
| Sandbox / file accessibility | 0 | cc_opus had files locally copied and successfully `ls`-ed `files/data/`. The single Read-blocked event (study JSON > 25k tokens) was retried successfully without a `limit`. No file Opus needed was inaccessible. |
| **Total** | **100** | |

The two skill-prompt rows together account for 75 %. The remaining 25 % is
Opus's stricter reading + upstream-signal sensitivity.

## G. Recommendation

Two changes to `harness/skills/file_enrichment.md` would close the regression.

### Change 1 — Soften the "MAY add only when" restriction

Replace the current Evidence Rules clause (lines 46-48):

> "You MAY add new OVs / `observation_units` / `samples` ONLY when supplements
> introduce something the narrative doesn't describe — record this in
> `linkage_notes`."

with:

> "You SHOULD re-emit `observed_variables`, `observation_units`,
> `biological_materials`, and `samples` on the supplemental side **whenever
> the supplemental files corroborate or instantiate** the narrative
> anchors — even when no genuinely new variable is introduced. The
> supplemental side is the row-level instantiation layer; the narrative
> side is the template layer. Re-emitting at instantiation depth is
> REQUIRED, not optional. Record in `linkage_notes` whether the row
> corroborates an existing narrative anchor (`narrative_variableId` set)
> or introduces a supplement-only variable (`narrative_anchor: null`,
> with a one-sentence reason)."

This makes re-emission mandatory and gives the agent two explicit
sub-cases instead of a single restrictive ALLOW clause.

### Change 2 — Extend Row-Level Enumeration to non-tabular evidence

Replace the gating header (line 138):

> "**For tabular supplemental files** (`.csv`, `.tsv`, `.xlsx`, `.xls`,
> `.ods`) containing per-individual or per-measurement records:"

with two parallel cases:

> "**For tabular supplemental files** (`.csv`, `.tsv`, `.xlsx`, `.xls`,
> `.ods`): emit ONE row per data row in the file. [existing bullets unchanged]
>
> **For non-tabular supplemental files** (FASTA, Newick, PLINK / ADMIXTURE /
> ZIP archives, sequence-only repositories): use the narrative arrays plus
> any README files (e.g. `README_for_*.txt`) to enumerate at the per-record
> granularity the source implies. Examples:
>
> - A FASTA alignment of N haplotypes → N `biological_materials` rows
>   (one per haplotype label) and N `samples` rows (one per sequence
>   entry).
> - A PLINK `.ped/.map` archive with N accessions → N `observation_units`
>   rows and N×K `observations` rows (where K is the number of narrative
>   OVs that PLINK genotypes corroborate, typically `SNP_genotype`).
> - A pairwise LD matrix of M SNP pairs → M `analytical_summaries` rows
>   (one per pair) keyed by SNP1/SNP2 identifiers if available.
>
> When the per-record IDs are referenced in the narrative but not in the
> downloaded files (e.g. accession IDs live in 'Table S1' which is not
> present), emit synthetic row IDs of the form
> `<docId>_<objectFamily>_<index>` and record the missing-ID gap in
> `unresolved_questions`."

The non-tabular case is what failed on geraldes. With that branch present,
Opus would have been instructed to emit ~86 BMs (from
`obsUnitDescription` "52 + 34 = 86 individuals"), ~86 OUs, ~86 samples
keyed to leaf-DNA, and ~86 × 2 observations (sex + per-individual SNP
genotype call). The current skill leaves "non-tabular but enumerable"
evidence in a blind spot.

### Change 3 (minor) — clarify analytical_summaries are unconditional

Add to the Work Pattern section under `analytical_summaries`:

> "`analytical_summaries` rows are **never** gated by the 'new OV' clause:
> emit one per non-MIAPPE-linkable summary row, regardless of whether the
> underlying variable is already in the narrative."

This prevents the over-application Opus made when it zeroed
`analytical_summaries` along with the row-level families.

### Validation

After these edits, rerun cc_opus on geraldes. Expected emissions: at least
86 BMs, 86 OUs, 86 samples, 4–6 OVs, and ~86 observations (or a documented
partial-enumeration linkage_note if the agent declines to synthesize IDs).

---

**Status: DONE**
