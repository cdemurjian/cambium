# Completeness review — wieghill-2018

Record under review: `outputs/wieghill-2018_260806/wieghill-2018_skeleton.json`
Paper: Weighill D. et al. (2018) "Pleiotropic and Epistatic Network-Based Discovery: Integrated Networks for Target Gene Discovery", *Front. Energy Res.* 6:30, doi:10.3389/fenrg.2018.00030 (20 pp.)
Standard: `harness/resources/MIAPPE_Checklist_Data_Model.tsv` (MIAPPE v1.1)
Reviewer stance: read-only; no pipeline runs and no network calls. Every claim below cites a source location.

---

## 1. What the source actually contains

### 1.1 The data files are not data
Two directories hold the same four HTML files: `outputs/wieghill-2018_260806/files/publisher/` and `input_pdfs/files/wieghill-2018/publisher/`.

| File | What it is |
|---|---|
| `1436886.html`, `1436886_1.html` | OSTI.GOV bibliographic landing page. The two files are duplicates of each other. |
| `599922c2c57b41ddba09b446437b1948.html` | DOAJ landing page |
| `full.html` | Frontiers full-text article HTML. It embeds the supplementary manifest, which lists `DataSheet1.pdf`, `DataSheet1.xlsx` and `DataSheet2.xlsx`. None of those three files was downloaded. |

- `*_file_evidence.json` reports 0 tables, 0 documents and 4 skipped landing pages.
- The only listed deposit is the bioRxiv preprint 10.1101/267997, which was not fetched.

**So the paper is the only real source.** The paper describes what the supplements hold:
- Table S1: lignin-related genes (p11)
- Table S2: lignin-related pyMBMS peaks (p11)
- Table S3: lignin-related metabolites plus RT/mz (p6, p11)
- Table S4: the 375 potential new target genes (p13)
- Table S5: SNP correlations (p10, p15)

None of these would be a per-individual roster or a table of per-genotype phenotype values, even if they had been fetched.

### 1.2 What the paper provides

**Organism**
- *Populus trichocarpa*.

**Material**
- 882 genotypes, resequenced at JGI (p4–5). The paper says they are "derived from whole genome sequencing of undomesticated *P. trichocarpa* genotypes collected from the U.S. and Canada, and clonally replicated in common gardens".
- The Introduction (p2) gives a different figure: 1,100 accessions in 4 common gardens.
- Metabolomics: "leaf samples for 851 unique clones were collected over 3 consecutive sunny days in July 2012. For 200 of those clones, a second biological replicate was also sampled" (p2). That makes 1,051 leaf samples.
- RNA-seq: Nisqually-1 cuttings (p7).
- **No individual IDs are listed anywhere.**

**Samples and tissues**
- Metabolomics leaves: leaf plastochron index (LPI) 9±1, taken from a south-facing branch in the upper canopy. They were wiped, fast-frozen on dry ice and stored at −80 °C (p2–3).
- pyMBMS: about 4 mg of air-dried, 20-mesh biomass (p4). No tissue is named.
- RNA-seq: leaf, stem, root and bud, harvested at LPI-15 and flash-frozen in liquid N₂ at −80 °C. There were at least 3 biological replicates, each pooled from 3 plants (p7). The expression atlas has 63 samples (p8).
- MeDIP-seq: 10 tissues — bud, callus, female catkin, internode explant, leaf, male catkin, phloem, regenerated internode, root and xylem (p8).

**Environment (RNA-seq plants, p7)**
- 4″×4″×5″ containers
- 1:1 peat:perlite
- 16 h light / 8 h dark
- 20–23 °C
- about 235 µmol m⁻² s⁻¹
- McCown's woody plant nutrient solution

**Factor (RNA-seq nitrogen study, p7)**
- 10 mM KNO₃, 10 mM NH₄Cl, or 10 mM urea.

**Traits**
- 1,262 pyMBMS phenotypes and 818 metabolomics phenotypes, 2,080 in total, were kept for GWAS (p6). They are not enumerated in the paper.
- Table 1 (p6) names 11 distinct phenotypes:
  - quinic acid
  - lignin (syringol)
  - 3-O-caffeoyl-quinate
  - coumaroyl-tremuloidin
  - hydroxyphenyl lignan glycoside
  - caffeoyl conjugate
  - lignin, syringyl (syringaldehyde)
  - benzoyl-salicylate caffeic acid conjugate
  - mz 297, RT 17.14
  - feruloyl conjugate
  - salicyl-coumaroyl-glucoside

**Methods**
- GC-MS of TMS derivatives, normalised to a sorbitol internal standard (Li 2012, Tschaplinski 2012, Timm 2016, Zhao 2015; p3–4).
- pyMBMS (Sykes 2009, Biswal 2015; p4).
- GWAS with EMMAX (p6).

**People (p1)**
- 15 authors with affiliation superscripts 1–7. Seven institutions are listed: University of Tennessee (Bredesen Center), ORNL Biosciences Division, UTIA Plant Sciences, DOE JGI, HudsonAlpha, West Virginia University, and NREL.
- Corresponding author: Daniel Jacobson, jacobsonda@ornl.gov.
- No ORCIDs appear in the PDF or in `full.html`.

**Other facts**
- Dates: received 30 Oct 2017, accepted 4 Apr 2018, published 11 May 2018 (p1).
- Licence: CC BY (p20; Unpaywall `license: cc-by` in `*_ingest.json`).

**Data locations**
- BESC GWAS SNP resource at http://bioenergycenter.org/besc/gwas/ (p2, p4). Its format is VCF, converted to .tfam/.tped (p5).
- Phytozome Gene Atlas expression data, sample list at https://phytozome.jgi.doe.gov/phytomine/aspect.do?name=Expression (p7).
- Phytozome v3.0 methylation data (p8).
- Frontiers supplementary URL (p17).

**Not stated in the source**
- Common-garden names or coordinates, the country of the experimental site, and the altitude.
- Block/plot design and BioSample accessions.
- Per-genotype phenotype values, i.e. observations.

---

## 2. Per-section field classification

Each MIAPPE field gets one label per section. Where a field is populated across several rows with mixed status, it takes the predominant label, and the minority errors are listed in the Notes column and in §5.

| Section | CORRECT | WRONG | MISSED | LEGIT-EMPTY | Notes |
|---|---|---|---|---|---|
| **Investigation** (8) | 4 | 0 | 1 | 3 | **Correct:** title, description, associatedPublication, miappeVersion. **Missed:** licence — CC BY per p20; borderline, because this is the article licence, which also covers the Frontiers supplement. **Legit-empty:** investigationId, submissionDate, publicReleaseDate. |
| **Study** (19) | 9 | 2 | 1 | 7 | **Correct:** title, description, studyStartDate ("July 2012" — supported, but partial and non-ISO, and it applies only to metabolomics sampling), expeDesignDesc, expeDesignType (free text, no CO accession), obsUnitLevelHierarchy, obsUnitDesc, growthFacilityDesc, culturalPractice. **Wrong:** studyEndDate "July 2012" (the source states no end date; the RNA-seq and pyMBMS work is undated); growthFacilityType "greenhouse" (the paper never says greenhouse — it describes controlled 16/8 h, 235 µmol conditions, and the metabolomics trees were in field common gardens). **Missed:** contactInst — ORNL Biosciences Division is the corresponding author's affiliation (p1). **Legit-empty:** studyId, locationCountry, siteName, latitude, longitude, altitude, expeDesignMap. |
| **Person** (5 fields × 15) | 1 | 0 | 3 | 1 | **Correct:** personName, 15/15 matching p1. **Missed:** personAffiliation (null for all 15; p1 gives superscripts 1–7), personRole (null per person; all are authors and Jacobson is corresponding author, p1), personEmail (jacobsonda@ornl.gov, p1). **Legit-empty:** personId — no ORCIDs in the source. Separately, the study-level `personRole` list includes "data submitter", which the source does not support. |
| **Data file** (3) | 0 | 0 | 2 | 1 | **Missed:** dataFileLink and dataFileDesc, with 0 rows in the record. The source names the BESC GWAS URL (p4; VCF → tfam/tped, p5), the Phytozome expression URL (p7), and the Frontiers supplementary URL (p17), whose manifest names DataSheet1.pdf/.xlsx and DataSheet2.xlsx (`full.html`). The record mentions these only in `unresolved_questions`. **Legit-empty:** version. |
| **Biological material** (23) | 6 | 2 | 1 | 14 | **Correct:** biologicalMaterialId (BM_001 is a legitimate study-level placeholder), organism (*P. trichocarpa*, NCBITaxon 3694), genus, species, preprocessing (clonal replication in common gardens), materialSourceDesc ("collected from the U.S. and Canada", p4). **Wrong:** materialSourceId and materialSourceInstName, both "DOE Joint Genome Institute; BESC; CBI". JGI did the sequencing (p5) and BESC/CBI funded the work (p17); none of them is the material source. **Missed:** materialSourceAccName/infraspecific for **Nisqually-1**, the single named genotype used for RNA-seq (p7). It appears only in OU_003 text and has no biological-material row. **Legit-empty:** extId, infraspecificName (population), the BM and material-source latitude/longitude/altitude/uncertainty (8 fields), DOI, accession number, institute code, and other IDs. |
| **Environment** (2) | 1 | 1 | 0 | 0 | **Wrong:** envParam is "Common-garden / field environment and controlled greenhouse environment", which is a design label rather than a parameter name. Row 1's value ("clonally replicated in common gardens") is not an environment parameter at all. **Correct:** envParamValue in row 2 carries correct values (16/8 h, 20–23 °C, 235 µmol), lumped into one string. **Parameter level:** of the 6 constant parameters the paper states (p7), 3 are in `environment` (lumped) and 3 are absent — rooting medium 1:1 peat:perlite, container size, and nutrient solution. Those 3 exist only in study free text. F3 deleted 16 structured env OVs (light_cycle, temperature, light_intensity, nutrient_solution, …) without moving them into `environment`; see §6. |
| **Experimental factor** (3) | 3 | 0 | 0 | 0 | **Correct:** type, description and values for genotype, nitrogen source (KNO₃/NH₄Cl/urea, p7) and tissue. **Row-level errors:** 2 of the 5 factor rows are spurious. "environment" (field vs greenhouse) compares separate experiments, not a factor varied across the same observation units. "time" has a single level ("July 2012"), and MIAPPE requires 2+ values. **Row-level misses:** the tissue factor omits the 10 MeDIP tissues (p8) and adds "wood", which the paper does not support. |
| **Event** (4) | 0 | 0 | 3 | 1 | **Missed:** eventType, eventDesc and eventDate. The record has no events section. The source gives one dated event — leaf sampling over 3 consecutive sunny days in July 2012 (p2) — and undated ones: potting of cuttings, N supplementation, and harvest at LPI-15 (p7). **Legit-empty:** eventAccNumber. |
| **Observation unit** (5) | 3 | 0 | 1 | 1 | **Correct:** obsUnitId (class-level IDs; the source gives none), obsUnitType, spatialDistribution (prose that matches the source's lack of location). **Missed:** obsUnitFactorValue — `factorValues: []` on all 3 rows, but OU_003's nitrogen-source levels are stated (p7). **Legit-empty:** externalId. |
| **Sample** (6) | 2 | 1 | 2 | 1 | **Correct:** sampleId (class-level), sampleDesc. **Wrong:** collectionDate "July 2012" on S_004–S_007 (RNA-seq); that date belongs only to metabolomics leaves. **Missed:** anatomicalEntity (`""` on all 7 rows; the source gives leaf and leaf/stem/root/bud), developmentStage (null on all 7; the source gives LPI 9±1 and LPI-15). **Legit-empty:** externalId. |
| **Observed variable** (16) | 10 | 1 | 0 | 5 | **Correct:** variableId, variableName, traitName, traitEntity, traitCharacteristic, methodName, methodDesc, methodRef, scaleName, timeScale. However, **traitName and timeScale exist only under `sources.narrative`**; the top-level traitName is absent on all 7 rows. **Wrong:** traitAccNumber is CHEBI:37527 on quinic_acid and on benzoyl-salicylate caffeic acid conjugate. That ID is the generic class "acid" (`harness/resources/ontologies/envo_expanded.csv: acid,CHEBI:37527,acid`), matched through the alias "acid". **Legit-empty:** variableAccNumber, trait-entity accession, trait-characteristic accession, method accession, scale accession. |
| **TOTAL** (94 fields) | **39** | **7** | **14** | **34** | |

### Headline field completeness
- **What counts as supported.** CORRECT + MISSED + those WRONG fields where the source supports a true value. That last group is growthFacilityType, envParam and sample collectionDate.
- **What is excluded.** Four WRONG fields are excluded because the source states no value for them: studyEndDate, materialSourceId, materialSourceInstName and traitAccNumber.
- **Result: 39 / 56 = 70%.**

---

## 3. Row completeness (record vs. source)

| Entity | Source | Record | Assessment |
|---|---|---|---|
| Biological materials | 882 genotypes and 851 clones are counted, but **0 IDs are listed**. The roster lives at the BESC portal, which was not staged. One named genotype, Nisqually-1, is given. | 1 (BM_001 placeholder) | The placeholder is appropriate — no per-individual rows could come from this source. **Nisqually-1 missed** as a biological material. |
| Observation units | 3 unit classes are described: 851 field trees, 882 genotypes, and Nisqually-1 potted cuttings (count not stated). No IDs are given. | 3 class rows: totalCount 851, 882, null | Complete at class level, and the counts are correct. |
| Samples | 5 sample classes: metabolomics leaf (851 + 200 = 1,051), pyMBMS biomass (count not stated), WGS (882), RNA-seq (63 samples across 4 tissues plus N study), MeDIP (10 tissues). | 7 rows: 1 metabolomics, 1 pyMBMS, 1 WGS, 4 RNA-seq, 0 MeDIP | 4 of 5 classes are present. **MeDIP is missing.** The 4 RNA-seq rows are indistinguishable duplicates because their tissue labels were lost. `totalSamples` is null everywhere, so 1,051, 882 and 63 are all missed. |
| Observed variables | 11 named phenotypes in Table 1. 2,080 phenotypes in total (p6), not enumerated. | 7 | **7/11 (64%)** of the named traits. Missing: caffeoyl conjugate, lignin syringyl (syringaldehyde), feruloyl conjugate, salicyl-coumaroyl-glucoside. The 2,080 / 1,262 / 818 counts appear nowhere in the record (grep = 0). |
| Observations | 0 values in the source | 0 top-level rows. There are 7 nested `skeleton_backfill` stubs with `value: null`. | Matches; the stubs are noise, not observations. |
| Data files | 3+ named locations: BESC GWAS, Phytozome atlas, Frontiers supplement (3 files) | 0 | **Missed.** |
| Persons | 15 | 15 | Complete as a list; individual attributes largely missed. |
| Factors | 3 real factors: genotype, N source, tissue | 5 | Plus 2 spurious factors. |
| Events | ≥1 dated (July 2012 leaf sampling) plus several undated | 0 | **Missed.** |

**Sampling or capping declared?** None. The record does not claim to have capped or sampled any table, and nothing in it suggests it did. The one count statement is F5-counts: "expected 882 total observation units; enumerated 3; gap=879". The arithmetic is right, but the note is misleading. The source has no per-unit roster to enumerate, and 882 is the genotype count, not the 851-tree metabolomics OU count. The 3 class rows already carry the correct totals.

---

## 4. Spot-check

The record has fewer than 10 biological-material and observed-variable rows, and no real observations. I therefore checked every BM, OV, OU and sample row, plus the study-level fields.

| # | Row | Values checked | Source | Result |
|---|---|---|---|---|
| 1 | BM_001 | organism, genus, species, taxon 3694 | p1 and throughout | match |
| | BM_001 | materialSourceId = "DOE JGI; BESC; CBI" | p5 (JGI sequenced), p17 (BESC/CBI funding) | **mismatch** |
| 2 | OV quinic_acid | Table 1 "Quinic acid"; GC-MS/TMS; sorbitol normalisation; Li / Tschaplinski / Timm refs | p6, p3–4 | match. The nested traitAccession CHEBI:37527 ("acid") is wrong. |
| 3 | OV lignin_syringol | Table 1 "Lignin (Syringol)"; pyMBMS m/z 30–450; Sykes 2009 / Biswal 2015 | p6, p4 | match. The nested "wood biomass" is unsupported. |
| 4 | OV 3O_caffeoyl_quinate | Table 1 "3-O-caffeoyl-quinate"; GC-MS; Zhao 2015 | p6, p3 | match |
| 5 | OV coumaroyl_tremuloidin | Table 1 "Coumaroyl-tremuloidin" | p6 | match |
| 6 | OV hydroxyphenyl_lignan_glycoside | Table 1 (Potri.013G102600 and Potri.009G053900) | p6 | match |
| 7 | OV benzoyl_salicylate_caffeic_acid_conjugate | Table 1 (Potri.010G141000) | p6 | match. The nested CHEBI:37527 is wrong. |
| 8 | OV mz_297_rt_17_14 | Table 1 (Potri.006G170800); note that RT/mz is given in Table S3 | p6 | match |
| 9 | OU_001 | plant; 851; upper canopy, south-facing branch | p2–3 | match |
| 10 | OU_002 | genotype; 882; U.S./Canada | p4–5 | match |
| 11 | OU_003 | Nisqually-1 cuttings, 4″×4″×5″, 16/8 h, ≥3 replicates | p7 | match |
| 12 | S_001 | July 2012; frozen / −80 °C; GC-MS; OU_001 | p2–3 | match |
| 13 | S_002 | storageMethod "frozen" | p4: "air dried 20 mesh biomass" | **mismatch** |
| 14 | S_003 | storageMethod "frozen" (not stated); linked OU_001 (should be the genotype unit, OU_002) | p5 | **mismatch** |
| 15–18 | S_004–S_007 | collectionDate "July 2012" (the RNA-seq harvest is undated; July 2012 is the metabolomics date); linked OU_001 (should be OU_003) | p7 vs p2 | **mismatch ×4** |
| — | 7 nested observations | `value: null` stubs | — | nothing to verify |

**Rows: 11 / 18 matched.** By type: BM 0/1, OV 7/7, OU 3/3, samples 1/7. If the nested CHEBI accessions count against their rows, the result is 9/18.

**Study-level fields: 18 / 22 matched.** The 4 errors are:
- studyEndDate
- materialSourceInstName
- growthFacilityType "greenhouse"
- personRole list including "data submitter"

**Person names:** 15/15 match.

---

## 5. Most important misses and errors

### Misses
1. **Sample tissue, stage and counts dropped.** All 7 samples have `anatomicalEntity: ""`, `developmentStage: null` and `totalSamples: null`. The paper gives:
   - "leaf plastocron index 9 plus or minus 1" (p2)
   - "leaf, stem, root, and bud tissues were harvested… LPI-15" (p7)
   - 851 + 200 replicate leaf samples (p2)
   - "63 different samples" (p8)

   Upstream `wieghill-2018_llm_obsunits.json` had these correct: vascular leaf PO:0009025 / LPI 9±1 / totalSamples 1051; stem, root and bud at LPI-15; totalSamples 882 for WGS. They were lost at skeleton assembly. `build_samples_from_file_enrichment` (`harness/pipeline/skeleton.py:1105–1138`) hard-codes `totalSamples`/`storageMethod` to None and takes tissue from file-enrichment rows, which were empty here.
2. **Person affiliations, roles and email.** All 15 persons have null affiliation and role. PDF p1 lists 7 affiliations with superscripts and "\*Correspondence: Daniel Jacobson, jacobsonda@ornl.gov". `contactInst` is also null despite ORNL Biosciences Division being the corresponding author's affiliation.
3. **Data files, events and the MeDIP arm.**
   - `data_files = []`, although the paper gives the BESC GWAS URL (p4) and the Phytozome expression URL (p7), and `full.html` names DataSheet1.pdf/.xlsx and DataSheet2.xlsx.
   - There is no events section, although July 2012 leaf sampling is stated (p2).
   - The MeDIP-seq samples from 10 tissues (p8) appear nowhere in samples, factors or observation units (grep for "catkin"/"xylem"/"callus" = 0).
4. **Four Table 1 phenotypes missing** from observed_variables (p6): caffeoyl conjugate, feruloyl conjugate, salicyl-coumaroyl-glucoside, and lignin syringyl (syringaldehyde).
5. **Nisqually-1** is not a biological-material row, although the paper names it as the RNA-seq genotype (p7).

### Errors
1. **Samples back-filled with the wrong date and wrong links.**
   - S_004–S_007 (RNA-seq) carry `collectionDate: "July 2012"`. That is the metabolomics sampling date (p2); the RNA-seq harvest is undated (p7). Upstream had null.
   - All 7 samples link to OU_001, the metabolomics field trees. WGS belongs to OU_002 and RNA-seq to OU_003.
   - The date is filled by `infer_collection_date` falling back to `studyStartDate` (`skeleton.py:1378–1386`).
2. **S_002 (pyMBMS) `storageMethod: "frozen"`.** The paper says "air dried 20 mesh biomass" (p4), and upstream had "air-dried". S_003 (WGS) "frozen" is unsupported. Both come from `infer_storage_method` (`skeleton.py:1388–1395`).
3. **Material source misattributed.** `materialSourceId` and `materialSourceInstName` are "DOE Joint Genome Institute; BESC; CBI". JGI performed the sequencing (p5) and BESC/CBI funded the work (p17); the material is natural U.S./Canada collections held in common gardens (p4).
4. **Smaller errors:**
   - growthFacilityType "greenhouse" is unsupported (p7 gives controlled light/temperature, never "greenhouse").
   - studyEndDate "July 2012" is unsupported.
   - Nested CHEBI:37527 ("acid") is used as the trait accession for two metabolites.
   - Two spurious experimental factors: "environment" and a single-level "time".
   - The envParam name is a design label, not a parameter.
   - The study-level personRole includes "data submitter".

---

## 6. Do unresolved_questions and linkage_notes describe the gaps accurately?

### unresolved_questions (2)
- **Q1 (supplementary material not downloaded)** is correct about the gap. It is partly misleading in calling it a "Table S1-style roster": the paper (p11) says Table S1 is a list of lignin-related genes, not individuals. The question could also have named the three concrete files listed in the staged `full.html`.
- **Q2 (BESC GWAS portal as the roster source)** is accurate and useful. It correctly surfaces the 882 vs 1,100 discrepancy between the Methods (p4) and the Introduction (p2).

### linkage_notes (29)

**Accurate**
- The data-file note says only 4 landing pages were staged and nothing was fetched.
- The OV notes say each trait is a "narrative-only passthrough".

**Stale**
- The BM note says "0 biological_materials rows are emitted". The final record has 1 (the BM_001 placeholder inserted at assembly).

**Misleading**
- The 16 F3 notes say env OVs were "demoted". The code (`skeleton.py:1893–1929`) simply deletes them, and they were not moved into `environment`. As a result, structured values such as light_cycle, temperature, light_intensity, nutrient_solution and nitrogen_treatment survive only as lumped prose.
- The F5-counts note ("gap=879") implies 879 missing units that the source could never supply.

**Not declared anywhere**
- The loss of the upstream sample tissue, development stage, counts and storage values.
- The back-filling of "July 2012" and "frozen" into samples that the source says otherwise about.

These are the record's largest defects, and nothing in the record flags them.

---

## 7. Verdict

**Where the record is good**
- The source is thin: a methods-light, data-integration paper whose only staged "files" are landing pages. Against that, the record captures most of what the paper states:
  - study- and investigation-level description
  - the three observation-unit classes with correct counts
  - 7 of 11 named traits, with accurate methods
  - all 15 author names
- It correctly declines to fabricate per-genotype biological materials or observations.

**Where it falls short**
- It misses person affiliations, roles and email, contact institution, data-file links, the one dated event, the MeDIP arm, and 4 Table 1 traits.
- Its sample layer is badly degraded at assembly: tissue, stage and counts are lost, and the wrong date, storage method and observation-unit links are back-filled.
- Upstream extraction had most of the sample values right.
- Field completeness is about 70% of source-supported fields; row-level fidelity is weakest in samples (1/7 rows correct).
