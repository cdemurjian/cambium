# isa-tab-gold-review

You are reviewing a gold-JSON output produced by a deterministic ISA-Tab parser.

## Goal

Verify that the gold JSON at `{deterministic_gold_path}` faithfully represents
the data in the raw ISA-Tab files at `{isa_tab_dir}` and conforms to the
target schema described below. If you find objective errors, return a
corrected version of the gold JSON. Otherwise approve.

## Tools available

You have **Read, Write, Bash** tool access. Use them efficiently:

- **For small text files** (i_investigation*.txt, < 1 MB): use **Read** to load the whole file.
- **For large text files** (s_*.txt, a_*.txt — can be 100+ MB): **DO NOT use Read on the full file.** Use Bash:
  - `head -1 file.txt | tr '\t' '\n' | nl` to inspect column headers
  - `head -20 file.txt` to see headers + first few data rows
  - `wc -l file.txt` to count rows
  - `awk -F'\t' '{print $N}' file.txt | sort -u | head -10` to see distinct values in column N
- **For binary xlsx files**: use Bash with openpyxl:
  - `uv run python -c "from openpyxl import load_workbook; wb=load_workbook('file.xlsx', read_only=True); print(wb.sheetnames); [print('\\n--', s); [print(r) for r in wb[s].iter_rows(values_only=True, max_row=10)]] for s in wb.sheetnames]"`

## Budget

You have approximately **15 turns max**. Be decisive. Don't re-read files you've already seen.

## Target schema (top-level keys)

A correct gold JSON has these top-level keys, matching what
`harness/pipeline/skeleton.py` emits for the extraction pipeline:

- `document_id` — string (the study folder name)
- `annotator` — must be the literal string `"isa_tab_derived"`
- `annotation_date` — ISO date string
- `source_variant` — one of: `"classic_miappe"`, `"genetic_resources"`, `"packed_isatab"`, `"multi_substudy"`, `"isa_xlsx"`
- `investigation` — object with: `investigationTitle`, `investigationDescription`, `associatedPublication` (single DOI string, not a list), `submissionDate`, `publicReleaseDate`, `license`, `miappeVersion`
- `study_metadata` — object with: `studyTitle`, `studyDescription`, `organism`, `genus`, `species`, `ncbiTaxonomyId`, `locationCountry` (list), `siteName`, `locationLatitude`, `locationLongitude`, `expeDesignType`, `expeDesignTypeAccession`, `obsUnitLevelHierarchy`, `obsUnitDesc`, `growthFacilityDesc`, `contactInst`, `studyStartDate`, `studyEndDate`
- `persons[]` — each: `personName` (flat full name, NOT separate first/last), `personAffiliation`, `personRole`, `personId` (ORCID URL), `personEmail`
- `biological_materials[]` — each: `biologicalMaterialId` (slugified), `organism`, `ncbiTaxonomyId`, `genus`, `species`, `infraspecificName`, `latitude`, `longitude`, `altitude`, `materialSourceId`, `materialSourceDoi`, `notes`
- `environment[]` — each: `envParam`, `envParamValue`, `unit`
- `observation_units[]` — each: `observationUnitId` (NOT `observationUnitDbId`), `observationUnitType`, `externalId`, `factorValues` (list of dicts), `spatialDistribution`
- `samples[]` — each: `sampleId`, `anatomicalEntity`, `anatomicalEntityAccession`, `sampleType`, `developmentStage`
- `observed_variables[]` — each: `variableId`, `variableName`, `methodName`, `methodDesc`, `scaleName`, `scaleType`, `traitEntity`, `traitEntityAccessionNumber`, `traitCharacteristic`, `traitCharacteristicAccessionNumber`
- `experimental_design` — object with: `expeDesignType`, `expeDesignTypeAccession`, `obsUnitLevelHierarchy`, `factors`

## What to check

1. **Field names match the target schema exactly.** No legacy names like `personLastName`, `personFirstName`, `observationUnitDbId`, `investigation.title`.
2. **Values are faithful** to the raw ISA-Tab files — not hallucinated, not silently dropped.
3. **Multi-source data** (multiple s_*.txt files, multiple isa_tab subfolders) is correctly unioned.
4. **CURIE decomposition for observed_variables:** PO/BTO/EO/CHEBI → `traitEntityAccessionNumber`; PATO/TO/CO_* → `traitCharacteristicAccessionNumber`.
5. **External IDs preserved** where present (URN for papoutsoglou, MIAPPE accession refs for le_floch).

## Output

**Write your verdict to this exact path using the Write tool:** `{result_path}`

The file contents MUST be a single JSON object:

```json
{
  "status": "approved" | "corrected",
  "notes": "1-3 sentences explaining what you found",
  "gold": { ... full corrected gold JSON ... }
}
```

The `gold` key MUST be present when `status == "corrected"` and absent when `status == "approved"`.

Do NOT also emit JSON on stdout — only write to the file. Keep `notes` short (1-3 sentences).

## Constraints

- DO NOT add fields the schema doesn't define.
- DO NOT make subjective improvements ("this is a typo").
- ONLY correct objective errors (wrong field name, missing extractable value, fabricated value, wrong type).
- If everything looks right after a reasonable inspection, return `approved`.
