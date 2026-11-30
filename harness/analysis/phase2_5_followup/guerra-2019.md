# guerra-2019 — phase2_5_followup comparison report

Comparison label: `phase2_5_followup`. Skill at commit `b7f6937` (followups) vs `9878f93` (hardened). Inputs (study JSON) are byte-identical across all four baselines (md5 `d6d8ce24…`); ingest JSONs differ only in run-dir absolute paths. Canonical inputs at `input_pdfs/files/guerra-2019/`.

## A. Quantitative diff per section

| Section (skeleton.json) | hardened_cc | hardened_codex | followup_cc | followup_codex |
|---|---:|---:|---:|---:|
| biological_materials | 461 | 461 | 461 | 461 |
| observation_units | 1844 (1383 plant + 461 accession) | 1844 (1383 plant + 461 accession) | **1383 (1383 plant only)** | 1844 (1383 plant + 461 accession) |
| samples | 1844 | **0** | 1383 | **1383** |
| observed_variables | 32 | 32 | 32 | 32 |
| observations | 0 | 0 | 0 | 0 |
| analytical_summaries | 429 | 429 | 325 | **1351** |
| linkage_notes | 4 | 27 | **11** | **14** |
| unresolved_questions | (5) | (4) | (4) | (3) |
| file_evidence_compact | absent | absent | **17.6 KB** | **17.6 KB** |
| narrative_variableId on OVs | 0/32 | 0/32 | **32/32** | **32/32** |
| build_enrichment.py location | n/a (no script) | n/a (no script) | **auxiliary/20260525_144340/** | **auxiliary/20260525_144201/** |

(`unresolved_questions` counts come from the enrichment file; skeleton mirrors them.)

## B. Skill / configuration delta (commit 9878f93 → b7f6937)

Five F-items modified the skill / pipeline:

- **F1 (compact wiring, code)** — `harness/pipeline/llm_harness.py:ensure_file_evidence`: "Always emits both the full and compact files. The compact companion stays under ~200 KB so the harness subagent's Read tool call lands under the 256 KB cap." Returns compact path unconditionally.
- **F2 (narrative_variableId, code)** — `harness/pipeline/skeleton.py:build_miappe_skeleton`: added `"narrative_variableId": (supplemental_ov.get("narrative_variableId") or narrative_ov.get("variableId"))` to both merge and side branches of OV emission.
- **F6 (samples-per-OU for clonal common-garden designs, skill)** — new block in skill: "For clonal / common-garden designs where the narrative describes whole-plant phenotypes on each planted ramet (no separate tissue extraction or library prep step), emit ONE `samples` row per `observation_units` row, with `sampleId` derived as `<obsUnitId>_sample` (or analogous). The 1:1 sample-to-OU emission is REQUIRED in this case so downstream observations can resolve a `sampleId` for every measured value."
- **F7 (linkage_notes density nudge, skill)** — "Emit one `linkage_notes` row for every non-obvious decision you make" with enumeration of triggers, then: "A rich `linkage_notes` array (typically ≥10 rows for a study with ≥4 supplemental files) is the audit trail downstream curators rely on. A sparse one (<5) suggests either decisions weren't documented or the supplemental side is genuinely thin."
- **F8 (scratch in run_dir, skill)** — "when you write a Python parser via Bash (e.g. `build_enrichment.py`, `inspect_xlsx.py`, one-off analysis scripts), write them into `{run_dir}` rather than `/tmp/`. The harness post-run archive moves them into `{run_dir}/auxiliary/<timestamp>/` for forensic audit."

Additional skill text not specifically scored here: partial-preview-parse REQUIRED block, too-large escape-clause reorder, BM-dedupe-across-files clarifier.

## C. Behavioral diff from JSONL logs

**followup cc_opus** — total tool uses: 2 Bash, 7 Read, 1 Write. The Write writes `build_enrichment.py` directly INTO the run dir (path `…/guerra-2019/build_enrichment.py`, the dir was named `harness_test_v2_followup_cc_260525` at run time and later renamed `phase2_5_followup_cc_260525`). The bash invocation is the simple relative-path form:

```
python3 build_enrichment.py
```

No `/tmp/` paths appear anywhere in the log. After the subagent exits, `archive_subagent_scratch_files()` in `llm_harness.py:76` moved `build_enrichment.py` into `auxiliary/20260525_144340/`. F8 evidence: confirmed.

Final assistant summary: "461 biological_materials (synthetic clone IDs) … 1383 observation_units (461 clones × 3 blocks, synthetic ramet IDs) … 1383 samples (1:1 per OU per clonal-common-garden rule)" — F6 explicitly invoked by name.

**followup codex** — total command_executions: ~20. Sequence shows it parsed the xlsx directly via inline `python3 -c "import zipfile…"` (the very pattern reproduced in the skill snippet), then wrote `build_enrichment.py` into the run dir and ran `python3 build_enrichment.py` (relative path). The script writes the samples block (lines 259-270) with:

```python
out["samples"].append(row(
    SAMPLE_KEYS, sampleId=sample,
    sampleDesc="Derived 1:1 sample placeholder for a planted ramet observation unit; tissue type is not separable from the synthetic identifier.",
    linkedObservationUnitIds=[ou], linkedBiologicalMaterialIds=[bm], …
    evidence_text="one ramet per clone per block; leaf, wood core, and DNA sampling described at narrative level",
    notes="Synthetic sample emitted to make each common-garden observation unit resolvable despite missing row-level sample IDs.",
))
```

Final agent_message tally: "461 biological materials, 1844 observation units, 1383 samples, 21 observed variables, 5 data files, 0 observations, 1351 analytical summaries, 14 linkage notes, 3 unresolved questions". F6 evidence: confirmed.

**hardened codex** (for contrast) — no `sample` token appears in any reasoning or agent_message stream; samples=0 was emitted silently. The hardened-cc log produces 4 linkage_notes, three of which are auto-generated per-column alignment notes — i.e. mechanical, not "decisions made". Hardened codex's 27 are mostly "Supplemental column(s) Table S1.X aligned to narrative variableId Y" repeated 20 times.

## D. Input-side check

Same canonical inputs. Same supplemental inventory (`12864_2019_6160_MOESM1_ESM.xlsx` + MOESM2..5 PDFs + html). Study JSONs are byte-identical (md5 `d6d8ce24…`). `experimental_design.notes` consistently says "TotalObservationUnits = 461 clones × 3 blocks = 1383 planted ramets" across all four baselines — so the OU shape divergence is purely a subagent interpretation difference, not an input change.

## E. Skill-side check (driver quotes per metric)

- **codex samples 0 → 1383** — driven by F6 block in `harness/skills/file_enrichment.md` ("emit ONE `samples` row per `observation_units` row … REQUIRED"). Codex followup adopted the rule verbatim (sample_id pattern `<obsUnitId>_sample`, scope=`samples` linkage_note, note text matches the skill's phrasing).
- **cc_opus linkage_notes 4 → 11** — driven by F7 ("typically ≥10 rows for a study with ≥4 supplemental files"). cc_opus emitted exactly 11, including one note per scope (BMs, OUs, samples) and one per analytical-summaries source. Quality is high (substantive decisions, not mechanical alignment).
- **codex linkage_notes 27 → 14** — F7 made codex CONSOLIDATE its previously chatty per-column alignment notes into denser, scope-tagged decisions. Net density improved even though count dropped.
- **followup cc_opus + codex compact 17.6 KB** — driven by F1 code change in `llm_harness.py:ensure_file_evidence` (unconditional emission).
- **followup OVs all carry narrative_variableId** — driven by F2 in `skeleton.py:build_miappe_skeleton`.
- **followup build_enrichment.py in auxiliary/<ts>/** — driven by F8 skill block; the actual archive move is performed by `archive_subagent_scratch_files()` (already present pre-F8). Crucial: F8 changed *behavior*, not just *housekeeping* — the hardened cc_opus run wrote to `/tmp/build_guerra_enrichment.py`, which is forensically invisible. Followup cc_opus writes to the run dir, captured.

## F. Attribution verdict

| Metric | Attribution | Notes |
|---|---|---|
| codex samples 0 → 1383 | **F6: 100%** | No other skill change targets samples. Reasoning text and code comments adopt F6 phrasing verbatim. |
| cc_opus linkage_notes 4 → 11 | **F7: 100%** | cc_opus landed exactly on the ≥10 target. Scope tags and per-decision pattern match F7 wording. |
| codex linkage_notes 27 → 14 | **F7: 100%** (consolidation, not regression) | Hardened 27 were 80% mechanical column-alignment notes. Followup 14 are substantive. Quality up, count down. |
| cc_opus OVs gain narrative_variableId | **F2: 100%** | Code change is deterministic. |
| codex OVs gain narrative_variableId | **F2: 100%** | Same. |
| compact file appears | **F1: 100%** | Code change is unconditional. |
| build_enrichment.py captured in auxiliary/ | **F8: 100%** | Skill caused the in-run-dir Write; harness archive step moved it. No `/tmp/` paths in followup logs. |
| codex analytical_summaries 429 → 1351 | **partial-preview-parse REQUIRED block: ~90%, F6: ~10%** | Codex used the skill's inline xlsx-parser recipe to enumerate every non-zero cell in Tables S1-S4 (1340 from xlsx vs 421 hardened). Also added 3 figure-PDF placeholder rows. |
| cc_opus analytical_summaries 429 → 325 | **regression: model interpretation, not skill-driven** | cc_opus opted for "per non-zero cell" only (no panel-b proportions, no S3/S4 per-SNP rows). Same skill text, different judgement call from cc_opus. |
| cc_opus OUs 1844 → 1383 | **REGRESSION, not skill-driven** | Hardened cc_opus emitted both ramet-level (1383, type=plant) AND clone-level analytical OUs (461, type=accession). Followup cc_opus dropped the 461 clone-level analytical OUs, keeping only ramets. F6 talks about samples, not OUs, so this is the model exercising fresh judgement and losing the dual-level enumeration. Codex KEPT both levels (1844). The narrative "461 clones × 3 blocks = 1383 ramets" supports either interpretation, but the dual-level emission is more downstream-useful. |

## G. Recommendation

**F6 + F8 victorious on guerra-2019.** F6 unblocked the samples-emission gap (codex 0 → 1383) without inflating cc_opus (already had it). F8 captured both followup parser scripts in `auxiliary/<ts>/`, recoverable for forensic audit; no `/tmp/` invocations.

**F7 working but asymmetric.** cc_opus hit the ≥10 target precisely (11) with high-quality scope-tagged notes. Codex consolidated 27 → 14 with quality going UP. Density is now comparable across harnesses. No tightening needed for this study; recheck on a study where hardened codex was at 5-8 notes to confirm the nudge generalizes.

**OU shape regression on cc_opus deserves a small skill clarifier.** Hardened cc_opus emitted dual-level OUs (1383 ramet + 461 clone-analytical = 1844) which mirrors how the paper actually uses the data (BLUP clone means for GWAS, ramet-level for raw phenotypes). Followup cc_opus collapsed to ramet-only. Suggested skill clarifier: "For clonal common-garden designs where the analysis uses BOTH per-ramet phenotypes AND per-clone analytical means (e.g. BLUPs for GWAS), emit OUs at BOTH levels: one ramet-level OU per planted ramet (type=plant), AND one clone-level OU per genotype (type=accession). Link the clone-level OU's `linkedSampleIds` to the analytical sample (mean BLUP)." That would re-instate codex's behavior on cc_opus.

**analytical_summaries asymmetry is data-side, not skill-side.** Codex enumerated every non-zero cell across all four S1-S4 sheets (1340 rows); cc_opus picked a narrower subset (~316 from xlsx). Both are defensible against the partial-preview block. If we want consistency, a "for matrix-style supplemental tables, emit one analytical_summaries row per non-zero cell across ALL sheets in the workbook" clarifier would force convergence on the higher count. Recommend deferring — codex's 1351 may be overcounting figure-derived PDFs.

---

Status: **DONE_WITH_CONCERNS**.

Concerns: (1) cc_opus dropped the clone-level analytical OUs (1844 → 1383) — a quiet regression from hardened. Codex preserved dual-level. Skill clarifier above would address. (2) analytical_summaries diverged 4x between the two followup harnesses (325 vs 1351) — both are defensible but downstream consumers will see very different shapes. Worth deciding which the v2 baseline target should reflect.
