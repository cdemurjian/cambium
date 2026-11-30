All cited code matches. The current-state map and research findings are accurate against the actual source. Writing the design doc now.

## Goal & scope (find files better + pull them past bot-blockers)

Improve the ingest file-acquisition step so it (1) **discovers** the real data deposits a paper names — including ones outside the current closed regex set and ones buried in a Data-Availability statement — and (2) **retrieves** full text + supplements past publisher bot/paywall blocks using free OA channels first and credentialed publisher APIs as a last resort. In scope: discovery (`ingest.py` orchestration + `artifact.py` link extraction/classification), repository API resolvers, the download gate (content-types/extensions/archive handling), and surfacing named-but-unfetched deposits downstream. Out of scope: pulling multi-GB raw sequence reads (we fetch SRA *metadata*, not FASTQ), and any change to the obsunit/skeleton extraction logic beyond passing through new fields.

## Current state

Discovery runs in `ingest.py:parse_document` (lines 933-950) regardless of staged/live mode: it merges PDF hyperlink annotations (`extract_pdf_links`), a fixed-regex scan of the whole plain body (`artifact.extract_repository_accessions` against `config.REPO_PATTERNS`, lines 143-159), and CrossRef/Unpaywall link blocks (`build_publisher_links`). Only Dryad/Zenodo/Figshare get API file enumeration (`resolve_repository_files`, artifact.py:812); everything else yields a bare landing-page record. In live mode `download_related_files` (artifact.py:1701) GETs each URL once (no retry, spoofed Chrome UA) through `download_file_record` (artifact.py:1467), which gates on extension-OR-header-content-type (`ALLOWED_DOWNLOAD_*`, config.py:161-176) and a flat 50 MiB cap. It fails because: publisher endpoints 4xx (no OA fallback, no TDM token), repository bundles arrive as `application/octet-stream`/zip-in-data which the gate rejects, software-citation DOIs scraped from References are queued as data, and real deposits on unsupported hosts (ORNL/OSTI, SRA) have no resolver at all.

## Failure modes → fixes

| Failure (observed) | Root cause | Recommended change | file:function | Impact / Effort |
|---|---|---|---|---|
| Wiley zhang `400 No TDM Client Token` + `403` on `/doi/pdf`, `/doi/full-xml` | No OA fallback; `build_publisher_links` flattens CrossRef `link` block, never special-cases Wiley TDM host; article not in PMC so genuinely gated | Add Unpaywall `oa_locations` walk (OSTI/repository PDF); optional `Wiley-TDM-Client-Token` header; else route to manual-pull tagged `requires Wiley TDM token` | `ingest.py:fetch_unpaywall`(769), `artifact.py:build_publisher_links`(1162), `download_file_record`(1467) | High / Low–Med |
| OUP nagle `403 Forbidden` on `academic.oup.com` article-pdf | Single unauth GET; no PMC/Europe PMC resolver even though both DOIs are CC-BY in PMC | New `resolve_europepmc_files(doi)` → `fullTextXML` + `supplementaryFiles` | new `artifact.py:resolve_europepmc_files`, called from `ingest.py:parse_document`(~943) | **High / Med** |
| Zenodo `files-archive` rejected: `archive blocked for data category` + `unsupported content type: application/octet-stream` | octet-stream absent from `ALLOWED_DOWNLOAD_CONTENT_TYPES`; hard zip-in-data guard | Add octet-stream/archive content-types + extensions; relax data-category zip block; add bounded archive extraction | `config.py:161-176`, `artifact.py:download_file_record`(1560) + new `extract_archive`, `build_file_evidence`(503) | **High / Med** |
| Zenodo 6570228 (GNU Parallel) queued as data | `fetch_zenodo_files` never reads `metadata.resource_type` | Skip non-data `resource_type.type` (software/poster/lesson/…) | `artifact.py:fetch_zenodo_files`(744), `fetch_figshare_files`(781) | **High / Low** |
| GitHub `naglemi/mtmcskat` etc. fetched as data (it's analysis code) | `resolve_repository_files` has no GitHub handler; classified `code_repository` but still queued | `fetch_github_files`: detect code-repo signature, return `[]` unless a `data/` dir exists, then enumerate via contents API | new `artifact.py:fetch_github_files`, dispatched in `resolve_repository_files`(812) | Med / Med |
| ORNL/CBI `10.25983/2263365`, SRA `SRP097016-36`, BESC portal never fetched | No recognizer for `10.25983`/`labkey.ornl.gov`; SRA in `SKIP_REPOSITORIES`; BESC matches no pattern | DataCite classifier + ORNL/LabKey WebDAV resolver; SRA *runinfo CSV* resolver; route BESC to manual-pull | `config.py:REPO_PATTERNS`(143), new `resolve_and_classify_doi`/`fetch_ornl_files`/`fetch_sra_runinfo`, `classify_manual_pull_candidate`(1375) | **High / Med** |
| `.pptx`, `.rar`, legacy `.doc` skipped; `.xls` parses empty | `build_file_evidence` dispatch + `summarize_table_file` `.xls` stub | Add `.xls` reader (pandas/xlrd), `summarize_pptx_file`, `.doc` via libreoffice/antiword; loosen artifact_type gate to include `repository_file` PDFs/DOCX | `artifact.py:build_file_evidence`(503), `summarize_table_file`(393) | Med / Med |
| Data-Availability statement invisible; References DOIs mined as data | No DAS section; `extract_repository_accessions` scans whole body incl. References | Add DAS to `SECTIONS_LIST`/`SECTION_ALIASES`; new `extract_data_availability_references` with reference-span exclusion + `context_sentence` | `config.py:75,101`, new `artifact.py:extract_data_availability_references` | High / Med |
| Phase-3 staged batch imported mis-staged files, masking acquisition failure | `--use-staged-files` zeroes `download_attempts`/`manual_pull_candidates` (ingest.py:957-958) | Discovery already runs in staged mode (ingest.py:936-942); surface `named_data_deposits` so staged runs still report what *should* have been fetched | `artifact.py:build_file_evidence`(503), `file_context.py:build_file_context`(294-306) | Med / Med |

## Recommended changes, prioritized

### No new credentials needed

1. **Accept octet-stream + archive content-types/extensions; stop hard-blocking data-category zips.**
   - *What:* Add `application/octet-stream`, `application/gzip`/`x-gzip`, `application/x-tar`, `application/x-bzip2` (and optionally `x-rar-compressed`/`x-7z-compressed`) to `ALLOWED_DOWNLOAD_CONTENT_TYPES`; add `.gz`, `.tar`, `.tgz`, `.bz2`, `.tar.gz`, `.tar.bz2` (+ `.rar`/`.7z` if libs present) to `ALLOWED_DOWNLOAD_EXTENSIONS`. Remove/relax the `category == "data"` zip guard. Add a compound-suffix helper (`Path.suffix` returns only `.gz` for `.tar.gz`).
   - *Where:* `config.py:161-176`; `artifact.py:download_file_record:1560`; new `helpers.py:archive_kind_from_name`.
   - *Why:* The exact Zenodo `files-archive` and Europe PMC `supplementaryFiles` we proved fetchable are octet-stream/zip and are rejected before bytes are written.
   - *Impact×Effort:* High × Low. *Risk:* octet-stream is broad — pair with a magic-byte sniff (#9) and `MAX_DOWNLOAD_BYTES` backstop so junk binaries don't slip through.

2. **Zenodo (and Figshare) `resource_type` filter.**
   - *What:* In `fetch_zenodo_files` read `data["metadata"]["resource_type"]["type"]`; skip a denylist (`software`, `poster`, `lesson`, `presentation`, `lecture`, `video`), returning a structured `skipped_reason` note instead of file records. Mirror with `defined_type_name` in `fetch_figshare_files`. Also enumerate `data["links"]["archive"]` when `files[]` is empty.
   - *Where:* `artifact.py:fetch_zenodo_files:744`, `fetch_figshare_files:781`; new `config.NON_DATA_ZENODO_TYPES`.
   - *Why:* Server-authoritative fix for the GNU-Parallel false positive — the field is already in the JSON we fetch.
   - *Impact×Effort:* High × Low. *Risk:* low; use a denylist (not a dataset-only allowlist) so legitimate `image`/`other` deposits survive. Log every skip.

3. **Europe PMC / NCBI-OA resolver as the first free fallback.**
   - *What:* New `resolve_europepmc_files(doi, session)`: `GET .../europepmc/webservices/rest/search?query=DOI:<doi>&format=json&resultType=core`; if `pmcid` and `isOpenAccess==Y`, emit two `repository_file` records — `.../rest/<PMCID>/fullTextXML` (application/xml) and `.../rest/<PMCID>/supplementaryFiles` (application/zip). Prefer `fullTextXML` over the PMC pdf hotlink (the latter returns an HTML interstitial — see Validated facts). Call from `ingest.py:parse_document` next to `resolve_repository_files`; runs in live **and** plan-files mode.
   - *Where:* new `artifact.py:resolve_europepmc_files`; `ingest.py:parse_document` ~943.
   - *Why:* Single highest-impact fix for OA/PMC publishers — recovers the exact OUP supplement zip that 403s on `academic.oup.com`, no credentials.
   - *Impact×Effort:* High × Med. *Risk:* depends on #1 (zip acceptance) being landed first or these records are dropped at the gate.

4. **Expand `fetch_unpaywall` to keep the full `oa_locations` array and emit repository-PDF fallbacks.**
   - *What:* Return `oa_locations` (not just `best_oa_url`); in `build_publisher_links` emit one ranked candidate per location, repository-host PDFs (OSTI `servlets/purl`, PMC) first, so `download_related_files` tries the OSTI PDF when the publisher URL 403s. Tag `content-version` so downstream knows preprint vs VoR.
   - *Where:* `ingest.py:fetch_unpaywall:769`; `artifact.py:build_publisher_links:1162`.
   - *Why:* OSTI `servlets/purl/1468259` for zhang downloads as a clean 2.7 MB PDF with no creds; both OUP DOIs list PMC+OSTI alternates we currently discard.
   - *Impact×Effort:* High × Low. *Risk:* OSTI/PMC may be submitted-version (preprint) — acceptable for metadata, tag accordingly.

5. **DataCite resolve-and-classify for generic/bare DOIs.**
   - *What:* `resolve_and_classify_doi(doi)` → `GET api.datacite.org/dois/<doi>` (Accept `application/vnd.api+json`); `200` + `resourceTypeGeneral ∈ {Dataset, Collection}` ⇒ keep as deposit, use `attributes.publisher`/`attributes.url` to pick a host resolver; `200` + `{Software, Text, JournalArticle}` ⇒ demote/exclude; `404` ⇒ treat as CrossRef article/supplement DOI, not a deposit. Gate before a record enters `data_links`; degrade to lexical `guess_repo_from_doi` on failure; cache by DOI.
   - *Where:* new `artifact.py:resolve_and_classify_doi`; hook in `resolve_repository_files:812` / `extract_repository_accessions:902`.
   - *Why:* One free API fixes both the ORNL miss and the Zenodo-software false positive (validated below).
   - *Impact×Effort:* High × Med. *Risk:* extra network hop + DataCite rate limits → cache and degrade gracefully.

6. **Add a generic-DOI + broadened-accession `REPO_PATTERNS` set, and a Data-Availability section.**
   - *What:* Add `Data Availability`/`Accession codes`/aliases to `config.SECTIONS_LIST`(75) + `SECTION_ALIASES`(101) using exact/alias (not fuzzy) match. Add `extract_data_availability_references(das_text, full_text)` that prefers the DAS span, excludes matches inside the References/Acknowledgements span, and attaches `source='data_availability_statement'` + `context_sentence`. Broaden `REPO_PATTERNS`: BioProject `PRJ(NA|EB|DB)`, SRA `[SED]R[PRXSZ]######+`, BioSample `SAM[NED]`, GEO `GSM/GPL/GDS`, assembly `GC[AF]_#########.#`, ENA `ERZ`, plus a generic data-DOI catch-all (`10.\d{4,9}/…`). Broadened SRA/ENA accessions stay in `SKIP_REPOSITORIES` for *download* but are now **named** for surfacing.
   - *Where:* `config.py:75,101,143-159`; new `artifact.py:extract_data_availability_references`; `ingest.py:933-941`.
   - *Why:* Top discovery gap — the generic-DOI pattern is what catches the ORNL `10.25983` deposit; section scoping + reference exclusion kills the References-DOI false-positive class.
   - *Impact×Effort:* High × Med. *Risk:* fuzzy header collision (`Data Analysis` vs `Data Availability`) — use exact/alias match; keep whole-body regex as fallback so nothing currently found is lost.

7. **Surface named-but-unfetched deposits + structured `UnresolvedQuestion` fields.**
   - *What:* In `build_file_evidence` add a top-level `named_data_deposits` list from `data_links` + `manual_pull_candidates` (each `{accession, doi, url, repository, record_type, resource_type_general, is_data_deposit, context_sentence, fetched}`); propagate through `build_file_context`. Add `deposit_id`/`deposit_type`/`deposit_url`/`resolved` to `UnresolvedQuestion` and update `file_enrichment.md` to populate them. `skeleton.py:2740` already forwards `unresolved_questions` verbatim, so no skeleton change is needed.
   - *Where:* `artifact.py:build_file_evidence:503`; `file_context.py:294-306`; `file_enrichment_models.py:384`; `harness/skills/file_enrichment.md:300-308`.
   - *Why:* Works in **both** staged and live mode (discovery always runs) — directly addresses the Phase-3 masking; makes the existing zero-row "name the deposit" instruction reliable for nagle-ORNL / zhang-SRA.
   - *Impact×Effort:* High × Med. *Risk:* `UnresolvedQuestion` is `extra='forbid'` — add fields as optional-with-defaults (backward compatible).

8. **ORNL/OSTI + LabKey WebDAV, GitHub-data-dir, SRA-runinfo, and Dryad-v2 resolvers.**
   - *What:* `fetch_ornl_files` (DataCite → `labkey.ornl.gov/_webdav/<container>/%40files/?method=JSON`, recurse folders, prefer SNP/CSV manifests over the 11,791-image folder); `fetch_github_files` (contents API: reject code-repo signature, recurse only `data/`,`datasets/`,`raw_data/`,`supplementary/`); `fetch_sra_runinfo` (eutils `esearch`→`efetch rettype=runinfo` CSV, keep raw FASTQ blocked); `fetch_dryad_files` v2 (`/api/v2/datasets/doi%3A<enc>` → `stash:files`) as companion to linkset.json.
   - *Where:* new fns near `artifact.py:fetch_dryad_files:715`, dispatched from `resolve_repository_files:812`; `config.REPO_PATTERNS:143`, `SKIP_REPOSITORIES:177`.
   - *Why:* Turns the real nagle ORNL deposit and zhang SRA run↔BioSample map into fetchable artifacts.
   - *Impact×Effort:* High × Med. *Risk:* WebDAV path derivation is portal-specific; unauth GitHub API is 60 req/hr (honor optional `GITHUB_TOKEN`); cap recursion/file counts.

9. **Polite UA + `mailto=`, retry/backoff + per-host rate limiting, magic-byte sniff.**
   - *What:* Replace spoofed Chrome UA with `TreeGenes-metadata/1.0 (+https://treegenes.org; mailto:<UNPAYWALL_EMAIL>)`; append `mailto=` to CrossRef/Unpaywall calls. Mount a `urllib3 Retry(total=3, backoff_factor=1, status_forcelist=[429,500,502,503,504])` on the session; add a per-host last-request throttle (1 s default, 10 s for `api.wiley.com`). After streaming, sniff magic bytes (`PK\x03\x04`→zip, `BZh`→bzip2, `\x1f\x8b`→gzip, `%PDF`→pdf, `<html`/`<!DOCTYPE`→html) to reclassify extension-less octet-stream downloads and reject mislabeled HTML error pages.
   - *Where:* `config.py:HTTP_HEADERS:242`; `ingest.py:fetch_crossref_metadata:716`; `artifact.py:make_http_session` + `download_file_record:1481,~1652`; new `helpers.py:sniff_magic_bytes`.
   - *Why:* Verified our current Chrome UA still 403s on OUP, so UA-spoofing buys nothing; backoff + polite pool reduce blocks; magic-byte sniff is the only robust router once octet-stream is allowed.
   - *Impact×Effort:* Med × Low–Med. *Risk:* low; keep retries small so gated content fails fast to manual-pull.

10. **Bounded archive extraction in `build_file_evidence`.**
    - *What:* `extract_archive(path, dest, max_uncompressed_bytes, max_files)` for `.zip`/`.tar*` (gz/bz2), optional `.rar`/`.7z`; reject path-traversal (`..`/absolute) members, enforce per-member + total uncompressed caps and a member-count cap, extract only `PARSEABLE_EXTENSIONS` members, feed them back as synthetic `downloaded_files`. Required because the OUP supplement is a zip-within-zip.
    - *Where:* new `artifact.py:extract_archive`; `download_file_record` success path (~1663) and `build_file_evidence:528`; new `config.MAX_ARCHIVE_UNCOMPRESSED_BYTES`/`MAX_ARCHIVE_MEMBERS`.
    - *Impact×Effort:* High × Med. *Risk:* decompression bombs/traversal — mitigated by caps + traversal rejection; guard optional `rarfile`/`py7zr` imports and degrade to manual-pull if missing.

11. **Add real parsers for newly-allowed formats + loosen artifact_type gate.**
    - *What:* Replace the `.xls` "not supported" stub with a pandas/xlrd reader; add `summarize_pptx_file` (python-pptx); `.doc` via libreoffice-headless/antiword else a structured note; loosen `build_file_evidence`'s gate so `repository_file` PDFs/DOCX (per-accession rosters on Dryad/Zenodo) are summarized as documents, not skipped.
    - *Where:* `artifact.py:summarize_table_file:393`, `build_file_evidence:516-527`, new `summarize_pptx_file`/`summarize_doc_file`; `config.py:254-258`.
    - *Impact×Effort:* Med × Med. *Risk:* new deps (`python-pptx`, `xlrd`) + system binary for `.doc` — guard and degrade.

### Needs publisher / API credentials (optional, env-gated)

12. **Wiley TDM client token** — `WILEY_TDM_TOKEN = os.getenv("WILEY_TDM_CLIENT_TOKEN")`; when host is `api.wiley.com/onlinelibrary/tdm` and the token is set, send `Wiley-TDM-Client-Token: <token>`, follow the 302, enforce ≥10 s/Wiley-host spacing (60 req/10 min). When unset, route straight to manual-pull `requires Wiley TDM token (subscribed content)`. *Where:* `config.py` (near `UNPAYWALL_EMAIL:142`), `download_file_record:1479`. **Only unlocks content the institution subscribes to** — for zhang/NPH it works only if TreeGenes licenses *New Phytologist*; otherwise still manual-pull. Do not commit the token.

13. **Springer Nature OA + Elsevier full-text adapters (forward-looking).** `SPRINGER_OA_KEY` (free, no institutional IP, full JATS for BMC/SpringerOpen) and `ELSEVIER_API_KEY` (`X-ELS-APIKey`, full-text only with institutional entitlement — key alone yields abstract-only). *Where:* `config.py` + new `resolve_publisher_tdm()` dispatched by CrossRef `publisher`. None of the three observed failures are Springer/Elsevier, so lowest priority.

## Validated facts

These were confirmed by a research agent hitting live endpoints (polite UA `TreeGenes-TDM/1.0 (mailto:metadata@treegenes.org)` / WebFetch). Everything else above is design inference from the code (which I re-verified: `config.py:143-176`, `artifact.py:fetch_zenodo_files:744`, `download_file_record:1536/1560`, `build_file_evidence:503-545` all match the map).

- **Europe PMC recovers the blocked OUP supplement, no creds:** nagle G3 (DOI `10.1093/g3journal/jkae026`) = `PMC10989874`, `isOpenAccess=Y`. `GET .../rest/PMC10989874/fullTextXML` → **HTTP 200, application/xml, 242,532 bytes** JATS body. `GET .../rest/PMC10989874/supplementaryFiles` → **HTTP 200, application/zip, 6,939,661 bytes** containing `jkae026_supplementary_data.zip` — the identical supplement that 403s on `academic.oup.com`.
- **OSTI fallback for the Wiley article:** Unpaywall for zhang (`10.1111/nph.15297`) → `is_oa=true`, `oa_status=green`, best location `osti.gov/servlets/purl/1468259`. Downloaded = **HTTP 200, application/pdf, 2,721,608 bytes, valid `%PDF-1.6`**.
- **Wiley zhang is genuinely gated:** Europe PMC core search returns `pmcid=None, isOpenAccess=N` — its Supporting-Info Table S1 is recoverable only via the Wiley TDM token (subscription) or manual pull. The CrossRef `link` block does expose the Wiley TDM endpoint (`api.wiley.com/onlinelibrary/tdm/v1/articles/<doi>`, `content-version=vor`, `intended-application=text-mining`).
- **Zenodo `resource_type` discriminates cleanly:** record `6570228` → `resource_type={"title":"Software","type":"software"}`, title "GNU Parallel 20220522", single file `parallel-20220522.tar.bz2` served at `.../content` as **application/octet-stream**; record `3674777` → `poster` (files `[]` but a `links.archive`); `3974481` → `lesson`. Confirms (a) the field flags non-data deposits and (b) `links.archive` is the reliable bulk endpoint.
- **DataCite separates dataset/software/article in one call:** `10.25983/2263365` → `resourceTypeGeneral=Dataset`, publisher "Oak Ridge National Laboratory" (the exact missed nagle deposit); `10.5281/zenodo.6570228` → `Software`/`SoftwareSourceCode`; `10.5061/dryad.dv41ns1z4` → `Dataset`/Dryad; `10.1111/nph.15297` → **HTTP 404** (a CrossRef article DOI, not a deposit — so 404 itself is a "not a deposit" signal).
- **ORNL files are enumerable:** `doi.org/10.25983/2263365` redirects (200) to `labkey.ornl.gov/.../project-begin.view`; `.../_webdav/CBI/Tuskan/PUBLIC_DATA/SNP_Images_Strauss_December_2023/%40files/?method=JSON` returns JSON listing `Image_data_to_publish` (11,791 images) + `SNP_dataset_to_publish` (40M SNPs), recursable per subpath. OSTI `api/v1/records/2263365` returns metadata but its `/media` sub-endpoint **404s** (OSTI does not list files).
- **SRA per-individual metadata is small and fetchable:** `esearch(db=sra, SRP097016, json)` → UID 3626450; `efetch(rettype=runinfo)` → per-run CSV (`SRR5186395`, `PRJNA341730`, BioSample `SAMN05727909`). ENA `filereport` gives per-run FASTQ FTP (~3 GB each) and NCBI SDL an S3 link — both far over the 50 MiB cap; the **runinfo CSV (few KB) is the MIAPPE-relevant artifact**, not the reads.
- **GitHub:** `api.github.com/repos/naglemi/mtmcskat/contents/` returns per-entry `{type, name, download_url}`; the repo is an R package (DESCRIPTION/NAMESPACE/R/man — analysis code) **but** contains a top-level `data/` dir — validating both "reject code repo as a deposit" and "still recurse into `data/`".
- **Confirmed failures:** `academic.oup.com` advance-article-pdf = **HTTP 403** with the current Chrome UA; PMC direct-pdf hotlink returned a **1,817-byte text/html interstitial** (prefer `fullTextXML`).

*Not validated (design inference only):* the GitHub code-repo signature heuristic and `data/`-dir recursion logic, the LabKey WebDAV container-path derivation rule (validated for *one* dataset only — per-dataset mapping may vary), archive-bomb caps, and the `.xls`/`.pptx`/`.doc` parser behavior. The Springer/Elsevier adapters (#13) are forward-looking — none of the three observed failures exercise them. `REPOSITORY_HOST_HINTS` (config.py:212) is imported but unused — confirm before relying on it.

## Phased rollout

- **P1 — quick wins, no creds (config + small fns):** #1 octet-stream/archive acceptance + zip-in-data relax, #2 Zenodo/Figshare `resource_type` filter, #4 Unpaywall `oa_locations`, #9 polite UA + retry/backoff + magic-byte sniff. Mostly `config.py` edits + localized `artifact.py`/`ingest.py` changes; immediately unblocks the OSTI PDF and stops the GNU-Parallel false positive. Land before P1-resolvers so saved bytes aren't re-dropped at the gate.
- **P1.5 — first OA resolver:** #3 Europe PMC resolver + #10 bounded archive extraction (the OUP supplement is a zip-in-zip, so #1 alone is insufficient). This is the single biggest recall win.
- **P2 — discovery + repo resolvers:** #5 DataCite classify, #6 DAS section + broadened accessions + reference exclusion, #7 `named_data_deposits` surfacing + structured `UnresolvedQuestion`, #8 ORNL/LabKey + GitHub-data-dir + SRA-runinfo + Dryad-v2, #11 `.xls`/`.pptx`/`.doc` parsers + loosened artifact_type gate.
- **P3 — credentialed publisher access (env-gated, optional):** #12 Wiley TDM token, #13 Springer/Elsevier adapters. Each gated behind an env var so absence is graceful and no secret is committed.

## Open questions / risks

- **Wiley TDM only works under subscription.** The token authorizes licensed content only — zhang Table S1 stays manual-pull unless TreeGenes licenses *New Phytologist*. Decision needed: is the token worth wiring, or do we accept manual-pull for non-OA Wiley?
- **Provenance for OA fallbacks.** OSTI/PMC may serve submitted-version (preprint) text, not version-of-record. Must tag `content-version` so the obsunit/study extractor knows it may differ from the published article. Unvalidated whether the zhang OSTI PDF differs materially from the VoR.
- **LabKey WebDAV generality.** The container-path → `_webdav/.../%40files/?method=JSON` mapping was validated on exactly one ORNL dataset. Other ORNL/ESS-DIVE deposits may use different layouts — build it defensively and fall back to manual-pull.
- **octet-stream is a wide net.** Allowing it (#1) is only safe paired with the magic-byte sniff (#9) and `MAX_DOWNLOAD_BYTES`; otherwise we save junk binaries. Confirm the sniff lands in the same release.
- **Network-dependency / rate limits.** Adding DataCite + Europe PMC + eutils + DataCite-per-DOI hops multiplies per-paper network calls against APIs that throttle unauthenticated traffic. Need response caching and graceful degradation (matching the existing "silently degrade to empty on exception" pattern), plus eutils `api_key`/`tool`/`email` params.
- **Scope on SRA/images.** We deliberately fetch SRA *runinfo CSV* and skip ORNL image folders, betting they're not MIAPPE-parseable. Confirm with curators that the run↔BioSample map (not the reads) is the wanted per-individual artifact.
- **Archive-bomb / path-traversal safety** in #10 must be enforced with hard caps; `.rar`/`.7z` need optional deps (`rarfile` requires the `unrar` binary) — degrade to manual-pull when missing rather than crash.
- **GitHub data-dir heuristic** (folder-name allowlist + code-repo signature) is unvalidated and will both miss oddly-named data dirs and risk pulling non-data files; make the recurse list configurable and cap counts.

Design doc complete. Key source files to touch: `/home/cdemu/code/ai-metadata-extraction/harness/pipeline/config.py`, `/home/cdemu/code/ai-metadata-extraction/harness/pipeline/artifact.py`, `/home/cdemu/code/ai-metadata-extraction/harness/pipeline/ingest.py`, `/home/cdemu/code/ai-metadata-extraction/harness/pipeline/file_context.py`, `/home/cdemu/code/ai-metadata-extraction/harness/pipeline/file_enrichment_models.py`, `/home/cdemu/code/ai-metadata-extraction/harness/skills/file_enrichment.md`.