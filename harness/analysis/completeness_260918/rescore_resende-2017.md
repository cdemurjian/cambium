# Controlled re-score: resende-2017 (post skeleton-drop fix)

## 0. Housekeeping note (important)

Mid-task, a **filename collision** was discovered: a concurrent sibling agent (rescoring
mckown-2013 in the same session's shared scratchpad) was writing to generically-named files
(`ov_after.json` etc.) in the same scratchpad directory used by this task, and at one point
clobbered this task's `ov_after.json` with mckown-2013 content (paternity/microsat OVs) between
two of my own commands. All scratch files for this task were regenerated under
resende-specific names (`resende_ov_before.json`, `resende_ov_after.json`, etc.) and re-verified
by `md5sum` / spot inspection before use. The diff shown below was independently reproduced
twice (once before and once after discovering the collision) with identical output, so the
findings in this report are not affected by the collision — but it is worth flagging as an
environment hazard for any other parallel rescoring in this session.

## 1. What changed — mechanism

`outputs/resende-2017_260806_o5/resende-2017_skeleton.json` (13,572,418 bytes, mtime 23:13) vs.
the pre-fix backup `.../skeleton_backup_pre_dropfix/resende-2017_260806_o5.json` (13,470,537
bytes). Row counts are identical in every section (866 biological_materials, 893
observation_units, 12,552 observations, 11 observed_variables, 7 persons, 2,480 samples, 4
data_files, 117 analytical_summaries).

Section-by-section diff (`jq -S` on each top-level key, unified diff):

| Section | Diff lines | Content |
|---|---|---|
| observed_variables | non-zero | see below |
| biological_materials | 4,330 | **schema-only**: 3 new keys (`materialSourceLatitude/Longitude/Altitude`) added to all 866 rows, **all null** in both before and after — confirmed by stripping those 3 keys and re-diffing: 0 lines remain. No content changed. |
| samples | 0 | no change |
| investigation, study_metadata, persons, data_files, experimental_design, environment, analytical_summaries, observations, linkage_notes, unresolved_questions, observation_units | 0 each | no change |

So for resende-2017 the fix's only *substantive* effect is inside `observed_variables`. The new
`biological_materials` lat/lon/alt keys are present but empty everywhere, consistent with the
original review's finding that the source states no coordinates anywhere — still correctly
LEGIT-EMPTY, unaffected.

## 2. observed_variables: field-level diff (11 rows, all 11 unchanged in row count/identity)

Stripping every trait/method/scale-related field and re-diffing the remainder (`linkedObservationUnitIds`,
`alignment_method`, `sources.*` provenance, etc.) yields **0 diff lines** — confirming the fix
touched *only* the descriptive trait/method/scale fields, exactly as the task description says,
and every diff hunk on the "before" side reads `null` (no previously-populated value was
overwritten or removed).

Per-OV, the newly-populated (null → value) fields:

| variableId | New fields populated |
|---|---|
| MAI | traitName, traitEntity, traitCharacteristic, methodName, methodDesc, scaleName |
| BWD | traitName, traitAccessionNumber, methodName, methodDesc, scaleName |
| SPY | traitName, traitEntity, traitEntityAccessionNumber, traitCharacteristic, traitAccessionNumber, methodName, methodDesc, scaleName |
| DBH | traitName, traitEntity, traitEntityAccessionNumber, traitCharacteristic, traitAccessionNumber, methodName |
| HEI | traitName, traitEntity, traitCharacteristic, traitAccessionNumber, methodName |
| VOL | traitName, traitAccessionNumber |
| EGV | traitName |
| GEGV | traitName |
| V_volume_vol | traitAccessionNumber |
| AGE_MEAS | traitName |
| SNP_genotype | traitName |

(`methodAccessionNumber`, `scaleAccessionNumber` were also added as keys but stayed `null`
everywhere — not counted as populated. `methodRef`, `variableAccessionNumber`,
`traitCharacteristicAccessionNumber`, `timeScale` did not change at all.)

**37 new non-null values total**, checked individually against the source (paper p.246 Materials
and Methods, p.248 Table 1 footnote, and the ontology resource files the pipeline draws from):

| variableId | Field | New value | Source check | Verdict |
|---|---|---|---|---|
| MAI | traitName | "mean annual increment" | p.246 "the mean annual increment (MAI)" | CORRECT |
| MAI | traitEntity | "whole plant" | MAI is per-individual-tree volume/age | CORRECT |
| MAI | traitCharacteristic | "growth rate (volume per year)" | matches "extrapolating...dividing by age" | CORRECT |
| MAI | methodName | "derived from VOL / age at measurement" | p.246 | CORRECT |
| MAI | methodDesc | "Individual-tree volume (Schumacher & Hall 1933, taper factor f = 0.45) extrapolated to one hectare and divided by the age at measurement." | verbatim match to p.246 Eq.(1)/text | CORRECT |
| MAI | scaleName | "m^3 ha^-1 yr^-1" | Table 1 footnote p.248: "MAI, mean annual increment (m³ ha⁻¹ per year)" | CORRECT |
| BWD | traitName | "basic wood density" | p.246 "basic wood density (BWD)" | CORRECT |
| BWD | traitAccessionNumber | "PO:0005848" | PO:0005848 = "secondary xylem/wood" (an **anatomy/entity** term, `harness/resources/ontologies/po_expanded.csv:1277`) — reused as the *trait* accession, duplicating `traitEntityAccessionNumber`. A trait accession should identify the density trait itself (e.g. a CO/TO density term), not the plant part. | **WRONG** |
| BWD | methodName | "water displacement on wood disk" | p.246 "water displacement method using a 3–5-cm-thick wood disk sampled at breast height" | CORRECT |
| BWD | methodDesc | "Water displacement method on a 3-5 cm thick wood disk sampled at breast height." | verbatim match | CORRECT |
| BWD | scaleName | "kg m^-3" | Table 1 footnote: "BWD, basic wood density (kg m⁻³)" | CORRECT |
| SPY | traitName | "screened pulp yield" | p.246 "screened pulp yield (SPY)" | CORRECT |
| SPY | traitEntity | "wood (secondary xylem)" | SPY estimated from "150 g of wood chips" | CORRECT |
| SPY | traitEntityAccessionNumber | "PO:0005848" | matches traitEntity "wood (secondary xylem)" (`po_expanded.csv:1277`) | CORRECT |
| SPY | traitCharacteristic | "pulp yield" | consistent with source | CORRECT |
| SPY | traitAccessionNumber | "CO_356:2000168" | `harness/resources/ontologies/crop_traits_simple.csv:4850`: CO_356:2000168 = "Yield" in the **grapevine** Crop Ontology (Entity: Grapes, Attribute: Weight) — a fuzzy-match artifact on the shared word "yield", semantically unrelated to Eucalyptus pulp yield | **WRONG** |
| SPY | methodName | "batch kraft digestion of wood chips" | p.246 "batch kraft digestion of 150 g of wood chips at 15–18% effective alkali" | CORRECT |
| SPY | methodDesc | "Batch kraft digestion of 150 g of wood chips at 15-18% effective alkali." | verbatim match | CORRECT |
| SPY | scaleName | "%" | Table 1 footnote: "SPY, screened pulp yield (%)" | CORRECT |
| DBH | traitName | "diameter at breast height" | matches abbreviation used throughout | CORRECT |
| DBH | traitEntity | "stem" | DBH is a stem/trunk diameter | CORRECT |
| DBH | traitEntityAccessionNumber | "PO:0009047" | PO:0009047 = "stem" (`po_expanded.csv:3499`) | CORRECT |
| DBH | traitCharacteristic | "diameter" | matches | CORRECT |
| DBH | traitAccessionNumber | "PATO:0000119" | `harness/resources/ontologies/pato_characteristics.json:4`: PATO:0000119 = **"height"**, not diameter — almost certainly a fuzzy-match artifact on the substring "...breast **height**" inside "diameter at breast height" | **WRONG** |
| DBH | methodName | "field measurement at breast height (instrument not specified)" | paper states DBH was phenotyped but never names an instrument — an honest, non-fabricated description | CORRECT |
| HEI | traitName | "height" | p.246 "height (HEI)" | CORRECT |
| HEI | traitEntity | "whole plant" | tree height is a whole-plant measure | CORRECT |
| HEI | traitCharacteristic | "height" | consistent | CORRECT |
| HEI | traitAccessionNumber | "PATO:0000119" | PATO:0000119 = "height" — correct here (unlike its reuse on DBH) | CORRECT |
| HEI | methodName | "field measurement (method not specified)" | paper never specifies instrument/method | CORRECT |
| VOL | traitName | "volume" | matches "tree volume (VOL)" | CORRECT |
| VOL | traitAccessionNumber | "CO_357:1000186" | `crop_traits_simple.csv:5008`: CO_357:1000186 = forest-tree "Volume" (hardwood trunk+branches volume) — an apt, on-topic ontology match | CORRECT |
| EGV | traitName | "expected genetic value" | ingest text: "...total **expected genetic value** in hybrid Eucalyptus" | CORRECT |
| GEGV | traitName | "genomic expected genotypic value" | ingest text: "...their **genomic expected genotypic value (GEGV)**" | CORRECT |
| V_volume_vol | traitAccessionNumber | "CO_357:1000186" | same Volume term as VOL, internally consistent (this row is itself a pre-existing spurious duplicate of VOL — see §3, unaffected by the fix) | CORRECT (value), row remains a duplicate |
| AGE_MEAS | traitName | "age at measurement" | p.246 "the age at measurement" | CORRECT |
| SNP_genotype | traitName | "SNP genotype" | consistent with "24,806 polymorphic SNPs...genotype calls" | CORRECT |

**NEW VALUES VERIFIED: 34 / 37 correct.** The 3 wrong ones are all `traitAccessionNumber`
fuzzy-ontology mismatches: BWD → PO:0005848 (an anatomy term reused as a trait ID, duplicating
its own `traitEntityAccessionNumber`), SPY → CO_356:2000168 (grapevine "Yield", matched purely
on the shared word "yield"), DBH → PATO:0000119 ("height", matched on the substring "breast
height"). All three land in fields that were `null` before the fix and stayed part of the
original review's LEGIT-EMPTY bucket (`traitAccNumber`) — see §4 for how that's handled in the
score.

## 3. Unaffected pre-existing defects (verified still present, unchanged)

- `V_volume_vol` remains a spurious duplicate of `VOL` (row-item WRONG in the original review) —
  untouched by the fix, still present, still wrong as a *row*.
- `EGV` and `GEGV` remain emitted as observed variables even though they are model outputs, not
  measurements in the Dryad deposit (row-item WRONG) — untouched.
- `methodRef` stayed `null` for MAI/BWD/SPY (unchanged) — still MISSED.
- `variableAccessionNumber`, `traitCharacteristicAccessionNumber`, `methodAccessionNumber`,
  `scaleAccessionNumber`, `timeScale` are unchanged (still null throughout) — still LEGIT-EMPTY.
- `materialSourceId="CENIBRA"` on all 866 biological_materials (WRONG per original review) —
  unchanged, still present, still wrong.
- Person affiliation/role/email, `contactInst`, license, publicReleaseDate — all unchanged,
  still MISSED as in the original review.
- `obsUnitLevelHierarchy="family > individual"` — unchanged, still WRONG.

## 4. Re-scoring (same 55-field denominator as the original review)

Per the task instructions, the score keeps the *same set of fields and same denominator* (55 =
35 CORRECT + 6 WRONG + 14 MISSED) as the original review, reclassifying only fields whose
dominant state changed. The 7 originally-MISSED Observed-variable fields
(`traitName, traitEntity, traitCharacteristic, methodName, methodDesc, methodRef, scaleName`)
were re-checked field-by-field across MAI/BWD/SPY (the deposited traits the original review used
to judge dominant state):

- `traitName`: MISSED → **CORRECT** (correct on MAI, BWD, SPY, and 7 more rows)
- `traitEntity`: MISSED → **CORRECT** (correct on MAI, SPY; already-correct-but-uncounted on BWD)
- `traitCharacteristic`: MISSED → **CORRECT** (correct on MAI, SPY; ditto BWD)
- `methodName`: MISSED → **CORRECT** (correct on MAI, BWD, SPY)
- `methodDesc`: MISSED → **CORRECT** (correct on MAI, BWD, SPY)
- `scaleName`: MISSED → **CORRECT** (correct on MAI, BWD, SPY, matches Table 1 footnote exactly)
- `methodRef`: **unchanged**, stays MISSED (still null on MAI/BWD/SPY)

6 fields moved MISSED → CORRECT; `methodRef` did not move.

`traitAccNumber` (part of the original 7-field LEGIT-EMPTY bucket, hence **outside** the 55-field
denominator by the original review's own accounting) went from uniformly null to populated-but-
wrong on 3 of 6 rows it now touches, including 2 of the 3 headline deposited traits (BWD, SPY).
Per the "keep the same denominator" instruction this is **not** folded into the percentage (it
was never part of the scored 55), but it is a real, verified defect — see §2 table and
REGRESSIONS-adjacent note below. It does not touch any field that was previously CORRECT.

**New tally:** CORRECT = 35 + 6 = **41**; WRONG = 6 (unchanged); MISSED = 14 − 6 = **8**;
denominator = 41 + 6 + 8 = 55 (unchanged, as required).

**41 / 55 = 74.5%** (was 35/55 = 63.6%).

## 5. Regression check

Diffing every field outside the newly-populated trait/method/scale set (linkage, provenance,
IDs, counts, all other sections) against the pre-fix backup returns **zero** differences. Every
diff hunk's "before" value is `null`; no previously non-null value was altered or cleared. No
previously-CORRECT field is now WRONG or missing.

**No scored regressions.** The one caveat worth surfacing prominently: the fix's ontology-
grounding side effect populated 3 wrong `traitAccessionNumber` values (BWD, SPY, DBH) that
weren't there before — not a regression by the strict CORRECT→WRONG test (the field was
LEGIT-EMPTY, never CORRECT), but a new, verifiable defect a future fix should address, likely by
tightening `enrich_with_fuzzy_ontology`'s `score_cutoff` gate or excluding single-word PO/PATO
matches from being written into `traitAccessionNumber`.

## 6. Still missing (top items, unchanged from original review)

1. Person affiliation (0/7), role (0/7), and `Study.contactInst` — the paper's author-affiliation
   footnotes (p.245) and correspondence email are never attached.
2. License and public release date — `data/dryad.ms580.html` JSON-LD states CC0 and "Published
   Jun 02, 2017", never surfaced even though `dataFileVersion` proves the page was read.
3. `methodRef` for MAI/BWD/SPY, and the field-trial not modeled as an experimental factor
   (paper's Eq. 2 "fixed effects corresponding to the field trial").

## 7. Verdict

The fix does exactly what it claims for resende-2017: it recovers the mandatory MIAPPE
observed-variable descriptive layer (trait/method/scale name, entity, characteristic) for the
three deposited traits, all field-checked correct against the paper's methods and Table 1
footnote, with zero regressions anywhere else in the record — but it also has an unadvertised
side effect of running the fuzzy ontology grounder against newly-visible `variableName`s, which
minted three wrong `traitAccessionNumber` values (an anatomy term reused as a trait ID, an
unrelated grapevine "Yield" term, and a "height" term misapplied to "diameter"); those sit
outside the original review's scored denominator but should be fixed before this
accession-number path is trusted.
