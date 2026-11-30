# guerra-2019

- Run dir: `/home/cdemu/code/ai-metadata-extraction/outputs/v2_baseline/guerra-2019_260429`
- Overall rating: `partial`

## Overall Verdict
The run correctly recognized this as a Populus trichocarpa common-garden clonal trial paired with exome resequencing and GWAS, and it used analytical summaries appropriately for the supplement tables. Recovery of core MIAPPE entities is weak: observation units, samples, observations, and experimental design are missing despite clear evidence in the ingest text.

## Coverage Assessment
Study-level metadata is fairly rich and the GWAS summary supplements were converted into data_files and analytical_summaries well. However, core MIAPPE object recovery is incomplete for a field phenotyping study: the ingest describes 461 clones from 101 provenances in a 3-block clonal trial, plus leaf DNA and wood-core sampling, but the skeleton has only one generic biological material, no observation units, no sample layer, no experimental design object, and only 18 observed variables instead of the 20 traits named in Table 1 and the abstract.

## Entity Linkage Assessment
Linkage is weak overall. Analytical summaries are correctly left unlinked to MIAPPE observations because the local supplement tables are summary GWAS outputs, but the run did not recover the upstream entity structure those summaries derive from. There are no observation-unit IDs, no sample IDs, no observation rows, and no links from variables to the clonal trial entities described in the paper.

## Evidence Alignment Assessment
Alignment is mixed. The high-level study description, field setting, and GWAS framing match the ingest evidence well, and the decision to store supplement rows as analytical summaries is evidence-consistent. But several extracted details are under-modeled or misaligned with the paper: only one biological material stands in for 461 clones, trial coordinates are reused as biological material coordinates, two study traits are missing from observed_variables, and persons are incomplete versus the author list in the ingest.

## Filled Keys Interpretation
- investigation and study_metadata capture the paper as a field common-garden GWAS study on 461 P. trichocarpa clones.
- biological_materials contains only a single generic record, so biological material recovery is minimal rather than panel-level.
- environment is reasonably supported by the ingest text: spacing, soil, irrigation, fertilizer, and sampling ages.
- observed_variables partially recover the trait set, but not all reported traits.
- data_files and analytical_summaries are the strongest part of the run and fit the local supplements well.
- linkage_notes and unresolved_questions show the extractor understood that the supplements are summary-only.

## Empty Keys Interpretation
- observation_units empty looks wrong because the ingest explicitly describes individual ramets/clones in a 3-block field trial.
- samples empty looks wrong because the ingest explicitly mentions leaf DNA material and wood cores.
- observations empty is understandable for the local supplemental files because no clone-level phenotype matrix is present.
- experimental_design empty looks wrong because randomized blocks, ramets per block, and spacing are clearly stated in the ingest.

## Strengths
- Study type was identified correctly as clonal field phenotyping plus exome-genotyping GWAS.
- Analytical summaries were used instead of forcing GWAS tables into MIAPPE observations.
- Data files are described concretely with sheets, columns, and summary-only notes.
- Environmental context and trial description are supported by ingest evidence.
- Linkage notes clearly explain why supplement rows cannot become row-level observations.

## Weaknesses
- No observation units were recovered despite explicit evidence for 461 clones/ramets in blocks.
- No sample layer was recovered despite explicit leaf DNA and wood-core sampling.
- Experimental design was left empty even though the paper gives block structure and spacing.
- Biological materials are collapsed into one generic record, losing clone/provenance structure.
- Observed variables are incomplete: only 18 were extracted though the study reports 20 traits.
- Entity linkage is effectively absent because no MIAPPE entities exist downstream of study metadata.

## Likely Correct Empties
- observations: the local supplement bundle contains GWAS summaries and top-hit tables, not clone-level phenotype rows.
- sample-linked observations: not expected from these summary GWAS tables alone.
- obsunit-linked observations: not expected from these summary GWAS tables alone.

## Suspicious Or Broken Patterns
- observed_variables is missing at least Wood lignin and Leaf δ15N, both named in the ingest and trait lists.
- biological_material BM_001 uses the Davis trial location as the material location, which conflates planting site with provenance/source material.
- Only one biological material record represents 461 clones from 101 provenances, which is overgeneralized.
- persons contains 7 records although the ingest author list has 11 names.
- experimental design details were put into study_metadata text fields but not recovered as structured entities.
- Zero observation_units and zero samples appear to reflect extraction failure, not true absence in the study.

## Next Steps
- Recover at least abstract observation-unit entities for the clonal trial: clone, ramet, block, and panel counts.
- Add sample entities for leaf DNA material and wood cores, even if no per-sample IDs are available.
- Populate experimental_design from the ingest text: randomized block design, 3 blocks, 1 ramet per clone per block, 1.83 x 1.83 m spacing.
- Restore the full 20-trait observed variable set, including Wood lignin and Leaf δ15N.
- Represent biological materials at a less collapsed level, ideally clone/provenance panel rather than one generic record.
- Link analytical summaries back to the study-level trait and trial entities, even when row-level observations are unavailable.
