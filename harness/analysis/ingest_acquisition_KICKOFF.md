# Kickoff: Improve the ingest file-acquisition step (find + fetch real data deposits)

**Repo:** `/home/cdemu/code/ai-metadata-extraction` (branch `gold_standard`). Pipeline extracts MIAPPE metadata from plant-science papers. Stages live in `harness/pipeline/`.

## Workspace setup — DO THIS FIRST (another agent is actively working on `gold_standard`)
Work in an isolated git worktree on your own branch so you don't collide on shared files/commits:
```bash
cd /home/cdemu/code/ai-metadata-extraction
git worktree add ../aime-ingest -b ingest-acquisition gold_standard
cd ../aime-ingest
# gitignored data/env/venv are NOT copied into a worktree — symlink them so ingest + verification work:
ln -s ../ai-metadata-extraction/input_pdfs input_pdfs
ln -s ../ai-metadata-extraction/outputs   outputs
ln -s ../ai-metadata-extraction/.env      .env
ln -s ../ai-metadata-extraction/.venv     .venv   # shares the installed env incl. the spaCy model; or run `uv sync` instead
```
Commit only on your `ingest-acquisition` branch; the human controls merges/pushes. Do NOT make uncommitted edits directly in the shared `gold_standard` checkout. (Note: a worktree starts from the last *commit* on `gold_standard`, so any uncommitted in-progress edits there won't carry over — fine for this work.)

**FIRST: read the full design doc** — `harness/analysis/ingest_acquisition_improvement_260529.md`. It has every recommendation with exact file:function targets and the validated-endpoint evidence. This file is the orientation + critical evidence; that doc is the spec.

## Overall goal
Make the **ingest** stage (1) **discover** the real data deposits a paper names — including ones outside the current hardcoded regex set and ones stated only in a Data-Availability statement — and (2) **fetch** full text + supplements past publisher bot/paywall blocks, using **free OA channels first** and credentialed publisher APIs only as a last resort. Out of scope: pulling multi-GB raw sequence reads (fetch SRA *metadata*, not FASTQ); no changes to obsunit/skeleton extraction logic beyond passing through new fields.

## Why this matters (background)
Analysis of a 32-run batch found that several studies (nagle-2023-regeneration, zhang-2018) show **0 or synthetic per-individual rows** because their per-individual data **is not in the staged publisher supplements** — it lives in **data repositories** (ORNL/CBI, NCBI SRA, BESC) or behind publisher bot-walls. The current ingest only reliably pulls publisher supplements, has no resolver for those repos, and even mis-resolves software-citation DOIs (e.g. GNU Parallel's Zenodo DOI) as "data." Fixing acquisition is the upstream unblock for those studies.

## CRITICAL EVIDENCE — validated against LIVE APIs (no credentials needed). These prove the approach and give exact endpoints:
- **Europe PMC recovers the supplement that 403s on the publisher:** nagle G3 (DOI `10.1093/g3journal/jkae026`) = `PMC10989874`, `isOpenAccess=Y`. `GET https://www.ebi.ac.uk/europepmc/webservices/rest/PMC10989874/fullTextXML` → **200, application/xml, ~242 KB** JATS. `GET .../rest/PMC10989874/supplementaryFiles` → **200, application/zip, ~6.94 MB** — the *identical* supplement that returns **403 on academic.oup.com**.
- **OSTI green-OA recovers the Wiley-gated article PDF:** Unpaywall for zhang (`10.1111/nph.15297`) → best location `https://www.osti.gov/servlets/purl/1468259` → **200, application/pdf, ~2.72 MB** (valid `%PDF`).
- **DataCite classifies deposit-vs-software-vs-article in ONE call** (`GET https://api.datacite.org/dois/<doi>`): `10.25983/2263365` → `resourceTypeGeneral=Dataset` (the real ORNL nagle deposit); `10.5281/zenodo.6570228` → `Software` (GNU Parallel — the false positive we currently fetch as data); `10.1111/nph.15297` → **404** (= "this is a CrossRef article DOI, not a deposit").
- **Zenodo `metadata.resource_type.type` discriminates** non-data deposits (record `6570228` = `software`); also use `links.archive` when `files[]` is empty.
- **ORNL files are enumerable:** `doi.org/10.25983/2263365` → `labkey.ornl.gov`; `GET https://labkey.ornl.gov/_webdav/CBI/Tuskan/PUBLIC_DATA/SNP_Images_Strauss_December_2023/%40files/?method=JSON` lists SNP_dataset + image folders (recursable).
- **SRA per-individual metadata is small + fetchable:** NCBI eutils `esearch(db=sra, SRP097016)` → UID; `efetch(rettype=runinfo)` → per-run CSV (run/BioProject/BioSample). The **runinfo CSV (few KB) is the MIAPPE-relevant artifact** — FASTQ reads (~GB) stay blocked.
- **GitHub:** `api.github.com/repos/<owner>/<repo>/contents/` gives per-entry `download_url`; `naglemi/mtmcskat` is an R *code* package (reject as data) **but** has a top-level `data/` dir (recurse into it).
- **Confirmed failures to design around:** `academic.oup.com` advance-article-pdf = **403** even with a spoofed Chrome UA (so UA-spoofing buys nothing — go polite). PMC's direct *pdf* hotlink returns a 1.8 KB HTML interstitial — prefer `fullTextXML`. Wiley zhang is genuinely gated (Europe PMC `pmcid=None`) — its Supporting-Info Table S1 needs the Wiley TDM token (subscription) or manual pull.

## Current code (where things live — verify line numbers against current source)
- **Discovery** runs in `ingest.py: parse_document` regardless of staged/live mode: PDF hyperlinks (`extract_pdf_links`), a fixed-regex body scan (`artifact.extract_repository_accessions` against `config.REPO_PATTERNS` — closed set: Dryad/Figshare/Zenodo/SRA/NCBI/GitHub/OSF/TreeGenes/ENA), and CrossRef/Unpaywall links (`build_publisher_links`, `fetch_unpaywall`).
- **Repo resolution:** `artifact.resolve_repository_files` — only Dryad/Zenodo/Figshare have API resolvers (`fetch_dryad_files`/`fetch_zenodo_files`/`fetch_figshare_files`); SRA/NCBI/ENA are in `SKIP_REPOSITORIES`; OSF/GitHub/TreeGenes yield bare landing records.
- **Download:** `artifact.download_related_files` → `download_file_record`: one `requests.get(timeout=20)` per URL, **no retry/backoff, no rate-limiting**, spoofed Chrome UA (`config.HTTP_HEADERS`), gate = extension-in-`ALLOWED_DOWNLOAD_EXTENSIONS` OR content-type-in-`ALLOWED_DOWNLOAD_CONTENT_TYPES` (neither includes `application/octet-stream` or archives), 50 MiB cap (`MAX_DOWNLOAD_BYTES`), hard-blocks zip in "data" category, bot-challenge HTML sniff. Failures → `classify_manual_pull_candidate`.
- **Downstream:** `artifact.build_file_evidence` summarizes only TABLE/DOCUMENT/DOCX files; everything else (landing pages, repo files) is skipped. `unresolved_questions` flows through `file_context.build_file_context` → `skeleton.py` verbatim.

## The work — prioritized (full detail + file:function in the design doc)

**P1 — quick wins, no credentials (mostly `config.py`), START HERE:**
1. Accept `application/octet-stream` + archive content-types/extensions (`.zip/.tar.gz/.tar.bz2/.gz`); relax the "zip blocked for data category" guard. *(Zenodo/PMC bundles are octet-stream/zip and currently rejected.)*
2. **Zenodo/Figshare `resource_type` filter** — skip Software/poster/lesson. *(Kills the GNU-Parallel-as-data false positive; the field is in JSON we already fetch.)*
3. Keep Unpaywall's full `oa_locations` array → emit repository-PDF fallbacks (OSTI/PMC) ranked ahead of the publisher URL. *(Recovers zhang's OSTI PDF.)*
4. Polite `User-Agent` + `mailto=` on CrossRef/Unpaywall, `urllib3 Retry` backoff (429/5xx), per-host throttle, post-download magic-byte sniff (`PK`=zip, `%PDF`, `<html` etc.) to route octet-stream + reject mislabeled HTML.

**P1.5 — biggest recall win:**
5. **Europe PMC resolver** `resolve_europepmc_files(doi)` → emit `fullTextXML` + `supplementaryFiles` records. *(Recovers the OUP supplement, free.)* Depends on P1 #1 (zip acceptance).
6. **Bounded archive extraction** in `build_file_evidence` (the OUP supplement is a zip-in-zip): traversal-safe, per-member + total caps, extract only parseable members.

**P2 — discovery + repository resolvers:**
7. **DataCite resolve-and-classify** for bare/generic DOIs (Dataset vs Software vs article-404).
8. Parse the **Data-Availability statement** section + broaden `REPO_PATTERNS` (BioProject `PRJ(NA|EB|DB)`, SRA `[SED]R[PRXSZ]\d+`, BioSample `SAM[NED]`, GEO, assembly `GC[AF]_`, generic data-DOI), **excluding the References span** (kills References-DOI false positives).
9. Surface **`named_data_deposits`** in `build_file_evidence` + add structured fields to `UnresolvedQuestion` (`deposit_id/type/url/resolved`) — makes the "name the missing deposit" behavior reliable in both staged and live mode.
10. New resolvers: ORNL/LabKey WebDAV, GitHub-`data/`-dir (reject code repos), SRA-runinfo CSV (eutils), Dryad v2 API.
11. Add `.xls`/`.pptx`/`.doc` parsers + loosen the artifact_type gate so repository-file PDFs/DOCX get summarized.

**P3 — credentialed, optional (env-gated, never commit secrets):**
12. Wiley TDM client token (`Wiley-TDM-Client-Token`) — **only unlocks content the institution subscribes to**; otherwise route to manual-pull. Decision needed: does TreeGenes license *New Phytologist*? If not, zhang Table S1 stays manual-pull.
13. Springer/Elsevier full-text adapters (forward-looking; none of the observed failures need them).

## Files to touch
`harness/pipeline/config.py` (allowlists, headers, REPO_PATTERNS, section lists), `harness/pipeline/ingest.py` (parse_document orchestration, fetch_unpaywall), `harness/pipeline/artifact.py` (resolvers, download_file_record, build_file_evidence, new fetch_* functions), `harness/pipeline/file_context.py` + `harness/pipeline/file_enrichment_models.py` (named_data_deposits + UnresolvedQuestion fields). `harness/skills/file_enrichment.md` if the unresolved-question schema changes.

## Constraints / gotchas
- `octet-stream` acceptance (#1) is a wide net — **must** ship with the magic-byte sniff (#4) + the `MAX_DOWNLOAD_BYTES` cap, or junk binaries slip through.
- New network hops (DataCite/Europe PMC/eutils) throttle unauthenticated traffic — add response caching + graceful degradation (match the existing "degrade to empty on exception" pattern); pass eutils `tool`/`email`.
- OSTI/PMC may serve submitted-version (preprint) text — tag `content-version`.
- LabKey WebDAV path mapping was validated on ONE dataset — build defensively, fall back to manual-pull.
- `UnresolvedQuestion` is `extra='forbid'` — add new fields as optional-with-defaults (backward compatible).
- Don't commit any API tokens. `outputs/` is gitignored. `scripts/*` is gitignored except 2 whitelisted entries.

## How to verify
Re-ingest in **discovery mode** (no `--use-staged-files`) and confirm the named deposits now resolve + download:
```bash
uv run python harness/pipeline/ingest.py -i input_pdfs/nagle-2023-regeneration.pdf --output-dir outputs/reingest_test --run-name nagle-regen
uv run python harness/pipeline/ingest.py -i input_pdfs/zhang-2018.pdf --output-dir outputs/reingest_test --run-name zhang-2018
```
Success = nagle-regen pulls the ORNL deposit (`10.25983/2263365`) and/or Europe PMC supplement; zhang pulls the OSTI PDF + SRA runinfo (`SRP097016`–`SRP097036`); GNU Parallel (`zenodo 6570228`) is **no longer** fetched as data. Write tests TDD-style for the pure logic (resource_type classifier, accession regex, DAS reference-exclusion, magic-byte sniff). Test suite baseline: `uv run pytest tests/ -q` → expect 1 pre-existing `test_build_gold_from_isatab` failure (unrelated).

## Test/validation studies
- `nagle-2023-regeneration` — DOI `10.1093/g3journal/jkae026`; data at ORNL `10.25983/2263365` + Europe PMC `PMC10989874`.
- `nagle-2023-rooting` — DOI `10.1093/hr/uhad125`; data is "available on request" (GitHub = code) — expect honest manual-pull.
- `zhang-2018` — DOI `10.1111/nph.15297`; data at BESC portal + NCBI SRA `SRP097016`–`SRP097036` + Wiley Supp Table S1 (gated).
- `evans-2014`, `mckown-2013/2017/2018` already fetch real supplements — use as regression baselines (don't break them).

**Recommended order:** implement **P1 first** (config-only, immediately recovers the OSTI PDF + stops the GNU-Parallel false positive), then **P1.5** (Europe PMC + archive extraction = the biggest recall win), then P2.
