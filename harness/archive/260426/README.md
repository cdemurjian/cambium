# Working V2 Ingest

`ingest_v2.py` is the current experimental Stage 1 ingest pipeline for richer paper acquisition.

It does all of the normal ingest work:

- parse PDF/DOCX/TXT into section text
- detect DOI and URLs
- enrich metadata from CrossRef
- enrich access metadata from Unpaywall
- extract tables and figure captions

It also adds a file acquisition layer:

- builds `files` metadata inside `*_ingest.json`
- discovers publisher links, supplemental links, and repository/data links
- downloads allowed file-like artifacts into a per-paper `files/` directory
- records downloaded files and failed download attempts in the ingest manifest
- scrapes downloaded HTML landing pages for additional paper-specific artifacts

Current download priorities:

- supplemental and repository-style artifacts first
- tabular files such as `csv`, `tsv`, `xlsx`, and `xls`
- supplemental PDFs and XML when available
- publisher-hosted files opportunistically

Current intentional exclusions:

- SRA / GEO / ENA raw sequence data
- obvious site-wide utility pages and policy/cookie/accessibility links

Typical output layout:

```text
outputs/<run>/<paper>/
  <paper>_ingest.json
  files/
    publisher/
    supplemental/
    data/
```

Staged-file mode:

- create pre-downloaded artifacts under `input_pdfs/files/<document-stem>/`
- if you want category control, place files under `data/`, `supplemental/`, or `publisher/`
- if you place files directly in `input_pdfs/files/<document-stem>/`, ingest treats them as `data/`
- run ingest with `--use-staged-files` to copy those files into the output `files/` tree and skip live file downloads

Example:

```text
input_pdfs/
  Evans_2014.pdf
  files/
    Evans_2014/
      data/
        dataset.csv
      supplemental/
        appendix.pdf
```

Run a single paper:

```bash
UV_CACHE_DIR=/tmp/uv-cache uv run python code/working-v2/ingest_v2.py \
  --input input_pdfs/Evans_2014.pdf \
  --output-dir outputs/task02_test \
  --run-name evans_2014_v2
```

Run a single paper with staged files only:

```bash
UV_CACHE_DIR=/tmp/uv-cache uv run python code/working-current/ingest_v2.py \
  --input input_pdfs/Evans_2014.pdf \
  --output-dir outputs/task02_test \
  --run-name evans_2014_v2 \
  --use-staged-files
```

Run all PDFs:

```bash
bash scripts/run_version2.sh input_pdfs outputs/task02_batch my_full_ingest_run_v2
```
