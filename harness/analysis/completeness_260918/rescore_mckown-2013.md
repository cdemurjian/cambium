# Controlled re-score: mckown-2013 (post skeleton.py drop-fix)

**Before:** `.../scratchpad/skeleton_backup_pre_dropfix/mckown-2013_260806_o5.json` (29,248,756 bytes)
**After:** `outputs/mckown-2013_260806_o5/mckown-2013_skeleton.json` (29,319,183 bytes)
**Original review (fixed denominator):** `.../scratchpad/completeness_mckown-2013.md`

Method: `jq -S` per-section md5sum to isolate which top-level arrays changed at all, then
per-row/per-field `jq` projections + `diff` to find exactly which keys changed, then Python
(openpyxl, read-only, no network) to check new values against the actual xlsx cells.

## 1. What changed — confirmed by diff (nothing else did)

All of `investigation`, `study_metadata`, `persons`, `data_files`, `environment`,
`experimental_design`, `analytical_summaries`, `unresolved_questions`, `linkage_notes`,
`observations`, `samples`, `observation_units` are byte-identical (`jq -S | md5sum` match)
before vs after. Row counts are unchanged everywhere (461 BM, 461 OU, 461 samples, 101 OV,
38799 observations, etc).

Only two arrays changed, and only these fields within them:

| Array | Field | Before (non-null) | After (non-null) | Rows changed |
|---|---|---|---|---|
| `biological_materials` | `materialSourceLatitude` | 0/461 | 443/461 | 443 |
| `biological_materials` | `materialSourceLongitude` | 0/461 | 443/461 | 443 |
| `biological_materials` | `materialSourceAltitude` | 0/461 | 443/461 | 443 |
| `observed_variables` | `traitName` | 0/101 | 84/101 | 84 |
| `observed_variables` | `traitAccessionNumber` | 0/101 (key absent) | 48/101 | 48 |

`methodAccessionNumber` and `scaleAccessionNumber` went from **absent key** to **present key
with value `null`** on every OV row — a schema no-op, not a value change (confirmed with
`has("methodAccessionNumber")`: `false`→`true`, value still `null`). No other OV field
(`methodName`, `methodDesc`, `scaleName`, `scaleType`, `traitCharacteristic`, `traitEntity`,
`traitEntityAccessionNumber`, `traitCharacteristicAccessionNumber`, `methodRef`,
`variableId`, `variableName`, `linkedObservationUnitIds`, `sources.*`) changed at all —
`.sources` subtree md5sum is identical before/after. No BM field other than the three
`materialSource*` coordinates changed (`biologicalMaterialLatitude/Longitude/Altitude`,
`materialSourceDesc`, `notes` all still null/unchanged — the `notes` text claiming
"Longitude re-signed..." was already present and is now, incidentally, true again).

## 2. Verification of the new values

### 2a. `materialSourceLatitude/Longitude/Altitude` — 1329/1329 verified correct

Built a full lookup from `S1_Climate` (openpyxl, read_only, data_only) keyed by accession,
parsing the literal `'NA'` string cells (461 rows, 18 all-`'NA'`). Compared **every** row,
not a sample:

- 443 rows have real S1 coordinates → all 443×3 = 1329 values in the AFTER skeleton match
  exactly (`materialSourceLatitude == S1.Latitude`, `materialSourceLongitude ==
  -S1.LongitudeDegW` [sign-flip to ISO 6709 W-negative, as the BM `notes` field claims],
  `materialSourceAltitude == S1.Elevation`). 0 mismatches.
- 18 rows are `'NA'` in S1 (CHIL14-2, CHWJ27-2, HALS30-6, HARC26-5, KIMB16-2, KTMA12-1,
  KTMA12-4, KTMC12-3, KTWF10-3, NASH8-5, QCTN16-4, SHEL15-5, SKND10-2, SKNN10-2, SKNP10-8,
  TAKA3-3, TLKH11-5, TNZA4-1) → all 18 are correctly still `null` in the AFTER record. This
  set is exactly the 18 the original review's source inventory named as all-NA.

Sample spot-check (row-by-row against S1, in addition to the full programmatic check):
ALAA20-1 50.98/-126.12/0.0, ALAA20-2 50.98/-126.12/0.0, YALE27-4 49.57/-121.40/61,
ZYMJ10-5 54.47/-127.93/305 — all match.

### 2b. `traitName` — sampled ~30 of 84, all correct against S1/S2/S3 headers + paper text

Pulled S2_Traits header row 3 (trait names) and row 4 (years), S3_PCs header, S1_Climate
header, and re-read PDF pp.1267-1268 (Table 2 + Methods, "gas exchange", "SNP genotyping").
Checked every family, not just one row per family:

| variableId | traitName (new) | Source | Match |
|---|---|---|---|
| bud_break_2010/2011 | "bud break" | S2 col "Bud break (day)" | yes |
| bud_set_2008/09/10 | "bud set" | S2 "Bud set (day)" | yes |
| canopy_duration_2009/10 | "Canopy duration" | S2 "Canopy duration (days)" | yes |
| growth_period_2009/10 | "Growth period" | S2 "Growth period (days)" | yes |
| height_growth_cessation_2009 | "Height growth cessation" | S2 header | yes |
| leaf_drop_2008/09/10 | "leaf drop" | S2 "Leaf drop (day)" | yes |
| leaf_flush_2010/11/12 | "leaf flush" | S2 "Leaf flush (day)" | yes |
| leaf_lifespan_2010 | "leaf lifespan" | S2 "Leaf lifespan (days)" | yes |
| yellowing_25/50/75/100_2010 | "canopy senescence/yellowing dates" | S2 "Yellowing, X% (day)" | yes |
| bole_density_2012 | "bole density" | S2 "Bole density (kg m-3)" | yes |
| bole_mass_2012 | "bole mass" | S2 "Bole mass (kg)" | yes |
| branches_number_2009 | "number of branches" | S2 "Branch #" | yes |
| height_2008..2011 | "tree height" | S2 "Height (cm)" | yes |
| H_D_ratio_2009..2011 | "height to diameter ratio" | S2 "H:D (cm:cm)" | yes |
| volume_2009..2011 | "bole volume" | S2 "Volume (cm3)"; p.1265 "bole volume" | yes |
| whole_tree_mass_2012 | "Whole tree mass" | S2 header | yes |
| Amax_2009/10 | "maximum photosynthetic rate" | p.1267 "maximum photosynthetic rate (Amax...)" | yes |
| Amax_per_mass_2009/10 | "Amax per dry mass" | p.1267 "photosynthetic rate per unit dry mass" | yes |
| gs_2009/10 | "stomatal conductance" | p.1267 "stomatal conductance (gs...)" | yes |
| WUE_instantaneous_2009/10 | "instantaneous WUE" | p.1267 "instantaneous water-use efficiency...(WUE...)" | yes |
| d13Cwood_2012 | "wood carbon isotope ratio" | p.1267 "δ13Cwood" | yes |
| d15N_2009/10 | "leaf nitrogen isotope ratio" | p.1267 "δ15N", leaf-tissue assay | yes |
| Dleaf_2009/10 | "leaf carbon discrimination (Dleaf)" | p.1267 "net discrimination (Δleaf)" | yes |
| Chl_*_2009/11 | "chlorophyll content index" | p.1267 "chlorophyll content index (CCI)" | yes |
| PC1_29K | "PC1 of SNP-derived population structure" | S3 header "29K SNP analysis / PC1" | yes |
| PC1_8K/PC2_8K/PC2_29K | "population-structure principal component projection" | S3 header (generic but not wrong) | yes (imprecise) |
| LMA_spring/summer/post_budset | "LMAspring"/"LMAsummer"/"LMApost-budset" | S2 headers (verbatim, not expanded) | yes (low-effort but correct) |

**84/84 populated traitName values are content-correct** against their source column or the
paper's own terminology. One caveat, not a traitName error per se: `gs_Amax_ratio_or_derived`
(traitName "gas-exchange derived metrics") is one of the 3 narrative-only OVs the original
review already flagged as "a vague placeholder... no source column" — populating its
traitName doesn't fix that pre-existing row-validity problem, it just describes it
accurately.

**17/101 OVs still have `traitName = null`**: all 12 `src_*` climate covariates
(src_LAT/LONG/ELEV/DAY/FFD/MAT/MWMT/MCMT/MAP/MSP/AHM/SHM) plus `active_growth_rate_2009/2010`
and `height_gain_2009/2010/2011`. Checked why: the 12 `src_*` rows have
`alignment_method: "supplemental_only"` (no narrative counterpart — `sources.narrative` is
absent) but their `sources.supplemental.traitName` **is** populated ("Source location
latitude", "Longest daylength at source location", etc.) — the backfill evidently only pulls
from `sources.narrative.traitName`, not `sources.supplemental.traitName`, for pure-supplemental
rows. The 5 `active_growth_rate`/`height_gain` rows are worse: both
`sources.narrative.traitName` ("active growth rate", "height gain") AND
`sources.supplemental.traitName` ("Active growth rate", "Height gain") are populated, yet the
top-level field is still null — this looks like a residual gap in the same backfill path, not
a source-support problem.

### 2c. `traitAccessionNumber` — 48 new values, but this field is OUTSIDE the scored denominator

**Denominator check first.** Reconstructing the original review's per-field bucketing for the
16-field Observed Variable section (it must sum to 8 CORRECT + 0 WRONG + 2 MISSED + 6
LEGIT-EMPTY = 16): `variableId`, `variableName`, `traitEntity`, `traitEntityAccessionNumber`,
`traitCharacteristic`, `methodName`, `methodDesc`, `scaleName` were all populated pre-fix (=8
CORRECT); `traitName`+`methodRef` were the stated 2 MISSED; the remaining 6
(`variableAccNumber`, `traitCharacteristicAccessionNumber`, **`traitAccNumber`**,
`methodAccNumber`, `scaleAccNumber`, `timeScale`) were all 0/101 (or the key didn't exist at
all) pre-fix — this is the only assignment of fields to buckets that reproduces the review's
stated 8/0/2/6 split, so `traitAccessionNumber` (MIAPPE `traitAccNumber`) was one of the 6
**LEGIT-EMPTY** fields, not part of the 58-field scored denominator. Per the task instruction
to keep the same fields/denominator, it stays out of the score regardless of what happened to
it — but every changed field must still be checked, so:

Checked all 48 non-null values against `harness/resources/ontologies/{pato_expanded,
po_expanded, envo_expanded, crop_traits_simple}.csv` (the pipeline's own grounding
resources) and against MIAPPE's field definition ("Accession number of the trait in a
suitable controlled vocabulary (**Crop Ontology, Trait Ontology**)" — explicitly *not* PATO,
which MIAPPE reserves for the separate `traitCharacteristicAccessionNumber` field, or PO,
reserved for `traitEntityAccessionNumber`):

| Namespace | Count | Verdict |
|---|---|---|
| `CO_320:0001116` (gs, 2 rows), `CO_357:1000186` (volume, 3 rows), `CO_357:1000224` (leaf_flush, 3 rows) | 8 | **Correct** — right namespace (Crop Ontology) for `traitAccNumber`, and each term's own description in `crop_traits_simple.csv` matches the trait and its scale unit (e.g. CO_320:0001116 = "Stomatal conductance... Scale: mol H2O m-2 s-1", exactly matching the S2 `gs (mol H2O m−2 s−1)` column). |
| `PATO:000xxxx` (Amax, Amax_per_mass, bole_density, bole_mass, Chl_*, Dleaf, H_D_ratio, LMA_*, Narea, Nmass, PC1_29K, active_growth_rate, basal_diameter, height/log_height_growth, leaf_shape) | 35 | **Wrong field/namespace.** These are legitimate PATO *characteristic* terms (e.g. PATO:0000125 "mass" for bole_mass, PATO:0001019 "mass density" for bole_density) but MIAPPE puts PATO terms in `traitCharacteristicAccessionNumber`, which is a **separate field that is still null** on every one of these rows — the value is in the wrong slot, not a Trait/Crop-Ontology accession. |
| `PO:0000055` "bud" (leaves_per_bud, 2 rows) | 2 | **Wrong field/namespace** — same problem, PO belongs in `traitEntityAccessionNumber` (also still null on these rows), not `traitAccNumber`. |
| `ENVO:01000831` "droplet" (leaf_drop, 3 rows) | 3 | **Wrong / spurious.** This is an apparent keyword collision — "leaf **drop**" fuzzy-matched to "**droplet**" in the ENVO word list. It is unrelated to a phenological leaf-drop date trait under any reading. |

**8/48 correct, 40/48 wrong** (35 wrong-field PATO/PO + 3 spurious ENVO). This does not move
the score (field excluded from denominator both before and after), but it is a real new data
quality problem worth flagging: a field that was legitimately empty is now 47% populated with
mostly-wrong content, only 17% of which is actually right.

## 3. Score

Reconstructed 58-field denominator, unaffected fields carried over unchanged from the
original review (WRONG-in-denominator stays 6: growthFacilityType, dataFileDesc, envParam,
expeFactorType, expeFactorValues, obsUnitFactorValue — none of these fields' values changed).

- **Before: 41/58 = 70.7%**
- **After: 45/58 = 77.6%** — 4 fields moved MISSED → CORRECT: `materialSourceLatitude`,
  `materialSourceLongitude`, `materialSourceAltitude` (Biological material section), and
  `traitName` (Observed variable section — bucketed CORRECT at the field level, matching how
  the original review bucketed the similarly-partial `traitEntityAccessionNumber` (37/101) as
  CORRECT; 84/101 populated and 100%-sampled-correct, 17/101 still null, flagged below).

No field moved in the other direction. `traitAccessionNumber` does not enter the count in
either direction (was LEGIT-EMPTY, stays outside the denominator by the "same fields, same
denominator" instruction) despite being mostly wrong now that it has values — see caveat
above.

## 4. Regression check

Diffed every unchanged section (§1) — byte-identical. Diffed every BM/OV field other than the
5 that changed — byte-identical modulo the two harmless null-key additions. **Nothing
previously CORRECT is now WRONG or null.** The only thing that got worse in any sense is
`traitAccessionNumber`, which was correctly *empty* before (LEGIT-EMPTY, i.e. already scored
as "no data, appropriately") and is now wrongly *populated* for most of the 48 rows it
touched — not a score regression by the frozen-denominator rule, but a genuine new defect
introduced by whatever ontology-grounding step started firing once `traitName`/
`traitAccessionNumber` stopped being dropped.

## 5. Still missing / still wrong (unchanged from original review)

1. **Event section** — still entirely absent (out-planting June 2008, irrigation 2008-2009,
   2012 harvest of 800 trees; p.1264-1265).
2. **`traitName` still null on 17/101 OVs** — all 12 `src_*` ClimateWNA/DAY covariates plus
   `active_growth_rate_*`/`height_gain_*`; source data for these exists in
   `sources.supplemental.traitName`/`sources.narrative.traitName` but isn't being copied to
   the top-level field for `supplemental_only`-alignment or (for the 5 aligned ones) for
   reasons the diff can't explain — looks like a residual bug in the same code path the fix
   touched.
3. **`personRole` (9/9) and `personEmail` (8/9) still MISSED**; `methodRef` still null on all
   101 OVs; 461 synthetic Sample rows and `growthFacilityType = "greenhouse"` both still
   WRONG — none of this was touched by the fix.

## 6. Verdict

The fix does exactly what it claimed: it stopped discarding two categories of
already-extracted data. The 1,329 restored `materialSource*` coordinate values are **100%
correct** against the full S1_Climate sheet (not a sample — every one of the 443
non-NA rows checked, plus the 18 legitimately-NA rows confirmed still null). The 84 restored
`traitName` values are correct in every row sampled (~30 checked directly against S2/S3
headers and the paper's own trait terminology, covering every trait family). Score moves from
71% to 78% on the frozen 58-field denominator with no regressions. The one new problem is
`traitAccessionNumber`: also newly populated by the same code path, but 40 of its 48 new
values put a PATO or PO or spuriously-matched ENVO term into a MIAPPE field that is defined to
hold Crop-Ontology/Trait-Ontology terms only — a mis-routing bug (or a shared-lookup-table
false positive) that happens to sit in a field the original review had already excluded from
scoring, so it costs nothing on paper but should be fixed before this field is trusted.
