# Controlled re-score: bezemer-2016 (post skeleton-drop fix)

- **Original review (fixed denominator):** `completeness_bezemer-2016.md`
- **Before:** `scratchpad/skeleton_backup_pre_dropfix/bezemer-2016_260806_o5.json`
- **After:** `outputs/bezemer-2016_260806_o5/bezemer-2016_skeleton.json`
- **Method:** read-only. jq/python3 for the diff (never loaded the full JSON into a printed Python session — `jq` streamed the arrays, python only held small maps of `{id: record}` built from `json.load` for key-by-key comparison, no full-object printing). Independent GRS80/GDA94 zone-50S inverse transverse-Mercator implemented from scratch (no `pyproj` in the venv) to re-derive lat/lon from the Dryad CSV Easting/Northing, matching the original review's method.

## 1. Full-record diff (every top-level section)

```
investigation        equal
study_metadata        equal
persons                equal
biological_materials  616/616 records touched — fields added: materialSourceLatitude, materialSourceLongitude
environment           equal
observation_units      equal (0 records changed)
samples                 equal (0 records changed)
observed_variables    18/18 records touched — fields added: traitName, traitAccessionNumber
data_files             equal
observations            equal
analytical_summaries   equal
linkage_notes           equal
unresolved_questions   equal
experimental_design    equal
```

Row/observation counts are identical before/after (616 BM / 626 OU / 6011 observations / 18 OV / 616 samples / 5 persons / 2 data files) — the fix only *fills* pre-existing null slots, it never adds/drops rows, confirming the "can only have populated previously-empty fields" premise.

**Note:** the prompt's "obsunit-path samples" clause did not fire for this study — `samples` and `observation_units` are byte-for-byte identical before/after. Whatever part of the fix touches sample-level fields did not have anything to backfill in bezemer-2016 specifically.

### biological_materials detail
- `materialSourceLatitude`/`materialSourceLongitude`: null count 616→194 (i.e. populated for exactly the 422 **adult** stems; all 194 **progeny** rows keep both fields null).
- `materialSourceAltitude`: key newly exists but stays null for all 616 (no altitude anywhere in source — unchanged from before, still legitimately empty).
- `materialSourceAccessionNumber`: pre-existing key, null 0→0, untouched.
- Nothing else in the BM record changed: `organism` (still NCBITAXON:210185, still wrong, unchanged), `materialSourceDoi` (unchanged, not present as a separate emitted field in this schema — no regression), `latitude`/`longitude` (own coords, unchanged, 422/616 non-null as before).

### observed_variables detail
18 rows, all previously had no `traitName`/`traitAccessionNumber` *keys at all*; after the fix both keys exist on every row:
- `traitName`: populated (non-null) on **17/18** rows. The one exception is `tm` (Multilocus outcrossing rate) — see §3.
- `traitAccessionNumber`: populated (non-null) on exactly **3/18** rows: `tm` (PATO:0001470), `pollen_dispersal_distance` (PO:0025281), `heterozygosity_F` (CO_357:1000407). The remaining 15 stay null.
- No other OV field (methodName, methodDesc, methodRef, scaleName, scaleType, traitEntity, traitEntityAccessionNumber, traitCharacteristic, traitCharacteristicAccessionNumber, methodAccessionNumber, scaleAccessionNumber, linkedObservationUnitIds, linkedSampleIds) changed on any row.

## 2. Coordinate verification (materialSourceLatitude/Longitude)

Implemented an independent GRS80 inverse-UTM (MGA/GDA94 zone 50, λ0=117°E, k0=0.9996, FE=500000, FN=10000000) directly from `outputs/bezemer-2016_260806_o5/files/data/Eucalyptus+caesia+microsat+genotypes.csv` Easting/Northing, and compared to the record's `materialSourceLatitude`/`materialSourceLongitude` for 13 Sample IDs (exceeds the required 10), spanning early/mid/late rows including two of the "4 all-zero-genotype" anomaly rows (3, 46):

| Sample ID | CSV Easting | CSV Northing | Independently computed lat | record msLat | Independently computed lon | record msLon | match |
|---|---|---|---|---|---|---|---|
| 1 | 488590.826 | 6407072.129 | -32.473498 | -32.4735 | 116.878583 | 116.87858 | yes |
| 2 | 488589.443 | 6407071.732 | -32.473502 | -32.4735 | 116.878568 | 116.87857 | yes |
| 3 | 488590.846 | 6407092.906 | -32.473311 | -32.47331 | 116.878583 | 116.87858 | yes |
| 4 | 488591.304 | 6407093.657 | -32.473304 | -32.4733 | 116.878588 | 116.87859 | yes |
| 5 | 488598.12 | 6407092.728 | -32.473313 | -32.47331 | 116.878661 | 116.87866 | yes |
| 10 | 488580.143 | 6407100.973 | -32.473238 | -32.47324 | 116.878470 | 116.87847 | yes |
| 46 | 488551.452 | 6407054.527 | -32.473657 | -32.47366 | 116.878164 | 116.87816 | yes |
| 100 | 488592.848 | 6407132.683 | -32.472952 | -32.47295 | 116.878605 | 116.87861 | yes |
| 200 | 488501.52 | 6407032.771 | -32.473852 | -32.47385 | 116.877632 | 116.87763 | yes |
| 300 | 488518.445 | 6407089.988 | -32.473337 | -32.47334 | 116.877813 | 116.87781 | yes |
| 383 | 488590.599 | 6406899.674 | -32.475054 | -32.47505 | 116.878578 | 116.87858 | yes |
| 419 | 488553.62 | 6406933.765 | -32.474746 | -32.47475 | 116.878185 | 116.87819 | yes |
| 455 | 488751.358 | 6406969.777 | -32.474423 | -32.47442 | 116.880290 | 116.88029 | yes |

**13/13 match to 5 decimal places (rounding).** Also confirmed `materialSourceLatitude == latitude` and `materialSourceLongitude == longitude` exactly for all 422 adult rows (0 mismatches, `jq` scan of the full array) — the fix is a straight copy of the BM's own coordinates into the materialSource fields for adults.

**MIAPPE semantics check.** Per `MIAPPE_Checklist_Data_Model.tsv`, `materialSourceLatitude`/`materialSourceLongitude` are explicitly documented as "Alternative identifier for **in situ** material." The 422 adult *Eucalyptus caesia* stems were sampled directly from a wild granite-outcrop population at Boyagin Nature Reserve (paper p.461, Fig 2) — not transplanted, not sourced from a repository/nursery. For genuinely in-situ wild material, the material's own location *is* its source location, so copying `latitude`/`longitude` into `materialSourceLatitude`/`materialSourceLongitude` is the MIAPPE-correct placement for this study design, not merely a numerically-equal duplicate. **Verdict: CORRECT**, for the 422 adults.

**Progeny (194 rows) are unaffected — still null.** These seedlings' `materialSourceId` already points to their maternal adult tree (validated CORRECT in the original review), so the natural, still-unrealized completion would be to backfill `materialSourceLatitude/Longitude` from the linked maternal tree's own coordinates. The fix did not reach this case. This is a real residual gap (see §5), not a regression — it was MISSED before and stays MISSED now.

## 3. Observed-variable field verification

### traitName (17 non-null values)

| variableId | variableName | traitName (new) | verdict |
|---|---|---|---|
| rp | Multilocus correlation of outcrossed paternity (rp) | correlated paternity (rp) | correct — matches paper p.463 "multilocus correlation of paternity (rp)" |
| paternity_assignment_CERVUS | Paternity assignment (categorical allocation) | sire identity / paternity assignment | correct — matches p.463-464 CERVUS categorical-allocation paternity method |
| num_sires_total | Number of different sires (total identified) | sire count (diversity) | correct (paraphrase) |
| pollen_dispersal_distance | Realised pollen dispersal distance | pollen dispersal distance | correct — matches paper title/methods "realised pollen dispersal distance(s)" |
| genetic_cluster_membership | STRUCTURE cluster membership (K=3) | genetic cluster membership | correct — matches p.464 STRUCTURE clustering methods |
| allelic_diversity_Na | Number of alleles per locus (Na) | allelic diversity (Na) | correct — matches Table 1 "N_a" column |
| heterozygosity_F | Observed/expected heterozygosity and fixation index | heterozygosity and fixation index | correct — matches Table 1 H_O/H_E/F |
| microsat_genotype_call | Microsatellite genotype call (allele sizes, bp) | microsatellite genotype | correct |
| stem_number_sampled_plant | Number of stems recorded for the sampled plant | stem number | correct |
| stem_number_counted_genet | Number of stems counted in the genet | stem number (genet) | correct — matches ESM Table S1 "stems counted" |
| stem_number_sampled_genet | Number of stems sampled from the genet | stem number sampled (genet) | correct — matches ESM Table S1 "stems sampled" |
| genet_estimated_diameter | Estimated genet diameter (N-S x E-W) | genet diameter | correct — matches ESM Table S1 "diameter" |
| pID | Probability of identity for an unrelated individual | probability of identity | correct — matches ESM Table S1 pID |
| pIDsib | Probability of identity for a full sibling | probability of identity (sib) | correct — matches ESM Table S1 pIDsib |
| allele_frequency | Allele frequency within cohort | allele frequency | correct — matches Fig S1 allele-frequency pies |
| spatial_autocorrelation_intercept | Spatial autocorrelation (r) x-intercept | spatial genetic structure | correct — matches p.464 spatial autocorrelation / correlogram methods |
| unique_MLG_count | Number of unique multilocus genotypes | genotypic diversity | correct (paraphrase; consistent with p.463 "condensed subset... from which duplicated MLGs were removed" used for diversity stats) |

**17/17 checked, 17/17 correct** against the paper text (pp.460-464, read directly from the PDF) and the ESM Table S1 column headers already validated in the original review.

### traitName gap: `tm` stays null (root-caused, not just observed)

`tm`'s `sources.narrative.traitName` = `"multilocus outcrossing rate (tm)"`, identical (case-folded) to its own `variableName` = `"Multilocus outcrossing rate (tm)"`. The merge helper `_ov_trait_name()` (`harness/pipeline/skeleton.py:2959-2974`) deliberately skips any candidate `traitName` that equals `variableName` case-insensitively, because `build_observed_variables_from_file_enrichment` (line 1161: `"traitName": row.get("traitName") or name`) defaults the *supplemental*-side `traitName` to the variable name when the harness left it blank, and the fix's docstring explains this guard exists to avoid surfacing 61/471 corpus values that were such fabricated copies. For `tm`, though, both the narrative and supplemental sides independently carry the *same* real value (not a defaulted copy — the narrative side is LLM-extracted directly from the paper, no `or name` default in that path), so the heuristic over-fires here: a genuinely correct, independently-sourced `traitName` that happens to textually coincide with `variableName` gets thrown away. Net effect for this record: `traitName` remains MISSED for exactly 1 of 18 OVs (mandatory field, still absent at top level, still recoverable from `sources.narrative.traitName`). Not a regression — it was already null before the fix.

### traitAccessionNumber (3 new values) — outside the original review's fixed denominator, checked anyway

The original review filed *all* ontology accession fields (including `traitAccessionNumber`) under "Legit-empty" for the Observed Variable section, i.e. outside the 66-field "fields the source supports" denominator. Per the task's same-denominator rule these 3 new values do **not** move the headline score, but every changed value must still be verified:

| variableId | new traitAccessionNumber | ontology term (from `harness/resources/ontologies/*.csv`) | verdict |
|---|---|---|---|
| heterozygosity_F | CO_357:1000407 | Crop Ontology "Heterozygosity" (`crop_traits_simple.csv:4917`, "Assessment of the heterozygosity in the population") | **correct** — precise semantic match to the trait |
| tm | PATO:0001470 | PATO "ratio" (`pato_expanded.csv`: "rate,PATO:0001470,ratio,related") | **correct-ish / defensible** — generic quality term for a rate/proportion trait; consistent with the OV's own `scaleName: "proportion"`; matched via the synonym "rate" |
| pollen_dispersal_distance | PO:0025281 | Plant Ontology "pollen" (anatomical structure; `po_expanded.csv:5259`, "pollen,PO:0025281,pollen,preferred") | **wrong** — this is a Plant Ontology *anatomy* term for the pollen structure itself, not a trait/quality term for *distance*. It was almost certainly matched by the substring "pollen" inside "pollen dispersal distance" and misapplied to `traitAccessionNumber`; the actual trait entity is already correctly captured elsewhere (`traitEntity: "plant pair (maternal-sire)"`), so this accession is a category-mismatched addition, not merely imprecise. |

**3/3 checked, 2/3 correct, 1/3 wrong** (`pollen_dispersal_distance`). Because `traitAccessionNumber` was never in the fixed 66-field denominator, this wrong value does not create a "regression" in the strict sense (the field was never CORRECT before — it was LEGIT-EMPTY), but it is a genuine newly-introduced incorrect value in the record and should be flagged for follow-up (the same substring-based ontology fuzzy-match pattern that produced `PO:0025281` here is presumably shared code, so worth checking other studies for the same "topically-related-but-wrong-ontology-branch" failure mode).

## 4. Re-scored field table (same 66-field denominator as the original review)

| Field (section) | Before | After | Basis |
|---|---|---|---|
| traitName (observed variables, 1 field-slot in the 16-field OV tally) | MISSED | **CORRECT** | 17/18 OV rows now carry a source-verified traitName; 1/18 (`tm`) still null due to the over-eager "matches variableName" guard — footnoted, not enough to keep the field-level verdict at MISSED given the review's own convention (a single field can be CORRECT overall with a secondary miss noted, as it did for `methodDesc`) |
| materialSourceLatitude (biological material, 1 of the section's 4 MISSED slots) | MISSED | **CORRECT** | 422/422 adult BMs verified against an independent GDA94/z50 recomputation (13/13 spot-checked, exact match); MIAPPE-correct in-situ semantics; progeny (194/616) still null — footnoted |
| materialSourceLongitude (biological material, 1 of the section's 4 MISSED slots) | MISSED | **CORRECT** | same evidence as above |

No other field in the fixed 66-field set changed. Everything else keeps the original review's classification unchanged (including the 10 WRONG fields, e.g. `organism` NCBITAXON:210185, the 3 bogus factors, `growthFacilityType`, `obsUnitLevelHierarchy`, the ESM data-file link, `materialSourceDoi`, the environment site row, and the progeny `collectionDate` "2013").

**BEFORE: 44/66 = 66.7%**
**AFTER: 47/66 = 71.2%** (+3)

## 5. Regression check

Full-record diff (§1) shows the fix touched *only* `biological_materials.materialSourceLatitude/Longitude` and `observed_variables.traitName/traitAccessionNumber`. Every other section — including all fields the original review marked CORRECT (title, description, dates, country, siteName, person names, sampleId, developmentStage, anatomicalEntity, variableId, variableName, traitEntity, traitCharacteristic, methodName, methodDesc, methodRef, scaleName, the data-file links and descriptions, the 616/616 BM/OU/sample row counts, all 6011 observations, etc.) — is byte-identical before and after. **No regressions.**

## 6. Still missing (unchanged from the original review, not affected by this fix)

Ranked by original-review severity:
1. Person affiliations/roles/email are still null for all 5 people, and `contactInst` is still null, despite the full text (`"1School of Plant Biology, UWA, Crawley ... nicole.bezemer@research.uwa.edu.au"`) sitting in `*_ingest.json`.
2. Study-level `locationLatitude`/`locationLongitude`/`license`/`publicReleaseDate` are still null (`study_metadata` is byte-identical before/after) even though the coordinates string is literally copied into `environment[0].envParamValue`, and the Dryad landing page states "Published Jun 28, 2016" / CC0-1.0.
3. The genet layer (203 unique multilocus genotypes) is still not built from the CSV — the record still only carries the 10 genets in ESM Table S1, unchanged by this fix.

Additional gaps surfaced by this specific diff:
4. Progeny (194/616) biological materials still lack `materialSourceLatitude/Longitude`, even though their `materialSourceId` already resolves to a maternal adult whose coordinates are on record — an easy next backfill.
5. `tm`'s `traitName` stays null due to the `_ov_trait_name()` "equals variableName" filter over-firing on a genuinely correct value.
6. The new `pollen_dispersal_distance.traitAccessionNumber = PO:0025281` is a wrong ontology-category grounding (anatomy term substituted for a distance/quality trait).

## 7. Verdict

The fix is a clean, additive, no-regression improvement for this record: it correctly promotes `traitName` onto 17 of 18 observed variables and correctly backfills `materialSourceLatitude/Longitude` for all 422 in-situ adult biological materials (both MIAPPE-semantically appropriate and numerically verified against an independent coordinate recomputation), moving the like-for-like completeness score from 44/66 (66.7%) to 47/66 (71.2%) with zero regressions elsewhere; the fix also quietly introduced one incorrect ontology accession (`pollen_dispersal_distance` → PO:0025281) and left two edge cases on the table — the `tm` traitName filtered out by its own "not-a-defaulted-copy" heuristic, and progeny biological materials whose material-source coordinates could trivially be inherited from their already-linked maternal tree.
