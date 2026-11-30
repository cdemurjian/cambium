# Completeness review — mckown-2018 (CAMBIUM record `outputs/mckown-2018_260806_o5/mckown-2018_skeleton.json`)

Reviewer: independent, read-only. Standard: `harness/resources/MIAPPE_Checklist_Data_Model.tsv` (MIAPPE v1.1, 94 fields across 11 sections).

## 1. Source inventory (what the source actually provides)

| Source | What it is | What it gives |
|---|---|---|
| `input_pdfs/mckown-2018.pdf` (New Phytologist 220:300–316, doi:10.1111/nph.15273) | The paper | 5 authors + affiliations; corresponding-author email `admckown@gmail.com` (p300); ORCID for McKown (p313); author contributions (p313); sites Totem Field 49.25°N 123.10°W, planted 2008, and Agassiz 49.25°N 121.95°W, planted 2009–2010 (p302); 475 UBC + 822 GW/BESC genotypes (p302); field trait = "emergence of leaf tips from the terminal bud of individual trees ... recorded using Julian number days (JD)" (p302); Totem 462 genotypes / 2047 trees (2010–11), Agassiz 1027 genotypes / 1795 trees (2012–13) (p302); chamber trials: 446 genotypes, 30 d vs 98 d at 4 °C, 10 vs 20 °C forcing, humidity 72 %, PPFD c. 450 µmol m⁻² s⁻¹, 24 h light (p303); Table 1 site-year chilling/forcing medians (p304); SRA PRJNA276056 (p304) |
| `nph15273-sup-0002-tabless1-s7.xlsx` | 7-sheet workbook | **S1**: 1287 genotypes (465 UBC, 822 GW/BESC) with provenance lat/long (3 longitudes = `NA`: KTMA-12-1, KTMA-12-4, KTMC-12-3) and Y/N flags for Agassiz (1023 Y) and Totem Field (447 Y); 183 at both. **S2**: 151 days × 4 site-years × Tmax/Tmean/Tmin = 1810 numeric values (2 blanks). **S3–S7**: GWAS hits, LD matrix, allele-class means, chamber-model significance, external expression data (all analytical, no per-unit observations) |
| `nph15273-sup-0003-methodss1-s3.pdf` | Methods S1–S3 | S1: 30 cm stem cuttings with a dormant terminal bud, collected over a week in **early December 2012** from coppiced trees in the Totem Field clone bank; potted in 5 cm Ray Leach cone-tainers with 70 % peat / 30 % Perlite; Conviron chamber; watered as needed; rotated weekly; bud break recorded as "days after planting"; trials C (207 genotypes, 6 h light) and D (182 genotypes, 135 d chilling). S2: DNA from developing leaves; HiSeq 2000 WGS |
| `nph15273-sup-0001-figss1-s7.pdf` | Figs S1–S7 | Images only |
| `files/data/efetch.fcgi` | SRA runinfo CSV | 1 run (SRR2895600, BioSample SAMN04168692, library AMER13-1) of PRJNA276056; does not map to any S1 genotype ID |
| `files/publisher/nph.15273.html` | Wiley landing-page stub (44 KB) | Metadata only: no SI links, no licence, no ORCID/email |

Things **not present anywhere** in the source files: per-tree or per-genotype bud-break dates, ramet IDs, per-genotype elevation, per-cutting chamber data, BioSample IDs per genotype, a data licence, and a CO/PO/TO accession for anything.

## 2. Per-section field classification

C = CORRECT, W = WRONG, M = MISSED, L = LEGIT-EMPTY. Fields are judged per section, using sampled rows. Where a section has many rows, the verdict reflects the dominant or most important row. For Observed Variable that is `bud_break_JD`, the study's only phenotypic trait.

| Section | Fields | C | W | M | L | Notes |
|---|---|---|---|---|---|---|
| Investigation | 8 | 4 | 0 | 0 | 4 | title, description, MIAPPE 1.1, DOI correct. ID, submission/release dates, licence not in source |
| Study | 19 | 11 | 2 | 3 | 3 | **M:** locationLatitude, locationLongitude (p302 gives both sites; the record has them only as text in `environment`/factors), culturalPractice (Methods S1 potting/watering/rotation). **W:** expeDesignType (free text, not a CO_715 term), growthFacilityType = "growth chamber" (the field/GWAS data are from outdoor common gardens, p302) |
| Person | 5 | 3 | 0 | 2 | 0 | 5/5 names and affiliations correct (including Klápště's dual affiliation). McKown ORCID 0000-0002-7402-9952 matches p313. **M:** personEmail (admckown@gmail.com, p300), personRole null on all 5 (p300 corresponding author; p313 author contributions). Roles appear only as an unattached list in `study_metadata.personRole` |
| Data file | 3 | 1 | 0 | 1 | 1 | **M:** dataFileLink null on all 3 rows (the file names sit in a non-MIAPPE `file_name` key; the SRA URL is stated on p304). xlsx dataFileDesc describes only Table S1, not the 7-table workbook (counted C, but incomplete) |
| Biological material | 23 | 9 | 0 | 2 | 12 | biologicalMaterialId, organism/NCBI 3694, genus, species, materialSourceId, materialSourceAccNumber correct on all 1287. preprocessing, InstName and Desc are correct at study level. **M:** materialSourceLatitude/Longitude. S1 gives them for every genotype, but BM rows have no such keys (and `latitude`/`longitude` are null on all 1287) |
| Environment | 2 | 0 | 2 | 0 | 0 | All 6 rows hold quantities that **vary** between units (site; site-year chilling/forcing metrics with placeholder values "site-year specific; Table 1"), which contradicts MIAPPE's Environment definition. The true chamber constants (72 % RH, ~450 µmol m⁻² s⁻¹, 24 h light, 70/30 peat–Perlite, 5 cm cone-tainers; Methods S1) are absent from the whole record |
| Experimental factor | 3 | 3 | 0 | 0 | 0 | site, chilling duration (30/98/135 d; ~29.5/96.5 CU), forcing temperature 10/20 °C, photoperiod 24 h/6 h, year all correct. 2 of 7 factor rows are doubtful: "genotype" lists collection sizes as values, and "Calculated seasonal metrics" is a derived covariate |
| Event | 4 | 0 | 0 | 3 | 1 | **No event section exists.** Source events: planting at Totem Field 2008, at Agassiz 2009–2010 (p302); cutting collection early Dec 2012 (Methods S1); chamber plantings after 30/98/135 d chilling (Methods S1) |
| Observation unit | 5 | 3 | 1 | 0 | 1 | IDs, site spatialDistribution and site factorValues match S1 exactly. **W:** obsUnitType "plot" is not supported (the source has clonal-ramet trees and no plots). The 1287 "accession"-type `_clone` OUs duplicate the BMs, and their spatialDistribution holds provenance coordinates, not unit positions |
| Sample | 6 | 0 | 3 | 2 | 1 | **W:** all 2757 samples are synthetic 1:1 copies of OUs with anatomicalEntity PO:0000003 "whole plant". The record itself says no physical sample exists for field phenotyping. **M:** the real physical samples (stem cuttings with dormant terminal bud, collectionDate early Dec 2012; DNA from developing leaves) have no representation. They are acknowledged in a linkage note |
| Observed variable | 16 | 2 | 0 | 6 | 8 | `bud_break_JD`: variableId and variableName correct. **M:** traitName (absent at top level on all 6 OVs), traitEntity, traitCharacteristic, methodName, methodDesc, scaleName are all null. p302 states all of them, **and the record's own `observed_variables[0].sources.supplemental` holds the correct values** ("terminal bud", "emergence of leaf tips from the terminal bud", "Julian day (JD)"), so the narrative/supplemental alignment merge dropped them |
| **Total** | **94** | **36** | **8** | **19** | **31** | |

**Field completeness:** 36 correct of 63 source-supported fields (C + W + M) = **57 %**. If the 6 bud-break fields sitting in the nested `sources` object counted as delivered, it would be 42/63 = 67 %.

## 3. Row completeness

| Entity | Source count | Record count | Assessment |
|---|---|---|---|
| Biological materials (genotypes) | 1287 in S1 (paper states 1297 = 475 UBC + 822 GW/BESC; S1 has only 465 UBC) | 1287 | 100 % of the file; the 10-genotype gap is correctly raised as UQ1 |
| Obs. units, genotype × site plantings | 1470 (447 Totem + 1023 Agassiz, from S1 flags) | 1470 (`plot`) | 100 % of enumerable units; every flag matches |
| Obs. units, individual trees | 3842 (2047 + 1795, p302), **not enumerable** from any file | 0 | Correctly declared non-enumerable (linkage note) |
| Obs. units, clone-level | not a source entity | 1287 (`accession`) | Synthetic layer that duplicates BMs |
| Obs. units, chamber cuttings | 446 + 207 + 182 genotypes, not enumerable | 0 | Legit |
| Samples | physical cuttings and DNA exist but have no IDs in files | 2757 synthetic | 0 source-backed; all Low-confidence scaffolding |
| Observations, per-unit bud-break | 0 in files (only medians in Table 1, allele-class means in S5) | 0 | Correct, and honestly disclosed |
| Observations, provenance lat/long | 1287 + 1284 = 2571 (3 NA longitudes) | 2571 | Exact. But these are material-source attributes, not measurements |
| Observations, daily temperatures | 1810 values (S2) | 0 | Collapsed into 1 `analytical_summaries` rollup row (the count of 1810 is exact); per-day values lost |
| Observed variables | 6 real variables: bud-break JD (field); bud-break as total chilling units (Fig. 3/Table 2); chamber bud-break in days after planting (Methods S1/Fig. 5); Tmax/Tmean/Tmin (S2) | 6 rows: 4 real + 2 provenance-coordinate pseudo-variables | 4 of 6 real variables captured. The CU and days-after-planting variables were missed (the CU form was demoted by F3) |
| Data files | 4 (xlsx, Figs PDF, Methods PDF, SRA PRJNA276056) | 3 | SRA deposit missing as a data_files row (it appears only inside UQ2) |
| Persons | 5 | 5 | 100 % |
| Factors | site, chilling, forcing temperature, photoperiod, year | all present (+2 doubtful) | 100 % |

**Declared caps and sampling:** the record declares no caps. Some declarations are inaccurate:
- "one data_files row is emitted per sheet (S1-S7)" is false: there are 3 rows, and the workbook is one row.
- "[coordinates] populate materialSourceLatitude/Longitude" is false: no BM row has those keys.
- "2574 rows = 1287 genotypes x latitude/longitude" is wrong: there are 2571, because the 3 `NA` longitudes were correctly skipped, but the skip is undisclosed.
- "F5-counts: expected 3842 ... enumerated 2757; gap=1085" compares individual trees with a mix of 1287 synthetic clone units and 1470 planting groups. The real tree-level gap is 3842 vs 0.

The site counts in the linkage note (1023/447/183) are accurate against S1.

## 4. Spot-check (values against source cells)

**Automated full pass:** all 1287 BM IDs equal the S1 IDs. For every BM, the collection→materialSourceId, the accession, the row number, and the linked OU set (clone + site flags) match S1, with 0 mismatches. All 2571 observation values match S1 (lat rounded to 4 dp; lon negated), with 0 mismatches. All 1470 site OUs carry the right site factor.

**Manual sample, 12 random genotypes (seed 2018):** MCMN-27-2, BESC-332, BESC-138, GW-9844, ZYMJ-10-1, KTMC-12-3, CSYJ-28-1, BESC-319, GW-9911, MCMN-27-4, NPLN-30-4, BESC-845.
- 12/12 BM rows matched (collection, site links). For example, MCMN-27-4 with Ag = Y and TF = Y links to `_clone`, `_Agassiz` and `_TotemField`.
- 12/12 observation pairs matched (23 values). KTMC-12-3 has longitude `NA` in S1 and correctly has no longitude observation.

**OV rows, 4 checked:**
- `bud_break_JD` variableName matches p302.
- `site_daily_temp_max/mean/min` method ("Government of Canada historical weather records") and scale °C match p302 and the S2 header. The paper also cites Weather Underground, which the record omits.
- `source_longitude` sign conversion is correct.

**Result: 28/28 sampled rows matched.** No populated value contradicted its source cell. The errors are omissions and wrong-section placement, not bad values.

## 5. Most important misses (with citations)

1. **Provenance coordinates are missing from Biological Material.** S1 (`Latitude (°N)`, `Longitude (°W)`) gives them for all 1287 genotypes. The BM rows have null `latitude`/`longitude` and no `materialSourceLatitude/Longitude` keys, even though a linkage note says the coordinates were put there. They survive only as 2571 "observations" and in the `_clone` OU spatialDistribution.
2. **The only phenotypic trait has no method, scale or entity.** Paper p302: "Spring bud-break in the field was identified as the emergence of leaf tips from the terminal bud of individual trees ... recorded using Julian number days (JD)." In the record, `bud_break_JD` has traitName, traitEntity, traitCharacteristic, methodName, methodDesc and scaleName all null at top level, although `sources.supplemental` has the right values. This is an alignment-merge drop.
3. **No Event section, and no chamber environment or cultural practice.** Paper p302 gives plantings in 2008 and 2009–2010. Methods S1 gives cuttings collected in early December 2012 and chamber plantings after 30/98/135 d. Methods S1 and p303 give 72 % humidity, ~450 µmol m⁻² s⁻¹ PPFD, 24 h light, 70 % peat / 30 % Perlite, 5 cm cone-tainers, and weekly rotation. None of these strings occur in the record.
4. Smaller misses:
   - the SRA PRJNA276056 data file (p304)
   - personEmail and per-person personRole (p300, p313)
   - study latitude/longitude (p302)
   - two observed variables: bud-break as total chilling units (Fig. 3, Table 2) and chamber bud-break in days after planting (Methods S1)
   - the per-day S2 temperature observations (1810 values reduced to one rollup)

## 6. Most important errors

1. **Synthetic sample layer.** 2757 samples are 1:1 copies of OUs, with PO:0000003 "whole plant" and sampleDesc text for units that were never physically sampled. The linkage note concedes "No physical tissue extraction is described for the field phenotyping". MIAPPE reserves Sample for physical material. The real samples (Methods S1 stem cuttings; Methods S2 leaf DNA) are not represented.
2. **Environment misuse.** The 6 environment rows are site identities and site-year metrics, which vary between units and so are factors or observations, not constants. Their values are placeholders ("site-year specific; Table 1") without Table 1's numbers (p304: 29.9/69.1/55.9/49.3 CU; 68/26/60/62 d; 10.0/9.4/7.9/8.2 °C).
3. **Wrong entity types.**
   - Provenance lat/long are modelled as observed variables. They make up 100 % of the record's observation rows, but they are material-source attributes from S1.
   - 1287 `accession`-type OUs duplicate the BMs.
   - `plot` is used for genotype × site groups the source never calls plots.
   - growthFacilityType is "growth chamber", yet the field/GWAS data are from outdoor common gardens (p302).
4. **Inaccurate self-descriptions** (see §3): the per-sheet data_files note, the materialSourceLatitude claim, the 2574 count, and the F5 gap arithmetic.

## 7. Unresolved questions and linkage notes: are they accurate?

- **UQ1–UQ5 are accurate and substantive:**
  - UQ1: the 1287 vs 1297 gap (the 10 missing are all UBC: 465 vs 475)
  - UQ2: no deposit exists for the phenotype data (verified: no per-unit bud-break in any file)
  - UQ3: chamber data only in figures and model summaries
  - UQ4: no ramet IDs
  - UQ5: no per-genotype elevation, though Figs 4 and S3 plot it
- **UQ6** (split the CI strings?) is a trivial formatting question.
- **Not raised:**
  - S1's site counts disagree with the paper: Totem 447 vs 462, Agassiz 1023 vs 1027, both 183 vs 185.
  - 3 genotypes have `NA` longitude.
- **Linkage notes:** most are accurate: the non-enumerable ramets, the absent sample layers, S2 dedupe, S4/S5/S6 handling, and "no bud-break observation rows". Four are factually wrong (see §3). The F3 demotion notes record 14 demoted "OVs" whose Table 1 numbers survive only in note text.

## 8. Verdict

At row level the record matches everything its source makes enumerable: all 1287 genotypes, all 1470 genotype × site plantings, and all 2571 provenance coordinates, with 0 mismatches in full automated checking. It is also honest that per-tree bud-break data do not exist in the source. Field-level completeness is only moderate at **~57 %** (36/63):
- the study's single phenotypic trait lost its method, scale and entity in the merge
- provenance coordinates sit in the wrong section
- events, chamber environment and cultural practice are absent
- the sample layer is synthetic
- four of its own linkage notes misdescribe what was emitted
