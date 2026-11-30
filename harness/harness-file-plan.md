Yes. That structure makes sense, and it is a better decomposition.

What you are proposing is essentially:

- stop asking the agent to “do MIAPPE obsunits” as one blurry task
- create a dedicated supplemental-file enrichment skill
- scope it to the MIAPPE objects that actually depend on supplemental tables/files
- derive the extraction target from `miappe.json`, instead of hardcoding a half-custom schema/prompt

That is the right direction.

## Target Design

New skill:
- `harness/skills/file_enrichment.md`

Purpose:
- inspect local supplemental files in a run directory
- use paper context from ingest + study output
- extract row-level or near-row-level structured metadata for the MIAPPE objects that are file-dependent

Primary objects this skill should target:
- `biological_material`
- `observation_unit`
- `sample`
- `observed_variable`
- optionally `data_file`
- optionally `observations` or `measurements` as a project-specific extension, since MIAPPE describes values as being in data files but does not provide a first-class “observation row” object in the checklist itself

Not primary for this skill:
- `investigation`
- `study`
- `person`
- most ISA-like high-level metadata already handled by `llm_study`

## What The Skill Should Receive

The skill prompt should explicitly enumerate available resources with concrete paths.

Inputs to name in the skill:
- run directory
- ingest JSON
- study JSON
- `miappe.json`
- target-object schema file generated from `miappe.json`
- supplemental files directory
- optional file evidence artifact if present
- output path

The prompt should explain the role of each:
- `*_ingest.json`: paper text, methods, results, full-text context
- `*_llm_study.json`: high-level study facts already extracted
- `miappe.json`: authoritative field definitions and object graph
- target schema JSON: only the MIAPPE objects relevant to this task
- supplemental files: actual evidence source for row-level extraction
- file evidence JSON if present: helper index, not authoritative content

## Prompt Strategy

The new skill should have 3 parts.

1. Resources
- tell the agent exactly what is available
- state that underlying local files are primary evidence
- state that prior JSON outputs are context, not truth

2. Extraction target
- do not embed a giant bespoke schema in the prompt
- instead pass a generated JSON file containing only the top-level objects relevant to file enrichment
- include object definitions and field definitions pulled from `miappe.json`
- include connection graph fragments relevant to those objects

3. Task instructions
- inspect the supplemental files
- determine which target objects can be populated from which files
- extract row-level records when IDs are present
- preserve linkages across objects where possible
- distinguish:
  - biological material identity
  - observation unit
  - sample
  - observed variable definition
  - measured values / matrices

## Derived MIAPPE Target File

I agree this should be generated from `miappe.json`, not handwritten.

Suggested generated file, for example:
- `harness/resources/targets/file_enrichment_target.json`

Contents:
- selected objects from `miappe.json.object_graph`
- selected sections/fields for:
  - `BIOLOGICAL MATERIAL`
  - `OBSERVATION UNIT`
  - `SAMPLE`
  - `OBSERVED VARIABLE`
  - maybe `DATA FILE`
- field definitions
- connections
- extraction notes

This lets the skill say:
- “Read this target file and extract only these objects/fields.”

That is much cleaner than today’s `obsunit_harness_output_schema.json`.

## Recommended Output Shape

I would not reuse the current obsunit schema.

A better file-enrichment output would look more like:

```json
{
  "biological_materials": [],
  "observation_units": [],
  "samples": [],
  "observed_variables": [],
  "data_files": [],
  "observations": [],
  "linkage_notes": [],
  "unresolved_questions": []
}
```

Key design choice:
- `observed_variables` are definitions
- `observations` are row-level values if extractable
- `data_files` describe which matrix/file produced them

For Evans:
- `ST1_544_info` likely yields many `biological_materials`
- possibly also `observation_units`
- `ST13` and figure/GWAS tables likely yield `observed_variables` and maybe `observations`
- sample rows only if there are true traceable sampled tissues/libraries/physical samples with enough evidence

## How To Decide What MIAPPE Keys To Pass

Use this rule:

Pass only objects whose values are likely to come from supplemental files rather than narrative methods text.

Strong candidates:
- biological material provenance and IDs
- observation unit IDs and spatial/grouping structure
- sample IDs and sub-plant traceable materials
- observed variable definitions if tables are more precise than text
- data file descriptions
- observations/value matrices if present

Weak candidates:
- study title, site description, growth facility, general design prose
- these stay with `llm_study`

So this new skill is not “extract all MIAPPE”.
It is “enrich the file-dependent MIAPPE objects from supplemental evidence”.

## Suggested Skill Behavior

The skill should instruct the agent to work in phases:

1. Inventory files
- identify candidate files by type and content

2. Classify each file/sheet
- provenance/sample metadata
- observation-unit metadata
- trait matrix
- GWAS/marker results
- methods/supporting document
- irrelevant/noise

3. Build object records
- emit row-level records when IDs exist
- otherwise emit summarized records with explicit `notes`

4. Build links
- connect `sample -> obsUnit`
- connect `obsUnit -> biologicalMaterial`
- connect `observation -> variable`
- connect `observation/sample/unit -> source_file`

5. Record uncertainty
- ambiguous mappings go to `unresolved_questions` or `linkage_notes`

## Main Concern: Binary File Readability

Your concern is valid. This is the main operational risk.

Why it failed before:
- the prior run depended on general-purpose agent file inspection
- the harness toolset was weak for `.xlsx` / `.ods`
- there was no deterministic pre-extraction layer

Best fix options, in order:

1. Add a deterministic preprocessing step before the coding agent
- parse `.xlsx`, `.ods`, `.csv`, `.tsv`, maybe PDFs
- emit text/JSON previews per sheet/file
- include headers, row counts, sample rows, inferred types
- optionally emit full row JSON for small/medium sheets

This is the strongest fix.

2. Generate a `file_evidence_enriched.json` before the extraction skill
- but richer than the current one
- enough that the agent may not need to open binary files directly

3. Allow shell/tooling in the harness that can inspect binary office files
- unzip xlsx
- parse xml
- run text extraction on PDFs
- this helps, but is less reliable than preprocessing

4. Convert office files into normalized JSON artifacts up front
- e.g. one JSON per sheet
- then the skill works entirely on text/JSON

If you want this to be robust for coding agents, I strongly recommend:
- do not rely on the agent directly reading raw `.xlsx` / `.ods`
- preprocess them into structured JSON first

## Concrete Plan

I would implement this in this order:

1. Define the new skill contract
- `file_enrichment.md`

2. Define the generated target file
- subset of `miappe.json`

3. Define a new output schema
- file-enrichment-specific
- row-level objects, not summaries

4. Add or improve preprocessing for supplemental files
- especially spreadsheets

5. Update harness entrypoint later
- prompt points only to the skill and concrete paths

## Compact Execution Plan For Next Turn

When you clear context, the implementation task should be:

1. Create `file_enrichment.md`
2. Create a generator or static builder for a MIAPPE subset target file from `miappe.json`
3. Draft the new output schema for file enrichment
4. Do not yet wire it into the old obsunit flow unless requested
5. Optionally sketch a preprocessing artifact format for spreadsheets

If you want, after context reset I can execute exactly that plan.
