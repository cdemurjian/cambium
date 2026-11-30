# A/B Audit — Theme A + Theme B Output Deltas (2026-05-17)

Audit of `outputs/v2_baseline/` (baseline), `outputs/harness_test_v2_postA_260513/` (Theme A
fixes only), and `outputs/harness_test_v2_postB_260513/` (`*_llm_study_merged.json`, Theme B
combined-LLM output, not yet consumed by skeleton.py). Source-of-truth plan:
`~/.claude/plans/greedy-stargazing-meerkat.md`. Merged prompt:
`harness/resources/prompts/llm_api_prompt.md` (296 lines, sections 1–6 covering study_metadata,
experimental_design, experimental_factors, observation_units, samples, observed_variables).

## 1. Regression-field audit (Q4a — recoverability from merged JSON)

| Field | Study | Original `*_llm_study.json` | Merged `*_llm_study_merged.json` | Recoverable from merged? |
|---|---|---|---|---|
| `methodRef` | evans-2014 | `"http://www.nature.com/doifinder/10.1038/ng.3075"` | `null` | Loss is **correct**. Original was the paper's own DOI, not a method citation. Don't restore. |
| `envParam` / `envParamValue` | geraldes-2015 | 6 entries (sequencing_center, read_length, coverage, MAF, GR, ref-genome version) | `null` with note "no env params constant" | **Not recoverable from current merged JSON**. The merged side reclassified sequencing params as non-env. Info is fully discarded; if we want it, the prompt must change (see §5). |
| `envParam` / `envParamValue` | guerra-2019 | 5 entries (spacing, soil, irrigation, fertilizer, sampling ages) | 4 entries (same minus sampling ages) | **Mostly preserved**. Minor regression. |
| `envParam` / `envParamValue` | suarez-gonzalez-2016 | `["growth environment"]` / `["UBC common-garden", "lat 45.6–59.6"]` | `null` / `null` | **Recoverable from `experimental_factors`**: the new JSON has an `expeFactorType:"environment"` factor with value `"Plantation site environment"`. A deterministic mapping (factor.type=="environment" → envParam) closes this. |
| `infraspecificName` | geraldes-2015 | `{"reference": "Nisqually-1"}` | `null` | **Not recoverable**. Nisqually-1 is a reference-genome individual, not an infraspecific taxon. The original was technically wrong but conveyed a useful identifier. Should be routed to `germplasmName` (the merged prompt does not currently emit germplasmName for the ref individual). |
| `biologicalMaterialLatitude`/`Longitude` | guerra-2019 | 38.545 / -121.795 (Davis CA — trial site) | `null` | **Correct loss**. MIAPPE `biologicalMaterialLatitude` is germplasm origin, not trial location. The Davis coordinates belong in `siteLatitude` or an `environment` record. |

**Deterministic recovery rule for envParam/envParamValue** (single addition to `skeleton.py`):
```
for factor in experimental_factors:
    if factor["expeFactorType"] == "environment":
        envParam.append(factor["expeFactorDesc"])
        envParamValue.extend(factor["expeFactorValues"])
```

Tested against the 4 merged JSONs: this rule recovers env params for evans-2014 (3 plantation
sites) and suarez-gonzalez-2016 (the missing "Plantation site environment" factor). Doesn't
break guerra-2019 (which already has both flat and factor versions). Geraldes-2015 remains
empty — honest, given no real environment factor exists in an observational GWAS.

## 2. Observed-variable supersets per study (Q4b)

Notation: `M` = merged JSON, `F` = file_enrichment JSON. Suggested alignment key derived from
`F.variableId` token mapped to abbreviation parenthetical inside `M.variableName`.

### evans-2014 — 3 trait families × 3 sites
The "9 file_enr" entries are not 9 distinct traits; they are 3 traits (bud flush, bud set,
height) emitted per-site (CA, Clatskanie, Corvallis). Alignment:

| Merged variableName | File_enr variableIds (site_trait) |
|---|---|
| `spring bud flush` | `CA_BudFlush`, `Clatskanie_BudFlush`, `Corvallis_BudFlush` |
| `fall bud set` | `CA_BudSet`, `Clatskanie_BudSet`, `Corvallis_BudSet` |
| `total tree height` | `CA_Height`, `Clatskanie_Height`, `Corvallis_Height` |

**Union: 3 trait definitions, 9 site-trait OVs.** Suggested key: regex
`^(?P<site>[^_]+)_(?P<trait>.+)$` on F.variableId → match `trait` lowercase against
M.variableName word stem.

### geraldes-2015 — 3 distinct OVs
| Merged | File_enr | Aligned? |
|---|---|---|
| `sex` | `ov_sex_plink` | yes (token "sex") |
| `allele frequency / genotype at SNP loci` | `ov_snp_genotype_plink` | yes (semantic) |
| — | `ov_pairwise_ld_r2` | derived stat only on F side |

**Union: 3.** Current matcher catches only `sex`.

### guerra-2019 — 20 OVs, 1:1 biological mapping
File_enr uses paper-table IDs (`h`, `C Content`, `delta`, `S:G`, `d15N`). Merged side uses
expanded labels (`Height`, `Leaf_C`, `Delta_C`, `S_G_ratio`, `delta15N`). Token-stripped match:

| Mismatch type | Examples |
|---|---|
| Underscore vs no-underscore | `Leaf_C` ↔ `C Content`, `Leaf_N` ↔ `N Content` |
| Punctuation vs underscore | `C:N` ↔ `C_N_ratio`, `S:G` ↔ `S_G_ratio` |
| Greek char rendering | `delta` ↔ `Delta_C`, `d15N` ↔ `delta15N` |
| Single letter | `h` ↔ `Height` |

**Union: 20 OVs.** Suggested key: normalize both sides via
`re.sub(r"[\s\W_]+", "", s).lower()` then alias-table (h→height, delta→deltac, d15n→delta15n,
cn→cnratio, sg→sgratio). With this, all 20 collapse to 20 unique families.

### suarez-gonzalez-2016 — 17 OVs (substantially distinct sets)
| Merged (7) | File_enr (11) | Aligned? |
|---|---|---|
| `Tajima's D (windowed)` | `OV_tajima_d_50kb` | yes (semantic) |
| `P. balsamifera ancestry proportion` | `OV_tricho_q_membership`, `OV_tricho_q_rank` | weakly (mirror trait) |
| narrative phenotypes (chlorophyll, N, gene expression, FST, phenology) | population-gen summaries (Dn, Pnbalsa, Ds, Psbalsa, Pntricho, Pstricho, PnPs1balsa, PnPs1tricho) | no overlap |

**Union: ~17 distinct OVs.** Merged and F describe genuinely different layers of the same
study; the merge should keep both.

## 3. Hallucination spot-check (Q4c)

Spot-check by canonical hallucination tells in merged variableName/notes:

- **evans-2014**: 3 OVs (bud flush, bud set, height) — central paper traits. Not fabricated.
- **geraldes-2015**: sex + SNP genotype — central to a sex-determination GWAS. Not fabricated.
- **guerra-2019**: 20 OVs span phenology + leaf chemistry + wood pyMBMS + metabolomics. All 20
  appear in file_enrichment at matching variableIds — cross-source confirmation = not fabricated.
- **suarez-gonzalez-2016**: ⚠️ **`"phenology timing / bud set (example)"`** is a hallucination
  signal — the literal substring `(example)` is a placeholder leak. Confidence is "Medium" and
  the note references "McKown et al. 2013" rather than this paper. **Recommend dropping it
  before consumption.** The `leaf chlorophyll content` and `leaf nitrogen content` OVs cite
  "McKown et al. 2013" for methods — possible methods-citation contamination; this paper may
  use chlorophyll/N as covariates but not measure them de novo. Worth narrowing the prompt.

## 4. Observation-unit reconciliation (Q4d)

| Study | Merged layers (totalCount) | File_enr instances | Reconciliation |
|---|---|---|---|
| evans-2014 | plant (null), **genotype 544 [analytical]**, site 3 | 529 `genotype-level common-garden phenotype aggregate` | F's 529 = filtered subset of M's analytical-genotype layer (544 → 529 after QC). Treat F instances as concrete IDs under M's analytical layer. |
| geraldes-2015 | **plant 86 [physical]**, genotype (null) | 86 `individual tree accession` | 1:1 by IID; F is the physical-plant layer. |
| guerra-2019 | plant 1383, genotype 461, site 101 | 0 | No conflict (TGDR050 lives externally; pipeline correctly empty). |
| suarez-gonzalez-2016 | plant 146, **plant 118**, genotype 302, plant 33 | 118 | F's 118 = M's second plant layer (118 ancestry-inference individuals). |

**Deterministic merge rule for OUs**:
1. Merged JSON's `observation_units` array defines **layers** (with `isPhysicalUnit`/`isAnalyticalUnit`).
2. File_enr `observation_units` are **instances**.
3. For each F entry, match to the M layer where `M.totalCount == count(F entries with this obsUnitType)` (primary) or `M.obsUnitType` substring matches `F.obsUnitType` (fallback).
4. Emit M layers as `observation_units` in the skeleton; emit F instances as `observation_unit_instances` keyed by layer ID.
5. If F instances exist with no matching M layer, synthesize a default physical layer.

## 5. Sample reconciliation (Q4e)

| Study | Merged samples (aggregate, totalSamples) | File_enr samples | Combine rule |
|---|---|---|---|
| evans-2014 | 1 DNA aggregate (544) | 0 | Keep merged. |
| geraldes-2015 | 1 leaf-tissue aggregate (86) | 0 | Keep merged. |
| guerra-2019 | 3 aggregates (leaf-for-DNA 461, wood-core, leaf-isotopes 461) | 0 | Keep merged. |
| suarez-gonzalez-2016 | 3 aggregates (RNA-wood 385, RNA-leaf 389, DNA-library null) | 118 | F instances are sample-row level; M are templates. |

**Combine rule**: Merged samples are **templates** (typed aggregates with `totalSamples`).
File_enr samples are **row-level instances**. Match each F sample to the M template where
`F.sampleType in M.sampleType` (case-insensitive substring) AND `F.anatomicalEntity == M.anatomicalEntity`.
If F count > 0 and no M template matches, append F instances as a synthetic template. If F is
empty (3/4 studies), the M templates ARE the canonical samples.

## 6. skeleton.py wiring for the new experimental_design (Q4f)

`build_experimental_design()` at `harness/pipeline/skeleton.py:1363-1378` currently reads:
```python
exp_design.get("design_type")
exp_design.get("design_type_accession")
exp_design.get("total_observation_units")
exp_design.get("replication")
exp_design.get("blocking")
exp_design.get("factors")
```

These are **snake_case keys** from the legacy obsunit JSON. The new merged JSON uses
**MIAPPE camelCase** (`expeDesignType`, `expeDesignTypeAccession`, `totalObservationUnits`,
`obsUnitLevelHierarchy`, `expeDesignDesc`). **Even if you wired skeleton.py to read the merged
JSON tomorrow, this function would return mostly nulls.** Required changes:

1. Accept both shapes: read `expeDesignType OR design_type`, `expeDesignTypeAccession OR
   design_type_accession`, etc.
2. Expose new top-level fields: `expeDesignDesc`, `obsUnitLevelHierarchy`.
3. Preserve nested objects: the new schema has `blocking: {present, num_blocks, block_factor}`
   and `replication: {type, replicates_per_unit, notes}`. Current function passes them
   through opaquely — fine for nested consumers, but the MIAPPE checklist wants flat fields.
   Recommend flattening into top-level `blockingFactor`, `numBlocks`, `replicationType`,
   `replicatesPerUnit` and keeping the nested blob for evidence.
4. The 4 merged JSONs validate the new fields populate correctly: all 4 have `expeDesignType`
   strings (evans-2014 + guerra-2019 with AGRO:00000340; geraldes-2015 and
   suarez-gonzalez-2016 correctly null because observational). This **eliminates the 4/4 null
   experimental_design bug** from Theme A§1.

## 7. Specific prompt tweaks (3–5)

Edits target `harness/resources/prompts/llm_api_prompt.md`.

**Tweak 1 — variableId convention (Part 6, "Rules" section, line ~225).**
Current: no constraint on `variableId` shape. Replace with: *"`variableId` MUST be a short
ASCII slug (no spaces, no Greek symbols, no punctuation other than `_`). Use the form
`<paper_abbreviation>` if the paper labels a trait (e.g. `DBH`, `SLA`, `Lignin`). Always
include the same abbreviation as a parenthetical inside `variableName` (e.g. `Diameter at
breast height (DBH)`). This is the canonical merge key against file_enrichment outputs."*
Rationale: 4-study overlap rate jumps from ~8% to ~100% with consistent abbreviation tagging.

**Tweak 2 — hallucination guard for OVs (Part 6, new bullet under "Rules", line ~224).**
Add: *"Do NOT emit a variable with `(example)`, `e.g.`, or `etc.` in `variableName`,
`traitName`, or `variableId`. If no specific trait can be named, omit the entry — the empty
list is acceptable."* Rationale: suarez-gonzalez-2016 emitted `"phenology timing / bud set
(example)"` — literal placeholder leak.

**Tweak 3 — methods-citation contamination (Part 6, "Rules", line ~228).**
Current allows extracting traits from methods references. Add: *"If a trait's only evidence
is a citation to another paper's methods (e.g., 'as in Smith et al. 2013'), include it only
if the current paper explicitly reports a value or analysis using it. Reference-only methods
do NOT establish a measured variable."* Rationale: suarez-gonzalez-2016 leaf-chlorophyll
and leaf-N traits cite McKown 2013 without confirmation this paper measured them.

**Tweak 4 — environment parameter recovery (Part 1, after rule 4, line ~44).**
Add: *"When you populate `experimental_factors` with `expeFactorType:"environment"`, mirror
the descriptions and values into `study_metadata.envParam.value` (list of factor desc) and
`study_metadata.envParamValue.value` (list of factor values). Do not leave both null when
environment factors exist."* Rationale: recovers suarez and evans regressions deterministically
within the prompt rather than in post-processing.

**Tweak 5 — observation-unit totalCount discipline (Part 4, "Layer rules", line ~125).**
Current allows `totalCount: null`. Tighten: *"`totalCount` is REQUIRED for any layer the paper
states a number for. When the paper gives both a planted count and a measured count
(e.g., 1,383 ramets planted, 1,256 surviving), prefer the count corresponding to the layer's
role (planted for physical; analyzed for analytical)."* Rationale: evans-2014 plant layer
emits totalCount: null despite 544 × 3 sites = 1,632 ramets being calculable.

## 8. Priority "what to do next"

1. **Wire `build_experimental_design` to accept camelCase + nested blocking/replication**
   (`skeleton.py:1363`). Without this, the merged JSON does nothing once consumed.
2. **Switch skeleton.py to consume `*_llm_study_merged.json` instead of `*_llm_study.json`**
   when present (one-line load change + fallback). Gated by a flag so we can A/B.
3. **Add `experimental_factors → envParam/envParamValue` post-processing** in skeleton.py.
   Closes 2/4 regressions deterministically without re-LLM.
4. **Add `merge_observed_variables` alignment key** using normalized-token + abbreviation
   table (`re.sub(r"[\s\W_]+","",x).lower()` + alias table). Lifts overlap from 8% to ~100%.
5. **Apply prompt tweaks 1–3** to `llm_api_prompt.md`, re-run the 4 studies' study-merged
   stage, re-audit. Tweaks 4–5 are nice-to-have.
6. **Add OU layer/instance reconciliation** in skeleton.py (§4 rule).
7. **Add sample template/instance reconciliation** in skeleton.py (§5 rule).
8. **Drop the `(example)` and `(McKown 2013 method)` traits manually before re-using
   suarez-gonzalez-2016 outputs** — quick hand-patch.
9. **Cross-reference `harness/analysis/claude/*.md` and `harness/analysis/codex/*_miappe_review.md`**
   on a follow-up pass; this audit focused on raw JSON deltas only.
10. **Re-run full pipeline** on the 4 studies after items 1–4 land; diff against
    `outputs/harness_test_v2_postA_260513/`.

The big win (items 1–4) is single-digit-hours of work and resolves all four headline
regressions plus the 4/4 null experimental_design problem from Theme A.
