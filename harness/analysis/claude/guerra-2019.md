# guerra-2019

- Run dir: `/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/guerra-2019_260429`
- Overall rating: `usable`

## Overall Verdict
The pipeline correctly identified this as a GWAS study with no clone-level phenotype data in the supplemental files, and handled that limitation gracefully by routing supplemental content into `analytical_summaries` rather than fabricating observations. Study metadata, environment, and observed variables are well-populated. The skeleton is structurally honest but its four empty core sections (observation_units, samples, observations, experimental_design) represent a meaningful gap for downstream MIAPPE consumers who expect entity-linked records.

## Coverage Assessment
The paper is a GWAS study on 461 Populus trichocarpa clones from 101 provenances, planted in a randomized-block clonal trial at UC Davis. Phenotypic data for 20 traits (growth, ecophysiology, wood chemistry, wood metabolome) were collected and used for association mapping with 813,280 exome-capture SNPs. The phenotype data themselves are deposited in TreeGenes (TGDR050); the supplemental files are GWAS result summaries, not raw phenotype matrices.

What the skeleton captures well: study title, description, DOI, dates, location, organism; all 11 CrossRef authors enumerated; all 20 traits from Table 1 in `study_metadata.traitName`; 18 of 20 traits as structured `observed_variables`; 387 analytical summary rows from the Excel GWAS supplement; environment conditions; growth facility type and cultural practices; 2 data files with correct sheet-level metadata.

What is missing: no observation units or samples (justified); no observations (justified); `experimental_design` is null; all `personAffiliation` fields are null; `ncbiTaxonomyId` is null; `investigation.associatedPublication` is null; Lignin and δ¹⁵N are absent from `observed_variables` despite being in Table 1.

## Entity Linkage Assessment
All linkage statistics are zero. This is structurally correct — the available supplemental files contain no clone/ramet identifiers or raw phenotype values. The `linkage_notes` section correctly explains this for each supplemental file, and `unresolved_questions` flags that the phenotype matrix exists externally (TreeGenes TGDR050) but was not available locally. There is no ID consistency problem because no IDs were generated for observation-level entities; the absence is documented rather than silently missing.

## Evidence Alignment Assessment
Extracted content is well-grounded in the ingest text. Study dates (April 2009 – September 2011), location coordinates (38.545, -121.795 ≈ UC Davis), design description (randomized block, 3 blocks, 1.83 × 1.83 m spacing), material source (GreenWood Resources), biological material preprocessing, and `analysisMethods` are all accurate and directly traceable to the Methods section.

Two notable misalignments: (1) `biological_materials` latitude/longitude is the trial site in Davis, CA — not the provenance collection localities in Oregon and Washington. The biological material origin should reflect the Pacific Northwest collection sites, not the planting site. (2) The skeleton assigns "corresponding author" to Haktan Suren, but the paper indicates David B. Neale (dbneale@ucdavis.edu) as the corresponding author.

## Filled Keys Interpretation
- **investigation**: Title and description accurate. `associatedPublication` is null — the DOI is known and appears in `study_metadata` but was not propagated here.
- **study_metadata**: Comprehensively filled. `personAffiliation` is null despite full affiliation details being in the paper. `expeDesignType` and `expeDesignTypeAccession` are null; "randomized complete block design" with an EFO or crop ontology term could be assigned.
- **persons**: 7 of 11 CrossRef authors represented. Role assignments appear to be generic categories distributed across names rather than mapped from the "Authors' contributions" section. Oliver Fiehn is listed as "fieldwork and sample collection" but his actual role is laboratory processing (metabolomics). James H. Richards is listed as "data analyst" but the paper attributes fieldwork to him.
- **biological_materials**: Single BM_001 record is appropriate for a population-level study. Latitude/longitude reflects the trial site rather than germplasm origin. `ncbiTaxonomyId` is null.
- **environment**: 5 well-grounded records, all accurate.
- **observed_variables**: 18 of 20 traits. Lignin and δ¹⁵N are present in `study_metadata.traitName` and `analytical_summaries` but not promoted to OV entries. Trait entity/characteristic decompositions are semantically reasonable. All `methodDesc` fields are generic fallbacks; all `scaleName` and `scaleType` fields are null.
- **data_files**: 2 files correctly identified. Sheet names, identifier columns, grouping columns, and variable columns are accurate.
- **analytical_summaries**: 387 entries faithfully representing chromosome-level significant SNP counts from Table S1 of the Excel supplement. Creative and technically correct use of this section for a GWAS study type.
- **linkage_notes**: 3 accurate and informative notes, one per supplemental file group.
- **unresolved_questions**: 2 appropriate questions; the first (missing clone phenotype matrix) is the most important gap flag.

## Empty Keys Interpretation
- **observation_units**: Correctly empty — no clone-level records in available supplements.
- **samples**: Correctly empty — follows from absence of observation units.
- **observations**: Correctly empty — raw phenotype matrix is hosted externally (TGDR050), not in local supplement.
- **experimental_design**: Gap — should not be null. A basic structured entry is warranted given the clear description of a randomized complete block design in the Methods.

## Strengths
- Correct identification of study type and appropriate pivot to `analytical_summaries` rather than fabricating observations.
- Comprehensive trait list extraction (all 20 traits in `study_metadata.traitName`).
- Well-structured environment records with accurate values from the Methods text.
- Precise location coordinate extraction and decimal conversion.
- Accurate study date range, design description, and cultural practices.
- Detailed `analysisMethods` list covering all major computational steps.
- Honest `linkage_notes` and `unresolved_questions` explaining supplement limitations.
- 387 analytical summary rows faithfully representing GWAS chromosome-level tables.
- Data file metadata with correct sheet names and variable column lists.

## Weaknesses
- Lignin and δ¹⁵N absent from `observed_variables` despite being in Table 1 and `study_metadata.traitName`.
- `biological_materials` latitude/longitude is the trial site (Davis, CA), not germplasm origin (Oregon/Washington).
- Corresponding author incorrectly assigned to Haktan Suren; should be David B. Neale.
- Only 7 of 11 authors in `persons`; remaining 4 silently absent.
- `personAffiliation` is null for all persons despite full affiliation text in paper.
- `experimental_design` is null despite a clear randomized block design described in Methods.
- `ncbiTaxonomyId` null; P. trichocarpa NCBI Taxon ID is 3694.
- Scale names and measurement units null for all 18 observed variables; Table 1 provides units for all 20 traits.
- `methodDesc` is a generic GWAS fallback for all OVs; actual measurement methods differ by trait group.
- `investigation.associatedPublication` null despite DOI being available.

## Likely Correct Empties
- `observation_units`, `samples`, `observations` — not recoverable from local supplements; external deposit (TGDR050) not ingested.
- `investigation.submissionDate`, `publicReleaseDate` — not reported.
- `locationAltitude`, `biologicalMaterialAltitude` — not stated in paper.

## Suspicious Or Broken Patterns
- Role assignments in `persons` array are round-robin generic categories rather than per-person extraction from "Authors' contributions". Oliver Fiehn → "fieldwork and sample collection" is factually wrong; James H. Richards → "data analyst" is wrong.
- `biological_materials[0].latitude/longitude` = 38.545, -121.795 is Davis, CA (trial site), not Oregon/Washington (germplasm origin). Conceptual misassignment.
- `persons` array has 7 entries; CrossRef provides 11. Last 4 authors silently dropped.
- `variableId: "delta"` is used for carbon isotope discrimination (Δ) while δ¹⁵N uses a different ID in analytical_summaries but is absent as an OV — the two isotope traits may have been partially conflated.
- `investigation` block and `study_metadata` block are inconsistent: `investigation.associatedPublication` is null while `study_metadata.associatedPublication` has the DOI.

## Next Steps
1. Add Lignin and δ¹⁵N to `observed_variables` — both appear in Table 1 and have IDs in analytical_summaries.
2. Fix corresponding author: assign "corresponding author" role to David B. Neale; populate `personEmail: "dbneale@ucdavis.edu"`.
3. Add all 11 authors to `persons` array; Neale, Shuren, Sykes, Davis are missing.
4. Populate `personAffiliation` from the "Author details" section.
5. Fix biological material coordinates — set to null or to a Pacific Northwest provenance centroid, and note that trial site coordinates are in `study_metadata`.
6. Populate `ncbiTaxonomyId` for P. trichocarpa (3694).
7. Add `experimental_design` block encoding design type (randomized complete block), number of blocks (3), replicate structure, and spacing.
8. Propagate DOI to `investigation.associatedPublication`.
9. Add scale/unit information to observed variables from Table 1.
10. Improve `methodDesc` per trait group: growth = field caliper/tape; ecophysiology = isotope ratio MS; wood chemistry = pyMBMS; wood metabolome = GC-TOF-MS.
