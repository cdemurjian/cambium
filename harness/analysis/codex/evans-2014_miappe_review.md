# evans-2014

- Run dir: `/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/evans-2014_260429`
- Overall rating: `usable`

## Overall Verdict
Usable extraction for a population-genomics/common-garden study. The run correctly separates genotype-level phenotype observations from summary genomic outputs and preserves strong observation linkage, but it under-models environments/design and includes some noisy metadata patterns.

## Coverage Assessment
Ingest evidence shows a resequencing plus common-garden phenotyping study: 544 wild Populus trichocarpa genotypes, clonally replicated in three plantations, with phenotype BLUPs for bud flush, bud set, and height, plus GWAS/selection-scan summaries. The skeleton captures the main MIAPPE phenotype layer well: 544 biological materials, 529 genotype-level observation units, 9 observed variables, 4,761 observations, 5 data files, and 9 analytical summaries. It does not recover a ramet/block layer, but the supplement only exposes genotype-level BLUPs, so genotype-level observation units are appropriate. Coverage is weaker for explicit environment and experimental-design objects despite clear evidence for three common gardens and a randomized block clonal design.

## Entity Linkage Assessment
Linkage is a strength. All 4,761 top-level observations link to both an observation unit and biological material, and the genotype IDs align cleanly for the 529 overlapping records. The run also explicitly documents the 544-to-529 mismatch and keeps non-overlapping genomics files as summary-only data files rather than forcing bad MIAPPE links. The main gap is that 15 biological materials flagged as used in association tests remain unlinked to observation units because they do not appear in the phenotype sheet.

## Evidence Alignment Assessment
Overall alignment with ingest evidence is good. Study type, organism, resequencing context, three-garden phenotyping, BLUP-based variables, and summary Qst outputs all match the paper and supplements. The extraction is more reliable for supplemental workbook content than for article-level metadata: person roles look inferred, country/site metadata are simplified, and some study-level fields contain repeated organism arrays rather than concise study metadata.

## Filled Keys Interpretation
- biological_materials are well grounded in Supplementary Table 1 provenance rows for 544 resequenced genotypes.
- observation_units appropriately model genotype-level BLUP entities rather than individual ramets.
- observed_variables correctly represent 3 traits across 3 plantations.
- observations are phenotype BLUP values, not misfiled GWAS or selection statistics.
- data_files are used appropriately to represent genotype-level and summary-only supplements.
- analytical_summaries are used appropriately for Qst table outputs.

## Empty Keys Interpretation
- samples is empty because the extracted layer is genotype-level phenotypes and summary genomics, with no explicit physical sample records in the supplements.
- environment being empty looks incomplete because the three plantation environments are central and evidenced.
- experimental_design being empty looks incomplete because the paper states a clonally replicated randomized block common-garden design.

## Strengths
- Study type recognized correctly as resequencing plus common-garden phenotyping.
- 529 genotype-level observation units are a defensible abstraction for BLUP tables.
- Observation linkage is strong: all observations connect to observation units and biological materials.
- Analytical summaries hold Qst outputs instead of mixing them into plant-level observations.
- Summary GWAS and selection-scan workbooks are kept as data files, avoiding false MIAPPE observation rows.
- Mismatch notes between 544 resequenced genotypes and 529 phenotype-linked genotypes are explicit.

## Weaknesses
- Environment objects for the three plantations are missing.
- Experimental design is not populated as a dedicated object despite clear evidence.
- 15 biological materials have no linked observation unit even though linkage notes say they were used in association tests.
- Observation values include literal NA entries instead of null or omitted records.
- Study metadata is noisy, including long repeated organism/genus arrays instead of concise study-level values.
- Person records are incomplete and some specific roles appear inferred rather than evidenced.

## Likely Correct Empties
- samples
- No SNP/window-level observations were created from GWAS and selection-scan summaries
- No analytical sample layer for sequencing libraries was forced from article text alone

## Suspicious Or Broken Patterns
- study_metadata.organism and genus are repeated hundreds of times like row-expanded values.
- persons has only 7 of 12 authors and assigns granular roles not directly supported by the ingest text.
- 76 observations keep value "NA" as data records.
- locationCountry is reduced to US even though biological materials span US and Canada and sites are multi-location.
- observation_count_estimate 9432 for the phenotype workbook is much larger than emitted observations and may be misleading without clearer explanation.

## Next Steps
- Promote the three plantations into environment records and link variables/observation units to them.
- Populate an experimental_design object from the randomized block clonal common-garden description.
- Convert NA phenotype cells to null or drop them from observations with a missingness note.
- Keep concise study-level organism metadata separate from row-expanded organism arrays.
- Review person extraction to avoid unsupported role assignment and recover the full author list if desired.
