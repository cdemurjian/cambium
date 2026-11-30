# CLAUDE.md

This file provides repository-specific guidance for coding agents working in this repo.

## Project Overview

The tool is named **CAMBIUM** — Curated Annotation of MIAPPE Biological Information from Unstructured Manuscripts. (The repository directory remains `ai-metadata-extraction`; use CAMBIUM in docs, slides, and any user-facing output.)

CAMBIUM extracts MIAPPE-aligned metadata from plant-science publications for TreeGenes/TPPS. The current pipeline mixes deterministic parsing, OpenAI-based extraction, ontology grounding, and post-processing into a final `*_skeleton.json`.

## Environment

```bash
uv sync
uv run python -m spacy download en_core_web_md
cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env`.

Additional current dependencies include `pymupdf4llm` and `pymupdf-layout` for the optional layout-aware ingest path.

## Active Code Paths

The canonical pipeline lives under `harness/pipeline/`:

- `harness/pipeline/ingest.py`
- `harness/pipeline/artifact.py`
- `harness/pipeline/llm.py`
- `harness/pipeline/llm_harness.py` — drives Claude Code (`claude -p`) or Codex (`codex -p`) as the LLM via subprocess for the supplemental file-enrichment stage
- `harness/pipeline/file_context.py`, `file_enrichment_models.py`, `miappe_targets.py` — supplemental-file enrichment scaffolding (Pydantic v2 schemas + MIAPPE target subset generator)
- `harness/pipeline/ner.py`
- `harness/pipeline/skeleton.py`
- `harness/pipeline/config.py`
- `harness/pipeline/helpers.py`
- `harness/pipeline/cli.py` — single-doc pipeline runner
- `harness/skills/*.md` — markdown agent prompts (`file_enrichment`, `obsunit_extraction`, `study_extraction`, `miappe_output_review`)
- `harness/resources/{schemas,targets,prompts}/` — generated MIAPPE target subsets and JSON output schemas

Top-level `cli.py` is the convenience wrapper and points at `harness/pipeline/cli.py`.

Use `scripts/pipeline_smoke.py` for staged smoke tests of the canonical pipeline.

The legacy `code/pipeline/` tree was retired 2026-05-25 — the entire current pipeline lives under `harness/`.

## Current Pipeline

Harness flow (single-doc): `ingest -> artifact -> llm study -> llm obsunits -> llm_harness file-enrichment -> ner -> skeleton -> ner --depparse-only -> skeleton`.

The canonical runner is `harness/pipeline/cli.py`; it gates two confirmation checkpoints (after files are summarized, and before the claude -p harness) unless `--yolo` is passed, and is resumable (skips stages whose output exists unless `--force`).

`--from STAGE` and `--until STAGE` bound the chain at each end (both inclusive); `--only STAGE` runs exactly one and cannot be combined with either. `--until` exists because the checkpoints only stop cleanly for an interactive TTY — a non-TTY caller's only lever is `--yolo`, which skips **both** checkpoints. Bounded phases let a script stop at a checkpoint boundary instead:

```bash
cli.py -i <pdf> [--claude-code] --until artifact --yolo    # phase 1: ingest -> merge -> artifact (stop where C1 sits)
cli.py -i <run_dir> --from study --until obsunits --yolo   # phase 2: cheap OpenAI stages (stop where C2 sits)
cli.py -i <run_dir> --from harness --yolo                  # phase 3: paid harness -> ... -> skeleton2
```

Do not document or reintroduce the old single-pass `ner -> skeleton` flow as the current default.

## Stage-Specific Notes

### `ingest.py`

- Supports `--use-staged-files` and `--staged-files-root`.
- Can import pre-downloaded artifacts from `input_pdfs/files/<document-stem>/`.
- Includes layout-aware PDF parsing plus the plain-text fallback path.
- Emits `section_text_markdown`, `section_text_plain`, `extraction_method`, and `text_format`.
- File acquisition uses free OA channels first: in discovery (non-staged) mode it calls `resolve_europepmc_files(doi)` to pull `fullTextXML` + `supplementaryFiles` for open-access PMC articles (recovers supplements that 403 on the publisher), and `fetch_unpaywall` keeps the full `oa_locations` array so `build_publisher_links` emits OSTI/PMC repository-PDF fallbacks ahead of a gated publisher URL.
- CrossRef/Unpaywall calls use a polite `User-Agent` + `mailto=`; repository/download HTTP goes through a `PoliteSession` with urllib3 retry/backoff (429/5xx only) and a per-host throttle.
- Discovery (P2): the body accession scan runs on `strip_reference_span()` output (references excluded) over a broadened `REPO_PATTERNS` (BioProject/SRA/BioSample/GEO/assembly/ENA); the `Data Availability` section is parsed by `extract_data_availability_references()` with a generic data-DOI catch-all. Generic/unknown DOI deposits are gated through DataCite (`classify_deposit_dois`): datasets kept+annotated, software/article-404 dropped. `resolve_publisher_tdm()` (Springer-OA/Elsevier) and Wiley TDM are env-gated (`SPRINGER_OA_KEY`/`ELSEVIER_API_KEY`/`WILEY_TDM_CLIENT_TOKEN`) — no-op/manual-pull when unset.

### `llm.py`

- Unifies study extraction, file-evidence enrichment, and obsunit extraction behind `--task`.
- Prefers `section_text_markdown`, then `section_text_plain`, then legacy `section_text`.
- Uses prompt-budget trimming before LLM calls.
- On invalid first-pass JSON/schema output, attempts a repair call.
- `--task obsunits` can incorporate supplemental file evidence and study-stage trait hints.

### `llm_harness.py`

- Runs the supplemental file-enrichment stage by invoking `claude -p` or `codex -p` as a subprocess.
- `ensure_file_evidence` always emits both `*_file_evidence.json` and `*_file_evidence_compact.json`; the compact companion stays under 256 KB so the harness subagent's Read calls don't truncate.
- `archive_subagent_scratch_files` archives any non-pipeline files left in the run dir under `<run_dir>/auxiliary/<timestamp>/` after a successful enrichment.

### `artifact.py`

- Produces deterministic supplemental-file summaries before the LLM enrichment pass.
- `_strip_footer_rows` (called from `summarize_rows`) trims trailing footnote/title rows from xlsx/csv/tsv inputs.
- The download gate accepts archives + `application/octet-stream` (`evaluate_download_gate`), made safe by a post-download magic-byte sniff (`reconcile_magic_bytes` + `helpers.sniff_magic_bytes`) that rejects mislabeled HTML/bot-challenge pages and re-routes ambiguous downloads. Office formats (`.xlsx/.docx/.ods`) sniff as zip but keep their real extension.
- `fetch_zenodo_files`/`fetch_figshare_files` skip non-data `resource_type` deposits (software/poster/lesson…), recording rejected records in `_NON_DATA_REPO_RECORDS` so HTML-scrape rediscovery can't re-fetch them as data.
- Repository resolvers (P2 #8): `fetch_dryad_files` broadened to `.txt`/`.nwk`/tree/annotation data files with a Dryad **v2** API fallback (`fetch_dryad_v2_files`); `fetch_sra_runinfo` emits the eutils runinfo CSV (run↔BioProject↔BioSample) for study/project accessions as repository `SRA-runinfo` (raw reads stay blocked); `fetch_github_files` rejects code-repo bulk and recurses only `data/` dirs; `fetch_ornl_files` lists the LabKey WebDAV `@files` JSON (degrades to manual-pull). `build_named_data_deposits` surfaces every discovered deposit with a `fetched` flag (works in staged + live mode).
- Parsers (P2 #11): `read_xls_table` (xlrd) replaces the legacy `.xls` stub; `summarize_pptx_file`/`summarize_doc_file` degrade to a note when python-pptx/antiword are absent; `build_file_evidence` now summarizes `repository_file` PDFs/DOCX too.
- `build_file_evidence` runs `extract_archive` (via `expand_archive_members`) on downloaded archive bundles: traversal-safe, with total-byte/member/node caps and depth limit (handles the OUP zip-in-zip and bare `.gz`/`.bz2`); extracted parseable members are summarized as supplemental evidence. Each summarizer is guarded so a corrupt member cannot crash the stage.

### `ner.py`

- Uses `section_text_plain` when present.
- Excludes `FullText` when named sections were already selected.
- Supports `--depparse-only` for the second pass after initial skeleton assembly.

### `skeleton.py`

Current deterministic post-processing includes:

- multi-organism biological-material handling
- CrossRef/ingest fallback for person metadata and ORCID-like IDs
- DOI normalization for `associatedPublication`
- sample inference and enrichment from study metadata
- stronger sample-to-observation-unit linking
- growth-facility inference
- observation placeholder backfill
- geocoding missing coordinates from site/country text
- `dedupe_data_files` collapses one-row-per-sheet emissions into one row per workbook
- `attach_narrative_variableId_deterministically` backfills the field on supplemental OVs before alignment so codex outputs benefit too
- `_aligned_entry` / `_solo_entry` propagate `narrative_variableId` through the final OV merge

Note that geocoding adds a network-dependent path to skeleton assembly.

## Commands

Primary usage:

```bash
uv run python harness/pipeline/cli.py -i input_pdfs/jordan-2017.pdf --claude-code          # discovery pull + merge + 2 checkpoints + extract
uv run python harness/pipeline/cli.py -i input_pdfs/mckown-2013.pdf --use-staged-files --yolo  # staged files, no checkpoints
uv run python harness/pipeline/cli.py -i outputs/<run> --only obsunits                      # run a single stage on an existing run dir
bash scripts/run_batch.sh "jordan-2017 resende-2017" -- --claude-code                       # sequential batch
```

Manual current flow:

```bash
uv run python harness/pipeline/ingest.py --input input_pdfs/mckown_2013.pdf --output-dir outputs --run-name my_run
uv run python harness/pipeline/artifact.py --input outputs/my_run
uv run python harness/pipeline/llm.py --task study --input outputs/my_run --model gpt-4.1
uv run python harness/pipeline/llm.py --task obsunits --input outputs/my_run --model gpt-4.1
uv run python harness/pipeline/llm_harness.py --task file-enrichment --input outputs/my_run --harness claude-code
uv run python harness/pipeline/ner.py --input outputs/my_run --no-log
uv run python harness/pipeline/skeleton.py --input outputs/my_run --no-log
uv run python harness/pipeline/ner.py --input outputs/my_run --no-log --depparse-only
uv run python harness/pipeline/skeleton.py --input outputs/my_run --no-log
```

## Output Expectations

Expect outputs under `outputs/<run>/`, including:

- `*_ingest.json`
- `*_llm_study.json`
- `*_file_evidence.json`
- `*_file_evidence_compact.json`
- `*_file_context.json`
- `*_llm_file_enrichment.json`
- `*_harness_file_enrichment.jsonl`
- `*_llm_obsunits.json`
- `*_ner_entities.json`
- `*_ner_phrases.json`
- `*_ner_vectors.json`
- `*_ner_relations.json`
- `*_skeleton.json`

Generated outputs and local paper inputs remain untracked.

## Git Hygiene

Commit source, prompt, config, and test changes. Do not commit:

- `input_pdfs/`
- `outputs/`
- `code/` (retired 2026-05-25; gitignored)
- `docs/superpowers/` (workflow scaffolding — specs, plans, brainstorms — local only)
- `.env` or other secrets
- local caches and virtualenvs

The active tracked source is `harness/`.

## Session reports / handoffs

- 2026-09-18 — Named the tool CAMBIUM and merged it; audited unresolved_questions (63% not clean gaps) and shipped Phase C + a deterministic validator; then six independent MIAPPE-completeness reviews found the records are ~65% complete on metadata with near-exact data, traced to three skeleton bugs that discarded already-extracted values — fixed, re-scored 65%->73%. See `.claude/reports/2026-09-18-cambium-question-quality-and-miappe-completeness.json`.
- 2026-08-12 — Closed Phase 0 (9 fixes, 4 of them bugs found during the work), extracted the full 23-study corpus on Opus 5 with 0 unlinked and 0 dangling references, ran a 13-pair controlled model comparison, and wrote the corpus review index plus slide bullets. See `.claude/reports/2026-08-12-phase0-fixes-and-full-corpus-extraction.json`.
- 2026-08-06 — Re-oriented after a 2-month gap: ran a 9-agent verification pass over the whole repo, found and corrected five factual errors in the June handoffs, mapped the MVP/talk deliverables, and wrote four reference docs onto branch docs/reference-260806. See `.claude/reports/2026-08-06-orientation-repo-status-mvp-roadmap.json`.
