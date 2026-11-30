# geraldes-2015

- Run dir: `/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/geraldes-2015_260429`
- Overall rating: `good`

## Overall Verdict
The pipeline successfully extracted the core MIAPPE entities for this Populus sex-determination GWAS study: all 86 individual accessions are represented as biological materials and observation units, per-individual sex phenotypes are decoded from PLINK PED metadata and linked to each accession, seven data files are catalogued with schema metadata, and the analytical pipeline is accurately described. The main weaknesses are affiliation scrambling in the `persons` array, an over-expanded `organism/genus/species` array in `study_metadata`, observations duplicated in both nested and top-level arrays, and a missing `experimental_design` section.

## Coverage Assessment
The paper describes whole-genome resequencing and GWAS of 52 Populus trichocarpa and 34 P. balsamifera individuals to locate sex-associated SNPs and estimate X-Y divergence. The skeleton captures: the study title and description accurately; 86 biological materials (one per PLINK IID); 86 observation units mapped 1:1 to biological materials; per-individual sex observations decoded from PLINK PED coding via the accompanying README; seven PLINK PED/MAP file pairs across three association populations (T52, B34, BT68); and four analytical summaries of pairwise LD r2 values from the PairwiseLD workbook.

Missing or weak: no NCBI Taxonomy IDs; geographic coordinates for collection sites are absent; collection-site names beyond institutional attribution are absent; validation taxa (P. deltoides, P. nigra, P. tremuloides) not modeled as biological materials; `experimental_design` is null.

## Entity Linkage Assessment
Linkage is strong and internally consistent. All 86 observations carry matching `obsUnitId`, `biologicalMaterialId`, and `variableId` (`ov_sex_plink`) values. Each biological material carries a `linkedObservationUnitIds` list pointing to exactly one observation unit with the same ID, and each observation unit carries a `linkedBiologicalMaterialIds` list pointing back — a clean 1:1 graph. The `linkedDataFiles` lists on observation units correctly name the PED files from which the individual was drawn. No `sampleId` links exist; this is justified and flagged in `linkage_notes`. The `ov_pairwise_ld_r2` and `ov_snp_genotype` observed variables correctly carry empty `linkedObservationUnitIds` lists since the PED genotype matrices and LD workbook cannot be row-expanded to individual SNP observations at scale.

Note: the 86 sex observations appear both nested inside `observed_variables[0].observations` and in the top-level `observations` array — consumers should not double-count.

## Evidence Alignment Assessment
The study description, DOI, analytical methods list, and organism names match the paper closely. The sex-coding scheme (2 = female, 1 = male in PED fields 5 and 6) is correctly decoded from the README and consistently applied across all 86 accessions. File-level metadata (row counts, paired MAP file SNP counts, population memberships) is accurate. The `envParam`/`envParamValue` block accurately captures sequencing technology (100 bp PE Illumina HiSeq), facility, MAF threshold (≥ 0.1), genotyping-rate threshold (≥ 0.9), and reference genome versions.

One concern: `contactInst` is set to "Greenwood Resources Portland OR 97201 USA", which is the affiliation of co-author B. Stanton (a commercial tree-breeder), not the lead author's institution. The lead author (A. Geraldes) and most authors are at UBC Botany; this is an implausible contact institution for this academic study.

## Filled Keys Interpretation
- **investigation**: Title and description accurate; `associatedPublication` is null here but correctly populated in `study_metadata`.
- **study_metadata**: Title, description, DOI, site description, and methods are well-grounded. `expeDesignDesc` is detailed and matches the GWAS design. `growthFacilityType` = "laboratory" is a simplification — these are natural-population accessions sequenced in a lab, not laboratory-grown plants. The `organism`/`genus`/`species` arrays are inflated to 86 elements.
- **persons**: 3 entries only (of 11 CrossRef authors); affiliations are scrambled (see Weaknesses). All 11 names and affiliations are correctly present in `study_metadata.personName`/`personAffiliation`.
- **biological_materials**: 86 entries, each with organism, genus, species, notes explaining ID naming convention, evidence text from PED rows, and source file provenance. Coordinates are null throughout, consistent with the paper not reporting per-accession GPS data.
- **environment**: Six parameters captured — all are sequencing/bioinformatics parameters rather than field or growth environment parameters, which is appropriate for a genomics study on field-collected accessions.
- **observation_units**: 86 entries, each with `observationUnitType` = "individual tree accession", `factorValues` encoding population and sex, and `linkedDataFiles`. Well-structured.
- **observed_variables**: Three variables defined: `ov_sex_plink` (primary phenotype), `ov_snp_genotype` (PLINK genotype matrix, not expanded), and `ov_pairwise_ld_r2` (LD r2 summary). Method and scale descriptions are accurate.
- **observations**: 86 sex observations, one per accession, with decoded male/female values, raw PED row excerpts, and evidence text citing the README coding scheme. (Also duplicated — see Weaknesses.)
- **data_files**: Seven files catalogued with row counts, SNP counts, file type, and schema metadata.
- **analytical_summaries**: Four representative pairwise LD r2 rows extracted from the 193,757-row workbook. Correctly flagged as representative.
- **linkage_notes / unresolved_questions**: Accurate, useful, and honest about limitations.

## Empty Keys Interpretation
- **samples**: Empty — justified. No separate sample table; the `_DNA###` ambiguity is documented.
- **experimental_design**: Null — a gap. The GWAS case-control design with three populations, SNP filters, and Bonferroni threshold is described in `study_metadata.expeDesignDesc` and could be structured here.

## Strengths
- Full enumeration of all 86 individual accessions as biological materials and observation units, correctly sourced from PLINK PED rows.
- Accurate sex decoding from PLINK PED coding using the README, with per-row evidence text.
- Seven data files catalogued with rich schema metadata.
- Clean 1:1 biological-material-to-observation-unit graph with consistent IDs throughout.
- Transparent handling of scale limitations: PED genotype matrices and PairwiseLD workbook represented as data files and OV stubs rather than being over-expanded.
- Detailed `analysisMethods` list covering all major pipeline steps (BWA, GATK, PLINK, MEGA, DnaSP, etc.).
- Accurate `envParam`/`envParamValue` block capturing sequencing parameters.
- Well-posed unresolved questions and linkage notes preserving curator-relevant ambiguity.

## Weaknesses
- **Affiliation scrambling in `persons` array**: Only 3 of 11 CrossRef authors appear. Affiliations are misassigned by position in a de-duplicated affiliation list rather than by name-to-affiliation matching. A. Geraldes gets "Greenwood Resources" (B. Stanton's institution); C. A. Hefer gets "Forest and Conservation Sciences" (R. D. Guy's institution).
- **`contactInst` = "Greenwood Resources"**: Same misattribution; should be UBC Botany for first-author institution.
- **Over-expanded `organism`/`genus`/`species` arrays**: 86-element arrays in `study_metadata` repeating species names per accession.
- **Observations duplicated**: 86 sex observations appear both nested inside `observed_variables[0].observations` and in the top-level `observations` array.
- **`experimental_design` is null**: A GWAS case-control design with populations and filters is clearly described.
- **No NCBI Taxonomy IDs**: P. trichocarpa (NCBI:txid3694) and P. balsamifera (NCBI:txid3699) are well-known.
- **Validation taxa not modeled**: P. deltoides, P. nigra, P. tremuloides used for phylogenetic validation are not represented.
- **`infraspecificName`: `{"reference": "Nisqually-1"}`**: Nisqually-1 is a reference genome assembly name, not an infraspecific taxon name — a category error.
- **`growthFacilityType` = "laboratory"**: Misleading; these are natural-population trees sequenced in a lab, not lab-grown plants.

## Likely Correct Empties
- `samples` — no separate sample table in the supplemental data; ambiguity documented.
- `submissionDate`, `publicReleaseDate`, `license`, `miappeVersion` — not reported in source.
- `locationLatitude`, `locationLongitude`, `locationAltitude` in `study_metadata` — multi-site natural population study; no single coordinate applies.
- `studyStartDate`, `studyEndDate` — not reported.
- `personId`, `personEmail` — not in source metadata.
- `culturalPractice` — not applicable for field-collected natural-population accessions.

## Suspicious Or Broken Patterns
- **`persons` affiliation mis-pairing**: Affiliations assigned by position in a de-duplicated affiliation list rather than by matching author name to CrossRef affiliation.
- **`organism` array with 86 elements in `study_metadata`**: Study-level field inflated to per-accession length.
- **`infraspecificName`: `{"reference": "Nisqually-1"}`**: Reference genome assembly name placed in a taxon-name field.
- **Duplicate observations**: Same 86 sex observations exist in two locations in the skeleton.
- **`growthFacilityType` = "laboratory"** conflicts with `growthFacilityDesc` which accurately describes field-collected natural populations.
- **`contactInst` = "Greenwood Resources"**: Wrong institution for the study's primary contact.

## Next Steps
1. Fix affiliation assignment in `persons`: use CrossRef `crossref_author_details` name-to-affiliation mapping rather than positional assignment; expand array to all 11 authors.
2. Default `contactInst` to the first author's CrossRef affiliation rather than an arbitrary affiliation from the list.
3. Collapse `organism`, `genus`, and `species` in `study_metadata` to unique-value arrays.
4. Deduplicate `observations`: define the top-level `observations` array as canonical and remove nested `observed_variables[].observations` sub-arrays, or vice versa.
5. Add NCBI Taxonomy ID lookup for common model organisms in `skeleton.py` post-processing.
6. Guard against reference genome assembly names being placed in `infraspecificName`; if no infraspecific taxon is applicable, leave null.
7. Populate a minimal `experimental_design` block from the design description already present in `study_metadata.expeDesignDesc`.
8. Consider a post-processing step that parses geographic codes in P. trichocarpa accession IDs (e.g., BELA, LONG, JEFF) to recover approximate collection coordinates via a curated reference table.
