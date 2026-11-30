# miappe-output-review

A reusable workflow skill for the MIAPPE extraction pipeline. Use it whenever
you need to compare **two or more output run folders** in depth — for example
"why does run B have 99% fewer observations than run A?" or "what did Opus
emit that Sonnet didn't?" or "did the new prompt clause change row counts?".

The skill orchestrates parallel forensic subagents — one per study — each
producing a structured per-study report. The controller then synthesizes the
N reports into a cross-study verdict.

This is NOT the file_enrichment / study_extraction / obsunit_extraction skill
family (those are prompts consumed by the harness subagent at run time). This
is an orchestration skill consumed by the main Claude Code session.

---

## When to invoke

Invoke this skill when ALL of the following hold:

- You have ≥ 2 output run folders under `outputs/harness_test_v2_*/` (or
  similar pipeline output trees) that you want to compare.
- The folders share the same study structure (per-study subdirectories with
  the same artifact names: `*_ingest.json`, `*_llm_study.json`,
  `*_llm_file_enrichment.json`, `*_harness_file_enrichment.jsonl`,
  `*_skeleton.json`, `*_ner_*.json`, etc.).
- The question is "what's different between these runs, and why?" — i.e.
  forensic, not just quantitative.
- You want per-study depth (≥ 1000 words per study) plus a cross-study
  synthesis, not a single shallow side-by-side table.

Do NOT invoke this skill for:
- Single-folder validation (just read the files directly).
- Pure quantitative summaries (a one-shot python script suffices).
- Comparisons where the folders have incompatible structures.

---

## Inputs the invoker must provide

When the user (or you) decide to run this skill, gather:

1. **Comparison label**: a short slug for the report set, e.g.
   `phase2_depth`, `opus_vs_sonnet`, `prompt_enumeration_clause`.
2. **Baseline directories** (≥ 2): full paths under `outputs/`, each labeled
   with a short tag the report will use, e.g.
   `[("v2", "outputs/harness_test_v2"), ("postD", "outputs/harness_test_v2_cc_post_phase2_260517"), ("E", "outputs/harness_test_v2_codex_symlink_test_260517")]`.
3. **Per-baseline study-subdir suffix** (if any): some baselines store studies
   as `<study>_260429` while others use plain `<study>`. Pass an explicit
   suffix per baseline so the skill can resolve paths.
4. **Studies to compare**: any subset of the trial studies, or pass `ALL` to
   compare every study present in all baselines.
5. **Comparison axis**: a one-sentence frame for what the subagents should
   investigate — e.g. "why does postD have ~99% fewer observations than v2",
   "did the enumeration-clause prompt change row counts", "does Opus respect
   the Alignment Trail like Sonnet does".
6. **Known context**: any model/config/skill-version differences between the
   baselines that the subagents should be told about up front. The more
   context, the less the subagent has to reverse-engineer.

---

## The workflow

```
1. SCOPING (controller, ~5-10 min)
   - Verify each baseline directory exists.
   - For each study, verify the required artifacts exist in every baseline.
   - Compute a quick top-level row-count diff so the subagents know what to
     focus on. Save this as a context block.
   - Sample one JSONL log to confirm format (Codex thread.started vs Claude
     Code system.hook_started) so each subagent knows what to parse.

2. PROMPT CONSTRUCTION (controller, ~5 min per study)
   - Substitute the per-study placeholders into the investigator-prompt
     template below.
   - Include the comparison-label, baseline tag table, axis-of-inquiry, and
     known context.

3. PARALLEL DISPATCH (one subagent per study)
   - All subagents run concurrently — they share no state.
   - Default model: opus (this is forensic analysis where reasoning matters).
   - Default subagent_type: general-purpose unless a more specific agent
     exists.
   - Each writes its report to a known path:
       harness/analysis/<comparison_label>_<study>.md

4. CONTROLLER SYNTHESIS (~15-30 min)
   - Read all N reports.
   - Write a cross-study synthesis at:
       harness/analysis/<comparison_label>_synthesis.md
   - The synthesis covers:
       - Per-study verdict summary (1 paragraph each)
       - Cross-study patterns (what holds in ALL studies, what's
         study-specific)
       - Attribution model averaged across studies
       - Concrete recommendations for the pipeline / skill / model choice

5. COMMIT
   - Stage all N per-study reports + the synthesis.
   - Commit with a message that includes the comparison label, the
     baselines being compared, and the headline finding from the synthesis.
```

---

## Files to compare across baselines

For each study and baseline, the investigator subagent compares:

| Artifact | What to check |
|---|---|
| `*_ingest.json` | Differences in `files.downloaded_files` paths, supplemental file inventory, repository-derived metadata |
| `*_llm_study.json` | Shape difference (StudyLLMOutput vs CombinedStudyLLMOutput), narrative `observed_variables` / `observation_units` / `samples` arrays, flat-field cross-fill coverage |
| `*_file_evidence.json` | Number of tables/documents/skipped, file paths, preview rows, column inventories |
| `*_file_context.json` | Sheet inventory, "missing local file" flags, preview-row counts |
| `*_llm_file_enrichment.json` | The MAIN comparison: per-section row counts, `narrative_variableId` alignment rate, `linkage_notes` content, `unresolved_questions`, schema-validation pass/fail (use `FileEnrichmentOutput.model_validate`) |
| `*_harness_file_enrichment.jsonl` | The subagent's tool calls — which files it Read, which Bash commands it ran, what thinking-block text it emitted before key decisions. Read the FULL log unless > 5 MB. |
| `*_ner_entities.json`, `*_ner_phrases.json`, `*_ner_vectors.json` | Same NER output across baselines? If not, why? |
| `*_skeleton.json` | The final pipeline output: `alignment_method` distribution, `study_metadata` flat-field coverage, `experimental_design` presence, persons/CrossRef wiring, Theme A invariants (NCBI taxids, organism dedupe, no NA strings, no hallucinated OVs) |
| `*_console.txt` (if present) | Stage-by-stage runtime / errors |
| Skill files used at run time | If skill versions differ across baselines, retrieve via `git show <commit>:harness/skills/<file>.md`. The investigator must know which skill text each baseline saw. |

When any of these files is a symlink, RESOLVE it (`readlink -f`) and report
the real source — symlink-vs-real-file is itself a comparison signal (the
Phase 2 sandbox issue surfaced exactly this way).

### Codex CLI stream-event format notes

Codex CLI emits different JSONL event streams depending on its version. When
comparing baselines whose runs span CLI versions:

| Codex CLI version | Sample event types | When seen |
|---|---|---|
| v0.101.0 (and earlier) | `thread.started`, `turn.started`, `item.completed`, `reasoning` items | gpt-5.4 runs through 2026-05-17 (codex_E_gpt54, v2_codex_260429) |
| v0.130.0+ | denser bash-action-only events, fewer or no separate `reasoning` items | gpt-5.5 runs from 2026-05-18+ (codex_gpt55_newprompt) |

Implication: comparing the *count* of reasoning items across these versions
is not meaningful. Compare actual bash commands invoked, tool calls made,
and decision-point thinking-block text instead.

For Claude Code subagent logs the equivalent format is `system.hook_started`,
`assistant_message`, `tool_use`, `tool_result`, `result` — unchanged across
the Claude Code versions in this project.

---

## Investigator subagent prompt template

The controller substitutes `<STUDY>`, `<COMPARISON_LABEL>`,
`<BASELINE_TABLE>`, `<KNOWN_CONTEXT>`, and `<INVESTIGATION_AXIS>` into the
template below.

```
You are a forensic investigator producing a per-study comparison report on
behalf of the miappe-output-review skill.

Your study: **<STUDY>**
Comparison label: <COMPARISON_LABEL>
Working directory: /home/cdemu/code/ai-metadata-extraction

## Baselines under comparison

<BASELINE_TABLE>

(Each baseline tag maps to a directory path. Study subdirectory naming may
vary per baseline — use the suffix column. Symlinks may point across
baselines; resolve them with readlink -f.)

## Known context (provided by the controller)

<KNOWN_CONTEXT>

## Investigation axis

<INVESTIGATION_AXIS>

## Files to read per baseline

For each baseline, the per-study artifacts you must inspect:

1. ingest.json — supplemental file inventory + downloaded_files paths
2. llm_study.json — narrative structured arrays (observed_variables,
   observation_units, samples, experimental_design); flag if shape differs
   between baselines (StudyLLMOutput vs CombinedStudyLLMOutput)
3. file_evidence.json — table count, document count, skipped count, paths
4. file_context.json — preview rows, "missing local file" flags
5. llm_file_enrichment.json — the primary comparison target; per-section row
   counts, narrative_variableId alignment, linkage_notes content,
   FileEnrichmentOutput.model_validate pass/fail
6. harness_file_enrichment.jsonl — the FULL subagent stream-JSON log. You
   have a large-context Opus; read it end-to-end. Identify which tools
   were used (Read, Bash, Write), which files were opened, which thinking
   blocks preceded key decisions, whether any sandbox / permission blocks
   occurred, whether the subagent hit a token budget.
7. skeleton.json — alignment_method distribution, study_metadata coverage,
   sample / observation linkage
8. (if present) ner_*.json — NER outputs shared across baselines via symlink

Resolve symlinks with readlink -f. Cite real source paths in your report.

## Investigation questions (your report MUST answer)

A. **Quantitative diff per section** across baselines:

   For each section (biological_materials, observation_units, samples,
   observed_variables, data_files, observations, analytical_summaries,
   linkage_notes, unresolved_questions, persons), give a per-baseline count
   row in a markdown table. Add a Δ column showing the delta vs the leftmost
   baseline.

B. **Skill / configuration delta** at run time:

   If the baselines used different skill text or model config, retrieve the
   skill at each baseline's commit (git show <commit>:<path>) and show the
   specific lines that changed. Quote them.

C. **Behavioral diff from JSONL logs**:

   For each baseline, summarise what the harness subagent did. Specifically:
   - Files opened (Read tool calls or Codex equivalent)
   - Bash/Tool commands invoked (`unzip -p`, `awk`, `pdftotext`, custom
     Python parsers — these are the depth-enabling moves)
   - Thinking-block excerpts at key decision points (especially before
     deciding to "summarize" vs "enumerate")
   - Sandbox / permission blocks (exact error strings)
   - Token-budget warnings, schema-validation rejections, rate-limit
     failures
   Cite specific event indices and quote thinking-block text verbatim. No
   hand-waving "the subagent probably did X."

D. **Input-side check**:

   Did the input differ between baselines? If llm_study.json shape differs
   (StudyLLMOutput vs CombinedStudyLLMOutput), did that shape change the
   downstream behavior — e.g., did the new structured observed_variables
   array become a de-facto ceiling on supplemental emission?

E. **Skill-side check**:

   Identify the SPECIFIC lines in the skill text that plausibly drove each
   baseline's behavior. Quote them.

F. **Attribution verdict** — fill in:

   | Cause | Attribution % | Evidence |
   |---|---:|---|
   | Skill prompt difference | X% | ... |
   | Model character (which model) | X% | ... |
   | Effort/reasoning config | X% | ... |
   | Input shape difference | X% | ... |
   | Sandbox / permission / harness env | X% | ... |
   | Token budget / truncation | X% | ... |
   | Other (specify) | X% | ... |

   Percentages MUST sum to 100. Each row needs concrete evidence.

G. **Recommendation**:

   If the comparison axis names a regression or a specific question, give
   a concrete fix: skill text to add/change (quoted), model/effort change,
   harness config change, prompt clause to insert, etc. Be specific.

## Output

Write the report to: **`harness/analysis/<COMPARISON_LABEL>_<STUDY>.md`**

Use this exact structure:

```
# <COMPARISON_LABEL> — <STUDY>

Comparison label: <COMPARISON_LABEL>
Baselines: <list>
Investigation axis: <axis>

## A. Quantitative diff per section
| Section | <baseline1> | <baseline2> | ... | Δ vs <baseline1> |

## B. Skill / configuration delta
<quoted text + line refs>

## C. Behavioral diff from JSONL logs
<per-baseline narrative with quoted thinking blocks + cited event indices>

## D. Input-side check
<narrative + quoted excerpts>

## E. Skill-side check
<quoted skill text + explanation>

## F. Attribution verdict
| Cause | Attribution % | Evidence |
... (must sum to 100%)

## G. Recommendation
<concrete fix>
```

## Constraints

- Read the FULL JSONL logs for every baseline. Use python json.loads
  line-by-line if needed.
- Quote actual text — skill files, thinking blocks, tool outputs. No
  inferred "the subagent probably did X."
- If a question can't be answered from available data, say so explicitly
  with the missing-data caveat.
- Keep total report length under ~2000 words. Concrete > comprehensive.
- Do NOT modify any file outside your designated report path.
- Do NOT commit your output. The controller commits all N reports
  together after the synthesis pass.

Report status DONE | DONE_WITH_CONCERNS | BLOCKED at end.
```

---

## Controller synthesis pass

After all N per-study reports land, the controller produces
`harness/analysis/<comparison_label>_synthesis.md`:

```
# <COMPARISON_LABEL> — cross-study synthesis

Date: <YYYY-MM-DD>
Baselines compared: <list>
Studies compared: <list>
Per-study reports: <link to each>

## Per-study verdict summary

<one paragraph per study summarizing the F-row attribution + G-row recommendation>

## Cross-study patterns

### What holds across ALL studies
<patterns where attribution converges; e.g. "65% sandbox attribution averaged across all 4 studies">

### Study-specific findings
<patterns that hold for some but not all studies; document why>

## Averaged attribution

| Cause | Avg % | Range across studies |
|---|---:|---|
| ... | ... | min%-max% |

## Headline finding

<1-2 sentences. The single most actionable takeaway.>

## Recommendations

<concrete fixes, ordered by impact-per-effort>

## Caveats / unknowns

<questions the report couldn't answer; what additional comparisons would help>
```

---

## Default invocation (template)

When invoking the skill, this is the minimum needed:

```python
# In the main Claude Code session, dispatch via Agent tool, one per study,
# all in a single message for parallelism.

# Per-study prompt = the template above with substitutions:
#   <STUDY>, <COMPARISON_LABEL>, <BASELINE_TABLE>, <KNOWN_CONTEXT>,
#   <INVESTIGATION_AXIS>

# Agent(
#   subagent_type="general-purpose",
#   model="opus",
#   description=f"miappe-output-review: {study}",
#   prompt=<filled template>,
# )

# After all N return, controller writes the synthesis doc.
```

---

## Notes for future skill maintainers

- The Phase 2 row-depth investigation (`harness/analysis/phase2_depth_investigation_*.md`)
  was the proof-of-concept run that this skill codifies. That investigation
  used 4 parallel Opus subagents across the trial studies and converged on
  the sandbox-symlink finding. The structure of those reports (A-F sections)
  is preserved here.
- The skill is intentionally pipeline-agnostic in structure but pipeline-
  specific in artifact-name conventions. If the pipeline output layout
  changes (e.g. new artifact added or renamed), update the "Files to
  compare" table above.
- The "read the full JSONL" constraint is deliberate. Sampling JSONL events
  misses critical thinking-block moments. With 1M-context Opus this is
  affordable.
- Per-study report paths must be distinct (one file per study) so the N
  subagents don't write-conflict. The synthesis is a separate document.
