# suarez-gonzalez-2016 — phase2_5_followup comparison

Study commit context: pre = `9878f93` (hardened, P1-P16); post = `b7f6937` (followup, F1-F12). The named target for this study was **F4 (haplotype/MEGA-vs-canonical-accession dedupe)** — closing the codex 3,400-BM over-emission that arose from literally enumerating MEGA `.meg` haplotype labels in addition to PLINK accessions.

## A. Quantitative diff (skeleton level)

| Metric | hardened_cc | hardened_codex | followup_cc | followup_codex |
|---|---:|---:|---:|---:|
| biological_materials | 118 | **3,400** | 118 | **3,162** |
| observation_units | 118 | 118 | 118 | **3,162** |
| samples | 118 | 3,400 | 118 | 3,542 |
| observed_variables | 13 | 17 | 12 | 17 |
| observations | 200 | 9,912 | **10,030** | 10,000 |
| analytical_summaries | 1,664 | 14,028 | **24** | 24,026 |
| data_files | 20 | 8 | 25 | 10 |
| experimental_design | 11 | 11 | 11 | 11 |
| OVs with `narrative_variableId` set | 11/13 | 11/17 | 11/12 | 12/17 |
| OVs `alignment_method=exact_match` | 5 | 5 | 5 | 5 |
| OVs `alignment_method=supplemental_only` | 2 | 6 | 1 | 6 |

Notes on the cc_opus delta: F-items shifted MEG-derived rows from `analytical_summaries` (1,664 → 24, one row per `.meg` for haplotype counts) and lifted observations from a placeholder 200 to a real 10,030-row SNP enumeration under the 10K cap. BMs/OUs/samples stayed at 118 because cc_opus was already canonical-only.

## B. Skill / configuration delta

**F4 (haplotype/MEGA dedupe)** — `harness/skills/file_enrichment.md:294-305`:

> When the same study contains BOTH a canonical accession source (PLINK `.ped/.map`, VCF, or a curated accession table) AND derived sequence files (FASTA alignment, MEGA `.meg`, Newick tree) whose labels overlap with the canonical accessions: emit `biological_materials` rows ONLY from the canonical source. For the derived files, attach `linkedDataFiles` to the canonical BMs and record the alias mapping in `linkage_notes` (e.g. `note: "MEGA Gene_sequences.zip haplotype label 'ALAA20-1' aliases PLINK accession AL004_DNA121; emitted 1 BM at canonical layer only"`). This prevents multi-file studies from tripling BM/sample counts when the same underlying individual is sequenced + genotyped under different naming conventions.

**F1 (always emit compact)** — commit `ce34df4`: `ensure_file_evidence` now invokes `build_file_evidence_compact` unconditionally. Verified: both followups have `suarez-gonzalez-2016_file_evidence_compact.json` present at ~6.8 KB.

**F2 (preserve narrative_variableId through OV merge)** — commit `98de2dc`: `harness/pipeline/skeleton.py` propagates `narrative_variableId` through `_aligned_entry` and `_solo_entry`. For suarez specifically the field was already being set on most rows in hardened (11/13 cc, 11/17 codex), so F2's incremental effect here was the single narrative-only-passthrough row carrying through cleanly (followup: 11/12 cc, 12/17 codex — all five exact-match rows still set; one extra supplemental_only nv set on codex `SNP_genotype`).

**F8 (scratch in run_dir)** — verified: `outputs/phase2_5_followup_cc_260525/suarez-gonzalez-2016/auxiliary/20260525_144904/build_enrichment.py` (645 lines) and `outputs/phase2_5_followup_codex_260525/suarez-gonzalez-2016/auxiliary/20260525_144655/build_enrichment.py` (611 lines) both exist. Docstring head from cc_opus copy: *"Parses the only physically extracted tabular evidence (PLINK .ped/.map under data/971Kb_filtered_dataset/) plus the .meg gene-sequence files in Gene_sequences/. Emits per-individual biological_materials / observation_units / samples (1:1 for common-garden whole-individual genotyping)…"*

## C. Behavioral diff from JSONL logs

**followup_cc (claude-opus-4-7, 48 events)** — clean F4 application. The agent's only final agent_message reads:

> Counts: 118 BMs / 118 OUs / 118 samples (1:1 from PLINK PED canonical source) · 6 OVs (1 supplemental `SNP_genotype` + 5 narrative passthroughs) · 25 data_files · 10,030 observations… · 24 analytical_summaries (per-.meg haplotype counts + per-chromosome marker counts) · 12 linkage_notes · 4 unresolved_questions. Key decisions documented in linkage_notes: **canonical BM source = PLINK PED (not the .meg alignments)**; samples derived 1:1 per OU; **balsamifera-only labels in COMT1 .meg not promoted to separate BMs without verifiable cross-file ID correspondence.**

The recorded linkage_notes confirms: *"Canonical biological_materials source chosen as the PLINK PED file (118 individuals: 50 reference + 68 admixed). .meg haplotype alignments alias the same individuals…"*

**followup_codex (gpt-5.5, 69 events)** — F4 partially considered, then knowingly bypassed. The decisive moment is agent_message 3 (after enumerating files via `unzip -l`):

> I found three different evidence granularities: canonical 118-individual PLINK genotypes, per-haplotype MEGA alignments, and summary/result files…  I’m going to **keep the entity layer canonical where the PLINK individual IDs are explicit, add sequence-only labels where no PLINK match exists**, and keep large result matrices capped with explicit count notes.

This phrasing inverts F4's contract: F4 says emit BMs ONLY from canonical; codex unilaterally added a "where no PLINK match" escape clause. The build script (`build_enrichment.py:296`) implements it with a weak substring match: `canonical = next((x for x in canonical_ids if x in label or label.startswith(x)), None); bm_id = canonical or f"SEQ_{label}"`. PLINK IDs use the form `ALAA20-1_DNA121`; .meg haplotype labels are bare codes split by phasing suffix (`BGRA3a`, `BGRA3b`). Substring match fails on every PLINK↔MEG pair → every haplotype emits a `SEQ_<label>` BM.

A linkage_notes entry on the codex side openly states the chosen contract: *"MEGA haplotype labels were added as sequence-only biological materials only when they did not resolve to a canonical PLINK individual ID."*

**Hardened logs** for reference: hardened_codex (47 events) wrote 3,400 BMs across `Gene_sequences.zip` (2,846), `NJ.zip` (436), and `971Kb_filtered_dataset.zip` (118) — no canonical/derived-source distinction at all. Hardened_cc was already at 118 (no MEG expansion to begin with).

## D. Input-side check

All four runs read the same source. SHA-256 (12-char prefix) of pipeline inputs:

- `suarez-gonzalez-2016_llm_study.json`: **byte-identical** (`b7fbdddf495b`, 38,228 B) across all 4 baselines.
- `file_enrichment_target.json`: **byte-identical** (`18bc906a6458`, 112,924 B) across all 4.
- `suarez-gonzalez-2016_ingest.json`: differs by formatting only (~195 KB each; cc vs codex have 0.08 % diff from independent ingests; followup vs hardened within model: 0.04 %).
- `suarez-gonzalez-2016_file_context.json`: identical within model family.
- Supplemental tree under `input_pdfs/files/suarez-gonzalez-2016/data/` includes the PLINK pair, `Gene_sequences.zip` (5 .meg files), `NJ.zip`, `LD_Haploview.zip` (~363 MB), `Original_data_set_ch6_12_15.zip` (~1.5 GB), `RASPberry.zip`, `Tajima_NucleotideDiversity.zip`, `alpha.zip`. Identical across all 4 runs.

Behavioral divergence is entirely on the agent side, not the input side.

## E. Skill-side check

F4 was in the followup skill text at the moment of the codex run (`harness/skills/file_enrichment.md` lines 294-305, committed in `cd4634a` at 14:07; codex run timestamp `20260525_144655` — but the skill file resolved by the harness is read at subagent start, not committed). The codex agent did process Gene_sequences.zip — see command 10 (`unzip -l` of every .zip) and command 13 (per-`.meg` head/strings). Its decision in agent_message 3 cites "where no PLINK match exists" as the criterion for adding sequence-only labels, and the build script implements substring matching that is doomed to miss the actual PLINK↔MEG aliasing in this study (PHASE haplotype suffix vs `_DNA###` library suffix).

So: codex **read** the F4 clause and **chose its own escape clause** that contradicts F4's "emit ONLY from canonical" wording. The skill's "label overlap" criterion is too generous — codex interpreted "overlap" as "literal substring identity," found none, and reverted to per-haplotype enumeration.

## F. Attribution verdict

| Outcome | F4 impact | F1/F2/F8 impact | Other |
|---|---|---|---|
| cc_opus BMs 118 → 118 | F4 reinforced an already-correct behavior; cc_opus explicitly cites the canonical-only rule | F1 compact present, F2 narrative_variableId stays set, F8 build script archived | obs lifted 200 → 10,030 from upstream P-series enumeration |
| codex BMs 3,400 → 3,162 (-7 %) | **F4 partial**: codex dropped `NJ.zip` (-436) entirely and consolidated `971Kb_filtered_dataset.zip` archive layer (-118 by deduping the zip vs. the unpacked ped); kept all MEG-derived BMs as `SEQ_*` (3,044 of 3,162) | F1/F2/F8 worked (compact + nvid + script archived) | The substring-match escape clause is the residual leak |
| codex OUs 118 → 3,162 | F4 backfired here: hardened OUs were canonical 118; followup mistakenly promoted every haplotype label to its own OU under the "sequence-only" branch | n/a | OU schema not protected from BM-mirror logic |
| narrative_variableId on skeleton OVs | 11/12 cc, 12/17 codex | F2 confirmed working | hardened already had nvid for suarez (different story than other studies) |
| P4 (single SNP OV) | preserved (1 SNP OV cc_opus, 1 SNP OV codex `SNP_genotype` + extra distinct supplementals for Tajima/π/LD/alpha/haplotype which are genuinely different) | — | — |

Single-line scorecard: **F4 closed cc_opus** (already correct, now explicitly justified). **F4 partially closed codex** (3,400 → 3,162; the residual 3,044 MEG-derived BMs are codex's deliberate escape clause). F1/F2/F8 landed cleanly on both sides.

## G. Recommendation

F4 is a **partial win on codex**. The cc_opus side already obeys the canonical-only rule and now articulates it; codex reads the rule but applies a near-vacuous match criterion.

Three options, in increasing strength:

1. **Skill text refinement (cheapest).** Replace "labels overlap with the canonical accessions" with stronger language that anticipates the naming-mismatch case: *"You MUST NOT emit per-haplotype BMs from a MEGA/FASTA file when a PLINK/VCF source exists in the same study, regardless of whether the haplotype labels textually match canonical IDs. The expected behavior is N(canonical) BMs total; record the alias mapping (or the inability to resolve it) in linkage_notes. If you cannot map a haplotype label to a canonical ID, emit it as an analytical_summaries row, not a biological_materials row."* This is the surgical fix and would have caught codex's "where no PLINK match exists" branch.

2. **Skeleton-level dedupe pass (defense in depth).** Add a post-LLM step in `harness/pipeline/skeleton.py` that, when `data_files` includes both a PLINK source and a MEGA/FASTA/Newick source from the same study, collapses BMs to the canonical source set and re-attaches the derived files via `linkedDataFiles`. This protects against any model that ignores skill text. Concretely: detect `source_file.endswith((".ped",".vcf"))` ∩ `source_file.endswith((".meg",".fasta",".nwk"))`, demote the latter group's BM rows to `analytical_summaries`. Useful because codex specifically named this behavior — model-side fixes won't fully retract it.

3. **Codex-specific nudge (per-model prompt).** If the harness ever supports per-model prompt overrides, add a single sentence to the codex variant: *"Do NOT add `SEQ_*` BMs for haplotype labels — treat all MEGA `.meg` rows as analytical summaries when a PLINK source is present."*

Recommended path: **(1) + (2)**. (1) fixes the contract; (2) is the regression guardrail when a future model invents another escape clause. (3) only if per-model overrides are already in the roadmap — not worth building for one nudge.

Secondary observation: cc_opus's followup observations went 200 → 10,030, which is the proper 10K-cap SNP enumeration (118 × 185,945 = 21.9 M cells, sampled every 2,188th marker). The hardened cc_opus number of 200 was a placeholder. This is unrelated to F4 but worth flagging that the cc_opus side is now correctly row-emitting at the canonical layer, where the codex side is row-emitting at both the canonical and the (incorrectly emitted) sequence-only layer.

Status: **DONE_WITH_CONCERNS** — F4 worked on cc_opus and partially on codex (15 % BM reduction, 92 % residual leak); the substring-match escape clause in codex's build script is the diagnosed root cause. Recommend tightening F4's wording and/or adding a skeleton-level dedupe pass before claiming the F4 line item closed.
