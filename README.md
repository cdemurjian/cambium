# CAMBIUM

**C**urated **A**nnotation of **M**IAPPE **B**iological **I**nformation from **U**nstructured **M**anuscripts

A pipeline for converting plant science publications into MIAPPE-compliant metadata for [TreeGenes/TPPS](https://treegenesdb.org).

> Cambium is the thin layer of a tree where growth actually happens — the boundary that turns
> undifferentiated material into structure. That is what this tool does to a publication.

## Overview

Many plant genomics datasets remain difficult to integrate due to incomplete or inconsistent metadata. CAMBIUM reads scientific papers plus their related files and produces structured, ontology-grounded metadata aligned with [MIAPPE](https://www.miappe.org/).

The governing constraint is that it does not invent rows. Where a publication's supplements
carry no per-individual table, CAMBIUM emits zero biological materials and records *why* in
`unresolved_questions` and `linkage_notes`, rather than synthesizing placeholder identifiers
from a narrative count. Those notes are part of the deliverable: they are the worklist a
human curator still owns.

Current outputs include:

- study-level MIAPPE JSON with evidence and confidence
- observation-unit and sample metadata
- ontology-grounded observed-variable skeletons
- supplemental-file evidence summaries for downstream extraction

The active implementation lives under `harness/pipeline/`. The legacy `code/pipeline/` mirror was retired 2026-05-25.

## Repository Layout

```text
ai-metadata-extraction/                     # repo name; the tool is CAMBIUM
├── cli.py                                  # convenience wrapper → harness/pipeline/cli.py
├── harness/
│   ├── pipeline/
│   │   ├── cli.py
│   │   ├── config.py
│   │   ├── helpers.py
│   │   ├── ingest.py
│   │   ├── artifact.py
│   │   ├── llm.py
│   │   ├── llm_harness.py                  # claude -p / codex -p subprocess driver
│   │   ├── file_context.py
│   │   ├── file_enrichment_models.py       # Pydantic v2 schemas
│   │   ├── miappe_targets.py
│   │   ├── ner.py
│   │   └── skeleton.py
│   ├── analysis/                           # forensic comparison reports
│   ├── resources/                          # schemas, prompts, MIAPPE assets, ontologies
│   └── skills/                             # markdown agent prompts
├── tests/
├── scripts/
├── input_pdfs/                             # ignored, including staged local files
├── outputs/                                # ignored
├── pyproject.toml
├── .env.example
└── CLAUDE.md
```

## Setup

```bash
uv sync
uv run python -m spacy download en_core_web_md
cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env`.

Supporting prompts, ontologies, and MIAPPE reference files live under `harness/resources/`.

## Usage

Primary entry point:

```bash
uv run cli.py -i input_pdfs/mckown_2013.pdf
uv run cli.py -i input_pdfs/mckown_2013.pdf --model gpt-4.1
uv run cli.py -i input_pdfs/mckown_2013.pdf --stage1-only
uv run cli.py -i input_pdfs/mckown_2013.pdf --skip-ner
uv run cli.py -i input_pdfs/mckown_2013.pdf --use-staged-files
uv run python harness/pipeline/cli.py -i input_pdfs/mckown_2013.pdf
```

Smoke-test helper:

```bash
uv run python scripts/pipeline_smoke.py -i input_pdfs/mckown_2013.pdf
uv run python scripts/pipeline_smoke.py -i input_pdfs/mckown_2013.pdf --live-llm
uv run python scripts/pipeline_smoke.py -i input_pdfs/mckown_2013.pdf --compare-baseline
```

The CLI now runs:

1. `ingest.py`
2. `llm.py --task study`
3. `artifact.py`
4. `llm_harness.py --task file-enrichment` (claude -p or codex -p)
5. `llm.py --task obsunits`
6. `ner.py`
7. `skeleton.py`
8. `ner.py --depparse-only`
9. `skeleton.py`

Output goes to `outputs/<paper_stem>_<yymmdd>/`.

## Staged Files

To skip live downloads during ingest, place pre-downloaded files under `input_pdfs/files/<document-stem>/` and run with `--use-staged-files`.

Supported layout:

```text
input_pdfs/
  Paper.pdf
  files/
    Paper/
      data/
      supplemental/
      publisher/
```

If files are placed directly under `input_pdfs/files/<document-stem>/`, they are treated as `data/`.

## Individual Scripts

```bash
uv run python harness/pipeline/ingest.py --input input_pdfs/mckown_2013.pdf --output-dir outputs --run-name my_run
uv run python harness/pipeline/llm.py --task study --input outputs/my_run --model gpt-4.1
uv run python harness/pipeline/artifact.py --input outputs/my_run
uv run python harness/pipeline/llm_harness.py --task file-enrichment --input outputs/my_run --harness claude-code
uv run python harness/pipeline/llm.py --task obsunits --input outputs/my_run --model gpt-4.1
uv run python harness/pipeline/ner.py --input outputs/my_run --no-log
uv run python harness/pipeline/skeleton.py --input outputs/my_run --no-log
uv run python harness/pipeline/ner.py --input outputs/my_run --no-log --depparse-only
uv run python harness/pipeline/skeleton.py --input outputs/my_run --no-log
```

## Pipeline Notes

- `ingest.py` includes layout-aware PDF parsing, dual `section_text_markdown` and `section_text_plain` output, and extraction-method metadata.
- `llm.py` unifies study extraction and obsunit extraction behind `--task`.
- `llm_harness.py` runs the supplemental file-enrichment stage via `claude -p` or `codex -p`. Always emits both `*_file_evidence.json` and `*_file_evidence_compact.json` and archives any subagent scratch files into `<run_dir>/auxiliary/<timestamp>/` after success.
- `artifact.py` owns deterministic supplemental-file summarization, including footer-row stripping for xlsx/csv/tsv inputs.
- `config.py` centralizes path resolution and shared constants for prompts, ontologies, and MIAPPE assets.
- `helpers.py` contains shared pure utilities used across the pipeline stages.
- `skeleton.py` performs deterministic post-processing, including person/ORCID fallback, sample inference and enrichment, growth-facility normalization, observation backfill, DOI normalization, site geocoding when coordinates are missing, `data_files` dedupe across multi-sheet workbooks, and deterministic `narrative_variableId` backfill on supplemental OVs.

## Git Hygiene

These new or modified source files should be committed:

- `cli.py`
- `harness/`
- `tests/`
- `scripts/`
- `README.md`
- `CLAUDE.md`
- `pyproject.toml`

These should remain ignored/local-only:

- `input_pdfs/` and `input_pdfs/files/`
- `outputs/`
- `code/` (legacy mirror, retired 2026-05-25)
- `docs/superpowers/` (workflow scaffolding — specs, plans, brainstorms)
- `.env*` except `.env.example`
- virtualenvs, caches, editor files

## License

[MIT License](LICENSE)
