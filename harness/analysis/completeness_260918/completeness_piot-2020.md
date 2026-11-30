# Completeness review: piot-2020 (CAMBIUM record)

**Record:** `outputs/piot-2020_260806/piot-2020_skeleton.json`
**Standard:** `harness/resources/MIAPPE_Checklist_Data_Model.tsv` (MIAPPE v1.1, 94 fields across 11 sections)
**Reviewer stance:** judged against what the source actually provides. Read-only; no pipeline runs, no network.

---

## 1. What the source actually is

**Paper:** Piot et al. 2020, *Front. Genet.* 10:1384, doi:10.3389/fgene.2019.01384, "Genomic Diversity Evaluation of *Populus trichocarpa* Germplasm for Rare Variant Genetic Association Studies" (13 pp.).

This is a computational population-genomics study. It has no field trial, no treatments and no phenotypes. The authors took existing whole-genome sequencing (WGS) reads and ran variant calling, filtering and annotation, plus a GO (Gene Ontology) enrichment.

| Source fact | Where |
|---|---|
| 1,038 *P. trichocarpa* individuals sequenced by US DOE BESC; retrieved "in fall 2017" from the JGI Genome Portal as raw reads | PDF p3–4, "P. trichocarpa Sequencing Reads" |
| Sampled in California, Oregon, Washington (USA) and British Columbia (Canada); species range is Alaska to Baja California Norte (31°N–62°N) | PDF p2–3; Fig. 1 (map only, no coordinates) |
| Illumina HiSeq 2000, 100 bp paired-end reads | PDF p4 |
| Trimmomatic (Phred >27, reads ≥50 bp), FastQC, BWA-MEM to v3.0; 21 genomes <5X dropped, leaving 1,017 | PDF p4 |
| Platypus v0.8.1 and GATK HaplotypeCaller v3.8; intersection with `bcftools isec`; SnpEff; PANTHER 14.1 GO enrichment | PDF p4–5 |
| Hybrid check against 2 *P. balsamifera*, 2 *P. deltoides*, 1 *P. angustifolia* and 1 *P. fremontii* (reads from JGI and GSA **CRA001510**); 3 hybrids removed (Skagit, Vancouver Island, Willamette), leaving 1,014 | PDF p8, "Hybrid Identification" |
| 18 named *P. trichocarpa* populations (Columbia, Dean, Fraser, Homathko, Jervis, Kitimat, Klinaklini, Lillooet, Nisqually, Nooksack, Olympic Peninsula, Puyallup, Skagit, Skykomish, Squamish, Tahoe, Vancouver Island, Willamette) | PDF p9, Fig. 6 legend (image only; Tahoe, Skagit, Vancouver Island and Willamette are also named in the text) |
| 7 authors with full affiliations; corresponding author Ilga Porth, ilga.porth@sbf.ulaval.ca | PDF p1; JATS `<contrib-group>`/`<aff>`/`<author-notes>`; also present in the ingest `FullText` |
| Author contributions (AP obtained and analysed data; IP designed the study, etc.) | PDF p12 |
| License CC BY 4.0 | PDF p1 footer; JATS `<permissions>` |
| Data availability: "Raw sequence data are available under https://phytozome.jgi.doe.gov/pz/portal.html" (generic portal, no accession) | PDF p12 |
| Supplementary material: https://www.frontiersin.org/articles/10.3389/fgene.2019.01384/full#supplementary-material | PDF p12; JATS `<supplementary-material xlink:href="Table_1.docx">` and `Table_2.docx` |

**Staged / downloaded files (checked for what they actually are):**
- `files/data/piot-2020_1.xsl` is the JATS XML of the article itself (misnamed `.xsl`). `input_pdfs/.../piot-2020_1_1.xsl` differs from it by only a PMID line.
- `files/data/piot-2020_2.zip` is the Frontiers supplement bundle: 12 figure images plus **Table_1.docx** (Table S1) and **Table_2.docx** (Table S2). `piot-2020_2_1.zip` has the same 14 members.
- `files/publisher/*.html` contains two Frontiers article pages, a DOAJ landing page, a PMC reCAPTCHA wall (`6997551.html`), a PMC "Preparing to download" stub, and the PMC article page. None of these is a data file.
- **The only real data files are Table S1 and Table S2.** Both are aggregate matrices:
  - **Table S1:** 26 variant-annotation categories × 6 columns. "Current study" spans 4 columns (Overlap after-hybrid, Overlap before-hybrid, Platypus, HaplotypeCaller). Evans et al. 2014 is **Samtools** (544 individuals). BESC is **GATK** (882 individuals). That gives 156 cells, 15 of them "N.D." (not determined).
  - **Table S2:** a 4×4 pairwise overlap matrix, giving 6 unique pairs, 1 of them N.D.
- **No file lists individuals, sample IDs, genotypes or phenotypes.** A per-individual roster cannot be derived from the source.

---

## 2. Per-section field classification

Each MIAPPE field is counted once per section. Where rows disagree, the note says so.

| Section | Fields | CORRECT | WRONG | MISSED | LEGIT-EMPTY | Notes |
|---|---|---|---|---|---|---|
| Investigation | 8 | 4 | 0 | 1 | 3 | C: title, description, miappeVersion, associatedPublication. M: license (CC BY 4.0, p1; borderline, since this is the article license covering the supplement). LE: investigationId, submissionDate, publicReleaseDate. |
| Study | 19 | 10 | 1 | 1 | 7 | C: title, description, startDate (2017-09 from "fall 2017", which is more precise than the source), country, siteName, expeDesignDesc, expeDesignType (free text; no CO term in source), obsUnitDesc, growthFacilityDesc, growthFacilityType ("field", free text). W: obsUnitLevelHierarchy "accession > genome" (1:1, not a repetition hierarchy; the source supports population > individual). M: **contactInst** (Université Laval, p1). LE: studyId, endDate, lat, lon, alt, culturalPractice, expeDesignMap. |
| Person (7 rows) | 5 | 1 | 0 | 3 | 1 | C: personName 7/7. M: **personAffiliation** null on 7/7 (p1 affiliation block); **personRole** null on 7/7 (p1 corresponding-author mark; p12 contributions); **personEmail** null for Porth (p1). LE: personId (no ORCIDs in PDF or JATS). |
| Data file (2 rows) | 3 | 0 | 1 | 1 | 1 | W: dataFileDesc for Table S1 misattributes 3 of 6 columns (see §5). The Table S2 description is correct. M: dataFileLink null on both, although p12 gives the supplement URL and JATS gives the file names (MIAPPE allows a file name). The raw-read deposit (Phytozome URL) appears only in unresolved_questions. LE: dataFileVersion. |
| Biological material (1 placeholder row) | 23 | 6 | 2 | 0 | 15 | C: organism (P. trichocarpa, NCBI 3694), genus, species, materialSourceId (BESC/JGI), materialSourceInstName, materialSourceDesc. W: biologicalMaterialPreprocessing (holds the read-trimming/alignment/variant-calling pipeline, which is not material treatment); materialSourceAccName (holds a count, "1,038 ... individuals", not a name). LE: biologicalMaterialId (placeholder BM_001; no IDs in source), extId, infraspecificName, the 4 BM coordinate fields, and the materialSource DOI, accession number, institute code, other IDs and 4 coordinate fields. |
| Environment (6 rows) | 2 | 0 | 2 | 0 | 0 | W: envParam and envParamValue hold sampling location (varies between individuals, so not constant) and Illumina HiSeq 2000 / 100 bp PE (assay parameters). The values are true, but none are growth-environment parameters. The source reports none, so this section should be empty. |
| Experimental factor (5 rows) | 3 | 0 | 3 | 0 | 0 | Per row: (1) genotype: type OK, but values are sample-size counts ("1,014 / 1,017 / 1,038"). (2) sampling location CA/OR/WA/BC: defensible provenance factor. (3) sequencing platform: constant, so not a factor. (4) variant-caller pipeline: analysis method, not applied to plants. (5) QC thresholds: processing parameters. 2/5 types, 2/5 descriptions and 1/5 value lists are defensible, so all three fields are counted WRONG. The source supports one factor (population/provenance, 18 populations). |
| Event | 4 | 0 | 0 | 0 | 4 | No dated plant events in source ("fall 2017" is data retrieval). |
| Observation unit (2 rows) | 5 | 2 | 0 | 0 | 3 | C: obsUnitType "individual (accession)"; spatialDistribution (CA/OR/WA/BC in free text, not key:value). LE: obsUnitId (synthetic class-level IDs), externalId, obsUnitFactorValue. Structural issue: OU_002 (1,014) is a subset of OU_001 (1,038), so these are one population at two filter stages, not two units. |
| Sample (1 row) | 6 | 1 | 0 | 0 | 5 | C: sampleDesc (WGS DNA reads). LE: sampleId (placeholder), developmentStage, anatomicalEntity (tissue not stated in paper; stored as `""`), collectionDate, externalId. |
| Observed variable (5 rows) | 16 | 7 | 1 | 2 | 6 | C: variableId, variableName, traitEntity, traitCharacteristic, methodName, methodDesc, scaleName. W: traitAccessionNumber **PATO:0000587 = "decreased size"** on `total_consensus_variants` (grounded from the alias "small"; stored in the nested `sources.narrative`). M: **traitName** (mandatory) is missing from every top-level OV row and exists only nested in `sources.*`; **methodRef** is null on all 5 although p12 references give DOIs (Trimmomatic 10.1093/bioinformatics/btu170, BWA 10.1093/bioinformatics/btp324, SnpEff 10.4161/fly.19695, GATK 10.1038/ng.806, bcftools 10.1093/bioinformatics/btr509). LE: variable/traitEntity/traitCharacteristic/method/scale accession numbers, timeScale. |
| **Total** | **94** | **31** | **10** | **8** | **45** | |

### Headline field completeness
- **Fields the source supports:** CORRECT (31) + MISSED (8) + WRONG where the source does hold a true value (5: obsUnitLevelHierarchy, dataFileDesc, 3 factor fields) = **44**.
- The other 5 WRONG fields (BM preprocessing, materialSourceAccName, envParam, envParamValue, traitAccessionNumber) are fields the source does **not** support. The record filled them with misclassified or unsupported content.
- **Completeness = 31 / 44 = 70%.**
- Stricter reading: treat the OV section as unsupported, because the source has no per-unit measured trait and the 5 "OVs" are dataset-level summary statistics. That gives 24/35 = 69%. The result is robust at about 70%.

---

## 3. Row completeness

| Entity | Source | Record | Assessment |
|---|---|---|---|
| *P. trichocarpa* individuals | 1,038 → 1,017 → 1,014, **with no IDs anywhere** (no roster in paper, S1, S2 or the data statement) | 1 placeholder BM; 2 class-level OUs carrying totalCount 1,038 and 1,014 | Per-individual enumeration is impossible from the source, so 0 enumerable rows is correct. The counts are captured correctly as totals. |
| Other species (hybrid check) | 6 individuals of 4 species: 2 *P. balsamifera*, 2 *P. deltoides*, 1 *P. angustifolia*, 1 *P. fremontii* (GSA CRA001510), p8 | 0 | **Missed.** 1 of 5 species is represented. Species, counts and an accession are all stated in the text and in the parsed ingest text. |
| Populations | 18 named (Fig. 6; 4 also in text) | 0 (provenance given only as 4 states/provinces) | Partially missed. Could have populated factor values, the hierarchy or spatialDistribution. |
| Samples | WGS DNA per individual; no IDs or tissue stated | 1 placeholder | Reasonable. |
| Observations (per unit) | None on disk (no genotype matrix, no phenotypes) | 0 top-level; 5 `skeleton_backfill` stubs with `value: null` inside OVs | 0 is correct. The null stubs are noise: the values they stand for (1,014; 7,441,340; 7,313,551; 377,148; 8,365) are in the source and in analytical_summaries. |
| Traits (phenotypic) | 0 | 5 dataset-level summary-statistic OVs | Category stretch. `individuals_count` (sample size) is not an observed variable. The other 4 are variant counts reported in the source and belong in analytical_summaries. |
| Supplementary table cells (non-MIAPPE) | S1: 141 non-N.D. cells; S2: 5 non-N.D. unique pairs = **146** | 146 analytical_summaries | 100% cell coverage and 146/146 values correct at position, but **63/146 attributed to the wrong dataset** (§5). |

**Declared capping/sampling in the record's own notes:**
- `F5-counts: expected 1014 total observation units; enumerated 2; gap=1012`. This is accurate.
- The linkage_notes explanations are also accurate: no per-individual roster in any supplement, N.D. cells skipped (15 skipped, 141 emitted, verified), and S2 deduplicated to unordered pairs (verified).

---

## 4. Spot-check (every BM/OV row, plus OU, sample, data-file and study-level fields)

The record has 1 BM, 0 observations and 5 OVs, which is fewer than 10 rows, so every row was checked plus study-level fields.

| # | Record value | Source | Result |
|---|---|---|---|
| 1 | BM_001 organism *P. trichocarpa*, taxon 3694 | title, p1 | ✓ |
| 2 | BM_001 materialSourceId BESC; JGI | p3–4 | ✓ |
| 3 | OV individuals_count evidence: 1,038 / 1,017 / 1,014; S1 header 1,017 / 544 / 882 | p3–4, p8; Table_1.docx header rows 1–2 | ✓ (value right; not a real OV) |
| 4 | OV total_consensus_variants: S1 Total = 7,441,340; 8.5M before, 7.4M after | Table_1.docx "Total" row; p1, p7 | ✓ |
| 5 | OV polymorphic_sites_count: 7,313,551; 8.4M | Table_1.docx; p7 | ✓ (row_number 3 here vs 4 in analytical_summaries for the same row: minor provenance inconsistency) |
| 6 | OV nonsynonymous_variants: 377k; 473K; sum 377,148 | p1 abstract; p7; recomputed from S1 asterisked rows = 377,148 | ✓ |
| 7 | OV stop_gained_variants: 8,365 in 6,327 genes | p8; Table_1.docx "stop gained" | ✓ |
| 8 | OV methodDesc: Trimmomatic Phred ≤27 removed, reads <50 bp dropped | p4 | ✓ |
| 9 | OV traitAccessionNumber PATO:0000587 | `ontologies/raw_ontologies/to.obo`: PATO:0000587 = "decreased size" | ✗ |
| 10 | OU_001 totalCount 1,038, retrieved fall 2017 from JGI | p3–4 | ✓ |
| 11 | OU_002 totalCount 1,014 | p1, p8 | ✓ |
| 12 | S_001 Illumina HiSeq 2000, 100 bp PE | p4 | ✓ |
| 13 | data_files[0] Table S1 desc "Evans et al. 2014 Platypus/HaplotypeCaller; BESC Samtools/GATK" | Table_1.docx header spans | ✗ |
| 14 | data_files[1] Table S2 desc | Table_2.docx | ✓ |
| 15 | investigationTitle / studyTitle | p1 | ✓ |
| 16 | associatedPublication doi:10.3389/fgene.2019.01384 | p1 | ✓ |
| 17 | personName ×7 | p1 | ✓ |
| 18 | studyStartDate 2017-09 | "fall 2017", p3 | ✓ (month is more precise than the source) |
| 19 | locationCountry "United States; Canada" | p3 | ✓ |

**Result: 17 / 19 matched.**

**Supplementary check (analytical_summaries):**
- Every Table S1 cell was verified programmatically against the docx cell grid: 141/141 values sit at the correct position. The 5 Table S2 values also match.
- The column **labels** are wrong for 63 cells:
  - 26 current-study Platypus cells are labelled "Evans et al. 2014 Platypus".
  - 26 current-study HaplotypeCaller cells are labelled "Evans et al. 2014 HaplotypeCaller".
  - 11 Evans 2014 Samtools cells are labelled "BESC Samtools".

---

## 5. Most important misses and errors

### Misses (the source states it, the record left it empty)
1. **Person affiliations: 7/7 null.**
   - Source: PDF p1, e.g. "1 Department of Wood and Forest Sciences, Université Laval, Quebec, QC, Canada … 5 Scion, Rotorua, New Zealand … 7 Smithsonian Tropical Research Institute (STRI), Ancon, Panama", with per-author superscripts.
   - Also in JATS `<aff>` and in the ingest `section_text_plain.FullText`. CrossRef returned empty affiliations, and the PDF text was not used as a fallback.
   - **contactInst** is null for the same reason.
2. **Person role and email.**
   - PDF p1: "*Correspondence: Ilga Porth, ilga.porth@sbf.ulaval.ca". PDF p12 Author Contributions.
   - personRole is null on all 7 rows. Only study_metadata carries a role list, and it is not tied to a person.
3. **Four comparison Populus species (6 individuals) absent from biological_materials.**
   - PDF p8: "two *Populus balsamifera*, two *Populus deltoides*, one *Populus angustifolia*, and one *Populus fremontii* individuals … from the Genome Sequence Archive of the BIG Data Center … accession number CRA001510".
   - These are in the parsed text and the CRA001510 deposit is never surfaced.
4. Other misses:
   - **dataFileLink** is null. Supplement URL is on p12; JATS `xlink:href="Table_1.docx"`/`"Table_2.docx"`. The linkage note says "no canonical public URL recovered", which is inaccurate.
   - **methodRef** is null on OVs (DOIs on p12).
   - **license** is empty (CC BY 4.0, p1).
   - **Population names** (Fig. 6; text p8) are not captured.

### Errors (populated, but contradicting the source or unsupported)
1. **Table S1 column misattribution.** Affects `data_files[0].dataFileDesc`, its `variable_columns`, and 63 analytical_summaries cells.
   - Table_1.docx header, from the cell spans: `Current study` has gridSpan=4 (Overlap ×2, Platypus, HaplotypeCaller; "1,017 individuals"). `Evans et al. 2014a` is `Samtools` ("544 individuals"). `BESCb` is `GATK` ("882 individuals").
   - Corroboration: paper p6 says Platypus gave 15,734,785 variants / 14,539,625 sites and HaplotypeCaller gave 19,971,499 / 19,478,954 "across the 1,017 P. trichocarpa individuals". Paper Table 1 (p7) puts these columns under "Current study". Fig. 5 (p8) shows "Samtools (Evans et al. 2014) 17,902,740".
   - The record labels the current study's own caller columns as Evans et al., with confidence "High".
   - Likely origin: `piot-2020_file_evidence.json` preview rows collapse the four duplicate "Current study" keys into one dict key, so the enrichment agent had to guess the mapping. The header list itself was correct.
2. **Environment and Experimental Factor sections hold non-environment, non-factor content.**
   - Sequencing platform and read length appear as environment parameters.
   - Variant-caller software and QC thresholds appear as factors.
   - The "genotype" factor's values are sample-size counts.
   - Source p3–5 describes all of these as uniform bioinformatic parameters.
3. **Ontology grounding and field misuse.**
   - `traitAccessionNumber: PATO:0000587` ("decreased size") on `total_consensus_variants`, grounded from the word "small" in "small genetic variants".
   - `biologicalMaterialPreprocessing` holds the read-processing and variant-calling pipeline.
   - `materialSourceAccName` holds a count.
   - `obsUnitLevelHierarchy: "accession > genome"` is a 1:1 pair, not a hierarchy.

---

## 6. The record's own unresolved_questions and linkage_notes

**Accurate:**
- The single unresolved question states the Data Availability limitation correctly (generic Phytozome URL, no accession, no roster). It is phrased as a statement and was itself flagged `not_interrogative` by the quality check.
- The linkage notes on the absent per-individual roster, the OU gap (1,014 expected vs 2), N.D. skipping, S2 deduplication and the 377,148 non-synonymous sum are all accurate and verifiable.

**Not acknowledged anywhere:**
- the empty affiliations, roles and contact institution;
- the omitted comparison species and CRA001510;
- any uncertainty about the Table S1 column mapping, which is asserted at "High" confidence and is wrong;
- the null-valued observation stubs.

The data_files note ("no canonical public URL recovered") understates what the source provides. The 20 "F3: demoted env/factor OV" notes are housekeeping. They also show that the demoted items ended up in the environment and factor sections, where they are equally misplaced.

---

## 7. Verdict

About 70% complete at the field level (31 of 44 source-supported fields populated correctly).

**Strengths:**
- The study-level narrative is captured well: titles, design, methods, organism and counts.
- All 146 supplementary-table values are transcribed correctly.
- The record is honest that per-individual rows cannot be enumerated. That is a genuine source limitation, and its declared gap is accurate.

**Weaknesses:**
- It leaves Person affiliation, role and contact institution empty although they are on page 1 of the parsed text.
- It omits the four comparison *Populus* species.
- It puts sequencing and QC parameters into the Environment and Experimental Factor sections.
- It confidently misattributes 3 of the 6 Table S1 columns to the wrong study.
