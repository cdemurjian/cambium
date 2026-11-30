# Completeness review: bezemer-2016 (CAMBIUM record)

- **Record:** `outputs/bezemer-2016_260806_o5/bezemer-2016_skeleton.json`
- **Reviewed against:** the paper `input_pdfs/bezemer-2016.pdf` (Heredity 117:460-471, doi:10.1038/hdy.2016.61, all 12 pages read), the ESM PDF `41437_2016_BFhdy201661_MOESM5_ESM.pdf` (Table S1 and Figs S1-S4), the Dryad CSV `Eucalyptus+caesia+microsat+genotypes.csv`, the Dryad landing page `dryad.43rv3.html`, and the parsed text in `*_ingest.json`.
- **Standard:** `harness/resources/MIAPPE_Checklist_Data_Model.tsv` (MIAPPE v1.1).
- **Method:** read-only. All CSV cross-checks were computed independently with python/awk/jq. The UTM-to-lat/lon conversion was recomputed with a GRS80 inverse transverse-Mercator (zone 50S).

## 1. What the source actually contains

| Source | Content |
|---|---|
| Dryad CSV, block 1 (lines 2-423) | **422 adult stem rows**. Columns: Sample ID (1-455, with gaps), Easting, Northing, No. stems, and 9 microsatellite loci x 2 alleles. The paper says 412 stems were sampled (p.461), so the deposit has 10 more rows than the paper. |
| Dryad CSV, block 2 (lines 425-625) | Own header "Progeny ID". **6 "maternal N" reference rows plus 194 progeny rows** ("<tree>-c<capsule>-r<n>") in 28 capsules. Per family: tree 1 = 68, 10 = 34, 101 = 50, 114 = 13, 17 = 17, 5 = 12. The paper says 196 seedlings were genotyped (p.462); Table 2 MLTR n sums to 197; CERVUS used 181. |
| ESM PDF p.1, Table S1 | The 10 largest genets: Tree ID, stems counted, stems sampled, diameter, pID, pIDsib (50 values). |
| ESM PDF pp.2-4 | Figs S1-S4: allele-frequency pies, LOD histogram, correlogram (x-intercept 78.5 m), Evanno plots. All analytical, none per-individual. |
| Dryad landing page | **Only one file** in the deposit (the CSV). "Published Jun 28, 2016". Links to a **CC0-1.0** licence. |
| Paper | Site: Boyagin Nature Reserve, 32°28'21.0"S 116°52'23.5"E (p.461, Fig 1 caption).<br>Datum: **GDA 94, Zone 50** (Fig 3 caption, p.466; Fig 5 caption, p.468).<br>GPS accuracy <1 m (p.461).<br>Affiliations, correspondence address and email (p.460 footnote).<br>72 fruits from 6 maternal trees, "2012/2013 flowering period"; germinated on agar at 20 °C day/night (p.461).<br>DNA from 2 cm² of leaf tissue and from whole seedlings harvested 1-2 weeks after germination (p.462).<br>Methods: CERVUS 3.0/3.0.3, MLTR, GenAlEx 6.5, STRUCTURE (pp.462-464).<br>Tables 1-3 are population-level statistics only. |

**Not in any source file:** per-progeny paternity assignments, per-mating dispersal distances, per-individual STRUCTURE memberships, and any sampling dates beyond "2012/2013". The Dryad page confirms the deposit holds only the genotype CSV.

## 2. Per-section field classification

Counts are one verdict per MIAPPE field per section. Three sections are counted per emitted or missed row instead, because their fields only make sense as rows: Environment (per parameter row), Experimental Factor (per factor row) and Event (per event). Data file splits `dataFileLink` into one line per file.

| Section | CORRECT | WRONG | MISSED | LEGIT-EMPTY | Notes |
|---|---|---|---|---|---|
| Investigation (8) | 4 | 0 | 2 | 2 | **Correct:** title, description, miappeVersion, associatedPublication.<br>**Missed:** `license` (Dryad page links CC0-1.0); `publicReleaseDate` (Dryad: "Published Jun 28, 2016").<br>**Legit-empty:** investigationId, submissionDate. |
| Study (19) | 10 | 2 | 4 | 3 | **Correct:** title, description, start "2012" / end "2013" (coarse; a literal reading of the "2012/2013 flowering period"), country AU, siteName, expeDesignDesc, expeDesignType (free text), obsUnitDesc, growthFacilityDesc.<br>**Wrong:** `growthFacilityType` = "laboratory" (a natural in-situ stand; 422 of 616 materials are wild field plants); `obsUnitLevelHierarchy` = "site > genet > stem > seedling" (seedlings are not nested in stems; the source structure is maternal tree > capsule > seedling).<br>**Missed:** `contactInst`, `locationLatitude`, `locationLongitude`, `expeDesignMap` (the Dryad CSV is the "sampling locations" file).<br>**Legit-empty:** studyId, altitude, culturalPractice. |
| Person (5 fields x 5 people) | 1 | 0 | 3 | 1 | **Correct:** names (5/5).<br>**Missed:** `personAffiliation` null for all 5; `personRole` null for all 5 in `persons[]`; `personEmail` null for Bezemer (the other 4 are legitimately empty).<br>**Legit-empty:** personId (no ORCIDs anywhere in the sources).<br>`study_metadata.personRole` adds "data submitter", which nothing supports. |
| Data file (2 rows) | 2 | 1 | 0 | 1 | **Correct:** CSV link = Dryad DOI; both descriptions (the CSV block boundaries were verified exactly).<br>**Wrong:** the ESM PDF's `dataFileLink` is the Dryad DOI, but the ESM comes from the publisher. The record's own linkage note says so.<br>**Legit-empty:** version. |
| Biological material (23) | 10 | 2 | 4 | 7 | **Correct:** ID, extId, genus, species, infraspecific "subsp.:caesia", lat/lon (adults, 5/5 recomputed exactly; progeny null is legit), preprocessing, materialSourceId (progeny -> maternal adult), materialSourceDesc.<br>**Wrong:** `organism` = NCBITAXON:210185 (see §5); `materialSourceDoi` = the Dryad data DOI, which is not a germplasm DOI.<br>**Missed:** BM coordinate uncertainty (<1 m); materialSource latitude/longitude/uncertainty. The linkage note claims materialSource coordinates were written, but the BM rows carry only `latitude`/`longitude`, and the study-level materialSource lat/lon are null.<br>**Legit-empty:** altitude x2, accession number/name, institute code/name, other IDs. |
| Environment (parameter rows) | 0 | 1 | 2 | 0 | **Wrong:** the only row is "Study site / habitat" = site name plus coordinates. That is a location, not a constant environment parameter.<br>**Missed:** germination medium "agar" and "20 °C day/night cycle" (p.461). |
| Experimental factor (factor rows) | 0 | 3 | 1 | 0 | **Wrong:** "genotype" has counts ("203 unique MLGs", "412 sampled stems") as its values; "environment" has one value; "time" does not vary between observation units. None is a factor.<br>**Missed:** maternal family (trees 1/5/10/17/101/114) is the real between-unit grouping (Table 2). It already appears in the observation units' `factorValues` but is not declared as a factor. Declaring zero factors would also have been acceptable. |
| Event (event rows) | 0 | 0 | 1 | 1 | There is no events section at all.<br>**Missed:** fruit/seed collection from 6 trees, 72 fruits, "2012/2013 flowering period" (p.461).<br>**Legit-empty:** germination and seedling harvest are real but undated in the source (eventDate is mandatory). |
| Observation unit (5) | 5 | 0 | 0 | 0 | ID, type ("plant"; "genet" for 10 rows), externalId, spatialDistribution (verified), factorValues.<br>Minor error: `factorValues` labels the CSV "No. stems" as `stems_sampled_for_this_plant`, but those values are stems counted (§4). |
| Sample (6) | 4 | 1 | 0 | 1 | **Correct:** sampleId (derived 1:1; the source has no sample IDs), developmentStage (text), anatomical entity (PO:0009025 leaf / PO:0000003 whole plant, accession only), sampleDesc.<br>**Wrong:** progeny `collectionDate` = "2013", a year the source never states.<br>**Legit-empty:** externalId. Adult collectionDate null is also legit. |
| Observed variable (16) | 8 | 0 | 1 | 7 | **Correct:** variableId, variableName, traitEntity, traitCharacteristic, methodName, methodDesc, methodRef, scaleName.<br>**Missed:** `traitName`, which is **mandatory**, is absent from the top level of all 18 OV rows. It survives only inside `sources.narrative` / `sources.supplemental`.<br>**Legit-empty:** all ontology accession fields, timeScale.<br>Secondary misses: methodRef is null on the microsat OV (the paper cites Steane et al. 2001 and Bradbury et al. 2013a for the primers); methodDesc is null on the 5 Table S1 OVs. |
| **Total** | **44** | **10** | **18** | **23** | |

**Field completeness.** Four of the 10 WRONG fields sit where the source does hold a true value: growthFacilityType, obsUnitLevelHierarchy, the ESM link and organism. The other 6 (materialSourceDoi, the environment site row, the 3 bogus factors, and the 2013 collectionDate) were populated where the source offers nothing. Excluding those 6, the fields the source supports are 44 + 18 + 4 = 66, of which **44 are populated and correct (67%)**.

The misses are unevenly weighted:
- The person misses cover 11 field-instances across 5 people.
- The four biological-material coordinate misses are low-value.
- The traitName omission is a mandatory field on every OV.

## 3. Row completeness

| Entity | Source count | Record | Assessment |
|---|---|---|---|
| Adult stems (BM / OU / sample) | 422 CSV rows (paper: 412) | 422 / 422 / 422 | Complete against the deposit. The 422-vs-412 gap is correctly flagged. |
| Progeny seedlings | 194 CSV rows (paper: 196) | 194 / 194 / 194 | Complete. The 194-vs-196 gap is correctly flagged. |
| Maternal reference rows | 6 | Attached to the adult OUs, no duplicate BMs | This produces 54 duplicated OU-locus genotype observations. **One of them conflicts:** Tree 5 EGM34 is 249/264 in the adult row (line 6) but 248/264 in the maternal row (line 429). Both are carried, and the conflict is not flagged. 249 is not an allele listed in Fig S1, so it is probably a typo in the deposit. The linkage note calls the maternal rows "re-listed genotypes", which is not exactly true for Tree 5. |
| Genets (unique MLGs) | 203 in the paper; **derivable from the CSV** | 10 (Table S1 only) | **Main row-level miss.** Grouping CSV rows with identical genotypes reproduces Table S1 exactly for all 10 genets: the number of rows equals "stems sampled" and the sum of "No. stems" equals "stems counted" (383: 15 rows / 55 stems; 157: 10/34; 172: 8/29; 41: 11/28; 316: 6/28; 401: 11/24; 151: 7/22; 192: 5/22; 82: 9/21; 345: 7/21). Exact grouping gives 194 distinct genotype strings. It is not 203 because CERVUS tolerates missing loci. The record says the genet layer "cannot be enumerated from the retrieved files"; that overstates it. |
| Genotype calls | 622 rows x 9 = 5,598 cells, of which 58 are 0/0 and 1 has a blank allele (line 600, 101-c4-r8 EGM25 "359,") | 5,539 | **100%** of scorable cells. A full cell-by-cell reconciliation found 0 value or OU mismatches. The note says "59 locus calls were scored 0/0"; it is actually 58 plus 1 half-blank. |
| Stem-count observations | 422 | 422 | 422/422 values match. |
| Table S1 observations | 50 | 50 | 50/50 match. |
| Observed variables | Row-level variables in the sources: genotype (9 loci), No. stems, Easting/Northing, 5 Table S1 columns | 18 OVs | Every row-level variable is captured (coordinates go into spatialDistribution). 11 of the 18 OVs have zero linked OUs or observations: 8 narrative statistics (tm, rp, number of sires, and so on) and 3 figure-level ones. |
| Paternity / dispersal / cluster data | Not deposited | 0 observations | Legitimately absent. |

The record declares no sampling or capping. That is accurate: every deposited row was enumerated. The linkage note "F5-counts: expected 203 ... enumerated 626; gap = -423" is correct arithmetic, but it compares genets with rows.

## 4. Spot-check: 30 of 32 matched

**Biological materials: 7 of 8**
- Adults 1, 46, 200, 383, 455: lat/lon equal an independent GDA94 zone 50S inverse of the CSV Easting/Northing to 5 dp. 5 of 5.
- Progeny 1-c1-r1 and 101-c3-r2: materialSourceId points to the right maternal adult, and the maternal genotypes match adult rows 1 and 101. 2 of 2.
- `organism` NCBITAXON:210185 contradicts the record's own `ncbiTaxonomyId` 592793. **Fail.**

**Observations: 14 of 14**
- Stem counts for OUs 17, 46, 200, 383, 419 and 455. 6 of 6.
- All 9 genotype loci for adults 17, 200, 383, 419, 455 and progeny 101-c3-r2. 6 rows of 6.
- Table S1 genets 383 and 157, all five values each. 2 of 2.
- Bulk checks: 5,539 of 5,539 genotype cells, 422 of 422 stem counts, 50 of 50 Table S1 values.

**Observed variables: 9 of 10.** Checked against the paper text (pp.462-464):
- Microsat methodDesc lists the 9 loci correctly.
- tm: MLTR, 1000 bootstraps, family-level resampling, Ritland 2002.
- Paternity: CERVUS v3.0.3, 95%/80% thresholds, most-likely sire at LOD ≥ 3.
- STRUCTURE: burn-in 100,000, 10^6 MCMC, ΔK.
- HO/HE/F: GenAlEx 6.5.
- Pollen dispersal: 20 m classes, Kolmogorov-Smirnov, kurtosis.
- Allelic diversity: Geneious scoring.
- pID: CERVUS 3.0 identity analysis.
- stem_number_sampled_plant definition.
- **Fail:** the OU factorValue label `stems_sampled_for_this_plant`. The genet reconciliation proves "No. stems" is stems *counted*, not stems sampled.

## 5. Most important misses and errors

**Misses**

1. **The genet layer is not built** (193 of 203 genets missing). The deposited CSV is enough to reconstruct genets by identical genotype, and doing so reproduces Table S1 exactly. See the CSV lines 2-423 vs ESM Table S1 p.1 comparison in §3. The record calls it impossible.
2. **Person affiliations, roles and email are all null.** Paper p.460 footnote: "1School of Plant Biology, UWA, Crawley ... 2Botanic Gardens and Parks Authority ... 3Centre of Excellence in Natural Resource Management, UWA, Albany ... 4Evolution, Ecology and Genetics, ANU". "Correspondence: N Bezemer ... E-mail: nicole.bezemer@research.uwa.edu.au". This text is in `*_ingest.json`. `contactInst` is also null.
3. **Study latitude/longitude, licence and release date are empty.**
   - Coordinates: paper p.461, "Boyagin Nature Reserve (32°28'21.0"S 116°52'23.5"E)". The record even copies this string into `environment[0].envParamValue`, yet leaves `locationLatitude`/`locationLongitude` null.
   - Licence and date: `files/data/dryad.43rv3.html` shows "Published Jun 28, 2016" and a CC0-1.0 link.
4. **`traitName` (mandatory) is missing from every observed variable**, even though the harness output holds it in `sources.*`.
5. **No events and no germination environment.** Paper p.461: "72 fruits ... 2012/2013 flowering period were collected ... germinated on agar under a 20 °C day/night cycle."

**Errors**

1. **`organism` = NCBITAXON:210185 on all 616 BMs and in study_metadata.** It was hardcoded in the harness subagent's build script (`bezemer-2016_harness_file_enrichment.jsonl`: `ORG, GEN, SPE = "NCBITAXON:210185", ...`). It contradicts `ncbiTaxonomyId` 592793 in the same rows, which comes from the pipeline's curated table (`harness/pipeline/skeleton.py:147`, "eucalyptus caesia": "592793", covered by `tests/test_skeleton_hardening.py:1150`). This was not verified online (no network), but the two IDs cannot both be right.
2. **Three bogus experimental factors.** "genotype" (its values are counts), "environment" (one site) and "time" do not vary between observation units, per MIAPPE's factor definition. The paper describes an observational study (pp.461-462).
3. **`growthFacilityType` = "laboratory"** for a wild, in-situ granite-outcrop stand (paper p.461, Fig 2). Only seedling germination happened in the lab. Also:
   - `materialSourceDoi` is the Dryad data DOI.
   - The ESM data file is linked to Dryad instead of the publisher.
   - `obsUnitLevelHierarchy` nests seedlings under stems.
   - The Tree 5 EGM34 genotype conflict is carried without a flag.

## 6. Unresolved questions and linkage notes: are they accurate?

**Accurate**
- 422 vs 412 adult rows.
- 194 vs 196 progeny.
- Adult collection dates are not stated.
- Paternity assignments are not in any retrieved file.
- The Fig S1-S4 limitations.
- The 4 all-zero adult rows (IDs 3, 46, 152, 374, verified).

**Inaccurate or overstated**
- The **datum question**: "Easting/Northing carry no stated datum ... MGA94/zone 50 was inferred". The paper states "GDA 94, Zone 50" in the Fig 3 and Fig 5 captions, and the ingest text contains it. The inference is right, but it was not needed.
- **Genet membership "cannot be enumerated"**: see §3.
- **Paternity data "listed as unfetched" in Dryad**: the Dryad landing page in the run directory shows the deposit's only file is the CSV that was fetched. The question can already be answered from the sources: no.
- **The linkage note that CSV "No. stems" and Table S1 "disagree for the same Tree ID (Tree 383: CSV 1, Table S1 55/15)"**: they are consistent. The per-ramet stem counts sum to the genet totals.
- **"59 calls scored 0/0"**: 58 are 0/0 and 1 has a blank allele.
- **materialSource coordinates "written"**: the fields are absent.
- **"Maternal rows are re-listed genotypes"**: Tree 5 differs at EGM34.
- Four of the six "questions" are statements; the record's own quality tag says so.

## 7. Verdict

Row-level transcription is excellent: every deposited individual, genotype call, stem count and Table S1 value is present and correct. The record is materially weaker on metadata the source plainly states:
- person affiliations, roles and email
- contact institution
- study coordinates, licence and release date
- traitName
- events

It also contains a wrong taxon ID, fabricated experimental factors and a mislabelled growth facility. The one substantive row-level miss is the genet layer, which the record wrongly declared impossible to derive.
