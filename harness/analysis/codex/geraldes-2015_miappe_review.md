# geraldes-2015

- Run dir: `/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/geraldes-2015_260429`
- Overall rating: `usable`

## Overall Verdict
The run correctly recognizes this as an accession-level whole-genome resequencing and sex-GWAS study in Populus and builds a mostly appropriate MIAPPE skeleton around 86 individual accessions. Core accession objects and sex observations are recovered with strong linkage, but important study outputs are undercaptured: genotype data are mostly pushed to file-level objects, analytical summaries are limited to a few representative LD rows, and several metadata fields are noisy or misassigned.

## Coverage Assessment
Coverage is good for the accession roster actually present in the supplemental PED files: 86 biological materials, 86 observation units, and 86 sex observations matching the T52 and B34 populations. Coverage is weaker for the broader study outputs described in the ingest evidence, including the combined BT68 analysis results, GWAS-significant SNP results, haplotypic Sanger alignments/trees, divergence estimates, and external archive links such as SRA PRJNA276056 and Dryad contents.

## Entity Linkage Assessment
Linkage is a strength for the recovered accession layer. Each observation links to both an observation unit and biological material, and observation units link back to the relevant PED files. The main weakness is structural collapse: the same `_DNA` identifier is reused as biological material and observation unit, with no explicit sample layer despite possible DNA-extract semantics. Summary-level SNP-pair outputs are kept separate, which is appropriate, but they are not linked to richer study entities beyond the source file and variable.

## Evidence Alignment Assessment
Alignment to evidence is mixed but mostly sound. The run reflects the main study design from the ingest text and supplemental PLINK files: two Populus species, known sex, and accession-level GWAS inputs. It also appropriately avoids exploding millions of SNP genotypes into MIAPPE observations. However, it omits several evidence-backed outputs available in the study and local staged files, and some metadata assignments appear wrong or overgeneralized, such as person affiliations and repeated organism/species arrays in study metadata.

## Filled Keys Interpretation
- `biological_materials` and `observation_units` capture the 52 T52 and 34 B34 accessions from PED files.
- `observations` are almost entirely accession-level sex calls parsed from PED sex/phenotype codes.
- `data_files` sensibly preserve very large PLINK genotype matrices at file level instead of forcing row expansion.
- `analytical_summaries` are present, but only as a tiny sample of the LD workbook rather than a fuller recovery of study summaries.
- `study_metadata` captures the study as resequencing plus GWAS, but some fields are noisy or overexpanded.

## Empty Keys Interpretation
- `samples` is empty because no separate sample table or explicit sample IDs were recovered from the PED-based evidence.
- `experimental_design` is empty even though the ingest evidence clearly describes three association populations and a case-control GWAS design.

## Strengths
- Correct study type: accession-level genomics/GWAS rather than a field phenotyping trial.
- Strong one-to-one recovery of 86 biological materials, 86 observation units, and 86 linked sex observations.
- Observation linkage is complete for recovered observations: obs unit and biological material IDs are populated throughout.
- Large genotype matrices are represented as data files, which is appropriate for million-marker PED/MAP inputs.
- Analytical summary rows from the LD workbook are kept as summaries rather than misfiled as accession observations.

## Weaknesses
- Only sex is materialized as row-level observations; the main genomic/GWAS outputs are largely not modeled beyond file placeholders.
- Analytical summaries are too thin: 4 representative LD rows do not adequately represent the study's summary outputs.
- Dryad/Sanger alignment and tree files present in the run directory are not represented in `data_files` or summaries.
- `experimental_design` is missing despite clear evidence for T52, B34, and BT68 populations and GWAS setup.
- Person/contact metadata are unreliable, with affiliations appearing mismatched to the actual authors.
- Study metadata overexpands organism/genus/species into long duplicate arrays rather than concise study-level descriptors.
- Environment encoding is malformed: one compound object is followed by several null-valued environment entries.

## Likely Correct Empties
- `samples`: no explicit sample namespace is evidenced beyond accession IDs in the PED files, so zero samples can be acceptable here.
- `sample_linked_observations`: appropriate if the study is modeled directly at accession level without a separate sample layer.

## Suspicious Or Broken Patterns
- `_DNA` accession IDs are reused as both biological materials and observation units, which may mask a distinct DNA-extract sample layer.
- `study_metadata.organism`, `genus`, and `species` are repeated per accession instead of summarized cleanly.
- `persons` appear misassigned: affiliations and roles do not line up well with the paper metadata.
- `environment` mixes one populated bundle with five null placeholder entries.
- Only 4 analytical summary rows were emitted from a 193757-row LD workbook.
- No data-file objects were created for the local Sanger FASTA/tree files or other Dryad-derived outputs mentioned in the ingest evidence.
- Main GWAS findings from the paper text, such as 623/650 sex-associated SNPs and X-Y divergence estimates, are not captured as analytical summaries.

## Next Steps
- Add explicit experimental-design objects for T52, B34, and BT68 populations.
- Ingest additional data files already present locally, especially Sanger FASTA/NWK outputs and archive references.
- Promote key study-level results into analytical summaries: significant SNP counts, sex-linked region size, XY inference, and divergence estimates.
- Revisit whether `_DNA` identifiers should generate a separate sample layer distinct from accession observation units.
- Clean up metadata normalization for persons, contact institution, environment, and study-level organism fields.
