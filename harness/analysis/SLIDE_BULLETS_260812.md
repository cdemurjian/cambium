# Slide Bullets + Real Examples — 2026-08-12

Additions to the 20-slide outline. Every number and quote below is from the actual
corpus (23 studies, extracted 2026-08-06); nothing here is illustrative-only.
Companion: `CORPUS_REVIEW_INDEX_260812.md` (where each study's output lives).

**Headline corpus figures, verified:**

| | |
|---|---|
| Studies extracted | **23** |
| Biological materials | **7,855** |
| Observation units | **11,703** |
| Samples | **13,559** |
| Observations | **168,772** |
| Observed variables | **494** |
| Referential integrity | **0 unlinked, 0 dangling** |
| Data-yielding / honest-zero | **14 / 9** |
| Taxonomy resolved | 13,397 / 15,569 materials (86%) |

⚠️ **Do not sum capped counts into a headline.** 8 studies hit the 10,000-row escape
clause; those counts are sampled enumerations, not true totals. The 168,772 figure is
honest as "rows emitted", **not** as "rows that exist in the literature".

---

## Slide 6 — Manual curation doesn't scale

Add the other half of the argument: it isn't only slow, it's *unauditable*.

- A curator reading suarez-gonzalez-2016 faces **21,941,510 genotype calls** across
  118 individuals × 185,945 markers. Nobody transcribes that. The question was never
  "how long" — it's "what do you do instead", and the honest answer has always been
  "record a summary and move on".
- The pipeline's answer is written down: *"85 markers were sampled at even intervals
  across the .map file (spanning all 19 chromosomes) and enumerated for all 118
  individuals, giving 10,030 observations rows. The full matrix remains in the
  data_files row."*
- That's the real contrast for this slide — not speed, but **a sampling decision that
  is stated, reproducible, and points at the source** versus one made silently in
  someone's head.

## Slide 10 — Why not just an LLM

Use a real failure, not a synthetic one. Two from this corpus:

- **Third-party data looks like study data.** jordan-2017's staged files include
  `population.txt`, `study.txt`, `association.txt` — 33,000 Arabidopsis gene IDs from
  the *goatools* package. The study is *Eucalyptus microcarpa*. A naive reader ingests
  Arabidopsis into a Eucalyptus study. Same for guerra-2019, which carries **mouse and
  human cytoband files** in a *Populus* paper.
- **The count in the narrative is not the count in the data.** mckown-2018's text says
  3,842 ramets; the only per-individual table yields 2,757. An LLM asked "how many
  observation units?" answers 3,842 and is wrong in a way nothing downstream can detect.

## Slide 11 — {tool name}

Still needs a name. Structure to show: **four phases, each using the tool that suits it**
— deterministic parsing where the answer is mechanical, LLMs where it's interpretive,
ontology matching where a curated vocabulary already exists, deterministic assembly to
put it back together.

## Slide 12 — Phase 1: Ingest

- Multi-channel OA acquisition: CrossRef → Unpaywall (`oa_locations` ranked) → Europe
  PMC (`fullTextXML` + supplements) → publisher links → repository resolvers (Dryad
  v2/OAuth, Zenodo, Figshare, SRA runinfo, GitHub, ORNL).
- Corpus file recovery went **34% → 71%** against hand-staged ground truth.
- Worth saying out loud: **acquisition is the binding constraint, not extraction.**
  2 of 23 studies (wieghill-2018, shu-2024) yield nothing because no data file was ever
  retrievable — publisher landing pages only. 9 more studies pull zero files and aren't
  in the corpus at all, most of them Wiley-locked.

## Slide 13 — Phase 2: LLM Extract

- Pass 1 (manuscript → study-level MIAPPE) is a constrained API call with a Pydantic
  schema. Pass 2 (supplements → samples × obs units × observations) is an **agentic
  harness** with filesystem access.
- The distinction matters and is demonstrable: for jordan-2017 the deterministic
  summarizer surfaced **one** table, but the harness read into the `.vcf.gz` directly
  and recovered **580 real sample IDs** (`EWN01`, `EWN03`…). A summary-only pipeline
  would have found nothing.

## Slide 14 — Protecting from hallucinations ★ strongest slide

Four verbatim examples, escalating. All from `linkage_notes` / `unresolved_questions`
that ship inside the output.

1. **Refusing to invent rows** — wieghill-2018:
   > *"The narrative cites 882 genotypes (SNP/GWAS dataset) and 851 unique clones
   > (metabolomics), but no per-individual roster is present in any retrieved file.
   > Per the fabrication-prohibition rule, 0 biological_materials rows are emitted
   > rather than synthesizing placeholder IDs."*

2. **Refusing to coerce a missing value into a real one** — piot-2020:
   > *"Cells marked 'N.D.' (not determined) … were skipped rather than emitted as zero
   > or null-valued rows, since 'N.D.' indicates the comparison study did not report
   > that category, not that the count is zero."*

3. **Reporting its own shortfall with a number** — mckown-2018:
   > *"F5-counts: expected 3842 total observation units; enumerated 2757; gap=1085"*

4. **Reconciling a discrepancy instead of hiding it** — resende-2017 emitted 866
   materials against an expected 856:
   > *"The extra 10 are the founder parents P1–P10 (male=female=0), which are real
   > biological materials in the pedigree but are not planted/measured in this trial;
   > the 856 progeny match the expected count exactly."*

**The line for the talk:** a system that reports being 1,085 short is making a far
stronger claim about itself than one that reports the round number from the abstract.

Same discipline in the deterministic layer: taxonomy is left **null** for resende
(interspecific hybrid), geraldes-2014 and mckown-2017 (two focal species) rather than
stamping one taxid across rows the study never assigned to one species.

## Slide 15 — Phase 3: NER

**Correct the numbers before presenting.** The deck says "39k terms across ENVO, PATO,
PO, CO, UO". What the pipeline actually loads:

| label | file | terms |
|---|---|--:|
| ENV_TERM | envo_expanded | 13,060 |
| PLANT_STRUCTURE | po_expanded | 7,028 |
| CROP_TRAIT | crop_traits_simple | 6,289 |
| TRAIT_QUALITY | pato_expanded | 2,804 |
| UNIT | uo_expanded | 1,002 |
| | **total** | **30,183** |

Also: the crop-trait source is `to.obo` — **Trait Ontology (TO)**, not Crop Ontology.

## Slide 16 — Phase 4: Assembly

- 36 deterministic post-processing steps. Good concrete one: taxonomy backfill resolves
  86% of materials from a local lookup, and **declines the remaining 14% on purpose**.
- Provenance is per-row, not per-study: every biological material carries
  `source_file` / `source_sheet` / `row_number`.

## Slide 17 — Outputs ★ now unblocked

Lead with the split, not the totals — the split is the actual finding:

- **14 of 23 studies yield per-individual rows; 9 do not.** That ~60% is not an error
  rate. It is a property of what publishers' supplements contain, and it is the single
  most useful number in the talk for anyone planning a curation effort.
- The 9 zeros still produce study metadata, observed variables and analytical summaries
  — 490 analytical rows for tuskan-2018, 732 for zhang-2019 — plus a written reason.
- Spread is enormous: **1 to 1,381 materials**, **0 to 38,799 observations** per study.
  A single "average study" number would misrepresent every study in the corpus.
- Engineering result worth one line: the NER vector stage went **299 MB → 1.8 MB** on
  mckown-2018 and **97 MB → 7 MB** on mckown-2017, entirely by de-duplicating a term
  list — nothing discarded.

## Slide 18 — Gold standard evaluation ⚠️ NOT READY

Do not present precision/recall from `evaluate.py` as-is:
- `observation_units` can never score — `CONTENT_KEYS` names fields absent from every
  gold row, so with `ROW_ALIGN_THRESHOLD = 0.5` nothing aligns.
- Gold `observed_variables` are ISA-Tab *protocol parameters*, identical across four
  unrelated studies — 0.000 by construction.
- All 7 gold files are `annotator: isa_tab_derived`. **No curator has signed off.**

Either fix those and get sign-off on 2–3 studies, or reframe as *"agreement analysis
against auto-derived reference data"* with the limits stated on the slide.

## Slide 19 — Enhancing the curation process

Show the actual artifact a curator receives, and be explicit that **the open questions
are the deliverable**, not a defect: 86 `unresolved_questions` and 988 `linkage_notes`
across 23 studies — a worklist of exactly what a human still needs to decide.

## Slide 20 — Meta-analysis in action

Still needs the samplesheet exporter (unbuilt). The corpus can support it: SRA runinfo
is already threaded (run ↔ BioProject ↔ BioSample), and jordan-2017 / resende-2017 /
bezemer-2016 carry genotype-linked accessions.

---

## What still blocks the deck

| # | Blocker | Effort |
|---|---|---|
| 1 | **Tool name** (slide 11) | a decision |
| 2 | **Samplesheet exporter** (slide 20) | new code |
| 3 | **Curator handoff artifact** (slide 19) | new code |
| 4 | **Gold evaluation** (slide 18) | fix + curator sign-off, or reframe |
| 5 | Ontology count + TO-vs-CO correction (slide 15) | edit the slide |
