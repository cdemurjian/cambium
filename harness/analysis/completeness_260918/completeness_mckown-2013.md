# Completeness review: mckown-2013

**Record:** `outputs/mckown-2013_260806_o5/mckown-2013_skeleton.json` (29.2 MB, written 2026-08-15 13:25)
**Standard:** `harness/resources/MIAPPE_Checklist_Data_Model.tsv` (MIAPPE v1.1)
**Reviewer stance:** independent and read-only. Nothing was modified, nothing was re-run, no network calls were made.

## 1. Source inventory

| Source | What it actually contains |
|---|---|
| `input_pdfs/mckown-2013.pdf` (New Phytol. 2014, 201:1263-1276, doi:10.1111/nph.12601) | 9 authors with 4 affiliations. Corresponding author A.D. McKown, email admckown@gmail.com (p.1263). There is one common garden, Totem Field at UBC in Vancouver, BC. Stecklings were grown in a glasshouse and out-planted in **June 2008** in a **random block design** at 1.5 x 1.5 m spacing over 40 x 54 m (2160 m²). The trees were watered daily through 2008-2009, the field was mowed, and no fertilizer was applied (pp.1264-1265). The panel is 461 accessions with 4-20 clonal replicates each (2,088 surviving trees), from 136 provenances. There are 40 traits: 13 phenology, 12 biomass and 15 ecophysiology. 800 trees were harvested before spring bud break after 4 yr of growth (p.1265). Instruments are named: LI-COR 6400/6400XT, CCM-200, the UC Davis SIF and the UBC SIF (p.1267). DAY comes from Forsythe et al. (1995), and the 9 climate variables come from ClimateWNA (Wang et al., 2012a) (p.1265). The paper has **no data-availability statement and no repository accession**. |
| `nph12601-sup-0002-tabless1-s8.xlsx` | **S1_Climate**: 461 accessions x 12 geoclimate columns. 18 accessions are NA across the board, leaving 443 x 12 = **5,316 numeric cells**. **S2_Traits**: 461 accessions, a "Ramets (#)" column (sum = 2,088) and **82 trait-year columns**. It holds 37,802 non-blank cells, of which 4,782 are literal "NA", leaving **33,020 numeric** accession-mean cells. Above those sit 5 garden-wide summary rows (n, mean, SD, min, max). **S3_PCs**: 461 accessions x 4 PCs, with 13 accessions NA, leaving **1,792 numeric**. **S4-S8**: SNP loadings, H² tables, correlation matrices and regressions. These are analytical and carry no per-unit IDs. |
| `nph12601-sup-0001-figs1.docx` | Fig. S1 only: a SNP-eigenvalue histogram with no tabular data. It is a genuine study file, not third-party. |

What the source does **not** contain: per-tree (ramet) IDs or values, block/plot/position IDs, physical sample IDs, the SNP genotype matrix, ORCIDs, a data license, any dataset submission or release dates, and coordinates for Totem Field.

## 2. Per-section field classification

Method: every MIAPPE field was classified once per section, and rows were sampled. "WRONG" includes values the source does not support.

| Section | Fields | CORRECT | WRONG | MISSED | LEGIT-EMPTY | Notes |
|---|---|---|---|---|---|---|
| Investigation | 8 | 4 (title, description, miappeVersion, associatedPublication) | 0 | 0 | 4 (investigationId, submissionDate, publicReleaseDate, license) | Title and DOI match p.1263 exactly. |
| Study | 19 | 13 | 1 (growthFacilityType) | 0 | 5 (studyId, latitude, longitude, altitude, expeDesignMap) | Start 2008-06 and end 2012 are both correct. expeDesignType is free text ("random block design") rather than a CO_715 accession, but the value itself is right. |
| Person | 5 | 2 (name 9/9, affiliation 9/9) | 0 | 2 (personRole, personEmail) | 1 (personId) | Every per-person affiliation matches the superscripts on p.1263. |
| Data file | 3 | 0 | 1 (dataFileDesc on the xlsx) | 1 (dataFileLink) | 1 (dataFileVersion) | The docx description is correct. |
| Biological material | 23 | 10 | 0 | 3 (materialSource latitude, longitude, altitude) | 10 | IDs are 461/461 and equal the S1/S2/S3 roster. The NCBI taxon 3694 is correct. |
| Environment | 2 | 1 (envParamValue) | 1 (envParam) | 0 | 0 | |
| Experimental factor | 3 | 1 (expeFactorDesc) | 2 (expeFactorType, expeFactorValues) | 0 | 0 | |
| Event | 4 | 0 | 0 | 3 (eventType, eventDesc, eventDate) | 1 (eventAccNumber) | The record has **no event section at all**. |
| Observation unit | 5 | 2 (obsUnitId, obsUnitType) | 3 (externalId, spatialDistribution, obsUnitFactorValue) | 0 | 0 | |
| Sample | 6 | 0 | 6 (all fields; the samples are synthetic) | 0 | 0 | The source supports no sample records. |
| Observed variable | 16 | 8 | 0 at field level (row-level errors are listed below) | 2 (traitName, methodRef) | 6 | |
| **Total** | **94** | **41** | **14** | **11** | **28** | |

**Field completeness.** 58 fields are ones the source supports: 41 CORRECT + 11 MISSED + 6 WRONG where the source has a right answer. The 8 WRONG fields for which the source has nothing to say (6 sample fields, OU externalId and OU spatialDistribution) are left out of the denominator. That gives **41 / 58 = 71%**. Counting all 55 populated fields, 41 of 55 (75%) are correct.

### Classification detail for the non-trivial fields

- **growthFacilityType = "greenhouse" (WRONG).** Every trait was measured in the outdoor Totem Field common garden. The glasshouse was used only to root stecklings before out-planting ("grew these as stecklings under glasshouse conditions, and out-planted young trees in June 2008", p.1264). The record's own growthFacilityDesc says "Outdoor field common garden", which contradicts its type field.
- **personRole (MISSED).** It is null on all 9 person rows. A de-linked list `["author","corresponding author"]` exists only in study_metadata. The source states that all 9 are authors and that McKown is the corresponding author (p.1263).
- **personEmail (MISSED, 1 of 9).** p.1263 prints "Email: admckown@gmail.com" for McKown. It is legitimately empty for the other 8.
- **dataFileLink (MISSED).** It is null on both rows. MIAPPE allows "URL or File name", and the file name `nph12601-sup-0002-tabless1-s8.xlsx` sits in a non-MIAPPE key (`file_name`) of the same row.
- **dataFileDesc on the xlsx (WRONG).** The description reads "Table S1: biogeographical ... climate data for 461 accessions". That misdescribes an 8-sheet workbook whose main content is S2 trait data.
- **Material-source coordinates (MISSED).** See Top miss #1.
- **envParam (WRONG).** All 6 rows carry the identical string "Common-garden environment (Totem Field, UBC) conditions where phenotyping occurred." The actual parameter name is folded into envParamValue (for example "spacing: 1.5 x 1.5 m"). One row, "location: Totem Field...", is not an environment parameter at all. The values themselves (spacing, plot area, irrigation, mowing, no fertilizer) all match p.1264-1265.
- **Experimental factors (2 of 3 factor rows WRONG).** The "genotype" factor is defensible. The "environment" factor lists constants: one garden, one spacing, one irrigation regime. By the MIAPPE definition a factor must vary between observation units. The "time" factor lists measurement windows, which are not a treatment. expeFactorValues for genotype is "461 genotypes (accessions)", a count rather than a value list.
- **Events (MISSED).** The source states discrete dated events: out-planting in June 2008 (p.1264), irrigation during 2008-2009 (p.1265), harvest of 800 trees before spring bud break after 4 yr, i.e. 2012 (p.1265), and cutting collection in spring 2008 (p.1264). None are recorded.
- **OU externalId (WRONG).** It repeats the accession code, which is not a persistent-repository OU identifier.
- **OU spatialDistribution (WRONG).** The value is "Totem Field common garden, ..." on all 461 rows. That is a site name, not a key:value position, and the source gives no per-unit position.
- **OU obsUnitFactorValue (WRONG).** The value is "clonal ramets planted: N", which is a count. The number itself is correct for 461/461 rows against the S2 "Ramets (#)" column. However, S2 and the paper describe these as *surviving* trees (sum 2,088), not planted ones.
- **Samples (all WRONG / unsupported).** There are 461 `<accession>_sample` rows with anatomicalEntity "whole plant", collectionDate "2008/2012" and a free-text developmentStage. No physical sample IDs exist in the source. The tissues the paper does describe are leaf discs (61 mm², upper-canopy leaves) and a basal stem disk (p.1267), not whole plants. The record discloses this in its own notes, which is to its credit.
- **traitName (MISSED, MIAPPE-mandatory).** The top-level key is absent on **all 101** observed_variables (`[.observed_variables[]|select(.traitName!=null)]|length` = 0). The value exists only nested under `sources.narrative.traitName` / `sources.supplemental.traitName`, and the source names every trait in the S2 headers and in Table 2.
- **methodRef (MISSED).** It is null on all OVs. The paper names method references: ClimateWNA (Wang et al., 2012a) for the 9 climate variables, Forsythe et al. (1995) for DAY, and McKown et al. (2013) for the Δleaf correction.

## 3. Row completeness

| Entity | Source count | Record count | Assessment |
|---|---|---|---|
| Biological materials (accessions) | 461 (S1 = S2 = S3 roster, verified by set equality) | 461 | 100%. The 136-provenance grouping is not modelled, but the accession code carries the drainage prefix. |
| Observation units | 2,088 surviving trees exist (S2 ramet sum = 2,088 = paper) but **are not enumerated anywhere**. There are 461 accession-mean rows. | 461 (accession level) | Correct choice. The declaration "expected 2088 ... enumerated 461; gap=1627" is accurate. |
| Samples | 0 identifiable physical samples | 461 synthetic | Over-generated. This is disclosed as "analytical rather than physical". |
| Observed variables | 98 per-accession data columns (82 S2 trait-years + 12 S1 + 4 S3), which is **40 traits** as the paper states | 101 | All 98 are covered, plus 3 narrative extras. basal_diameter_10cm is legitimate: D was measured (p.1265) but is not reported per accession. heritability_H2 is a statistic, not an observed variable. gs_Amax_ratio_or_derived is a vague placeholder that duplicates Amax_per_mass. |
| Observations (per-accession numeric cells) | 40,128 = S2 33,020 + S1 5,316 + S3 1,792 | 38,799 = S2 33,020 + S1 3,987 + S3 1,792 | **96.7%**. S2 is 100% and S3 is 100%. S1 has 9 of its 12 columns at 100% (443 x 9). The **LAT, LONG and ELEV columns (443 x 3 = 1,329 cells) appear nowhere in the final record.** |
| Analytical summaries (supplementary) | S2 summary block 5 x 82 = 410; S4-S8 | 410 S2 rows + 48 S8 rows + 5 roll-up rows | S2 summaries are complete. S4-S7 are rolled up into single rows, as disclosed. |

**The record's declared capping and sampling.** The note "Full enumeration chosen over the 10,000-row partial-enumeration cap: Table S2 yields 33020 observation rows (461 accessions x 82 trait-year columns, blanks skipped)" is **accurate**: 33,020 is exactly the numeric cell count, and the 4,782 "NA" cells were the ones skipped. The 18 accessions missing climate observations are all-NA in S1, so that is correct, not a loss.

## 4. Spot-check results

In addition to the rows below, **all 38,799 observations were compared programmatically against their source cells: 38,799 matched, 0 mismatched, 0 duplicate (unit, variable) keys.** Separately, all 461 BM evidence_text coordinates matched S1 (443 matched, 18 NA) and all 461 OU ramet counts matched S2.

| # | Record row | Record value | Source | Match |
|---|---|---|---|---|
| 1 | BM ALAA20-1 | ID; evidence "lat 50.98, long 126.12, elev 0" | S1 row 3: 50.98 / 126.12 / 0 | yes |
| 2 | BM KSPA9-3 | evidence "lat 55.77, long 128.53, elev 518" | S1: 55.77 / 128.53 / 518 | yes |
| 3 | BM ZYMJ10-5 | ID + organism P. trichocarpa, taxon 3694 | S1 last row; paper title | yes |
| 4 | Obs ALAA20-1 bud_break_2010 | 76.1 | S2 row 12 "Bud break (day) 2010" = 76.1 | yes |
| 5 | Obs NASH8-5 leaf_lifespan_2010 | 203 | S2 = 203 | yes |
| 6 | Obs KSPA9-3 gs_2009 | 0.3398 mol H2O m-2 s-1 | S2 = 0.3398 | yes |
| 7 | Obs KSPA9-3 height_2011 | 211 cm | S2 = 211 | yes |
| 8 | Obs PHLC22-3 d13Cwood_2012 | -26.11 per mil | S2 = -26.11 | yes |
| 9 | Obs SKNP10-11 yellowing_100_2010 | 273.5 | S2 = 273.5 (bole_mass_2012 is "NA" in S2 and correctly not emitted) | yes |
| 10 | Obs ALSC1-4 src_MCMT | -9.7 °C | S1 = -9.7 | yes |
| 11 | Obs HOMB21-3 PC1_29K | -22.774 | S3 = -22.774 | yes |
| 12 | Obs ZYMJ10-5 PC2_8K | -6.297 | S3 = -6.297 | yes |
| 13 | OV gs_2010 method | LI-COR 6400 / 6400 XT | p.1267 "using either a LI-COR 6400 or LI-COR 6400 XT" | yes |
| 14 | OV d13Cwood_2012 method | UBC Stable Isotope Facility, basal stem disk | p.1267 "basal homogenized stem disk at the UBC Stable Isotope Facility" | yes |
| 15 | OV bole_density_2012 method | bole fresh mass / bole volume, kg m-3 | p.1265 "calculated as bole fresh mass divided by bole volume" | yes |
| 16 | OV Chl_* method | CCM-200 plus SPAD, CCI | p.1267 | yes |
| 17 | OV src_DAY method | "ClimateWNA-derived source-location covariate" | p.1265: DAY calculated "based on Forsythe et al. (1995)". The S1 header "DAY (h)" lacks the ClimateWNA footnote 2 that FFD through SHM carry. | **no** |
| 18 | OV yellowing_25_2010 variableName | "Canopy senescence / yellowing (25%, 50%, 75%, 100%)" (the same name on all 4 variables) | S2 separates "Yellowing, 25% (day)" and the other levels | partial (imprecise, not wrong) |

Scale units were checked against the S2 headers for every trait family (day, cm, cm³, kg m-3, µmol m-2 s-1, CCI, ‰, mg mm-2, mg mg-1 and so on), and all match.

**Spot-check total: 16 / 18 matched**, with 1 wrong (src_DAY method) and 1 partial (yellowing name).

## 5. Most important misses (with citations)

1. **Per-accession provenance latitude, longitude and elevation are dropped from the final record.** S1_Climate has columns "Latitude (deg N)", "Longitude (deg W)" and "Elevation (m)" for 443 accessions, sourced from MFLNRO records (paper p.1265 and Table 1). The enrichment stage *did* extract them: `mckown-2013_llm_file_enrichment.json` holds `materialSourceLatitude/Longitude/Altitude` on 461 BM rows, for example ALAA20-1 at 50.98 / -126.12 / 0.0. In the skeleton, every BM row has `latitude/longitude/altitude = null` and no materialSource* keys. There are also 0 observations for src_LAT, src_LONG and src_ELEV. The cause is in `harness/pipeline/skeleton.py:1048-1075`: `build_biological_materials_from_file_enrichment` copies only `biologicalMaterialLatitude/Longitude/Altitude` and never `materialSourceLatitude/Longitude/Altitude`. The same function also discards `materialSourceDesc` whenever `notes` is set. This is the single largest data loss in the record, and the data is geographic, which is the paper's central variable.
2. **traitName, which MIAPPE marks mandatory, is absent on all 101 observed variables.** The source names every trait in the S2_Traits row-3 headers and in Table 2 (pp.1266-1267). The value exists only nested under `sources.*`.
3. **There is no Event section and no per-person role or email.** Out-planting in June 2008 (p.1264), irrigation during 2008-2009, and the 2012 harvest of 800 trees (p.1265) are all stated. personRole is null on every row, and McKown's email (p.1263) is not recorded.

## 6. Most important errors (with citations)

1. **growthFacilityType = "greenhouse".** The study is an outdoor field common garden (Totem Field, p.1264). The glasshouse was used only for pre-study steckling propagation.
2. **461 synthetic samples.** They use `<accession>_sample` IDs, anatomicalEntity "whole plant" and collectionDate "2008/2012". The source contains no sample identifiers, and the tissues it describes are leaf discs and a basal stem disk (p.1267). Linkage notes and sample notes disclose this, but these rows are still unsupported MIAPPE Sample records.
3. **The linkage notes contradict the final record.** "Coordinates written to materialSource* ... re-signed to negative decimal degrees for ISO 6709 in materialSourceLongitude" is false in the skeleton: those fields are absent. Each BM row's `notes` still claims "Longitude re-signed to negative decimal degrees". "One data_files row was emitted per sheet" is also false: there are 2 rows, one per file. Minor errors besides these: the src_DAY method attributes DAY to ClimateWNA instead of Forsythe et al. (1995). The environment and time experimental factors describe constants. envParam holds a generic description on all 6 rows. The OV `gs_Amax_ratio_or_derived` is a vague placeholder with no source column.

## 7. Are the unresolved_questions and linkage_notes accurate?

- **UQ 1** says ramet-level IDs and values are absent and no deposit is named. **Accurate**: the paper has no data-availability statement and the supplements hold only accession means.
- **UQ 2** says the SNP genotype matrix is absent and no accession is cited. **Accurate**.
- **UQ 3** says "the supplements do not identify which 13 accessions were excluded from the genotyped subset". **Inaccurate.** S3_PCs is NA for exactly 13 accessions: CHWJ27-2, CSYJ28-4, DEND17-2, HALS30-6, HARC26-5, IRVC7-4, LILA26-1, MCHA19-1, MCHA19-2, SKNM10-6, SKNP10-2, STHA21-2 and STHB21-1. That matches 461 - 448 = 13 and is directly derivable from the supplement. The record even emits PC observations for exactly 448 accessions without drawing the connection.
- All 3 UQs were already self-flagged `quality: not_interrogative`. They are statements, not questions.
- **Linkage notes that are accurate:** the OU gap (2,088 vs 461), full S2 enumeration (33,020, NA skipped), the S4-S8 analytical routing, the trait-year split rationale, the derived-sample disclosure, and the F3 demotions of environment observed variables.
- **Linkage notes that are inaccurate:** materialSource* coordinates (the claim is false in the final record); "LAT/LONG/ELEV ... emitted both as biological-material source fields" (they are neither on the BM rows nor emitted as observations); and "one data_files row per sheet" (superseded by the dedupe).

## 8. Verdict

On data, this record is strong. Every numeric trait, climate and PC cell it emits (38,799 of them) matches the supplement exactly, and S2 and S3 are enumerated 100%. The observation-unit decision, 461 accession-level units rather than 2,088 fabricated ramets, is correct and honestly declared.

It falls short on metadata. About 71% of source-supported MIAPPE fields are populated correctly. The record loses the per-accession provenance coordinates it had already extracted (a skeleton.py mapping bug), omits the mandatory traitName and all Events, mislabels the field garden as a greenhouse, and pads the Sample section with 461 synthetic rows. Some of its own linkage notes describe fields that are no longer present.
