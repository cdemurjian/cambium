# MIAPPE Extraction Review: suarez-gonzalez-2016

**Reviewer:** Claude (automated curation agent)
**Date:** 2026-05-01
**Run:** v2_baseline / suarez-gonzalez-2016_260429
**DOI:** 10.1111/mec.13539
**Journal:** Molecular Ecology (2016)
**Study type:** Population genomics — adaptive introgression in *Populus* (resequencing + PLINK genotype matrices)

---

## Overall Verdict

**Rating: usable**

The pipeline successfully extracted the full cohort of 118 individual trees as biological materials, observation units, and samples, and correctly linked all 136 row-level observations (ancestry Q-proportions and ranks from the RASPberry admixture workbook) back to those entities. The data_files and analytical_summaries sections are well-populated and accurately scoped. However, the study is a population genomics / introgression analysis rather than a phenotyping field trial, and this mismatch with MIAPPE's design assumptions creates structural weaknesses: organism/species are stored as 118-element per-individual arrays, persons are truncated to 3 of 7 authors with questionable affiliation assignments, 9 of 11 observed variables have no row-level observations, provenance coordinates are absent throughout, and experimental_design is completely empty. The extraction is suitable as a starting point for curation but requires significant manual correction before submission.

---

## Coverage Assessment

| Section | Count | Rating |
|---|---|---|
| investigation | 1 | good |
| study_metadata | 1 | partial |
| persons | 3 (of 7) | partial |
| biological_materials | 118 | good |
| environment | 1 | good |
| observation_units | 118 | good |
| samples | 118 | good |
| observed_variables | 11 | partial |
| observations | 136 | partial |
| data_files | 11 | good |
| analytical_summaries | 4026 | excellent |
| linkage_notes | 5 | good |
| unresolved_questions | 2 | good |
| experimental_design | 0 | poor |

**Narrative:** Coverage is strong for the core entity tables (bio-materials, obsunits, samples) and the analytical summaries tier. The 136 observations represent only 2 of 11 observed variables — the remaining 9 (Tajima's D windows, Dn/Ds/Pn/Ps selection statistics) exist as variables with no row-level data, because those values are population- or window-level summaries that the pipeline correctly routed to analytical_summaries. The study_metadata section is structurally present but noisy (organism arrays of 118 elements, missing dates, missing site coordinates).

---

## Entity Linkage Assessment

**Rating: excellent** (for what is linked)

All 136 observations are fully linked:
- linked_observations: 136 / 136
- sample_linked_observations: 136 / 136
- obsunit_linked_observations: 136 / 136
- biomaterial_linked_observations: 136 / 136
- file_enrichment_variable_observations: 136 / 136
- dependency_parsing_variable_observations: 0

The file-enrichment pass correctly populated the Q-membership proportion and Q-rank variables from the RASPberry.zip accession workbook. The 9 gene/window-level observed variables have empty `linkedObservationUnitIds`, which is expected given their population-level nature. No broken cross-references or mismatched IDs were detected in the sections reviewed.

---

## Evidence Alignment Assessment

**Rating: good**

- The 136 observations are sourced from `RASPberry.zip / output_info_accessions` sheet — traceable and correct.
- Biological material IDs (e.g., `PTRI_KW_001`, `PBAL_PR_001`) are derived from the PLINK PED file `adriana118MAF01GR095.ped` and accurately reflect the 118 accessions in the dataset.
- Species assignment (PTRI_ = *Populus trichocarpa*, PBAL_ = *Populus balsamifera*) is inferred from ID prefixes, not from an explicit metadata table — flagged appropriately as Medium confidence in the skeleton.
- Data files cover all major supplemental datasets: full PLINK PED/MAP, per-chromosome PLINK files, RASPberry.zip, Original_data_set VCFs, Tajima/NucleotideDiversity.zip, alpha.zip, Gene_sequences.zip, NJ.zip, LD_Haploview.zip.
- Analytical summaries (Tajima's D per 50 kb window for chr6 balsa and tricho; gene-level Dn/Pn/Ds/Ps for alpha estimation) are correctly segregated from row-level MIAPPE observations and flagged as not linked to individual observation units.

One alignment concern: the VCF-level genotype data (Original_data_set) is listed as a data file but no variables are linked to it. The PLINK PED/MAP files are referenced by observation units, which is appropriate.

---

## Filled Keys Interpretation

**13 of 14 top-level skeleton keys are non-empty.**

- `investigation`: Title present; `associatedPublication` is null at investigation level (correct — DOI lives in study_metadata).
- `study_metadata`: `associatedPublication` = `doi:10.1111/mec.13539` (correct); `analysisMethods` has 13 well-described methods (RASPberry HMM, PLINK filtering, Tajima's D sliding windows, alpha estimation, NJ phylogeny, LD Haploview, etc.); `growthFacilityType` = "field"; `obsUnitLevelHierarchy` = "individual>chromosome>SNP".
- `biological_materials`: 118 entries with genotype IDs, inferred species, and confidence ratings. Well-structured given available evidence.
- `environment`: Single entry documenting "field common-garden at the University of British Columbia (outplanted trees)" — accurate.
- `observation_units`: 118 entries of type "individual tree accession", linked to PED/MAP files.
- `samples`: 118 entries using DNA identifiers; correctly noted as inferred from PLINK PED column.
- `observed_variables`: 11 variables defined; 2 have embedded row-level observations; 9 are population/window-summary level.
- `observations`: 136 total from RASPberry admixture workbook; Q-proportion and Q-rank per individual for the admixed Kalamalka population.
- `data_files`: 11 files with types, descriptions, and source paths.
- `analytical_summaries`: 4026 entries — the largest section by far; detailed population-level statistics from Tajima and selection analysis files.
- `linkage_notes`: 5 notes documenting extraction decisions and caveats.
- `unresolved_questions`: 2 entries flagging curation questions (likely species-assignment ambiguity and missing coordinates).

---

## Empty Keys Interpretation

**1 of 14 top-level keys is empty: `experimental_design`**

This is a meaningful gap. The study uses a common-garden design with admixed and parental tree populations for introgression analysis. An `experimental_design` block should capture:
- Design type: common garden / observational
- Number of replicates (if any)
- Treatment/factor structure (none — this is a natural population study)
- Chromosomes targeted: 6, 12, 15

The pipeline likely failed to populate this because the paper describes an analysis of existing field plantings rather than a controlled experiment with explicit design tables. The absence is structurally expected but should be curated manually.

---

## Strengths

1. **Complete individual-level entity table.** All 118 accessions are captured as biological materials, observation units, and samples with consistent IDs and cross-references.
2. **Full linkage for Q-value observations.** All 136 ancestry observations trace cleanly to their source file (RASPberry.zip), observed variable, sample, obsunit, and biological material.
3. **Correct analytical summary segregation.** The pipeline correctly identified that Tajima's D windows and Dn/Ds/Pn/Ps gene-level statistics are not row-level phenotypic observations and routed them to analytical_summaries (4026 entries) rather than forcing them into the MIAPPE observations table.
4. **Rich data_files section.** All 11 supplemental files (PLINK, VCF, RASPberry, Tajima, alpha, NJ, LD, Gene_sequences) are catalogued with descriptions.
5. **analysisMethods coverage.** 13 distinct methods are listed, including non-obvious ones (RASPberry local ancestry HMM, Smith & Eyre-Walker alpha estimation, Haploview LD blocks).
6. **Environment correctly identified.** The UBC common-garden field site is documented.

---

## Weaknesses

1. **Persons truncated to 3 of 7 authors.** CrossRef returned 7 authors but the persons section contains only 3. Affiliation assignments appear incorrect: Adriana Suarez-Gonzalez is shown with a UVic affiliation but CrossRef records her at UBC; Charles Hefer is labeled "corresponding author" but the paper's corresponding author is Quentin Cronk.
2. **Organism/species arrays are 118 elements long.** `study_metadata.organism`, `genus`, and `species` each contain one entry per individual accession rather than the 2 distinct species in the study (*P. trichocarpa*, *P. balsamifera*). This is very noisy and will break downstream consumers expecting a compact species list.
3. **No provenance coordinates.** Biological materials have no `lat`, `long`, or `altitude` despite the study sampling multiple geographic origins (BC Interior, Alaska, Peace River, Kalamalka). Site coordinates for the UBC common garden are also absent from the environment entry.
4. **9 of 11 observed variables have no row-level observations.** Variables for Tajima's D, Dn, Ds, Pn, Ps, and PnPs ratios have empty `linkedObservationUnitIds`. While this is architecturally correct (population-level stats don't map to individuals), a curator should confirm whether any per-individual genotype or expression values exist that could populate these variables.
5. **experimental_design is empty.** No design type, factors, or replicate structure is recorded.
6. **Samples have null sampleType and anatomicalEntity.** These fields are blank across all 118 samples; the source material is leaf/cambium DNA but this is not specified.
7. **No studyStartDate / studyEndDate.** The paper was published 2016-03-14; the common-garden planting date is not extracted.
8. **personAffiliation has only 4 entries vs. 7 personName entries.** Length mismatch will cause indexing errors in downstream consumers that assume parallel arrays.
9. **contactInst appears to be a non-corresponding author's affiliation.** Should be Quentin Cronk's UBC affiliation.

---

## Likely Correct Empties

- `experimental_design`: Expected empty for a natural-population resequencing study with no controlled treatment structure. Partial manual curation possible (design type = observational/common-garden).
- `sampleType` and `anatomicalEntity` in samples: The paper does not report tissue type explicitly in a structured way; leaf-extracted DNA is implied but not confirmed in available text.
- `studyStartDate` / `studyEndDate`: Common-garden planting dates are rarely in Methods sections of genetics papers.
- `spatialDistribution` in observation_units: Tree positions within the common garden were not reported.
- `factorValues` in observation_units: No experimental factors apply; this is an observational study.

---

## Suspicious Or Broken Patterns

1. **organism array length = 118.** The study_metadata organism/genus/species fields should be a short controlled-vocabulary list (2 species), not one entry per accession. This strongly suggests the LLM iterated over individual IDs when constructing these fields.
2. **personAffiliation length (4) != personName length (7).** Parallel array length mismatch. At minimum this will cause silent data corruption when indexing by position.
3. **Charles Hefer labeled as "corresponding author."** CrossRef and typical publication practice for this paper indicate Quentin Cronk (UBC) is corresponding author. The pipeline may have matched "corresponding" to a keyword in the affiliation text rather than the paper's actual correspondence line.
4. **9 observed variables with no observations and no linkedObservationUnitIds.** These variables (Tajima D, Dn/Ds/Pn/Ps) are structurally present but effectively orphaned in the MIAPPE sense. A curator should either link them to analytical_summaries entries or document explicitly why they cannot be expressed as row-level observations.
5. **Species assignment confidence = Medium for all 118 accessions.** Prefix-based inference (PTRI_/PBAL_) is reasonable given the file structure, but the exact boundary between trichocarpa and balsamifera individuals should be confirmed against the RASPberry workbook's species column.

---

## Next Steps

1. **Fix persons section:** Re-extract all 7 CrossRef authors with correct affiliations and identify the true corresponding author (Quentin Cronk, UBC). Align personAffiliation array length to match personName.
2. **Collapse organism arrays:** Replace the 118-element organism/genus/species arrays in study_metadata with a 2-element controlled list: [*Populus trichocarpa*, *Populus balsamifera*].
3. **Add provenance coordinates:** Look up collection coordinates for the BC Interior, Alaska, and Peace River populations; add lat/long/altitude to biological_materials entries. Add UBC common-garden coordinates to the environment entry.
4. **Populate experimental_design:** Add at minimum: design type = "observational / common garden", description of chromosome-6/12/15 targeted resequencing, note on two-species admixed cohort.
5. **Resolve sampleType and anatomicalEntity:** Confirm DNA extraction tissue (likely leaf or cambium) from Methods and populate these fields.
6. **Document orphaned observed variables:** For the 9 population-level variables, add a note in linkage_notes explaining why row-level observations cannot be assigned, and cross-reference the corresponding analytical_summaries entries.
7. **Verify species assignments:** Cross-check PTRI_/PBAL_ prefix assignments against the RASPberry workbook species column to confirm the 118 accession split.
8. **Add studyStartDate:** Planting date of the common garden (even an approximate year) would improve temporal coverage.
