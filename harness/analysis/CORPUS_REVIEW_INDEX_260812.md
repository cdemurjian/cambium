# Corpus Review Index — 2026-08-12

Every extracted study, where its output lives, and what to look at. Generated from
the skeletons themselves, not transcribed by hand.

**23 studies** · 7,855 biological materials ·
11,703 observation units · 168,772 observations ·
494 observed variables

**Referential integrity across the whole corpus: 0 unlinked, 0 dangling.**

Model: Opus 5 for the 14 data-yielding studies, Sonnet 5 for the honest-zeros
(every model produced identical structure there, so re-running bought nothing).

---

## How to review one study

```bash
D=outputs/<dir>                 # from the tables below
jq '.study_metadata' $D/*_skeleton.json           # 51 MIAPPE study fields
jq '.biological_materials[0:3]' $D/*_skeleton.json
jq '.unresolved_questions' $D/*_skeleton.json     # what it could NOT resolve
jq '.linkage_notes' $D/*_skeleton.json            # why counts are what they are
uv run python -c "import json,glob;from harness.pipeline.runner import format_review;\
  print(format_review('x', json.load(open(glob.glob('$D/*_skeleton.json')[0]))))"
```

Read `unresolved_questions` and `linkage_notes` **first**. They are where the system
says what it could not do, and they are the most reviewable part of the output —
86 open questions and 988 linkage notes across the corpus.

---

## A. Data-yielding studies (14) — per-individual rows extracted

| study | model | BM | OU | samples | OV | observations | taxid | capped | run dir |
|---|---|--:|--:|--:|--:|--:|:--:|:--:|---|
| mckown-2013 | opus-5 | 461 | 461 | 461 | 101 | 38,799 | 461/461 | — | `outputs/mckown-2013_260806_o5` |
| evans-2014 | opus-5 | 1,062 | 3,127 | 3,668 | 25 | 23,262 | 1062/1062 | observations | `outputs/evans-2014_260806_o5` |
| suarez-gonzalez-2016 | opus-5 | 118 | 118 | 118 | 14 | 14,298 | 118/118 | observations | `outputs/suarez-gonzalez-2016_260806_o5` |
| resende-2017 | opus-5 | 866 | 893 | 2,480 | 11 | 12,552 | 0/866 | observations | `outputs/resende-2017_260806_o5` |
| mckown-2017 | opus-5 | 1,381 | 1,381 | 1,381 | 131 | 10,950 | 1378/1381 | — | `outputs/mckown-2017_260806_o5` |
| geraldes-2014 | opus-5 | 434 | 434 | 434 | 3 | 9,982 | 434/434 | observations | `outputs/geraldes-2014_260806_o5` |
| geraldes-2011 | opus-5 | 20 | 20 | 20 | 11 | 9,980 | 20/20 | observations | `outputs/geraldes-2011_260806_o5` |
| geraldes-2015 | opus-5 | 86 | 86 | 86 | 5 | 9,966 | 86/86 | observations | `outputs/geraldes-2015_260806_o5` |
| geraldes-2013 | opus-5 | 72 | 79 | 72 | 13 | 9,936 | 72/72 | observations | `outputs/geraldes-2013_260806_o5` |
| jordan-2017 | opus-5 | 580 | 607 | 580 | 5 | 9,860 | 580/580 | observations | `outputs/jordan-2017_260806_o5` |
| mostert-o-neill-2020 | opus-5 | 595 | 827 | 595 | 19 | 9,803 | 595/595 | observations | `outputs/mostert-o-neill-2020_260806_o5` |
| bezemer-2016 | opus-5 | 616 | 626 | 616 | 18 | 6,011 | 616/616 | — | `outputs/bezemer-2016_260806_o5` |
| mckown-2018 | opus-5 | 1,287 | 2,757 | 2,757 | 6 | 2,571 | 1287/1287 | — | `outputs/mckown-2018_260806_o5` |
| flores-renteria-2021 | opus-5 | 268 | 268 | 268 | 15 | 802 | 268/268 | — | `outputs/flores-renteria-2021_260806_o5` |

## B. Honest-zero studies (9) — no per-individual table in the supplements

Not failures. Each emits study metadata, observed variables and analytical summaries,
and records **why** no rows could be grounded. These are the best examples of the
no-fabrication discipline.

| study | model | OV | analytical | open Qs | run dir |
|---|---|--:|--:|--:|---|
| nagle-2023-regeneration | opus-5 | 24 | 1,000 | 4 | `outputs/nagle-2023-regeneration_260806_o5` |
| zhang-2019 | sonnet-5 | 7 | 732 | 1 | `outputs/zhang-2019_260806` |
| nagle-2023-rooting | sonnet-5 | 39 | 510 | 1 | `outputs/nagle-2023-rooting_260806` |
| tuskan-2018 | sonnet-5 | 4 | 490 | 1 | `outputs/tuskan-2018_260806` |
| guerra-2019 | opus-5 | 21 | 389 | 3 | `outputs/guerra-2019_260806_o5` |
| piot-2020 | sonnet-5 | 5 | 146 | 1 | `outputs/piot-2020_260806` |
| shu-2024 | sonnet-5 | 4 | 0 | 2 | `outputs/shu-2024_260806` |
| wieghill-2018 | sonnet-5 | 7 | 0 | 2 | `outputs/wieghill-2018_260806` |
| zhang-2018 | sonnet-5 | 6 | 0 | 2 | `outputs/zhang-2018_260806` |

---

## C. Highest-value reviews, in order

If you only look at a few:

1. **`outputs/mckown-2013_260806_o5`** — 461 materials, 38,799 observations, 101 OVs.
   The richest extraction in the corpus.
2. **`outputs/mckown-2018_260806_o5`** — the honesty showcase. 1,287 materials but only
   **2 samples**, because bud-break is scored non-destructively; and a linkage note
   reading *"expected 3842 total observation units; enumerated 1470; gap=2372"*.
3. **`outputs/resende-2017_260806_o5`** — the `.txt` fix. Every row traces to
   `Pedigree_data.txt` / `Phenotypic_data.txt`, which the pipeline could not read at all
   before 2026-08-06. Real traits: DBH, wood density, pulp yield, MAI.
4. **`outputs/piot-2020_260806`** — honest zero with the cleanest refusal note:
   *"Cells marked 'N.D.' were skipped rather than emitted as zero or null-value."*
5. **`outputs/evans-2014_260806_o5`** vs **`_s5`** — same upstream, different harness
   model. 23,262 vs 9,252 observations, 0 unlinked in both.

## D. Known gaps to have in mind while reviewing

- **Taxonomy is null by design in 3 places** — resende (interspecific hybrid),
  geraldes-2014 and mckown-2017 (two focal species). Refusing is correct; stamping one
  taxid across a hybrid would invent provenance.
- **`capped` column** = the 10,000-row too-large escape clause fired. The count is a
  sampled enumeration, not the study's true size; the real total is in `linkage_notes`.
  **Do not sum capped counts into a headline figure.**
- **wieghill-2018 and shu-2024 have no data files at all** — their staged trees are
  publisher landing-page HTML only. They are zero because acquisition found nothing,
  not because extraction failed. Different root cause from the other 7 zeros.
- **`gonzalez-2016` is excluded** — same DOI and title as suarez-gonzalez-2016.
- **Observed-variable names can be under-specific** — nagle-2023-rooting has four rows
  named "PCs of root area and LRL groups" with distinct `variableId`s. Count
  `variableId`, not `variableName`.
