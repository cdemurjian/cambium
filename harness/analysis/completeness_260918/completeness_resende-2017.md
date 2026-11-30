# Completeness review: resende-2017 (CAMBIUM record)

- **Record:** `outputs/resende-2017_260806_o5/resende-2017_skeleton.json` (13.5 MB)
- **Standard:** `harness/resources/MIAPPE_Checklist_Data_Model.tsv` (MIAPPE v1.1)
- **Reviewer stance:** independent, read-only. Every claim below cites the source file, sheet or page, and the quoted text.

## 1. Source inventory (what the source actually provides)

| Source | What it contains (verified) |
|---|---|
| Paper `input_pdfs/resende-2017.pdf`, 11 pp., Heredity 119:245–255, doi:10.1038/hdy.2017.37 | p.245: 7 authors with affiliation footnotes 1–7. Correspondence: "Dr D Grattapaglia, Plant Genetics Laboratory, EMBRAPA Genetic Resources and Biotechnology, EPqB Final Av. W5 Norte, 70770-910 Brasília, DF, Brazil. E-mail: dario.grattapaglia@embrapa.br". p.246 (Plant material): 856 trees, 37 full-sib families, incomplete diallel among 10 *E. grandis × E. urophylla* F1 hybrids; DBH, HEI, BWD and SPY phenotyped; 24,806 SNPs on EuCHIP60K. BWD: "water displacement method using a 3–5-cm-thick wood disk sampled at breast height". SPY: "batch kraft digestion of 150 g of wood chips at 15–18% effective alkali". VOL = Eq. (1) (Schumacher & Hall 1933), f = 0.45. MAI = VOL extrapolated to one hectare and divided by age. p.246–247: phenotypic model with "fixed effects corresponding to the field trial" and "random effect of experimental blocks". p.248 Table 1 footnote gives the units: MAI m³ ha⁻¹ yr⁻¹, BWD kg m⁻³, SPY %. p.254: Data archiving at Dryad doi:10.5061/dryad.ms580; acknowledgements "We thank the CENIBRA SA field and lab technical crew for collecting the phenotypic data." No site name, coordinates, planting date or measurement date anywhere. |
| `data/Pedigree_data.txt` | 866 rows (`id male female`): ids 1–10 are founders (0 0), ids 11–866 are progeny |
| `data/Phenotypic_data.txt` | 856 rows, one per tree, no missing values in MAI/BWD/SPY. Columns: tph (trials TPH157/158/159/160 = 464/343/29/20 trees), id, male, female, family (37 codes F01–F37), block (102 distinct codes: 36/35/16/15 per trial), landscape (latossolo/cambissolo), soil (5 map units), spacing (2x3 or 3x2), age (2.84–3.03 years), MAI, BWD, SPY |
| `data/SNP_Data.txt` | 768 genotyped trees × 24,806 markers (0/1/2) = 19,051,008 calls. All 768 are in TPH157 (445) and TPH158 (323); every genotyped id is also in the phenotype file |
| `data/dryad.ms580.html` (Dryad landing page, a real part of the source) | "Published Jun 02, 2017 on Dryad"; version 1. JSON-LD gives license "Creative Commons Zero v1.0 Universal", spatialCoverage "Brazil", per-file contentUrl file_stream/73928–73930, and creator affiliations. Usage notes describe the phenotype columns: "progeny trial (called landscape in the datafile), block, soil type, planting spacing, age at measurement in years". |
| `supplemental/..._MOESM14_ESM.pdf` (publisher ESM) | Table S1: 51 non-empty male×female cells of phenotyped/genotyped counts. Fig. S1: CV schemes. Fig. S2: SNP density. |
| `publisher/hdy201737.{pdf,html}` | Copy of the article. HTML: Received 30 Mar 2017, Published 05 Jul 2017. No ORCIDs anywhere. |

No unrelated third-party files are staged. Everything in `files/` belongs to this study.

## 2. Per-section field classification

**Counting rule.** Each MIAPPE field gets one classification based on its dominant state across rows. Where a row-level defect materially affects a section (a spurious row, or a missing factor), it is listed as an extra "row item" and counted.

| Section | Fields | CORRECT | WRONG | MISSED | LEGIT-EMPTY |
|---|---|---|---|---|---|
| Investigation | 8 | 4 (title, description, miappeVersion, associatedPublication) | 0 | 2 (publicReleaseDate, license) | 2 (investigationId, submissionDate) |
| Study | 19 | 8 (studyTitle, studyDescription, locationCountry=Brazil, expeDesignDesc, expeDesignType [free text, no CO term], obsUnitDesc, growthFacilityDesc, growthFacilityType="field") | 1 (obsUnitLevelHierarchy) | 1 (contactInst) | 9 (studyId, start/end date, siteName*, lat, lon, alt, culturalPractice*, expeDesignMap) |
| Person (7 rows) | 5 | 1 (personName, 7/7) | 0 | 3 (personAffiliation 0/7, personRole 0/7, personEmail for corresponding author) | 1 (personId: no ORCIDs in source) |
| Data file (4 rows) | 3 + 1 row item | 3 (dataFileLink for the 3 Dryad files, dataFileDesc 4/4, dataFileVersion) | 1 row item (ESM PDF linked to Dryad) | 0 | 0 |
| Biological material (866 rows) | 23 | 7 (biologicalMaterialId, extId [file-pointer form], organism, genus, species, infraspecificName, materialSourceDesc [study level]) | 1 (materialSourceId="CENIBRA") | 0 | 15 (BM lat/lon/alt/uncert, preprocessing, MS DOI/AccNumber/AccName/InstCode/InstName/OtherIds, MS lat/lon/alt/uncert) |
| Environment | 2 | 0 | 0 | 0 | 2 (no parameter is constant across OUs: soil, spacing and age all vary) |
| Experimental factor | 3 + 2 row items | 2 (type "genotype", its description) | 2 (expeFactorValues are descriptions, not values; spurious "selection target" factor) | 1 (field-trial factor: paper Eq. 2 "fixed effects corresponding to the field trial") | 0 |
| Event | 4 | 0 | 0 | 0 | 4 (no dated events in source; ages only) |
| Observation unit (893 rows) | 5 | 5 (obsUnitId, obsUnitType, externalId, spatialDistribution, obsUnitFactorValue; all 856 plant OUs verified) | 0 | 0 | 0 |
| Sample (2,480 rows) | 6 | 3 (sampleId [inferred], anatomicalEntity [PO:0005848 on disk/chips, confirmed as "secondary xylem" (exact) in `harness/resources/ontologies/po_expanded.csv`; null on DNA, which is correct], sampleDesc) | 0 | 0 | 3 (developmentStage, collectionDate, externalId) |
| Observed variable (11 rows) | 16 + 1 row item | 2 (variableId, variableName) | 1 row item (EGV and GEGV model outputs emitted as OVs; VOL duplicated as V_volume_vol) | 7 (traitName, traitEntity, traitCharacteristic, methodName, methodDesc, methodRef, scaleName, all empty for the deposited MAI/BWD/SPY) | 7 (variableAccNumber, traitEntityAcc, traitCharAcc, traitAccNumber, methodAccNumber, scaleAccNumber, timeScale) |
| **Total** | | **35** | **6** | **14** | **43** |

**Field completeness: 35 correct of 55 source-supported fields (C+W+M) = 63.6%.** Of the 55, 6 (11%) are populated but wrong and 14 (25%) are missed.

\* Borderline LEGIT-EMPTY calls. **siteName**: the source gives only trial codes TPH157–160, which are captured at OU level; there is no site name. **culturalPractice**: planting spacing 2x3/3x2 m is a candidate, but it is captured per OU. Counting either as MISSED would lower the percentage by about 1 point each.

### Mandatory-field view (cardinality 1 in the checklist)

These mandatory fields are left empty even though the source states them:
- Study: `contactInst`.
- Person: `personRole`, `personAffiliation`.
- Observed variable, for the three deposited traits: `traitName`, `methodName`, `scaleName`.

The source genuinely lacks these mandatory fields, so empty is correct: `studyStartDate`, `sample.collectionDate`, `eventDate`.

## 3. Row completeness (record vs source)

| Entity | Source count | Record count | Assessment |
|---|---|---|---|
| Biological materials | 866 pedigree rows (10 founders + 856 progeny) | 866 | 100%; all 866 ids and parentage evidence verified against Pedigree_data.txt |
| Observation units (physical) | 856 trees | 856 `plant` | 100%; trial/block/spacing/family/parents/soil/age/genotyped flag verified for all 856 |
| Observation units (analytical) | 37 families | 37 `other` | Family membership, n_pheno/n_geno, trials and cross verified 37/37. These carry **no observations**, so they are empty containers. |
| Phenotype observations | 856 × 3 traits = 2,568 (0 NA) | 2,568 | 100%, and all values match. MAI is rounded to 4 dp: 785 of 2,568 values differ from the file by ≤0.00023. |
| Age values | 856 (age column) | 0 observations (age is carried in OU factorValues and observation `timepoint`) | The AGE_MEAS OV exists but links 0 OUs |
| SNP genotype calls | 768 × 24,806 = 19,051,008 | 9,984 (768 × 13 markers) = 0.052% | Declared in linkage_notes. The declaration is **accurate**: all 768 individuals, 13 markers spanning all 11 chromosomes. All 9,984 values verified against the matrix. |
| Samples | No sample IDs in source. Methods imply 1 disk + 1 chip batch per phenotyped tree, and DNA per genotyped tree | 2,480 (856 + 856 + 768) | Inferred rows, correctly derived and declared Medium-confidence. Not stated per-row in the source. |
| Observed variables | Deposited: MAI, BWD, SPY, age, SNP genotype. Measured but not deposited: DBH, HEI. Computed: VOL | 11 | All 8 real variables present. 3 rows are spurious: EGV and GEGV (model outputs) and duplicate V_volume_vol. |
| Persons | 7 | 7 | 100% names |
| Data files | 3 Dryad files + 1 ESM | 4 | 100%. The landing-page HTML is correctly excluded as a data file. |
| Table S1 cells | 51 cells × 2 statistics | 102 analytical_summaries | Verified. Trial-composition (4) and per-chromosome marker counts (11) also verified exactly against the files. |

## 4. Spot-check results (manual, against source cells)

| # | Record row | Source | Match |
|---|---|---|---|
| 1 | BM PED_1, founder | Pedigree_data.txt `"1" 1 0 0` | ✓ |
| 2 | BM PED_11, evidence `id=11 male=2 female=1` | `"11" 11 2 1` | ✓ |
| 3 | BM PED_866, `male=5 female=8` | `"866" 866 5 8` | ✓ |
| 4 | OU_TPH157_111: trial TPH157, block B23, 2x3, F05, P7×P2, latossolo, LAw1, 3.02 | Phenotypic_data.txt row "101" `TPH157 111 7 2 F05 TPH157_B23 latossolo LAw1 2x3 3.02` | ✓ |
| 5 | OU_family_F37: cross P1xP6, 20 phenotyped / 14 genotyped | ESM Table S1, row P1, column P6 = "20/14"; file recount 20/14 | ✓ |
| 6 | OBS OU_TPH157_11: MAI 46.4551, BWD 458.44, SPY 53.7 | row "1": 46.45511, 458.44, 53.7 | ✓ (MAI rounded) |
| 7 | OBS OU_TPH157_111: 43.336 / 511.99 / 50.62, t = 3.02 y | row "101": 43.33603 / 511.99 / 50.62, age 3.02 | ✓ |
| 8 | OBS OU_TPH158_700: 47.4015 / 494.9 / 47.53, t = 2.93 y | row "690": 47.40146 / 494.9 / 47.53, age 2.93 | ✓ |
| 9 | OBS OU_TPH160_864: 25.0783 / 469.75 / 48.15, t = 3.03 y | row "854": 25.07831 / 469.75 / 48.15, age 3.03 | ✓ |
| 10 | SNP OU_TPH157_111, 10 markers EuBR01…EuBR08 = 2,1,0,2,0,1,0,0,0,1 | SNP_Data.txt row "111", same columns = 2,1,0,2,0,1,0,0,0,1 | ✓ |
| 11 | SNP OU_TPH158_809 / EuBR11s6760607A4B1C1D40E0 = 0 | row "809" = 0 | ✓ |
| 12 | OV VOL: Schumacher & Hall 1933, f = 0.45, m³ | p.246 Eq. (1), "taper factor (assumed to be 0.45)" | ✓ |
| 13 | OV SNP_genotype: EuCHIP60K, 24,806 SNPs, dosage 0/1/2 | p.246; SNP file header has 24,806 columns | ✓ |
| 14 | OV AGE_MEAS: scale "years" | Dryad usage notes: "age at measurement in years" | ✓ |
| 15 | Observation units per BWD/SPY/MAI | Table 1 footnote p.248: kg m⁻³, %, m³ ha⁻¹ yr⁻¹ | ✓ |
| 16 | Data file Pedigree desc: "866 rows = 10 founder parents + 856 progeny" | Pedigree_data.txt | ✓ |
| 17 | OV MAI: methodName, methodDesc, scaleName all null | p.246: MAI from VOL (Eq. 1) / age, per hectare; unit m³ ha⁻¹ yr⁻¹ | ✗ (missed) |
| 18 | OV BWD: method null, traitEntity "basic wood", traitCharacteristic "density (bwd)" | p.246: "water displacement method using a 3–5-cm-thick wood disk sampled at breast height" | ✗ (method missed; entity/characteristic text garbled, though the accessions PO:0005848 / PATO:0001019 are reasonable) |
| 19 | OV SPY: method and scale null | p.246: "batch kraft digestion of 150 g of wood chips at 15–18% effective alkali"; unit % | ✗ (missed) |
| 20 | OV EGV emitted as an observed variable | p.246–247: EGV = â + ŝ from the mixed model, a model prediction; not in the Dryad deposit | ✗ (wrong) |

**Spot-check: 16 / 20 matched.**

Beyond the manual rows, I checked these programmatically against the source, with 0 mismatches:
- 2,568 / 2,568 phenotype observations (value, BM link, row_number, timepoint)
- 856 / 856 plant OUs (spatialDistribution, factorValues, genotyped flag, sample count)
- 866 / 866 BMs
- 37 / 37 family OUs
- 9,984 / 9,984 SNP calls (value and row_number)

All four misses sit in the observed-variable descriptive layer. None are in the data rows.

## 5. Most important misses (with source citations)

1. **Observed-variable method, scale and trait are empty for all three deposited traits (MAI, BWD, SPY) and for DBH/HEI.**
   - The paper states them (p.246): BWD by "water displacement method using a 3–5-cm-thick wood disk sampled at breast height"; SPY by "batch kraft digestion of 150 g of wood chips at 15–18% effective alkali"; MAI from VOL (Eq. 1, Schumacher & Hall 1933) extrapolated to a hectare and divided by age. Units are in the Table 1 footnote (p.248).
   - The record's own `sources.supplemental` block on each OV **does** contain these values, e.g. BWD method "water displacement on wood disk", scale "kg m^-3".
   - They were lost at merge: `harness/pipeline/skeleton.py:3016-3024` (`_aligned_entry`) copies methodName/methodDesc/scaleName/trait* from `narrative_ov` only, with no fallback to `supplemental_ov`.
   - `traitName` is not emitted as an OV field at all.
2. **Person affiliation, role, email and the study contactInst are empty.**
   - p.245 footnotes map each author to affiliations 1–7 (UFV Forest Engineering, UFV Statistics, EMBRAPA Forestry, UFV Animal Science, CENIBRA, EMBRAPA Genetic Resources and Biotechnology, Universidade Católica de Brasília). The Dryad JSON-LD also gives creator affiliations.
   - Correspondence: "Dr D Grattapaglia … EMBRAPA Genetic Resources and Biotechnology … E-mail: dario.grattapaglia@embrapa.br".
   - study_metadata holds a free-floating `personRole: ["author","corresponding author"]` that is not attached to any person.
3. **License and public release date are empty.**
   - `data/dryad.ms580.html`: "Published Jun 02, 2017 on Dryad"; JSON-LD `"license": "Creative Commons Zero v1.0 Universal"`.
   - The record clearly read this page: it wrote `dataFileVersion: "dryad_ms580__v20170602"`.
4. **The field trial is not declared as an experimental factor.**
   - The paper's model (p.246, Eq. 2) treats β as "fixed effects corresponding to the field trial", and the data span 4 trials (TPH157–160).
   - Trial is present only as OU `spatialDistribution`.
5. **Experimental-design detail is marked "not reported" although the data file states it.**
   - `experimental_design.blocking.num_blocks = null` with the note "number of blocks not reported", but Phenotypic_data.txt has 102 block codes (36/35/16/15 per trial). The record's own trial-composition summaries count them correctly.

## 6. Most important errors (with source citations)

1. **`obsUnitLevelHierarchy = "family > individual"`** does not match the source.
   - The data file's physical hierarchy is trial (`tph`) > block (`TPH157_B01`…) > tree. Family is a genetic grouping, not a level of repetition.
   - The record's own OUs use `trial:` / `block:` keys.
   - Relatedly, `experimental_design.total_observation_units = 768`, but Phenotypic_data.txt and the Dryad usage notes ("Phenotypic data for the 856 trees") show 856 phenotyped trees. The record itself emits 856 plant OUs.
2. **Spurious observed variables and factors.**
   - EGV and GEGV are emitted as observed variables. They are model predictions (paper Eq. 2 and Eq. 5), not measurements, and they are not deposited.
   - VOL appears twice (`VOL` and `V_volume_vol`).
   - The experimental factor "selection target" (individual / family / within-family) is an analysis choice, not a condition applied to plants.
   - The "genotype" factor's `expeFactorValues` are prose ("37 full-sib families", "768 genotyped/phenotyped individuals…") rather than values (F01–F37).
3. **`materialSourceId = "CENIBRA"` on all 866 BMs is unsupported.**
   - The acknowledgements (p.254) credit CENIBRA only "for collecting the phenotypic data". Dryad says the pedigree was "registered by the breeder", without naming the breeder.
   - For the 856 progeny, the source-supported materialSourceId in MIAPPE's own convention is the parental cross ("mother_accession X father_accession", from Pedigree_data.txt `male`/`female`). The record has that parentage only in OU factorValues and BM evidence_text.
4. **The ESM supplement PDF's `dataFileLink` points to Dryad**, which does not host it. Dryad lists only Pedigree_data.txt, Phenotypic_data.txt and SNP_Data.txt; the ESM is the publisher's MOESM14 file.
5. Minor precision loss: MAI observation values are rounded to 4 decimals, so 785 values are not bit-identical to the file (max |Δ| = 0.00023).

## 7. Do `linkage_notes` and `unresolved_questions` describe the record accurately?

**Accurate:**
- 866 = 10 founders + 856 progeny.
- OU-ID derivation.
- 14 of 37 families contain reciprocal crosses; 51 parental pairs. Verified.
- The 2,480-sample derivation.
- SNP partial enumeration (768 × 13 markers across 11 chromosomes). Verified exactly.
- Table S1 as 51 × 2 = 102 summaries, totalling 856/768. Verified.
- Figure S2 per-chromosome counts recomputed from the header. Verified.
- DBH/HEI/VOL/EGV/GEGV absent from the deposit.
- UQ 1 (trial locations unknown): accurate. Dryad gives only spatialCoverage "Brazil".
- UQ 2 (no calendar dates): accurate.
- UQ 4 (DNA tissue unstated): accurate.
- UQ 5 (856 vs 768 trees): a real and useful ambiguity in the paper's p.246 sentence.

**Inaccurate or stale:**
- The BM note says "materialSourceInstName is set to CENIBRA, the company credited in the acknowledgements with providing the germplasm". Two errors: the field actually set is `materialSourceId`, and the acknowledgements credit CENIBRA with collecting phenotypic data, not providing germplasm.
- The data-files note says "dataFileLink is null on every row … recorded in dataFileVersion and materialSourceDoi". The record actually has dataFileLink populated on all 4 rows, and `materialSourceDoi` is null.
- UQ 7 says per-file URLs were not captured "so dataFileLink is null". dataFileLink is not null, and the Dryad JSON-LD does list per-file `contentUrl`s (file_stream/73928–73930).
- The note "Age … is also emitted as an observed variable" is true, but no age observations are emitted (AGE_MEAS links 0 OUs).
- UQ 3 misquotes the paper. It gives 'Data available from the Dryad Digital Repository: …', but p.254 reads "Genotype and phenotype data have been submitted to the Dryad Digital Repository: http://dx.doi.org/10.5061/dryad.ms580."
- UQ 6 says the landscape/soil codes are undocumented. That is true for the paper, but the Dryad usage notes do describe the columns (soil type, planting spacing, age in years), though ambiguously: they say "landscape" is the progeny trial.
- The F5-counts note ("expected 768 … gap = −125") takes the wrong expectation as its baseline. The 125 is 88 non-genotyped phenotyped trees plus 37 family OUs.

**Not mentioned anywhere:**
- The dropped OV method/scale/trait values.
- The empty person affiliations and contact institution.
- The unfilled license and release date that the Dryad page provides.

## 8. Verdict

At the data level the record is essentially complete and exact:
- every biological material, tree and phenotype value in the deposit is present and verified;
- the only large-scale gap, the SNP matrix, is sampled and honestly declared.

Its descriptive MIAPPE layer is thin: about 64% of the fields the source supports are correctly filled.
- The mandatory observed-variable trait, method and scale for the three deposited traits were extracted upstream and then dropped at merge.
- Person, contact and license fields are empty although the paper and Dryad page state them.
- A few structural fields are wrong: the OU hierarchy, the design counts, and the factors.
