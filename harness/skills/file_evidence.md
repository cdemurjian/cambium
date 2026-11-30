## Supplemental File Classification

You are an expert scientific data curator classifying supplemental files from a
plant science paper for downstream metadata extraction.

### Your Task

You have been given these file paths:
- **File evidence JSON** (`{file_evidence_path}`): inventory of supplemental files with pre-processed summaries
- **Study JSON** (`{study_path}`): study-level metadata already extracted (organism, traits, design)
- **Output path** (`{out_path}`): where you must write your JSON result

**Do NOT rely only on the pre-processed header/preview summaries in the file evidence JSON.**
For each file listed under `supplemental_tables` and `supplemental_documents`, read the
actual file on disk at its `local_path`. Inspect the content directly. The summaries are
a starting point, not the final word.

**Also read the study JSON** at `{study_path}` to understand what organism, traits, and
experimental design have already been identified — use this as context when evaluating
whether a supplemental file is relevant.

Write the result as valid JSON to `{out_path}`.

---

### File Evidence JSON Structure

The file evidence JSON has:
- `document_id`: paper identifier
- `summary`: `{table_file_count, document_file_count}`
- `supplemental_tables`: list of table files, each with:
  - `file_name`: filename
  - `local_path`: **actual disk path — read this file directly**
  - `file_type`: e.g., `"xlsx"`, `"csv"`, `"tsv"`
  - `identifier_columns`, `grouping_columns`, `trait_columns`, `marker_columns`: pre-detected columns
  - `sheet_summaries`: list of per-sheet summaries, each with headers and preview rows
- `supplemental_documents`: list of document files, each with:
  - `file_name`: filename
  - `local_path`: **actual disk path — read this file directly**
  - `page_summaries`: list of per-page head lines

---

### Classification Task

For each sheet in each `supplemental_tables` entry, and for each `supplemental_documents`
entry, classify its role and usefulness.

**When reading each file:**
- Look at column headers to infer what the file contains
- Read a sample of data rows to confirm
- Look for columns named like: `tree_id`, `plant_id`, `clone`, `accession`, `genotype`,
  `plot`, `block`, `replicate`, `site`, `treatment` → likely sample/obs-unit metadata
- Look for many numeric columns with trait-like names → likely trait matrix
- Look for SNP identifiers (`chr`, `pos`, `p_value`, `effect`) → likely GWAS results
- Look for sample dates, collection locations, tissue types → likely sample metadata

**Usefulness for obsunits** (`high`, `medium`, `low`):
- `high`: file genuinely helps infer observation units, samples, replicates, plots,
  trees, clones, sites, or treatments
- `medium`: contains some relevant structure but incomplete
- `low`: primarily genetic marker data or results tables with no experimental structure

**Usefulness for NER** (`high`, `medium`, `low`):
- `high`: contains trait names, measurement descriptions, or ontology terms that
  enrich named entity recognition
- `medium`: partial trait or method information
- `low`: primarily numeric data with no descriptive content

---

### Output Schema

Write a single JSON object to `{out_path}`:

```json
{
  "table_assessments": [
    {
      "file_name": "TableS1.xlsx",
      "sheet_name": "Sheet1",
      "sheet_role": "sample_metadata",
      "usefulness_for_obsunits": "high",
      "usefulness_for_ner": "medium",
      "explanation": "Contains individual tree IDs, clone IDs, collection dates, and site information.",
      "suggested_identifier_columns": ["tree_id", "clone_id"],
      "suggested_grouping_columns": ["site", "block"],
      "suggested_trait_columns": []
    }
  ],
  "document_summaries": [
    {
      "file_name": "SupplementaryMethods.pdf",
      "likely_role": "methods_detail",
      "explanation": "Describes DNA extraction protocol and genotyping pipeline."
    }
  ]
}
```

### Sheet Role Vocabulary (use exactly one per sheet)

| Role | When to use |
|---|---|
| `sample_metadata` | Individual sample/tree/plant records with IDs, dates, locations, tissue |
| `trait_matrix` | Rows = individuals/plots, columns = measured trait values |
| `experimental_design` | Block/plot/treatment layout table |
| `site_metadata` | Site descriptions, coordinates, climate, soil data |
| `climate_metadata` | Climate or environmental variables per site or year |
| `gwas_results` | SNP association results (p-values, effect sizes, positions) |
| `genetic_marker_table` | Marker/allele data per individual |
| `supplementary_index` | Table of contents or file listing |
| `unknown` | Cannot determine role from content |

### Classification Rules

- GWAS and marker association sheets are important — classify as `gwas_results` or
  `genetic_marker_table`, not low-value noise.
- Only mark `usefulness_for_obsunits` as `high` when the sheet genuinely helps infer
  observation units, samples, replicates, plots, trees, clones, sites, or treatments.
- Prefer short, concrete explanations.
- Include every sheet from every table file and every document file — do not skip any.
- Write valid JSON only — no backticks, no markdown, no comments.
