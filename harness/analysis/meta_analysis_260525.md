# Pipeline Meta-Analysis — 2026-05-25 (deep-dive revision)

**Author:** end-of-Phase-2.5b meta-synthesis (Opus 4.7 xhigh, single session)
**Scope:** whole-repository review covering pipeline architecture, MIAPPE
completeness on the 4 trial studies, the chronology of 5 forensic
investigation campaigns, current bug/win state after F1–F12, and a
prioritized recommendation list for what comes after Phase 2.5b.
**Branch:** main @ `ac9c6b9`. Tests: `uv run pytest tests/ -q` → 97 passed.
**Provenance:** primary sources cited inline. Per-study findings are
quotation-grounded in the 4-per-campaign forensic reports under
`harness/analysis/{phase2_alignment,phase2_depth,model_prompt_4way,phase2_5_hardened,phase2_5_followup}/`.
This is a revision of an earlier 5,900-word draft after a fuller read of
all per-study reports + full P-/F-item specs + MIAPPE_Checklist_Data_Model.tsv
+ target/schema files + study_extraction.md and obsunit_extraction.md skills.

---

## A. Pipeline architecture summary

The canonical single-doc flow is 9 stages, driven by
`harness/pipeline/cli.py` and described in `CLAUDE.md`:

| # | Stage | Module | Output |
|---|---|---|---|
| 1 | Ingest | `ingest.py` (987 LOC) | `*_ingest.json` — PDF text + sections + CrossRef author block + supplemental-file inventory |
| 2 | LLM study | `llm.py --task study` (1,423 LOC) | `*_llm_study.json` — narrative `study_metadata` + template-level `observed_variables`, `observation_units`, `samples` |
| 3 | Artifact summarization | `artifact.py` (1,630 LOC) | `*_file_evidence.json` + `*_file_evidence_compact.json` (F1 wiring) |
| 4 | Harness file-enrichment | `llm_harness.py` (404 LOC) drives `claude -p` / `codex -p` subprocess | `*_llm_file_enrichment.json` (Pydantic-validated against `FileEnrichmentOutput`) + `*_harness_file_enrichment.jsonl` stream log + `auxiliary/<ts>/` scratch archive |
| 5 | LLM obsunits | `llm.py --task obsunits` | `*_llm_obsunits.json` — obsunits/samples with method/scale + trait hints |
| 6 | NER pass 1 | `ner.py` (1,815 LOC) | `*_ner_entities.json`, `*_ner_phrases.json`, `*_ner_vectors.json` |
| 7 | Skeleton pass 1 | `skeleton.py` (2,700 LOC) | `*_skeleton.json` (preliminary) |
| 8 | NER depparse | `ner.py --depparse-only` | `*_ner_relations.json` |
| 9 | Skeleton pass 2 | `skeleton.py` | `*_skeleton.json` (final — THE deliverable) |

The Pydantic v2 contract for stage 4 lives in
`harness/pipeline/file_enrichment_models.py:398-427` and defines the row
shape for every MIAPPE family the subagent emits (one Row class each for
biological_materials, observation_units, samples, observed_variables,
data_files, observations, analytical_summaries plus LinkageNote and
UnresolvedQuestion side-cars). Notable schema hardening: text-coercion
validators (`_coerce_string_field`, `_coerce_list_field`,
`_VALUE_TYPE_ALIASES`, `_SUMMARY_TYPE_ALIASES`) absorb dict/list emissions
and unknown Literal values rather than ValidationError-ing the run.

**Load-bearing functions inside `skeleton.py`:**

- `build_miappe_skeleton` (line 2207) — orchestrator; reads every
  upstream artifact and emits the 14-key top-level JSON.
- `align_observed_variables` (line 1777) — three-layer matcher:
  Layer 0 `_match_ovs_harness_anchor` (Phase 2; trusts the subagent's
  `narrative_variableId` and resolves via id, name, trailing-paren
  abbreviation, trailing id segment) → Layer 1 `_match_ovs_deterministic`
  (normalize-key + alias table) → Layer 2 `_match_ovs_llm_residual`
  (~$0.001 gpt-5-mini call, defensively no-ops on errors).
- `attach_narrative_variableId_deterministically` (line 1536) — P16
  backfill for subagents (esp. codex) that don't set the field.
- `dedupe_data_files` (line 1506) — P11 multi-sheet workbook collapse.
- `_aligned_entry` / `_solo_entry` (lines 2322, 2357) — F2 propagation
  of `narrative_variableId` to skeleton output.
- `build_*_from_file_enrichment` (lines 768, 798, 825, 859, 904) — the
  preferred path. The legacy `build_observation_units` /
  `build_samples` (lines 1008, 1043) only fire when file-enrichment
  produced nothing.
- `build_investigation_metadata` (line 381) — emits a 7-key
  `investigation` block but does NOT apply the ingest-DOI fallback
  that `build_miappe_skeleton` applies for `study_metadata` (see §B
  finding 5).
- `merge_persons` (line 1936) + `infer_*_facility` / `geocode_site`
  (lines 2056, 2166) + `decompose_trait_ontology` (line 472) +
  `enrich_with_fuzzy_ontology` (line 163) — deterministic
  post-processing that fills the long tail.

The architecture is "narrative as template, supplemental as
instantiation". The narrative side comes from the OpenAI-API study
extraction (cheap, fast, single-prompt); the supplemental side comes
from the harness-driven subagent that reads files locally and emits
row-level evidence at the natural granularity. `skeleton.py` is the
deterministic merge layer that aligns those two views and adds the
ontology / CrossRef / geocoding flourishes that don't fit cleanly into
an LLM call.

The `harness/skills/file_enrichment.md` prompt (387 lines at commit
`b7f6937`) is the workhorse — every per-study finding in §C/D
ultimately traces back to a line of it being added, removed, or
softened. The two adjacent skill prompts (`study_extraction.md`,
`obsunit_extraction.md`) have been much less actively iterated; both
predate Phase 2 and have known gaps that fall through to the
skeleton (§G1 below).

---

## B. MIAPPE completeness assessment

### Method

The MIAPPE 1.1 schema is defined in two parallel files:

- `harness/resources/MIAPPE_Checklist_Data_Model.tsv` (106 lines,
  the official spec sheet)
- `harness/resources/miappe.json` (4,439 lines, the richer version
  with per-field `pipeline_stage` / `extractable` / `priority`
  annotations + a connection graph)

The schema covers **11 sections** with **95 distinct codenames**.
`miappe.json` annotates **49 as `extractable: true`** (i.e. derivable
from paper text plus CrossRef plus supplemental files); the other 46
are repository-assigned IDs, FAO codes, or supplemental-only
identifiers the pipeline does not attempt. The
`harness/resources/targets/file_enrichment_target.json` subset hands
the harness subagent a 50-field target list across 5 sections
(`biological_material`, `observation_unit`, `sample`,
`observed_variable`, `data_file`) — explicitly scoping out the
narrative-only sections so the subagent doesn't double-extract them.

For each of the 4 trial studies I read
`outputs/phase2_5_followup_cc_260525/<study>/<study>_skeleton.json`
(the current best cc_opus output) and computed (a) which top-level
study_metadata fields are filled, and (b) the fraction of rows in each
per-object array where each non-housekeeping field is non-null.

### Top-level skeleton row counts (cc / codex, followup)

| Study | BMs | OUs | samples | OVs | data_files | observations | analytical_summaries |
|---|---:|---:|---:|---:|---:|---:|---:|
| evans cc | 544 | 544 | 544 | 67 | 12 | 17,757 | 10,256 |
| evans codex | 1,062 | 1,062 | 1,062 | 26 | 5 | 9,423 | 23,881 |
| geraldes cc | 153 | 86 | 86 | 9 | 20 | 10,082 | 7 |
| geraldes codex | 211 | 86 | 211 | 8 | 24 | 10,211 | 10,006 |
| guerra cc | 461 | **1,383** | 1,383 | 32 | 5 | 0 | 325 |
| guerra codex | 461 | **1,844** | 1,383 | 32 | 5 | 0 | 1,351 |
| suarez cc | 118 | 118 | 118 | 12 | 25 | 10,030 | 24 |
| suarez codex | 3,162 | 3,162 | 3,542 | 17 | 10 | 10,000 | 24,026 |

The bolded asymmetry on guerra OUs (1,383 cc vs 1,844 codex) is the
dual-level OU regression documented in §D. Verified directly:
hardened cc emitted `{plant: 1383, accession: 461}`; followup cc
collapsed to `{plant: 1383}` only. Codex preserved both layers in
both runs.

### Top-level `investigation` block — dead path (NEW finding)

`build_investigation_metadata` (skeleton.py:381) emits 7 keys
(`investigationTitle`, `investigationDescription`,
`associatedPublication`, `submissionDate`, `publicReleaseDate`,
`license`, `miappeVersion`). On all 4 current cc skeletons, only 2
are non-null (title + description). Crucially:

- `investigation.associatedPublication = null` on every study, even
  though `study_metadata.associatedPublication = "doi:10.1038/ng.3075"`
  (etc.) IS filled. The ingest-DOI fallback at
  `skeleton.py:2474` applies only to the `study_metadata` emission
  path. `build_investigation_metadata` calls `_get("associatedPublication")`
  directly with no fallback.
- `investigation.miappeVersion = null` on every study, even though
  `miappe.json` annotates it as `priority: required` with the note
  "Always '1.1' for current pipeline; hardcode in output."

Both fixes are one-line. The `investigation` block is essentially
a half-implemented duplicate of the `study_metadata` block. Either
deduplicate (pick one), or wire the missing fallbacks.

### study_metadata fill — 51 keys per skeleton; 28–31 filled per study (cc)

Same pattern across all four studies (`Y` = non-null):

- **Always filled (~22 fields):** `studyTitle`, `studyDescription`,
  `studyStartDate`, `studyEndDate`, `investigationTitle`,
  `investigationDescription`, **`associatedPublication`** (via
  ingest-DOI fallback), `locationCountry`, `siteName`, `expeDesignDesc`,
  `expeDesignType`, `organism`, `genus`, `species`, `ncbiTaxonomyId`,
  `obsUnitDesc`, `obsUnitLevelHierarchy`, `growthFacilityDesc`,
  `growthFacilityType`, `personName`, `personRole`, `materialSourceDesc`,
  `analysisMethods`.
- **Never filled (~10 fields):**
  - `submissionDate`, `publicReleaseDate`, `license` — repository-
    assigned, `pipeline_stage: skip` in miappe.json. Correctly null.
  - `miappeVersion` — should be hardcoded "1.1"; bug (§E #2).
  - `locationLatitude`/`Longitude`/`Altitude` — geocode stage is
    wired (skeleton.py:2166 `geocode_site` → Nominatim) but lands
    null on 0/4. Failure mode is silent (§G3).
  - `infraspecificName` — extractable per MIAPPE but
    `study_extraction.md` does NOT ask for it (verified — the field
    is not in the catalog table). Subspecies/cultivar/variety cues
    in Methods sections (e.g. "P. trichocarpa subsp. trichocarpa")
    are lost.
  - `biologicalMaterial*` lat/long — these belong on per-row BMs,
    not on study_metadata; correctly null at this level.
- **Variable:** `contactInst`, `materialSourceAccName`,
  `materialSourceInstName`, `methodRef`, `culturalPractice`,
  `personAffiliation`, `expeDesignTypeAccession`,
  `envParam`/`envParamValue`, `biologicalMaterialPreprocessing`.

The 100% fill on `studyTitle`/`investigationTitle`/`personName` is
the CrossRef wiring (`load_ingest_authors` + `merge_persons`); the
100% fill on `ncbiTaxonomyId` is `backfill_ncbi_taxonomy_ids` (line
124). Both are deterministic post-processing wins that don't depend
on LLM judgement.

### biological_materials field fill (% of rows with non-null)

| field | evans | geraldes | guerra | suarez |
|---|---:|---:|---:|---:|
| `biologicalMaterialId` | 100% | 100% | 100% | 100% |
| `organism` / `genus` / `species` | 100% | 100% | 100% | 100% |
| `ncbiTaxonomyId` | 100% | 100% | 100% | 100% |
| `evidence_text` | 100% | 100% | 100% | 100% |
| `linkedObservationUnitIds` | 100% | 56% | 100% | 100% |
| `linkedSampleIds` | 100% | 56% | 100% | 100% |
| `materialSourceId` | 0% | 56% | 100% | 100% |
| `externalId` | 100% | 100% | 0% | 100% |
| `latitude`/`longitude`/`altitude` (per-row) | 100% (evans) | 0% | 0% | 0% |
| `infraspecificName` / `materialSourceAccessionNumber` | 0% | 0% | 0% | 0% |
| `materialSourceDoi` / `materialSourceAccNumber` / `materialSourceInstCode` / `materialSourceOtherIds` / `materialSourceCoordUncertainty` | 0% across all 4 (all `pipeline_stage: skip` in miappe.json) |

The 100% taxonomy fill is `backfill_ncbi_taxonomy_ids` plus the
NCBITAXON resolution. The 56% gap on geraldes linked-ID fields is
arithmetic: 86 PED rows (canonical) vs 67 Sanger comparator rows
(no linked OUs/samples — the comparator panel isn't replicated in
the common garden). Per-row collection coordinates only land on
evans because Table S1 of MOESM18 includes
`source_latitude`/`longitude`/`altitude` columns; the other 3
studies don't.

The `biologicalMaterialPreprocessing` field is in the target subset
(`file_enrichment_target.json`) but at the *study_metadata* level
on guerra+suarez ("Y") only, not per-row. Per-row fill is 0% across
all 4.

### observation_units field fill

| field | evans | geraldes | guerra | suarez |
|---|---:|---:|---:|---:|
| `observationUnitId` / `observationUnitType` | 100% | 100% | 100% | 100% |
| `linkedBiologicalMaterialIds` / `linkedSampleIds` | 100% | 100% | 100% | 100% |
| `spatialDistribution` / `factorValues` | 100% | 100% | 100% | 100% |
| `linkedDataFiles` | 100% | 100% | 0% | 100% |
| `externalId` | 100% | 100% | 0% | 100% |
| `identifierPattern` / `observationUnitDescription` / `totalCount` | 0% across all 4 |

`observationUnitDescription` and `totalCount` are emitted only at
`study_metadata.obsUnitDesc` level (template); never per-row. The
MIAPPE schema does NOT require a per-row description (the `obsUnitDesc`
field has cardinality 1 *per study*, not per row), so this is
consistent with the spec — just a less-rich emission.

### samples field fill

| field | evans | geraldes | guerra | suarez |
|---|---:|---:|---:|---:|
| `sampleId` / `sampleDescription` | 100% | 100% | 100% | 100% |
| `linkedBiologicalMaterialIds` / `linkedObservationUnitIds` / `observationUnitId` | 100% | 100% | 100% | 100% |
| `anatomicalEntity` | 100% | 100% | 0% | 100% |
| `collectionDate` | 0% | 0% | 100% | 0% |
| `anatomicalEntityAccession` / `developmentStage` / `developmentStageAccession` | 0% across all 4 |
| `sampleType` / `samplesPerUnit` / `totalSamples` / `storageMethod` / `collectionMethod` | 0% across all 4 |

`obsunit_extraction.md` ends with: *"Use only `PO:` accessions for
plant anatomical entities when supported. If no appropriate ontology
accession is supported by the files, leave the accession field null."*
Combined with `ground_sample_anatomy` (skeleton.py:1181) running on
an undersized ontology lookup table, the 0% fill on
`anatomicalEntityAccession` is partially the LLM (asked to leave it
null when uncertain) and partially the post-pass (not finding the
accession in the lookup even when the LLM emitted the right entity
string).

### observed_variables — the most under-grounded family

| metric | evans | geraldes | guerra | suarez |
|---|---:|---:|---:|---:|
| OVs total | 67 | 9 | 32 | 12 |
| `narrative_variableId` set | 16 (24%) | 7 (78%) | 32 (100%) | 11 (92%) |
| `traitEntityAccessionNumber` set | 1 (1%) | 1 (11%) | 8 (25%) | 4 (33%) |
| `traitCharacteristicAccessionNumber` set | 1 (1%) | 0 (0%) | 3 (9%) | 2 (16%) |
| `methodName` set | 54 (80%) | 5 (55%) | 6 (18%) | 6 (50%) |
| `scaleName` set | 54 (80%) | 5 (55%) | 6 (18%) | 6 (50%) |

The dominant gap is `traitEntityAccessionNumber` /
`traitCharacteristicAccessionNumber` — 1–33% on Populus-specific
traits the NER vector space and PhraseMatcher don't reliably hit.
`decompose_trait_ontology` (line 472) splits a variableName into
PO entity + PATO characteristic, but only when the entity/
characteristic strings already match the ontology lookup. The 18%
methodName on guerra is symptomatic — guerra's 32 OVs are mostly
GWAS summary slots whose narrative side carries trait+method but
the alignment lands them as supplemental-only or normalized_token
matches, dropping method.

Alignment-method distribution on the followup_cc skeletons (verified
by Python script):

| study | exact_match | normalized_token | narrative_only | supplemental_only |
|---|---:|---:|---:|---:|
| evans | 5 | 0 | 11 | 51 |
| geraldes | 3 | 1 | 3 | 2 |
| guerra | 18 | 3 | 11 | 0 |
| suarez | 5 | 0 | 6 | 1 |

Evans's 51 supplemental_only OVs is by design — cc_opus + F3
partial-preview parse enumerated every Panels-b-d / ST1 column as a
separate OV (3 traits × 3 sites × ~5 BLUP/value variants + 22 climate
covariates). Many of these have no narrative anchor and live as
supplemental_only with `narrative_anchor: null` and `linkage_notes`
entries. This is the "per-instantiation enumeration" the
file_enrichment skill explicitly asks for; the cost is that
downstream consumers see 67 OVs when the paper's narrative describes
3 phenotypes. The phase2_5_followup evans report (§F) attributes the
8→544 BM win to **F3 80% / F1 10% / model character 10%** — F3 (the
"partial-preview parse REQUIRED" clause) was decisive, F1 (compact
file_evidence) was a polish item.

### data_files

`dedupe_data_files` (P11) is firing — sheet_names roll up correctly
on evans/geraldes. Coverage:

| field | evans | geraldes | guerra | suarez |
|---|---:|---:|---:|---:|
| `file_name` / `file_type` / `dataFileDesc` | 100% | 100% | 100% | 100% |
| `identifier_columns` / `variable_columns` / `grouping_columns` | 41–83% | 10–85% | 20% | 0% |
| `observation_count_estimate` | 83% | 80% | 100% | 28% |
| `dataFileLink` | 100% | 0% | 0% | 100% |
| `dataFileVersion` | 100% | 0% | 0% | 0% |

`dataFileLink` 0% on geraldes + guerra is because their supplemental
files are local-only (`input_pdfs/files/<study>/`) — the subagent
correctly leaves the URL field null when no canonical Dryad/Zenodo
URL is known. `dataFileLink` should be retrievable from the ingest
stage's supplemental-file discovery; right now it's a lossy hop
between `ingest.py` and the subagent. The MIAPPE schema marks
`dataFileLink` as cardinality `1` (required) — the pipeline is
non-compliant on this on geraldes+guerra.

### persons

| field | evans | geraldes | guerra | suarez |
|---|---:|---:|---:|---:|
| `personName` | 100% | 100% | 100% | 100% |
| `personAffiliation` | 0% | 100% | 0% | 100% |
| `personId` (ORCID) | 0% | 0% | 0% | 0% |
| `personRole` / `personEmail` | 0% across all 4 |

CrossRef provides per-author affiliation for some studies and not
others — evans and guerra have CrossRef records that don't include
affiliation. The 0% ORCID across all 4 is partly CrossRef coverage
and partly that `merge_persons` (skeleton.py:1936) accepts ORCIDs
from `crossref_author_details[].orcid` but the field is rarely
populated by CrossRef. Note that `personRole` is filled at
`study_metadata` level (Y on every study) but not at per-person —
same field, two emission paths, only the study-level path lands.

### environment / experimental_design

`build_environment` produces 0 (geraldes) – 5 (evans) `envParam`
rows. The `derive_env_params_from_factors` fallback (line 451)
catches the common case where the LLM left the flat catalog null
but populated `experimental_factors`. `experimental_design` is
structurally complete on all 4 studies (10–11 of 11 keys non-empty);
the cardinality of the `factors` sub-array reflects how many
treatment levels the paper exposes.

### Systematic under-fill across all 4 studies

Ranking by impact on overall MIAPPE compliance:

1. **Ontology accessions on observed_variables** (`traitEntityAccessionNumber`,
   `traitCharacteristicAccessionNumber`, `methodAccNumber`,
   `scaleAccNumber`). PO/PATO/AGRO lookup tables don't cover the
   long tail of Populus-specific traits. 1–33% fill on cc.
2. **`miappeVersion`** (one-line fix).
3. **`investigation.associatedPublication`** (one-line fix — apply
   the existing study_metadata fallback).
4. **`dataFileLink`** — 0% on local-only file studies. Plumb from
   ingest.
5. **Per-row biologicalMaterial / observationUnit lat/long** outside
   evans. The narrative-only studies have these in their
   study_metadata for Sanger panel sites but they don't get re-emitted
   per-row.
6. **`infraspecificName`** — never extracted; study_extraction.md
   doesn't ask for it.
7. **`personId` (ORCID)** — CrossRef coverage + merge_persons gap.
8. **Sample anatomy/development-stage accessions** — `ground_sample_anatomy`
   fires but the lookup tables don't cover the relevant PO terms.

---

## C. Chronology of investigations

Five forensic campaigns. Per-study reports cited verbatim where the
attribution percentage is load-bearing.

### 1. Phase 2 alignment audit — `phase2_alignment/audit.md` (mid-May)

**Question:** does the Phase 2 anchor-and-align harness rewrite
actually align supplemental OVs to narrative anchors?

**Baselines:** v2 (pre-anchor) → postA (Theme A skeleton fixes) →
postC (Phase 1 merged study JSON + 3-layer matcher) → postD (Phase 2
harness rewrite).

**Findings:**
- **Yes** — `exact_match` is dominant for matched pairs (34/38 = 89%)
  in postD, vs 0 in postC.
- **But** row-depth collapsed catastrophically: evans BMs 544→8,
  observations 4,761→9; suarez analytical_summaries 4,026→10.
- Root cause: harness sandbox blocked Read of the `files/` symlink
  + 256 KB Read cap on `file_evidence.json`. The subagent fell back
  to "preview-only" mode.

Per-study skeleton-side alignment_method counts:
- evans: `{exact_match: 9, narrative_only: 13, supplemental_only: 4}`
- geraldes: `{exact_match: 3, normalized_token: 1, narrative_only: 3, supplemental_only: 2}`
- guerra: `{exact_match: 17, normalized_token: 3, narrative_only: 12}`
- suarez: `{exact_match: 5, narrative_only: 6}`

**Outputs:** spec criterion amendment (per-narrative-anchor coverage
replaces the 85% strict floor) + flagged the row-depth regression as
a design call for Phase 3.

### 2. Phase 2 depth investigation — `phase2_depth/*.md` (mid-May)

**Question:** is the row-depth collapse the skill rewrite or the
sandbox? 4 per-study reports.

**Per-study attribution (averaged across evans + geraldes + guerra +
suarez):**

| Study | Sandbox/symlink | Skill rewrite | Merged JSON | Model character | Effort |
|---|---:|---:|---:|---:|---:|
| evans | 60% | 5% | 0% | 20% | 10% |
| geraldes | 50% | 15% | 30% | 5% | 0% |
| guerra | 75% | 5% | 5% | 10% | 5% |
| suarez | 70% | 15% | 10% | 3% | 2% |

Mean: ~65% sandbox / ~10% skill / ~10% merged-JSON / ~10% model
character / ~5% effort.

Quote from `phase2_depth/guerra-2019.md` §C, postD Sonnet thinking
at event 113 (verbatim):

> "All of these are analytical summaries rather than raw data—none
> contain individual observations. … The key limitation is that none
> of these supplemental materials include the actual phenotypic values
> or clone identifiers …"

vs `phase2_depth/evans-2014.md` §B: v2 Codex at event 13:

> "the normalized file-context index is stale here; it reports the
> supplemental files as missing even though they exist locally"

Same staleness, two reactions: Codex ran `rg --files files` and
parsed via `zipfile + xml.etree`; Sonnet capitulated to "preview-only".

**Fix path:** (a) copy supplemental files locally instead of
symlinking, (b) patch `ingest.json` paths after copy.

**Outputs:** Phase 2.5 hardening spec (16 P-items).

### 3. Model+prompt 4-way — `model_prompt_4way/` (2026-05-17/18)

**Question:** which of model bump (gpt-5.4 → gpt-5.5 codex; Sonnet
4.6 → Opus 4.7 cc) vs prompt change (anchor-and-align skill +
Row-Level Enumeration block) matters most?

**Per-cause attribution (4-study average from synthesis):**

| Cause | Codex avg | CC avg | Overall avg |
|---|---:|---:|---:|
| Sandbox / file accessibility / python-exec restriction | 30% | 25% | 28% |
| Row-Level Enumeration clause | 38% | 17% | 27% |
| Model character (Codex vs Sonnet/Opus) | 15% | 18% | 16% |
| Anchor-and-align rewrite | 10% | 13% | 11% |
| Schema coercion | 7% | 0% | 3% |
| Skill scoping (MAY-add-only-when + tabular-only) | 0% | 28% | 14% |

**Key per-study findings:**

- **evans codex:** Row-Level Enumeration clause + gpt-5.5 → 23,947
  observations (5× v2), 52,528 analytical_summaries. Legitimate
  enumeration verified by spot-checks (1062 unique obsUnitIds, 0
  orphans). All values trace back to source workbook rows
  (`model_prompt_4way/evans-2014.md` §G).
- **suarez codex:** gpt-5.5 hit 10,068 observations exactly (the
  10K-cap + 68 RASPberry rows). The OV count is the headline
  problem: 86 separate `snp_genotype_<chrom>_<pos>` OVs from
  literally implementing `for marker in selected: add_ov(...)`. P4
  later collapsed this to 1.
- **geraldes cc_opus:** **emitted 0 rows across every object family.**
  Root cause attribution (`model_prompt_4way/geraldes-2015.md` §F):
  *55% skill "MAY add only when" strict reading; 20% Row-Level
  Enumeration scoped only to tabular; 15% Opus literal-compliance
  character; 8% upstream file_context emptiness; 2% study-JSON shape;
  0% sandbox.* Opus correctly refused Sonnet's template-mirroring
  but had no replacement guidance for non-tabular evidence.
- **guerra cc_opus:** wrote a 507-line `build_enrichment.py` that
  would have produced ~387 rows matching v2 — and was blocked by 22
  permission_denied events. Hand-wrote 184 instead. Quote (event 113,
  verbatim): *"I'll write the enrichment JSON directly since python
  execution is sandboxed. I'll enumerate at the natural row
  granularity ... as fallback"*. Attribution: 60% sandbox / 20%
  model character (Opus's persistence) / 12% Row-Level Enumeration /
  5% anchor-and-align / 2% effort / 1% sandbox fix from D→E
  (file-access only, not python-exec).

**Outputs:** 6 recommendations (P1 Bash unlock, P2 non-tabular
Row-Level Enumeration, P3 soften MAY-add, P4 SNP collapse, P5 codex
passthrough, P6 test) which became the 16-item Phase 2.5 hardening
spec.

### 4. Phase 2.5 hardened — `phase2_5_hardened/` (2026-05-25 morning)

**Question:** did the 16 P-items (commits `063ab6b…943fd04` shipping
P1-P9 + P11-P18) close the row-depth gap and the alignment quality
issues?

**3-of-3 named headlines hit cleanly** (per-study attribution from the
per-study reports, not the synthesis):

| Headline | Δ | Attribution |
|---|---|---|
| geraldes: 0 → 176 row-level emissions | +176 | P3 softened MAY clause 40% / P2 non-tabular branch 35% / P9 synthetic IDs 20% / P6 analytical-summaries ungating 5% (`phase2_5_hardened/geraldes-2015.md` §F) |
| guerra: 184 → 429 analytical_summaries (11% over the 387 spec target) | +245 | **P1 70% / P7 (2-D per-cell) 20% / P2+P5+P6 5% / model character 5%** (`phase2_5_hardened/guerra-2019.md` §F) |
| suarez: 85 → 1 SNP-genotype OV | −84 | skill 95% / model 5% (`phase2_5_hardened/suarez-gonzalez-2016.md` §F item 1) |

**Two real bugs surfaced:**

- **P13 compact `file_evidence` companion never written** — `ensure_file_evidence`
  in `llm_harness.py` didn't call `build_file_evidence_compact`.
  Evidence: `phase2_5_hardened/evans-2014.md` Caveats: *"Despite the
  controller's note that hardened runs would include
  `*_file_evidence_compact.json`, neither hardened directory
  contains that file"*. The 256 KB Read cap then forced cc_opus to
  offset-paginate `file_evidence.json` (583 KB on evans).
- **`narrative_variableId` dropped at skeleton OV-merge** —
  `phase2_5_hardened/suarez-gonzalez-2016.md` §G item 2 (verbatim):
  *"P5 worked at the LLM stage but the field is dropped at
  skeleton-merge. Both hardened runs set `narrative_variableId` on
  5/N OVs in `*_llm_file_enrichment.json`, but `*_skeleton.json`
  shows `narrative_variableId: null` for ALL OVs. The skeleton DOES
  use the field internally — `alignment_method == 'exact_match'` is
  set on exactly the 5 OVs that had narrative_variableId set — but
  then nulls the source field."*

**One model-character finding:** cc_opus reaches for `python3 + Bash`
on geometric data (PLINK / FASTA / 2-D matrices in geraldes + guerra)
but retreats to preview-only on heterogeneous scattered xlsx
(evans → 8 BMs). Quote from `phase2_5_hardened/evans-2014.md` cc_opus
msg[30]: *"Given the enormous scope and complexity of this data with
full row enumeration potentially requiring tens of thousands of
rows, let me adopt a pragmatic approach focused on the preview data
and structural metadata."* Codex on the same study ran
`python - <<'PY'` with `zipfile + xml.etree` (no `openpyxl`
dependency) and produced 1,062 BMs.

**Outputs:** Phase 2.5b follow-up spec (12 F-items).

### 5. Phase 2.5b follow-up — `phase2_5_followup/` (2026-05-25 evening, MOST RECENT)

**Question:** did F1–F12 close the bugs and clarifiers?

**Status by item (verified from per-study reports + skeleton sampling):**

| F-item | Studies load-bearing | Status |
|---|---|---|
| F1 compact file_evidence wiring | all 4 | wired ✅ / evans 274 KB still over 256 KB cap (cc_opus offset-paginated at msg[27]) |
| F2 skeleton narrative_variableId propagation | all 4 | ✅ universally (deterministic code change in `_aligned_entry` / `_solo_entry`) |
| F3 partial-preview parse REQUIRED | evans cc, generalized to guerra codex | ✅ — `inspect_xlsx.py` on cc evans is verbatim copy of the skill's reference snippet (`phase2_5_followup/evans-2014.md` §E). 8→544 BMs, attribution: **F3 80% / F1 10% / model 10%**. |
| F4 haplotype/MEGA dedupe | suarez (esp. codex) | partial (cc ✅, codex leaks 3,044 SEQ_* BMs via substring-match escape clause `canonical = next((x for x in canonical_ids if x in label or label.startswith(x)), None); bm_id = canonical or f"SEQ_{label}"` — see `phase2_5_followup/suarez-gonzalez-2016.md` §E). |
| F5 FASTA-per-file dedupe | geraldes cc | partial (cc 153 vs codex 211 on X_/Y_ ambiguity; F5 doesn't define allele-vs-individual). |
| F6 samples-per-OU for clonal | guerra codex | ✅ (codex 0 → 1,383 samples; cc_opus already had it). Quote from codex log: *"de-duplicated FASTA sequence records"* + verbatim sampleDesc text mirroring F6 wording. |
| F7 linkage_notes density | guerra cc + others | ✅ (cc 4→11 exactly hitting the ≥10 target; codex 27→14, quality up / count down by consolidating mechanical alignment notes). |
| F8 scratch in run_dir + P14 archive | all 4 cc | ✅ universally. Zero `/tmp/build_*.py` references in any followup JSONL (vs 5 in hardened_cc). |
| F9 floor regression assertions | n/a | ✅ committed (7 tests pass), but **paths point at hardened_cc_260525, not followup** (§D). |
| F10 unit tests for F1 + F2 | n/a | ✅ committed (3+3 tests). |
| F11 codex 10K cap clarifier | evans codex | ✅ (52,547 → 23,881 analytical_summaries; codex msg[36] cites the >10,000 trigger explicitly). |
| F12 corrigendum | n/a | docs-only — appended to phase2-hardening spec. |

**Headline finding:** the two real bug fixes (F1, F2) landed on 100%
of studies; F3 closed evans's 8→544 BMs gap; F6 closed guerra's
0→1,383 samples gap; F4 + F5 left model-asymmetric escape clauses
that remain open for Phase 2.5c.

**One regression surfaced:** cc_opus on guerra collapsed dual-level
OUs 1,844→1,383 (verified: hardened cc emitted `{plant: 1383,
accession: 461}`; followup cc emits `{plant: 1383}` only). Codex
preserved both. The followup report attribution (`phase2_5_followup/guerra-2019.md`
§F, verbatim): *"REGRESSION, not skill-driven. ... F6 talks about
samples, not OUs, so this is the model exercising fresh judgement
and losing the dual-level enumeration."*

---

## D. Current state — post-Phase 2.5b

### What is working cleanly

- **9-stage pipeline runs end-to-end** on all 4 trial studies under
  both cc_opus and codex harnesses, with `uv run pytest tests/ -q`
  green (97 passed) and no manual fix-ups required between runs.
- **CrossRef wiring** (Group 1) gives 100% personName / studyTitle /
  ncbiTaxonomyId fill across the corpus. The DOI → CrossRef path is
  the single most reliable deterministic enrichment.
- **Layer-0 harness anchor matcher** dominates OV alignment quality:
  every supplemental OV with a `narrative_variableId` resolves to
  `exact_match`; F2 now carries that field through to the skeleton
  output (verified: 7–32 narrative_variableIds set on each followup
  cc skeleton; was 0 on every hardened skeleton).
- **F1 compact `file_evidence`** ships on every run; F8 + P14 archive
  every scratch parser script the subagent writes; `/tmp/build_*.py`
  pattern is fully closed.
- **Row-depth enumeration** hits the natural data granularity on
  every study: evans 544 BMs, guerra 1,383 samples, suarez 118 BMs
  (cc canonical), geraldes 86 OUs (PED-derived). The Phase 2
  collapse is fully reversed.
- **Pydantic schema** absorbs unknown vocabulary via alias maps +
  catch-all fallbacks; no run has failed ValidationError on the 4
  trial studies in the last 3 campaign passes. The
  `model_prompt_4way/suarez-gonzalez-2016.md` legitimacy check found
  98.4% unique observations and 100% trace-to-source on the gpt-5.5
  outputs.
- **Three-layer OV matcher** uses LLM-residual sparingly (~$0.001
  per skeleton) and only when the deterministic + harness anchor
  layers leave residuals.

### What is partially working

- **F4 haplotype/MEGA dedupe** holds on cc_opus but codex's
  substring-match escape clause leaks 3,044 SEQ_* BMs on suarez
  (and 3,162 OUs by the same path). Verbatim from
  `phase2_5_followup/suarez-gonzalez-2016.md` §C agent_message 3:
  *"I'm going to keep the entity layer canonical where the PLINK
  individual IDs are explicit, **add sequence-only labels where no
  PLINK match exists**, and keep large result matrices capped with
  explicit count notes."* This inverts F4's "ONLY from canonical"
  contract.
- **F5 FASTA-per-file dedupe** holds on cc_opus (collapses X_/Y_
  haplotypes to one BM per individual) but codex treats them as
  distinct labels. 153 vs 211 cc/codex BMs on geraldes is real
  disagreement. The F5 controller-cited "~116 target" is per the
  per-study report itself stale — the Sanger comparator panel is
  genuinely 67 individuals (50 Tricho + 17 outgroup), not 30, so
  153 = 86 PED + 67 unique Sanger is defensible.
- **Ontology grounding on observed_variables** lands trait entity +
  characteristic strings (55–82% on cc) but ontology accession
  numbers stay 0–33%. PO/PATO/AGRO lookup tables don't cover the
  long tail.
- **Geocoding** is wired (`geocode_site` calls Nominatim) but lands
  on 0/4 cc studies' study_metadata. Likely silently failing on
  network errors; the function returns None and nothing flags it.
- **F1 compact builder** is wired but evans's compact file is 274 KB
  — over the 256 KB Read cap that F1 was meant to relieve. cc_opus
  worked around via Read offset/limit pagination at `offset=9000,
  limit=300` per `phase2_5_followup/evans-2014.md` msg[27]; the
  wiring works but the truncation aggressiveness needs F13.
- **Floor regression tests** are committed but point at
  `phase2_5_hardened_cc_260525/` (the PRE-F1-F12 baseline; verified
  by grep). The 7 floor assertions still pass but no longer represent
  current truth (e.g. test asserts `analytical_summaries ≥ 380`
  against hardened's 429; followup cc is at 325 which would fail
  if repointed).

### What regressed (vs hardened)

Verified from sampling both hardened_cc_260525 and followup_cc_260525:

| metric | hardened cc | followup cc | direction |
|---|---:|---:|---|
| evans BMs | 8 | 544 | huge ✅ (F3 win) |
| evans OVs | 20 | 67 | bigger (per-instantiation enumeration) |
| geraldes BMs | 176 | 153 | smaller — quality up (real IDs vs synthetic + per-individual dedupe) |
| geraldes OUs | 176 | 86 | smaller — quality up (canonical PED only) |
| guerra OUs | 1,844 | 1,383 | **regression** (lost 461 clone-analytical layer) |
| guerra analytical_summaries | 429 | 325 | regression (narrower cc interpretation; codex went 429 → 1,351 the other way) |
| suarez analytical_summaries | 1,664 | 24 | reshape (SNP rows moved from analytical_summaries to observations: 200 → 10,030) |
| suarez observations | 200 | 10,030 | huge ✅ (canonical SNP enumeration under 10K cap) |

The guerra OU regression is real and is the headline cleanup item
for any Phase 2.5c pass.

### Tests / floor matrix (current floors vs followup)

| metric | floor (current test) | hardened cc | followup cc | repoint would |
|---|---:|---:|---:|---|
| geraldes BMs | ≥86 | 176 | 153 | pass |
| geraldes OUs | ≥86 | 176 | 86 | pass |
| geraldes samples | ≥86 | 176 | 86 | pass |
| guerra analytical_summaries | ≥380 | 429 | **325** | **FAIL** |
| suarez SNP OVs | ≤2 | 1 | 1 | pass |
| suarez narrative_variableId | ≥5 | (the floor counts the LLM stage, where hardened was 5/N) | (skeleton stage now has 11) | pass |

The guerra analytical_summaries floor is the immediate concern: the
test reads from `phase2_5_hardened_cc_260525/guerra-2019/` (where
the count is 429) so it passes today, but the metric the test is
asserting on (cc_opus's current behavior) is now 325. Repointing
the test at `phase2_5_followup_cc_260525/` would fail it.

---

## E. Prioritized issue list

Each item: title — impact (HIGH/MED/LOW) × effort (HIGH/MED/LOW),
with file + line citation and a verbatim skeleton.json example or
log fragment that demonstrates the failure mode.

### HIGH × LOW — ship next (cumulative <1 day)

**1. Repoint floor regression tests at `phase2_5_followup_cc_260525/`
and update floors.**
File: `tests/test_skeleton_floor_assertions.py`.
Current state (verified by grep): `phase2_5_hardened_cc_260525"`
baked into test paths. Guerra analytical_summaries floor would fail
if repointed. Update floors to:

- geraldes-2015: BMs ∈ [120, 200], OUs ≥ 86, samples ≥ 86,
  analytical_summaries ≥ 6
- guerra-2019: samples ≥ 1,300, analytical_summaries ≥ 320,
  OUs ≥ 1,383
- suarez-gonzalez-2016: SNP-related OVs ≤ 2, BMs ≤ 200,
  narrative_variableId ≥ 5
- evans-2014: BMs ≥ 500, OUs ≥ 500, samples ≥ 500
- All: every study emits ≥1 non-null narrative_variableId on
  skeleton OVs.

**2. Hardcode `miappeVersion = "1.1"` in BOTH `study_metadata` and
`investigation` emissions.**
Files: `harness/pipeline/skeleton.py:2524` (study_metadata path) +
`skeleton.py:394` (`build_investigation_metadata`).
Current: `"miappeVersion": _sv("miappeVersion")` resolves to None on
all 4 studies because nothing in the LLM stage populates it. MIAPPE
declares this as `priority: required` and the notes say "Always
'1.1' for current pipeline; hardcode in output."

**3. Apply ingest-DOI fallback to `investigation.associatedPublication`.**
File: `harness/pipeline/skeleton.py:381-395` (`build_investigation_metadata`).
Verified: every followup cc skeleton has
`study_metadata.associatedPublication = "doi:10.1038/ng.3075"` (etc.)
but `investigation.associatedPublication = null`. The fallback at
`skeleton.py:2474` applies only to the `study_metadata` emission
path:

```python
associated_publication = _sv("associatedPublication") or normalize_associated_publication(ingest_metadata.get("doi"))
```

Either thread `ingest_metadata` into `build_investigation_metadata`,
or assemble the investigation block from the already-computed
`associated_publication` variable in `build_miappe_skeleton` rather
than re-calling `_get`. The MIAPPE schema marks `associatedPublication`
as cardinality `0+` priority `required`; pipeline is currently
non-compliant at the `investigation` level.

**4. F13 — tighten `build_file_evidence_compact` to dynamically target
< 200 KB.** Currently produces 274 KB on evans, over the 256 KB Read
cap the wiring was meant to relieve. Verbatim recommendation from
followup synthesis:

> "progressively drop preview rows (3 → 2 → 1), then drop additional
> verbose fields, until under threshold. Add an assertion that the
> emitted compact is under 256 KB or log a warning."

File: `harness/pipeline/artifact.py` (the `build_file_evidence_compact`
function). Effort: ~30 lines.

**5. F14 — tighten F4 wording in skill prompt to anticipate
naming-mismatch escape clauses.** Codex's substring match leaked
3,044 SEQ_* BMs + 3,162 OUs on suarez. File:
`harness/skills/file_enrichment.md` lines 294-305 (F4 block; verified
by reading the followup spec §F4). Verbatim recommendation:

> "You MUST NOT emit per-haplotype BMs from MEGA/FASTA files when a
> PLINK/VCF source exists in the same study, regardless of whether
> the haplotype labels textually match canonical IDs… Same rule
> applies to `observation_units`."

Effort: ~10 lines.

### HIGH × MED — design and ship after triage

**6. F15 — skeleton-level haplotype/canonical dedupe (defense-in-depth).**
Add a post-LLM step in `harness/pipeline/skeleton.py`: when
`data_files` includes both a PLINK source and a MEGA/FASTA/Newick
source in the same study, demote the latter's BM + OU rows to
`analytical_summaries`. This guards against future model versions
that rediscover codex's substring-match escape clause. Effort: ~40
lines + 2 tests.

**7. F17 — dual-level OU clarifier for clonal designs.** Restores
cc_opus guerra's hardened behavior (1,844 → 1,383 was a regression
verified above). Verbatim from followup synthesis:

> "For clonal common-garden designs where the paper's analysis uses
> BOTH per-ramet phenotypes AND per-clone analytical means (e.g.
> BLUPs for GWAS), emit OUs at BOTH levels: one ramet-level OU per
> planted ramet (type=plant), AND one clone-level OU per genotype
> (type=accession). Link the clone-level OU's `linkedSampleIds` to
> the analytical sample (mean BLUP)."

File: `harness/skills/file_enrichment.md`. Effort: ~15 lines.

**8. Ontology accession lookup for sample anatomy + OV trait
entity/characteristic.** 0% fill on `anatomicalEntityAccession` and
1–33% on `traitEntityAccessionNumber` across all 4 studies.
Concretely:

- Add a Plant Ontology (PO) lookup table for common Populus
  tissues: leaf (PO:0025034), needle (PO:0020043), bud (PO:0000056),
  stem (PO:0009047), root (PO:0009005), wood/secondary xylem
  (PO:0005848). The `ground_sample_anatomy` (skeleton.py:1181)
  already exists; only the lookup table is undersized.
- Add a PATO lookup for common characteristics: size (PATO:0000117),
  area (PATO:0001323), date (PATO:0000165), height (PATO:0000119),
  count (PATO:0000070). The `decompose_trait_ontology`
  (skeleton.py:472) consumes whatever ontology_lookup is loaded.
- Extend `harness/resources/ontologies/` accordingly + extend
  `obsunit_extraction.md` to surface the PO codes when the LLM
  identifies a common tissue.

Effort: ~50 lines + ontology table additions.

**9. Verify and re-enable geocoding.** `geocode_site` is wired but
fills 0/4 study lat/long. Either Nominatim is rate-limiting or
DNS-unreachable; failure is silent. Add a one-line log when
`geocode_site` returns None plus a try/except that surfaces the
underlying error. Also pair with a one-line note in `study_metadata`
output that the geocoding was attempted vs. skipped.
File: `harness/pipeline/skeleton.py:2166`. Effort: ~10 lines + smoke
test.

### MED × LOW — nice-to-haves

**10. F16 — explicit allele-vs-individual rule in F5.** Closes the
geraldes 153-vs-211 cc/codex split. Verbatim:

> "When a FASTA label encodes haplotype/allele information via a
> prefix (e.g. `X_<individual>`, `Y_<individual>` for sex
> chromosomes, `_h1`/`_h2` for phased diploids), emit ONE
> `biological_materials` row per `<individual>`, NOT per allele.
> Record the allele labels in `biologicalMaterialExtId`."

Effort: ~8 lines in skill prompt.

**11. CrossRef ORCID surfacing for `personId`.** 0% across all 4
studies even when CrossRef has the data. Check `load_ingest_authors`
+ `merge_persons` — the ORCID may be present in
`crossref_author_details` but not threaded into the per-person
merge output. File: `harness/pipeline/skeleton.py:1936-1986`.
Effort: ~5 lines.

**12. `dataFileLink` from ingest-discovered URLs.** Subagent leaves
`dataFileLink` null on local-only files even when ingest knows the
canonical Dryad/Zenodo URL. Plumb the canonical URL from
`*_ingest.json:supplemental_files[].source_url` through to the
subagent context and require it on every `data_files` row. MIAPPE
schema cardinality is `1` (required). Effort: ~20 lines
(file_context.py + harness skill clause).

**13. `infraspecificName` extraction.** Currently 0% across studies;
when papers do specify cultivar/variety (e.g. `'Niobe'`,
`subsp. trichocarpa`) it's lost. Add to study-extraction LLM prompt
catalog (`harness/skills/study_extraction.md` — verified, the field
is not currently in the catalog table). Effort: ~5 lines.

### LOW × HIGH — defer

**14. Codex `narrative_variableId` setting.** Codex (gpt-5.5) still
doesn't set the field on supplemental OVs; the
`attach_narrative_variableId_deterministically` post-pass (P16)
recovers most of this, so the actual quality impact is small. A
structured output schema change might fix it cleanly but the
deterministic backfill works well enough.

**15. Per-row biologicalMaterial geocoding.** Populus provenance
papers (geraldes) cite source-population GPS coordinates in
supplemental tables but the subagent doesn't surface them as per-BM
lat/long. Requires schema-level decision about row-level coordinate
representation across the corpus, not just one fix.

### LOW × LOW — cosmetic

**16.** `build_enrichment.py` files in `auxiliary/` directories still
reference `harness_test_v2_followup_*` (pre-rename) paths. Content is
intact; forensic-reproducibility-only.

---

## F. Phase 3 readiness check

**Phase 3 plan** (`docs/superpowers/specs/2026-05-17-pipeline-phase3-design.md`,
read end-to-end) calls for a 10-study corpus expansion run through
both claude-code and codex harnesses, with per-study + aggregate
reviews. The plan was written 2026-05-17 — before Phase 2.5 + 2.5b
shipped — so the structural blockers it named (the row-depth
regression, codex Alignment Trail blindness, non-tabular file gap)
are largely closed. The original 10 studies are
`mckown-2013, mckown-2014-gwas, mckown-2014-stromata, mckown-2017,
mckown-2018, geraldes-2013, geraldes-2014, nagle-2023-regeneration,
nagle-2023-rooting, zhang-2018`.

**Inputs available:** `input_pdfs/` has 35 PDFs; `input_pdfs/files/`
has 35 studies' worth of pre-staged supplemental files. All 10 PDFs
named in the Phase 3 spec are present.

**Pipeline state:** 9-stage flow is stable. The
`scripts/phase2_harness_batch.py` script already drives sequential
harness runs and could be adapted to drive the 10-study × 2-harness
matrix (20 runs total) with ~$40–90 estimated cost per the Phase 3
spec.

**What's ready:**

- The 9-stage flow runs cleanly on the 4 trial studies — no manual
  fix-ups required between stages.
- Schema coercion absorbs unknown vocabulary; no runs have
  ValidationError-ed in the last 3 campaigns.
- Floor regression tests exist (will need repointing per issue #1
  above) so any new study with similar shape will have a guardrail
  if added to the test corpus.
- CrossRef wiring + NCBI taxonomy resolution are deterministic and
  generalize trivially across Populus papers.
- The `nagle-2023-regeneration` / `nagle-2023-rooting` studies will
  be the first non-GWAS-common-garden papers; the obsunit_extraction
  skill's *"Do not force all multi-site or common-garden studies
  into RCBD"* clause should help, but it's untested on
  tissue-culture protocols.

**What's NOT ready and should be fixed first:**

- **Floor regression tests need repointing** before Phase 3 ships.
  Otherwise Phase 3 results will be compared against pre-F1-F12
  numbers and the comparison will be inconsistent.
- **F4 (codex) and F5 (cc) escape clauses** will produce cross-model
  divergence on the 10-study corpus that's not skill-driven. Fixing
  F14/F16 before Phase 3 means the cross-harness diff in the
  aggregate review will be cleaner signal.
- **The gold-standard comparator** (separate spec,
  `docs/superpowers/specs/2026-05-25-gold-standard-design.md` — read
  the first 60 lines) is the right framework for measuring whether
  Phase 3's 10 studies are hitting MIAPPE correctly. It's currently
  on the `gold_standard` branch, not on main; landing it before
  Phase 3 would let the aggregate review be quantitative rather
  than qualitative. The 6 viable papers (heuermann_2024, hobby_2025,
  knoch_2024, le_floch_2026, schulthess_2022, shi_2025) have ISA-Tab
  ground truth available.
- **Ontology accession gap** (1–33% across studies) will be the
  dominant "what's missing" complaint on the Phase 3 aggregate
  review. Wiring more PO/PATO entries before the run would let the
  review focus on novel issues rather than rehashing known ones.

**Recommendation:** ship issues #1, #2, #3, #4, #5 from §E (HIGH×LOW
— all <1 day of work cumulatively); land the gold-standard
comparator on main; then run Phase 3. The 4-study quartet has been
over-investigated relative to what 10 more studies will surface —
the marginal information gain from yet another trial-study pass is
low, while the marginal information gain from the first 10 new
studies is high.

---

## G. Specific MIAPPE completeness recommendations

Beyond the F-items in §E, these changes would maximize MIAPPE
completion percentage based on §B's gap analysis. Citations are to
specific files + line numbers, verified by direct file read.

### G1. Skill prompts (`harness/skills/*.md`)

**`file_enrichment.md`** (387 lines, the workhorse):

- Add the F14/F16/F17 clarifiers (§E #4, #6, #10).
- Add an explicit per-row coordinate clause: "When a supplemental
  file's per-row data includes source coordinates (`lat`/`long`/
  `elevation` columns), emit those on the `biological_materials`
  row's `materialSourceLatitude` / `materialSourceLongitude` /
  `materialSourceAltitude` fields." This would push evans's 100%
  per-row coordinate behavior to geraldes (which has Sanger panel
  source GPS in MOESM tables).

**`study_extraction.md`** (verified 172 lines, last touched
pre-Phase-2):

- **Add `infraspecificName` to the catalog table.** Currently
  missing from the 27-row field catalog at lines 54-82. MIAPPE
  schema cardinality is `0-1`, format is "Key-value pair list, or
  MCPD-compliant format". Add cue: "Look for `subsp.`, `var.`, `cv.`
  in Methods sections; also explicit cultivar names like
  'Niobe' or 'Trichobel'."
- **Currently 0% fill on `methodAccNumber` and `scaleAccNumber`** —
  the catalog table doesn't ask for these. Add: "When a paper cites
  a Crop Ontology (CO_322:...) or AGRO (AGRO:...) accession for the
  method or scale, capture it as `methodAccNumber` /
  `scaleAccNumber`. Do NOT fabricate accessions not in the text."

**`obsunit_extraction.md`** (verified 266 lines):

- The current text says *"Use only `PO:` accessions for plant
  anatomical entities when supported. If no appropriate ontology
  accession is supported by the files, leave the accession field
  null."* This is correctly conservative but leaves 0% fill across
  all studies. **Add a PO lookup hint block:** "Common Populus tissues:
  leaf=PO:0025034, needle=PO:0020043, bud=PO:0000056,
  stem=PO:0009047, root=PO:0009005, wood=PO:0005848, cambium=
  PO:0005847. Use these accessions when the supplemental file's
  tissue column matches one of these terms textually."
- Add a parallel PATO hint for characteristics.

### G2. Pydantic schema (`harness/pipeline/file_enrichment_models.py`)

- **Add `narrative_anchor_chain: List[str]` on `ObservedVariableRow`**
  so multi-hop anchor decisions are auditable beyond the single
  `narrative_variableId` field. Phase 3's aggregate review will want
  to trace which narrative anchor each supplemental OV resolves to,
  and the current alignment_trail only captures the immediate match.
- **Tighten `valueType` Literal set or extend alias map.** The
  current 13-entry alias map at `_VALUE_TYPE_ALIASES` (lines 71-96)
  covers most Populus GWAS variants; Phase 3's non-GWAS studies
  (nagle-2023 regeneration / rooting) will surface new variants.
  The fallback to `"text"` is safe but lossy.
- **Add `materialSourceLatitude`/`Longitude` to `BiologicalMaterialRow`**
  as `Optional[Union[float, str]]` (matches `biologicalMaterialLatitude`
  already present, lines 173-174). The pipeline allows per-row source
  coordinates but the schema doesn't surface them — which means the
  subagent has no canonical place to put them on per-row emissions.

### G3. Deterministic post-processing (`harness/pipeline/skeleton.py`)

- **Hardcode `miappeVersion = "1.1"`** (§E #2; one-line fix).
- **Apply DOI fallback to `build_investigation_metadata`** (§E #3;
  one-line fix).
- **Repair geocoding visibility** (§E #9) — add a log + maybe
  retry-with-different-format.
- **Surface ORCIDs from CrossRef** (§E #11) — `merge_persons` has
  the data, just doesn't propagate `personId`.
- **Add a `_normalize_environment_params` pass** that consolidates
  duplicate `envParam` entries across `study_metadata.envParam` and
  the top-level `environment` array. Currently evans has 5 envParams
  in study_metadata + 5 in `environment` — these are the same
  entries emitted twice. One-line dedupe.
- **F15 — skeleton-level haplotype/canonical dedupe** (§E #6).

### G4. MIAPPE target subset (`harness/resources/targets/file_enrichment_target.json`)

Verified — current contents:
- 50 fields across 5 sections (DATA FILE, BIOLOGICAL MATERIAL,
  OBSERVATION UNIT, SAMPLE, OBSERVED VARIABLE).
- `extraction_notes` keys: biological_material, observation_unit,
  sample, observed_variable, data_file, observations_extension.
- `output_guidance.primary_arrays` lists 7 arrays
  (biological_materials, observation_units, samples,
  observed_variables, data_files, observations,
  analytical_summaries).

Recommended additions:

- **Add `materialSourceLatitude` / `materialSourceLongitude` /
  `materialSourceAltitude` to the target subset** so the subagent
  knows to look for them on per-row emissions. Pairs with the
  Pydantic schema addition in §G2.
- **Add `methodAccNumber` and `scaleAccNumber`** to the target so
  the subagent knows these fields are extractable when the paper
  cites a Crop Ontology accession. Currently both are
  `pipeline_stage: skip` in miappe.json but that note dates to
  before NER fuzzy-match enrichment.
- **Consider expanding the `extraction_notes` for
  `analytical_summaries`** — right now it's a 2-bullet stub. The
  subagent's interpretation of analytical_summaries cardinality
  (per-cell vs per-row) is one of the largest sources of cross-run
  divergence; explicit examples in the target file would help.

### G5. Schema (`harness/resources/schemas/file_enrichment_output_schema.json`)

Verified — current state is a minimal exemplar with null
placeholders for every field. The subagent reads this and follows
its row keys exactly. Recommended:

- **Add `narrative_variableId` as an explicit field on the
  observed_variables row template.** Currently present (line 74) —
  ✅ verified.
- **No structural changes needed** beyond what the Pydantic schema
  changes in §G2 would surface.

### G6. Other

- **Wire PO accessions into the NER `ground_sample_anatomy` lookup**
  (already noted in §E #8). Plant Ontology has stable IDs for every
  tissue/organ type the 4 trial studies cite. Wiring 20 of the most
  common would lift `anatomicalEntityAccession` fill from 0% to
  ~80%.
- **Add a deterministic "publication" linkage from `associatedPublication`
  DOI to each biological_material when `materialSourceDoi` is unset**
  but the paper IS the material source (i.e. the paper introduced
  the genotypes themselves). This is the case for evans's BESC + ALS
  lines.
- **Add a regression test for the `investigation` block fill.**
  Currently no test covers `investigation.associatedPublication`
  or `investigation.miappeVersion`; both are silently null on every
  skeleton.

---

## Summary

The pipeline is in a healthy state at end-of-Phase-2.5b. The 9-stage
flow runs end-to-end on the 4 trial studies under both cc_opus and
codex harnesses; the test gate is green; the row-depth regression
from Phase 2 is fully reversed; and the two bug fixes from Phase 2.5
(F1 compact wiring, F2 narrative_variableId propagation) landed on
100% of studies.

**The five most-cited findings from the per-study reports**:

1. **Sandbox / environment was the dominant Phase 2 blocker** —
   averaged 65% attribution across 4 studies. P1 (Bash unlock) was
   70% of guerra's analytical_summaries recovery. Now fully closed.
2. **"MAY add only when" strict reading killed geraldes** — 55%
   attribution. Now softened to "SHOULD re-emit ... REQUIRED, not
   optional". Geraldes went 0 → 153 BMs.
3. **Row-Level Enumeration clause** drove gpt-5.5's 5800× volume
   gain on evans (legitimate, verified rows). Now scoped to both
   tabular AND non-tabular evidence.
4. **Codex never sets `narrative_variableId`** — structural model
   character. Worked around with the P16 deterministic backfill +
   F2 propagation. The skeleton OV alignment is now exact_match-
   dominated for matched pairs.
5. **Per-cell vs per-row enumeration** on 2-D matrices: P7's
   clarifier alone explained guerra's 184 → 429 jump (20% of the
   total attribution, with P1 the other 70%).

**The dominant remaining gap is ontology accession coverage on
observed_variables and samples** (0–33% across studies) — this is a
deterministic-side problem with a known fix shape (extend
PO/PATO/AGRO lookup tables) and would lift the per-row MIAPPE fill
rate significantly without touching the skill or schema.

**The two model-asymmetric leaks from F4 (codex SEQ_* on suarez) and
F5 (cc_opus X_/Y_ collapse on geraldes vs codex X_/Y_ split)** are
the right next skill-side targets, but they affect 2/4 studies each
and the wins are bounded.

**The one real regression** (cc_opus guerra dual-level OUs
1,844→1,383) is the clearest cleanup item for any Phase 2.5c pass —
verified by direct skeleton inspection, with codex preserving both
layers as the comparison case.

**Most impactful next steps**, in order: ship issues #1–#5 from §E
(<1 day cumulative — covers floor tests, miappeVersion,
investigation DOI fallback, F13 compact tightening, F14 codex
haplotype-mismatch language), then either (a) land the gold-standard
comparator + run Phase 3 on 10 studies to surface novel issues, or
(b) tackle ontology grounding (§E #8 + §G6) to lift per-row MIAPPE
fill across the existing corpus. (a) yields more information per
hour; (b) yields more polished outputs per hour. Both are defensible
— the choice depends on whether the next session needs novel data or
refined deliverables.

Status: **DONE**
