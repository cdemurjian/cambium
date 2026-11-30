# suarez-gonzalez-2016

- Run dir: `/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/suarez-gonzalez-2016_260429`
- Overall rating: `partial`

## Overall Verdict
Usable accession-level population-genomics skeleton with good file inventory and appropriate analytical summaries, but MIAPPE recovery is incomplete and some linkage/metadata claims are overstated.

## Coverage Assessment
The ingest shows a mixed population-genomic and functional study: resequencing/local ancestry across 118 Populus accessions, plus common-garden phenotype and gene-expression follow-up. The skeleton captures the 118 accession entities and the main Dryad genomic outputs, but accession-linked measurements are reduced to 68 Q-membership/rank observations and miss the phenotype/expression layer described in the paper.

## Entity Linkage Assessment
Biological materials, observation units, and inferred DNA samples are mostly aligned 1:1 and cross-linked consistently. Linkage weakens at the observation layer: the 136 observations point to samples and biological materials, but their observationUnitId field is null, so direct observation-unit linkage is missing even though the summary reports them as linked.

## Evidence Alignment Assessment
Alignment is mixed. The run correctly recognizes introgression/local-ancestry, Tajima D, and alpha outputs and places gene/window summaries under analytical_summaries. But study metadata overstate a single common-garden framing, miss much provenance detail, and mention phenotype/RNA-seq themes without recovering corresponding MIAPPE objects.

## Filled Keys Interpretation
- biological_materials, observation_units, and samples recover the 118 accession-level individuals from PED/XLSX evidence.
- observed_variables and observations mainly capture the RASPberry accession workbook: Q-membership values and ranks for 68 admixed accessions.
- analytical_summaries carry the bulk of the real science output: Tajima D windows and gene-level alpha component tables.
- data_files are well populated and reflect the major Dryad archives used in the study.

## Empty Keys Interpretation
- experimental_design is empty even though the ingest clearly describes resequencing, ancestry inference, and common-garden comparison design.

## Strengths
- Study type was recognized as a population-genomic introgression study with accession-level trees and downstream genomic summaries.
- The 118 accessions are represented consistently across biological_materials, observation_units, and inferred DNA samples.
- Tajima D and alpha rows were appropriately emitted as analytical_summaries rather than misfiled as MIAPPE observations.
- The data_files section gives broad coverage of PED/MAP, VCF, RASPberry, Tajima, alpha, LD, NJ, and gene-sequence archives.

## Weaknesses
- Only 68 accession-linked measurements were recovered, and they are limited to admixture Q values and ranks.
- Observation records lack direct observationUnitId values, so linkage is weaker than the summary stats suggest.
- Persons are incomplete: only 3 authors were extracted, with missing roles and affiliations.
- Study metadata collapse the study into a UBC common-garden setting even though major analyses use wild-source accessions from both species.
- Geographic/provenance attributes for materials are mostly null despite clear ingest evidence for 28 drainages, 46 provenances, and latitude span.
- experimental_design was not materialized despite strong evidence in the ingest.

## Likely Correct Empties
- No accession-linked observations for Tajima D or alpha is appropriate because those are window-level and gene-level summaries.
- No rich sample anatomy or development-stage fields is acceptable because the local files only expose DNA-style identifiers.
- Not expanding the very wide PED/VCF genotype matrices into raw MIAPPE observations is reasonable for this run.

## Suspicious Or Broken Patterns
- study_metadata.organism, genus, and species are long repeated arrays instead of concise study-level descriptors.
- contactInst points to a University of Victoria affiliation, while the ingest correspondence is Carl J. Douglas at UBC.
- All sample objects are inferred from DNA-labelled identifiers rather than explicit sample tables.
- skeleton_summary reports all 136 observations linked to observation units, but the observation records themselves have observationUnitId=null.
- The metadata mention RNA-seq, qRT-PCR, chlorophyll, nitrogen, phenology, and biomass work, but no matching observed variables or observations were recovered.

## Next Steps
- Populate experimental_design directly from the methods text already captured in the ingest.
- Backfill direct observationUnitId on the 68 Q-membership observations.
- Recover the full author list, roles, affiliations, and correct the study contact.
- Extract provenance/geolocation from Table S1 or other linked supplementary metadata when available.
- If source tables exist, add accession-linked phenotype and gene-expression observations; otherwise mark them explicitly unavailable.
