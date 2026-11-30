# Controlled re-score — mckown-2018 (post skeleton-drops fix)

Denominator source: `completeness_mckown-2018.md` (original review), same 94-field MIAPPE
checklist, same C+W+M = 63 source-supported-fields denominator.

Before: `skeleton_backup_pre_dropfix/mckown-2018_260806_o5.json`
After: `outputs/mckown-2018_260806_o5/mckown-2018_skeleton.json`

## 1. Diff summary (jq, whole-file, per top-level section)

Row counts identical in every section (biological_materials 1287, observed_variables 6,
samples 2757, observation_units 2757, etc.). A full `jq -S` diff of every top-level section
except `biological_materials` and `observed_variables` produced **0 diff lines** — nothing
else in the record changed. `samples` and `observation_units` are byte-identical before/after
(the task brief flagged "obsunit-path samples" as a possible change category, but for this
study the fix touched nothing there).

**`observed_variables`** (6 rows): new keys `traitName`, `methodAccessionNumber`,
`scaleAccessionNumber`, `traitAccessionNumber` appeared on all 6 rows; previously-null
`methodName`, `methodDesc`, `scaleName`, `traitEntity`, `traitCharacteristic` are now populated
on all 6 rows. The 3 new accession-number fields stayed `null` on all 6 rows (no ontology
accessions exist in source — correctly left empty). Stripping exactly these 9 keys from both
files and re-diffing yields **0 diff lines** — nothing else on any OV row moved.

**`biological_materials`** (1287 rows): new keys `materialSourceLatitude`,
`materialSourceLongitude`, `materialSourceAltitude` appeared on all 1287 rows.
`materialSourceLatitude` populated on all 1287; `materialSourceLongitude` populated on 1284
(null on exactly the 3 genotypes with `NA` longitude in Table S1: KTMA-12-1, KTMA-12-4,
KTMC-12-3 — matches the original review's known edge case exactly); `materialSourceAltitude`
is `null` on all 1287 (no altitude data anywhere in source — correctly left empty, unchanged
from before). The pre-existing `latitude`/`longitude`/`altitude` keys (the *biological material*
coordinate fields, a distinct MIAPPE field from *material source* coordinates) remain null on
all rows, unchanged. Stripping the 3 new keys from both files and re-diffing yields
**0 diff lines** — nothing else on any BM row moved.

## 2. Field-level mapping to the MIAPPE checklist

- **Observed Variable section** (16 checklist fields; original review: 2 C / 6 M / 8 L).
  The 6 fields the original review listed as MISSED are exactly the 6 that got populated:
  `traitName`, `traitEntity`, `traitCharacteristic`, `methodName`, `methodDesc`, `scaleName`.
  The 3 newly-appeared accession keys map to `variableAccNumber`-family checklist fields that
  were already counted L (legit-empty) and remain L (still null, still unsupported by source).
- **Biological Material section** (23 checklist fields; original review: 9 C / 2 M / 12 L).
  The 2 fields flagged MISSED were exactly `materialSourceLatitude`/`materialSourceLongitude`.
  `materialSourceAltitude` was already bucketed under the 12 L (no source altitude data) and
  stays L.

So exactly **8 fields** move from MISSED to a new verdict: 6 in Observed Variable, 2 in
Biological Material. No other field in the 63-field denominator is touched.

## 3. Verification against source

### Observed variables (all 6 rows checked, all newly-populated fields)

`bud_break_JD` — verified against `input_pdfs/mckown-2018.pdf` p.302 (PDF page 3), "Field
assessments of bud-break": *"Spring bud-break in the field was identified as the emergence of
leaf tips from the terminal bud of individual trees during early spring months and recorded
using Julian number days (JD)."*
- `traitName` "Bud-break phenology" — accurate label. CORRECT.
- `methodName` "Field scoring of bud-break (emergence of leaf tips from the terminal bud)" —
  matches the sentence closely. CORRECT.
- `methodDesc` — accurately describes JD scoring at the two gardens and correctly notes Table
  S5 only carries genotype-class means, not per-ramet dates (matches source-file reality).
  CORRECT.
- `scaleName` "Julian day (JD)" — matches "Julian number days (JD)". CORRECT.
- `traitEntity` "terminal bud (bud/meristem)" — matches "terminal bud". CORRECT.
- `traitCharacteristic` "timing of bud-break / phenological date" — accurate. CORRECT.
- All 6 values are also stored verbatim in the row's own `sources.supplemental` block (an
  earlier extraction stage already produced them correctly) — the fix is a passthrough of an
  already-correct value into the top-level field, exactly as the original review's §2/§5
  diagnosis predicted ("alignment-merge drop").

`source_latitude` / `source_longitude` — verified against the xlsx workbook, sheet `S1`,
header row: `Tree genotype | Latitude (°N) | Longitude (°W) | Collection | Agassiz, BC |
Totem Field, BC`.
- `traitName` "Provenance latitude"/"Provenance longitude" — accurate. CORRECT.
- `methodName` "Recorded collection coordinates of the wild source tree" — accurate given S1's
  framing (columns are per-accession collection coordinates). CORRECT.
- `methodDesc` — correctly references Table S1 and, for longitude, correctly describes the
  sign flip from S1's positive-degrees-West convention to negative-decimal (ISO 6709), which
  the original review had already spot-checked as correct. CORRECT.
- `scaleName` "decimal degrees (°N)" / "decimal degrees (ISO 6709, negative = West)" — matches
  S1 header semantics exactly. CORRECT.
- `traitEntity` "whole plant (source tree)", `traitCharacteristic` "geographic
  latitude"/"geographic longitude" — accurate, reasonable characterizations. CORRECT.

`site_daily_temp_max` / `_mean` / `_min` — verified against p.302: *"Daily minimum, maximum
and mean temperatures (°C) extracted for Totem Field (2009–2011) and Agassiz (2011–2013)
using publicly available historical weather records (Table S2) from the Government of Canada
... and Weather Underground..."*
- `traitName` "Air temperature" — accurate. CORRECT.
- `methodName` "Government of Canada historical weather records" — matches one of the two
  cited sources; the paper also cites Weather Underground, which is omitted (same minor
  omission the original review already noted for this field pre-fix, not a new defect).
  CORRECT (with the pre-existing incompleteness carried over unchanged).
- `methodDesc`, `scaleName` "°C", `traitEntity` "experimental site (ambient air)",
  `traitCharacteristic` "{max/mean/min} daily air temperature" — all accurate against source
  and the S2 sheet. CORRECT.

**Result: 6/6 observed-variable rows, all newly-populated fields, verified CORRECT.**

### Biological material provenance coordinates (18 rows checked against Table S1, row-by-row)

Random sample of 15 genotypes (Python `random.seed(42)` over the full 1287-row S1 sheet) plus
the 3 known `NA`-longitude edge-case genotypes (KTMA-12-1, KTMA-12-4, KTMC-12-3):

| genotype | S1 lat / lon | record materialSourceLat / Lon | match |
|---|---|---|---|
| BESC-36 | 46.10369 / 122.8843 | 46.1037 / -122.8843 | yes |
| BESC-47 | 46.10056 / 122.8772 | 46.1006 / -122.8772 | yes |
| BESC-51 | 46.09851 / 122.8763 | 46.0985 / -122.8763 | yes |
| BESC-173 | 47.07846 / 122.1994 | 47.0785 / -122.1994 | yes |
| BESC-186 | 47.08511 / 122.2064 | 47.0851 / -122.2064 | yes |
| BESC-205 | 47.09515 / 122.2185 | 47.0951 / -122.2185 | yes (±0.0001° float-rounding, immaterial) |
| BESC-226 | 47.09836 / 122.1935 | 47.0984 / -122.1935 | yes |
| BESC-287 | 47.84608 / 121.9692 | 47.8461 / -121.9692 | yes |
| BESC-463 | 48.51888 / 122.0534 | 48.5189 / -122.0534 | yes |
| BESC-805 | 47.078 / 122.2027 | 47.078 / -122.2027 | yes |
| BESC-850 | 47.04639 / 122.2024 | 47.0464 / -122.2024 | yes |
| BLCG-28-1 | 49.83333 / 125.1833 | 49.8333 / -125.1833 | yes |
| GW-9965 | 45.95 / 122.8167 | 45.95 / -122.8167 | yes |
| NHTB-27-1 | 49.96667 / 121.8167 | 49.9667 / -121.8167 | yes |
| SLMB-28-3 | 50.21667 / 125.8167 | 50.2167 / -125.8167 | yes |
| KTMA-12-1 | lat only, lon=NA | 49.1 / null | yes |
| KTMA-12-4 | lat only, lon=NA | 49.1 / null | yes |
| KTMC-12-3 | lat only, lon=NA | 49.1 / null | yes |

All values round to 4 dp correctly and longitude is correctly negated (S1 stores positive
°W). Aggregate check: `materialSourceLatitude` non-null on 1287/1287; `materialSourceLongitude`
non-null on 1284/1287 (exactly matching the 3 known NA-longitude genotypes);
`materialSourceAltitude` null on 1287/1287 (correctly, no altitude source exists — matches
the original review's UQ5 finding).

**Result: 18/18 checked biological-material provenance rows verified CORRECT.**

## 4. Regression check

- Diffing `biological_materials` and `observed_variables` with the changed keys stripped out
  produces 0 diff lines in both cases — every field that was previously populated (correctly
  or incorrectly) is byte-identical after the fix.
- All other top-level sections (`observation_units`, `samples`, `data_files`, `environment`,
  `experimental_design`, `investigation`, `linkage_notes`, `observations`, `persons`,
  `study_metadata`, `unresolved_questions`, `analytical_summaries`) are byte-identical,
  0 diff lines each.
- No previously-CORRECT field regressed to WRONG or empty. No previously-WRONG field changed
  (the two Study-section W's, the Observation-unit W, and the three Sample W's are untouched,
  consistent with the record being byte-identical outside the 9 changed keys).

## 5. Unchanged-field note (not folded into the score)

The original review's §6 "Wrong entity types" critique — that `source_latitude`/
`source_longitude` are modeled as Observed Variables at all, when they are really
material-source attributes — is a pre-existing, unchanged design classification (the OV
row's `variableId`/`variableName` did not change in this diff) and is out of scope for this
re-score per the task's instruction to keep unchanged fields at their original classification.
Flagging only for visibility, not scoring: the newly-populated `traitName`/`methodName`/etc.
values on these two rows are themselves accurate restatements of what Table S1 contains, even
though the row's entity-type choice remains debatable.

## 6. Score

| | C | W | M | L | Total | C/(C+W+M) |
|---|---|---|---|---|---|---|
| BEFORE (original review) | 36 | 8 | 19 | 31 | 94 | 36/63 = 57.1% |
| AFTER (this re-score) | 44 | 8 | 11 | 31 | 94 | 44/63 = 69.8% |

Moved MISSED → CORRECT (8 fields, all independently verified against source):
- Observed variable: `traitName`, `methodName`, `methodDesc`, `scaleName`, `traitEntity`,
  `traitCharacteristic` (all 6, on `bud_break_JD`, the section's representative row per the
  original review's own per-section sampling convention)
- Biological material: `materialSourceLatitude`, `materialSourceLongitude`

## 7. Still missing (top of original review's list, unaffected by this fix)

1. No Event section (plantings 2008/2009–2010, Dec-2012 cutting collection, chamber plantings)
   — still absent.
2. Environment section still misuses site/site-year metrics as constants; chamber environment
   (72% RH, PPFD, 24h light, substrate mix) still absent from the whole record.
3. Sample section is still a synthetic 1:1 OU copy (2757 rows, PO:0000003 "whole plant");
   the real physical samples (stem cuttings, leaf DNA) are still unrepresented.

## 8. Verdict

The fix delivered exactly what it promised and nothing more: it passed through 8
previously-dropped, already-correct values (6 observed-variable trait/method/scale fields that
existed intact in the row's own `sources.supplemental` block, and 2 biological-material
provenance-coordinate fields that existed intact in Table S1) into their proper top-level MIAPPE
fields, without touching any other field, row count, or section, and without introducing any
new errors — raising field completeness on the same 63-field denominator from 36/63 (57%) to
44/63 (70%).
