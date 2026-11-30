# evans-2014

- Run dir: `/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/evans-2014_260429`
- Overall rating: `good`

## Overall Verdict
Strong extraction for a population-genomics/common-garden study. All primary MIAPPE sections are populated, linkage is comprehensive (all 4,761 observations cross-linked to observation units and biological materials), and supplemental file evidence is well-structured. Main gaps are missing environment and experimental_design objects and several noisy metadata patterns.

## Coverage Assessment
The paper is a resequencing and common-garden phenotyping study: 544 wild Populus trichocarpa genotypes clonally replicated in three plantations, with phenotype BLUPs for bud flush, bud set, and height, plus GWAS/selection-scan summaries. The skeleton captures the core MIAPPE layer well: 544 biological materials, 529 genotype-level observation units, 9 observed variables (3 traits × 3 plantations), 4,761 observations, 5 data files, and 9 analytical summaries. Coverage is weaker for environment (three plantations are not represented) and experimental design (randomized block clonal design is not captured as a dedicated object).

## Entity Linkage Assessment
Linkage is a clear strength. All 4,761 observations link to both an observation unit and biological material, with source_file/sheet/row provenance on every record. Genomic summary sheets (GWAS, selection scans) are correctly filed as data_files rather than forcing spurious MIAPPE observation rows. The 15-genotype mismatch between ST1 and the BLUP phenotype table is documented in linkage_notes. The one gap is that `linkedObservationUnitIds` is empty on all 9 observed_variables despite each having hundreds of observations.

## Evidence Alignment Assessment
Overall alignment is good. Study type, organism, three-garden phenotyping, BLUP-based variables, and Qst summary statistics all match the paper and supplements. Supplemental workbook content is more reliably extracted than article-level metadata — person roles appear inferred, country/site metadata simplified, and some study-level fields contain repeated organism arrays rather than concise values.

## Filled Keys Interpretation
- `biological_materials`: Well-grounded in Supplementary Table 1 provenance rows for 544 resequenced genotypes.
- `observation_units`: Appropriately model genotype-level BLUP entities rather than individual ramets.
- `observed_variables`: Correctly represent 3 traits × 3 plantations; method and scale descriptions present.
- `observations`: Phenotype BLUP values, not misfiled GWAS or selection statistics.
- `data_files`: Correctly represent genotype-level and summary-only supplements.
- `analytical_summaries`: Properly holds Qst outputs with 95% CI context (9 entries).
- `linkage_notes`: 5 notes including the 544-to-529 genotype mismatch — well-formed.
- `unresolved_questions`: 3 legitimate questions documented.
- `persons`: 7 records present but incomplete (5 of 12 CrossRef authors missing).

## Empty Keys Interpretation
- `samples`: Correctly empty — extraction layer is genotype-level phenotypes, no physical sample records.
- `environment`: Looks like a gap — three plantation environments are central to the study and evidenced.
- `experimental_design`: Looks like a gap — the paper explicitly describes a clonally replicated randomized block design.

## Strengths
- All 4,761 observations link to both observation units and biological materials.
- Genomic summary outputs correctly filed as data_files/analytical_summaries, not spurious observations.
- Source file, sheet, and row provenance on every observation.
- Qst statistics extracted into analytical_summaries with confidence interval context.
- Mismatch between 544 resequenced genotypes and 529 phenotype-linked genotypes explicitly documented in linkage_notes.

## Weaknesses
- Environment objects for the three plantations are absent.
- Experimental design not populated despite clear evidence.
- `study_metadata.organism` is a 544-element repeated array — should be a single string or small unique list.
- Only 7 of 12 CrossRef authors appear in persons; 5 silently dropped.
- `linkedObservationUnitIds` empty on all 9 observed_variables.
- `ncbiTaxonomyId` null on all materials (P. trichocarpa NCBI taxid 3694 is trivially known).
- `associatedPublication` filled in study_metadata but null in investigation block.
- Ontology accession numbers absent across all trait/entity/characteristic fields.
- Float values serialized at maximum Python precision (e.g., `-0.29311303693479002`).
- 76 observations keep value `"NA"` instead of null.

## Likely Correct Empties
- `samples` — only genotype-level BLUP phenotypes extracted; no physical sample layer in supplements.
- No SNP/window-level observations created from GWAS and selection-scan summaries.

## Suspicious Or Broken Patterns
- `study_metadata.organism` and `genus` repeated 544 times as row-expanded arrays.
- Persons list drops 5 of 12 CrossRef authors with no explanation.
- 76 observations use `"NA"` as a string value rather than null.
- `locationCountry` reduced to `"US"` even though materials span US and Canada.
- `linkedObservationUnitIds` uniformly empty on observed_variables despite dense observation linkage.

## Next Steps
- Populate environment records for the three plantations (Clatskanie OR, Corvallis OR, Placerville CA).
- Populate experimental_design from the randomized block clonal common-garden description.
- Collapse `study_metadata.organism` to a unique list or single value.
- Convert NA phenotype cells to null or drop them.
- Fix `associatedPublication` in the investigation block to match study_metadata.
- Add NCBI taxid for P. trichocarpa (3694) to biological_materials.
- Round float BLUP values to a reasonable precision.
