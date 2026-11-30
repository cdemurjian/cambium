# Kickoff: Comprehensive pipeline-quality audit (how good is our output, really?)

**Repo:** `/home/cdemu/code/ai-metadata-extraction` (branch `gold_standard`). The pipeline turns plant-science PDFs into MIAPPE-aligned `*_skeleton.json`. Stages live in `harness/pipeline/`; see `CLAUDE.md`.

## Workspace setup — DO THIS FIRST (another agent is actively working on `gold_standard`)
Work in an isolated git worktree on your own branch so you don't collide on shared files/commits:
```bash
cd /home/cdemu/code/ai-metadata-extraction
git worktree add ../aime-audit -b pipeline-audit gold_standard
cd ../aime-audit
# gitignored data/venv are NOT copied into a worktree — symlink them (this audit READS outputs/, so it must see them):
ln -s ../ai-metadata-extraction/outputs    outputs
ln -s ../ai-metadata-extraction/input_pdfs input_pdfs
ln -s ../ai-metadata-extraction/.venv      .venv   # shares the installed env; or run `uv sync`
ln -s ../ai-metadata-extraction/.env       .env    # only needed if you re-run any LLM stage (the audit shouldn't)
```
This audit is read-only on `outputs/` and writes its report to the tracked `harness/analysis/` — commit that on your `pipeline-audit` branch only. The human controls merges/pushes. Don't edit the shared `gold_standard` checkout directly.

**Concurrent work in flight (read this):** A separate chat is *actively implementing the ingest-acquisition P-fixes* in the main checkout (editing `config.py`, `ingest.py`, `artifact.py`, `helpers.py`). This does NOT affect your audit, but stay clean about it:
- Your worktree branches off `gold_standard`'s last commit, so you will **not** see their uncommitted P-fix code — that's correct and expected. You are auditing the **existing batch outputs** (`outputs/harness_test_v3_260525/<slug>_cc/`), which predate and are independent of their changes.
- **Do not re-run any pipeline stage** (no ingest, no LLM calls) — audit the artifacts already on disk. The ingest chat owns re-ingestion; if you see new `outputs/reingest_*` dirs appear, ignore them.
- **Do not propose ingest/file-acquisition fixes** in your "new fixes" list — those are already owned and specced (`ingest_acquisition_KICKOFF.md`). Focus your new-fix recommendations on the *other* phases: study extraction, file-enrichment quality, obsunits, skeleton post-processing, NER grounding, ontology-accession justification.

**Goal of this chat:** evaluate how well the *whole pipeline* is doing — phase by phase AND end-to-end — by comparing the **source paper (in the ingest JSON) against the final skeleton**: does the output faithfully represent the paper? What's hallucinated, omitted, or wrong? Then identify a prioritized set of **new fixes** (distinct from the ingest-acquisition work already planned). The output should be **presentation-ready** — it will be turned into slides/a report for leadership. **Use a Workflow** for the fan-out (you have explicit opt-in).

## The pipeline (9 stages) and their outputs
`ingest → llm study → artifact → llm_harness file-enrichment → llm obsunits → ner → skeleton → ner --depparse → skeleton`. Per `outputs/<run>/`: `*_ingest.json` (parsed paper sections + CrossRef + file inventory — **this is the source-of-truth paper text**), `*_llm_study.json`, `*_file_evidence(_compact).json`, `*_file_context.json`, `*_llm_file_enrichment.json`, `*_llm_obsunits.json`, `*_ner_*.json`, `*_skeleton.json` (the final MIAPPE output). Skeleton top-level keys: `investigation`, `study_metadata`, `biological_materials`, `observation_units`, `samples`, `observed_variables`, `environment`, `experimental_design`, `unresolved_questions`.

## What's ALREADY known — build on this, do NOT re-derive (findings from the prior session)
Read these memory files first: `phase3-5a-cc-correct-codex-fabricates`, `ner-oom-root-cause-vector-sentence-bloat` (in `~/.claude/.../memory/`).
- **CC (claude-code) is the chosen quality path; codex fabricates** — so **evaluate the `_cc` runs**, not `_codex`. Codex invents synthetic per-individual rows (`<slug>_BM_0001…`) and bloats matrix cells into BMs (§5b: le_floch_codex = 43k BMs) and `analytical_summaries` (§5c: knoch_codex = 120k rows).
- **§5a:** when a study's per-individual data is **not in the staged supplements**, CC correctly emits 0 at the supplemental layer (skeleton backfills 1) and flags it; codex fabricates. So a "low BM count" is often *correct*, not a bug — check whether the paper's per-individual data was actually available.
- **NER memory bug is FIXED** (vector-sentence bloat → `ner_vectors.json` was 2.7 GB; truncated + streaming chunks; peak 13 GB→2.9 GB; 35M-char input now runs at 4.5 GB). NER input = ingest narrative + flattened file-enrichment output (NOT raw supplements).
- **Ingest acquisition gaps** are being fixed in a separate chat (`harness/analysis/ingest_acquisition_KICKOFF.md` + `ingest_acquisition_improvement_260529.md`): nagle/zhang per-individual data lives in repos (ORNL/SRA) the pipeline doesn't yet fetch.
- Recently shipped (working tree, uncommitted): `.docx` supplement parsing, floor-test "Path A" (guerra), an emit-0/name-the-deposit anti-fabrication guardrail in `file_enrichment.md`.
- The 32-run batch is at `outputs/harness_test_v3_260525/<slug>_{cc,codex}/`. Known per-study counts grid: regenerate with the python snippet in `HANDOFF_phase3_260526.md` §8.

## What to evaluate

### A. End-to-end faithfulness (the core ask) — per study, compare ingest JSON vs final skeleton
For each study, read `*_ingest.json` (the paper text — `section_text_plain` / `sections`) and `*_skeleton.json`, then audit **each skeleton section against what the paper actually says**, grounding every judgment in a quote from the ingest text:
- `study_metadata` / `investigation`: title, organism + genus/species + NCBI taxon, design type, persons/affiliations/institution, start/end dates, growth facility & cultural practice, site/country + coordinates (geocoded — verify plausibility), `associatedPublication` DOI.
- `biological_materials`: does the count + the IDs match the panel the paper describes? Real IDs vs synthetic placeholders? infraspecificName.
- `observation_units` / `samples`: consistent with the described design + replication? Backfilled placeholder vs enumerated?
- `observed_variables`: do the traits match the paper's measured traits? Are `traitEntity`/`traitCharacteristic`/method/scale + the **ontology accessions (PO/PATO/etc.) actually justified**, or guessed?
- `experimental_design`, `environment` (envParams).
Flag per section: **HALLUCINATION** (in skeleton, not supported by paper), **OMISSION** (in paper, missing from skeleton), **ERROR** (wrong value), **UNSUPPORTED_ACCESSION**. Give each section a fidelity score (0–5) with the supporting/contradicting quote.

### B. Per-phase code + output health
For each stage (ingest, llm study, artifact/file-enrichment, obsunits, ner, skeleton), review the code + 2–3 studies' intermediate outputs for correctness/robustness issues and concrete improvement ideas. Note where a downstream error originates (e.g., a wrong skeleton field traced back to which stage produced it).

### C. Gold-standard scoring (where gold exists)
Run `evaluate.py` (gold vs skeleton field comparator) for the gold studies and summarize field-level precision; note where the gold stubs themselves need curator sign-off.

## Existing tooling to reuse (don't reinvent)
- `harness/analysis/evaluate.py` — field-by-field gold-vs-skeleton comparator.
- `harness/analysis/skeleton_summary.py` — row-count summary across run dirs.
- `harness/analysis/report_skeletons.py` — HTML field-completeness report.
- `harness/analysis/review_harness_runs.py` — spawns a per-run MIAPPE review subagent against `harness/resources/schemas/miappe_run_review_schema.json` (currently uses **codex**; repoint to **claude-code** since CC is the quality path). This is the existing per-run review pipeline.
- Gold standard: `evaluation/gold_standard/*_gold.json` (stubs — flag where they need sign-off).
- Note: there is **no existing 32-run meta-analysis**; `harness/analysis/meta_analysis_260525.md` covers only the 4 pre-batch trial studies. This audit IS that missing analysis.

## Studies to evaluate (use the `_cc` runs; drop `_codex`)
In `outputs/harness_test_v3_260525/`: evans-2014, geraldes-2013/2014/2015, guerra-2019, suarez-gonzalez-2016, mckown-2013/2017/2018, nagle-2023-regeneration, nagle-2023-rooting, zhang-2018 (Phase 3 + trial), and gold: heuermann_2024, hobby_2025, knoch_2024, le_floch_2026 — all the `<slug>_cc/` dirs. Each has both `*_ingest.json` and `*_skeleton.json`. Caveat: guerra/nagle/zhang are §5a "honest-zero" cases (per-individual data not in supplements) — judge fidelity against *what was available*, not against the paper's headline N.

## Suggested workflow (paste/adapt and run it; tune the fleet to budget)
```javascript
export const meta = {
  name: 'pipeline-quality-audit',
  description: 'End-to-end faithfulness (ingest paper vs final skeleton) + per-phase health + prioritized new fixes',
  phases: [
    { title: 'Faithfulness', detail: 'per-study: compare ingest paper vs skeleton, section by section' },
    { title: 'PhaseHealth', detail: 'per-stage code+output review' },
    { title: 'Synthesize', detail: 'scorecard + prioritized new fixes, presentation-ready' },
  ],
}
const ROOT = '/home/cdemu/code/ai-metadata-extraction'
const RUN = `${ROOT}/outputs/harness_test_v3_260525`
const STUDIES = ['evans-2014','geraldes-2013','geraldes-2014','geraldes-2015','guerra-2019',
  'suarez-gonzalez-2016','mckown-2013','mckown-2017','mckown-2018','nagle-2023-regeneration',
  'nagle-2023-rooting','zhang-2018','heuermann_2024','hobby_2025','knoch_2024','le_floch_2026']
const STAGES = ['ingest','llm(study)','artifact+file-enrichment','llm(obsunits)','ner','skeleton']

const FIDELITY = { type:'object', additionalProperties:false, properties:{
  study:{type:'string'},
  sections:{type:'array', items:{type:'object', additionalProperties:false, properties:{
    section:{type:'string'},
    fidelity_0_5:{type:'integer'},
    issues:{type:'array', items:{type:'object', additionalProperties:false, properties:{
      kind:{type:'string', enum:['HALLUCINATION','OMISSION','ERROR','UNSUPPORTED_ACCESSION','OK']},
      detail:{type:'string'}, paper_quote:{type:'string'}}, required:['kind','detail','paper_quote']}}},
    required:['section','fidelity_0_5','issues']}},
  overall:{type:'string'}}, required:['study','sections','overall'] }

phase('Faithfulness')
const audits = (await parallel(STUDIES.map(s => () =>
  agent(`Audit study "${s}". Read ${RUN}/${s}_cc/${s.replace(/_/g,'-')}_ingest.json (the SOURCE paper: section_text_plain / sections) and ${RUN}/${s}_cc/${s.replace(/_/g,'-')}_skeleton.json (final output). For EACH skeleton section (study_metadata/investigation, biological_materials, observation_units, samples, observed_variables, experimental_design, environment), judge fidelity to the paper and flag HALLUCINATION / OMISSION / ERROR / UNSUPPORTED_ACCESSION, each grounded in a quote from the ingest text. NOTE: low per-individual counts may be CORRECT if the paper's per-individual data isn't in the supplements (§5a) — judge against what was available. Return structured findings.`,
    { label:`audit:${s}`, phase:'Faithfulness', schema:FIDELITY, agentType:'Explore' })
))).filter(Boolean)

phase('PhaseHealth')
const health = (await parallel(STAGES.map(st => () =>
  agent(`Review pipeline stage "${st}" in ${ROOT}/harness/pipeline/. Read its code + 2-3 studies' intermediate outputs under ${RUN}/<slug>_cc/. Identify correctness/robustness issues and concrete improvements. Cite file:function. Build on known findings (NER memory fixed; codex fabrication; §5a/b/c) — find NEW issues. Return a prose review + a bulleted issue list.`,
    { label:`stage:${st}`, phase:'PhaseHealth' })
))).filter(Boolean)

phase('Synthesize')
const report = await agent(`You are writing a presentation-ready pipeline-quality report for leadership.
FAITHFULNESS AUDITS:\n${JSON.stringify(audits,null,2)}\nPHASE REVIEWS:\n${JSON.stringify(health,null,2)}
Write GitHub-flavored markdown: ## Executive summary (how good is the pipeline, 1 paragraph + a per-section fidelity scorecard table averaged across studies) ## End-to-end fidelity findings (top recurring HALLUCINATION/OMISSION/ERROR patterns, with study + quote) ## Per-phase health (one block per stage) ## Prioritized NEW fixes (ordered; each: what, where file:function, impact×effort, expected fidelity gain — EXCLUDE the already-planned ingest-acquisition P-fixes and the already-shipped NER/§5a fixes) ## What's working well. Be concrete; cite studies + quotes; don't invent.`,
  { label:'synthesize-report', phase:'Synthesize' })
return { audits, health, report }
```
After it runs, save the synthesized report to `harness/analysis/pipeline_quality_audit_<YYMMDD>.md` and present the scorecard. Scale the fleet up (more studies, adversarial verify of each flagged hallucination, a completeness critic) if you want higher confidence — the more rigorous, the better for the leadership deck.

## What to produce
A **presentation-ready** `harness/analysis/pipeline_quality_audit_<date>.md`: (1) executive summary + per-section fidelity scorecard, (2) end-to-end findings with paper-quote evidence, (3) per-phase health, (4) a prioritized list of **new** fixes (not the ingest P-fixes, not the already-shipped NER/§5a work), (5) what's working. This + the ingest-acquisition fixes + the NER fix become the leadership story: *what we found, what we fixed, what's next.*

## Don't break / gotchas
- `outputs/` is gitignored (ephemeral); never `git add` it. Don't re-run expensive LLM stages — audit the *existing* outputs.
- Evaluate `_cc` runs; codex is being retired.
- Geocoding in skeleton.py is network-dependent.
- Test suite baseline: `uv run pytest tests/ -q` → 1 pre-existing `test_build_gold_from_isatab` failure (unrelated).
