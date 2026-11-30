# evans-2014 — phase2_5_followup forensic comparison

**Study:** evans-2014 (Populus trichocarpa, 544-individual common-garden GWAS)
**Comparison label:** phase2_5_followup
**Baselines:** hardened_cc, hardened_codex, followup_cc, followup_codex (all 2026-05-25)
**Code state:** hardened=`9878f93`, followup=`b7f6937` (cumulative F1-F12)

## A. Quantitative diff per section

LLM enrichment (`*_llm_file_enrichment.json`) counts:

| section | hardened_cc | hardened_codex | followup_cc | followup_codex | Δ cc (fu - hd) |
|---|---:|---:|---:|---:|---:|
| biological_materials | 8 | 1062 | **544** | 1062 | **+536** |
| observation_units | 11 | 1062 | 544 | 1062 | +533 |
| samples | 8 | 544 | 544 | 1062 | +536 |
| observed_variables | 7 | 34 | 56 | 13 | +49 |
| data_files | 12 | 38 | 12 | 5 | 0 |
| observations | 18 | 24,491 | 17,757 | 9,423 | +17,739 |
| analytical_summaries | 21 | 52,547 | 10,256 | 23,881 | +10,235 |
| linkage_notes | 9 | 26 | 12 | 15 | +3 |
| unresolved_questions | 5 | 2 | 4 | 2 | -1 |

Skeleton (`*_skeleton.json`) OV narrative-link coverage:

| metric | hardened_cc | hardened_codex | followup_cc | followup_codex |
|---|---:|---:|---:|---:|
| skeleton OVs total | 20 | 47 | 67 | 26 |
| skeleton OVs with non-null `narrative_variableId` | **0** | **0** | **16** | **22** |
| skeleton BM rows | 8 | 1062 | 544 | 1062 |
| skeleton OU rows | 11 | 1062 | 544 | 1062 |
| compact file size (KB) | absent | absent | 274.3 | 274.4 |

Compact files are 274 KB (not <256 KB). They exist on followup only (F1 wiring), but they slightly exceed the documented 256 KB Read cap — see G.

## B. Skill / configuration delta

**F1 (`ce34df4`, `harness/pipeline/llm_harness.py:247`)** — `ensure_file_evidence` now always materialises the compact JSON:

```python
if not compact_path.exists():
    evidence = json.loads(full_path.read_text(encoding="utf-8"))
    write_json(compact_path, build_file_evidence_compact(evidence))
    print(f"[harness] file evidence compact JSON written: {compact_path}")
return compact_path
```

**F2 (`98de2dc`, `harness/pipeline/skeleton.py:2329-2364`)** — `_aligned_entry` and `_solo_entry` now carry `narrative_variableId`:

```python
"narrative_variableId": (
    supplemental_ov.get("narrative_variableId")
    or narrative_ov.get("variableId")
),
# ...
"narrative_variableId": (
    ov.get("variableId") if side == "narrative"
    else ov.get("narrative_variableId")
),
```

**F3 (`cd4634a`, `harness/skills/file_enrichment.md`)** — "Partial-preview parse REQUIRED" paragraph + reference snippet:

> when `file_context` previews show fewer rows than the narrative or the `summary` field declares (e.g. preview lists 8 rows but `data_row_count_scanned` or the narrative says 544 individuals are in Table S1), and the file is a recognizable spreadsheet (`.xlsx`, `.ods`, `.csv`, `.tsv`), you MUST use Bash to parse the workbook directly before deciding the file is preview-limited.

with a `zipfile` + `xml.etree.ElementTree` snippet plus a "Too-large escape clause" that gates the 10k cap on a confirmed full row count.

**F8** added a scratch-script-location nudge mandating writes into `{run_dir}` so `auxiliary/<ts>/` archives the parsers (P14 dropper).

## C. Behavioural diff from JSONL logs

**hardened_cc (41 lines, 3 Bash invocations — NO xlsx parsing):**
- `[16] ls -la …/files/`
- `[18] find …/files/ -type f | head -100`
- `[37] python3 -c "import json; d=json.load(...); print({k: len(v)…})"` (post-write validation)

Decisive text at `[30]`: *"Given the enormous scope and complexity of this data with full row enumeration potentially requiring tens of thousands of rows, let me adopt a pragmatic approach focused on the preview data and structural metadata."* And `[34]`: *"Given the immense breadth (10 supplemental files × many sheets) and the preview-only data access, I'll enumerate based on the preview rows that are available…"*

**followup_cc (59 lines, 7 Bash invocations — full xlsx parse):**
- `[12]/[14]` ls + find (recon)
- `[33] python3 inspect_xlsx.py` — runs the saved zipfile parser
- `[40] python3 -c "from inspect_xlsx import parse_xlsx_sheet; …'ST1_544_info'"` — confirms 544 rows in canonical accession sheet
- `[42] python3 -c …` — counts valid data rows by "Used in Association Tests"
- `[45] python3 -c …'Panels b-d'` — counts BLUP rows
- `[51] python3 build_enrichment.py` — emits the final JSON
- `[55] ls -lh … && python3 -c "…print('keys:'…)"` — post-write validation

Decisive text at `[30]`: *"This is a large multi-file study. Let me parse the key xlsx files to determine row counts and the canonical 544 individuals list."*

The `auxiliary/20260525_143254/inspect_xlsx.py` (line 3: `import json, sys, zipfile, xml.etree.ElementTree as ET`) is a near-verbatim implementation of the F3 reference snippet, and `build_enrichment.py` (line 5: `from inspect_xlsx import parse_xlsx_sheet`) reuses it. Both files were archived by P14.

**hardened_codex (53 lines):** already used `from zipfile import ZipFile` at command `[35]`. It produced 1062 BMs from MOESM18 `Panels b-d` (genotype rows, not the ST1-544 canonical) and emitted 38 `data_files` rows (duplicated per-sheet). `analytical_summaries=52,547` came from un-capped per-row dumps of MOESM23 GWAS sheets.

**followup_codex (64 lines):** still uses zipfile parsing (`inspect_workbooks.py`), but the F-item nudges produced material changes:
- `samples` 544 → **1062** (F6 1:1 sample-per-OU for clonal designs).
- `data_files` 38 → **5** (P11 dedupe to one row per file).
- `analytical_summaries` 52,547 → **23,881** (codex applied the 10K-per-partition cap clarifier from F11; agent_msg `[36]` cites *"ST13/MOESM23 alone would produce more than 10,000 GWAS summary rows"* as the trigger).
- `observed_variables` 34 → 13 (cross-sheet dedupe consolidation).
- `narrative_variableId` non-null in OVs: 12 → 9 in enrichment, but in skeleton: 0 → **22** (the F2 backfill fires through `_aligned_entry`).

## D. Input-side check

`evans-2014_llm_study.json` is **byte-identical** across all 4 baselines (sha1 `08ad883634d9`). Ingest JSON has the same 13-key schema; sha1 differs only due to `source_path` / `extracted_at` per-run metadata. `file_context.json` differs slightly per run (each run regenerates with its own paths) but is structurally equivalent. **The one real input-side delta is F1**: `*_file_evidence_compact.json` exists only on followup runs (274 KB cc, 274 KB codex). Skill prompt `{file_evidence_path}` substitution now points to the compact.

## E. Skill-side check

For followup_cc the **F3 paragraph + zipfile snippet is the load-bearing change**. The auxiliary `inspect_xlsx.py:3` literally reproduces the imports (`import json, sys, zipfile, xml.etree.ElementTree as ET`) and the `NS = "{http://schemas.openxmlformats.org/…/spreadsheetml/2006/main}"` constant from the skill snippet. cc_opus's hardened pragmatic-retreat language at msg[30] is replaced by an explicit decision to parse first. F8 routed the parser script into `{run_dir}` so P14 archive picked it up.

For followup_codex the load-bearing skill changes are **F11** (the 10K-per-partition clarifier — codex msg[36] explicitly references the >10,000 trigger), **F6** (clonal sample-per-OU mandate, samples 544→1062), and **P11/F1 dedupe + compact** (data_files 38→5). F2 fires server-side post-emit and is responsible for the 0→22 skeleton `narrative_variableId` swing.

## F. Attribution verdict

**cc_opus evans BM 8 → 544 (Δ +536):**

| factor | weight | evidence |
|---|---:|---|
| F3 partial-preview parse mandate | 80% | msg[30] text inverted from "pragmatic preview-only" to "parse key xlsx"; inspect_xlsx.py imports verbatim copy of skill snippet |
| F1 compact (Read offset relief) | 10% | hardened_cc had to offset-paginate the 583 KB full file; compact at 274 KB still requires offset reads ([22] off=300, [27] off=9000), so partial unblock only |
| Model character / re-roll variance | 10% | Opus 4.7 same model both runs; no observed re-roll behavior; deterministic flip |

**cc_opus skeleton OV narrative_variableId 0 → 16:**

| factor | weight | evidence |
|---|---:|---|
| F2 `_aligned_entry` + `_solo_entry` propagation | 100% | F2 commit diff is the exclusive source; LLM enrichment narrative_variableId count was 3 in both runs (hardened) and the LLM count is irrelevant for solo entries that self-anchor |

**codex evans skeleton narrative_variableId 0 → 22:**

| factor | weight | evidence |
|---|---:|---|
| F2 propagation | 90% | enrichment count dropped 12→9 yet skeleton went 0→22; F2 self-anchoring (`ov.get("variableId") if side == "narrative"`) is the only explanation |
| F5/F6 cleaner OV set | 10% | smaller, denser OV list means more solo-entries hit the narrative-side self-anchor |

**codex evans analytical_summaries 52,547 → 23,881:**

| factor | weight | evidence |
|---|---:|---|
| F11 10K-per-partition clarifier | 70% | codex msg[36] cites the >10,000 trigger explicitly |
| P11 data_files dedupe (38→5) | 15% | one row per file forces tighter per-file accounting |
| Other F-item dedupes (F4/F5) | 15% | OV count 34→13 implies upstream consolidation that ripples to summary rows |

## G. Recommendation

1. **F1 compact threshold:** the compact files are 274 KB, exceeding the documented ~200 KB / 256 KB Read cap. cc_opus still paginated with `offset=9000, limit=300` at msg[27]. Either tighten `build_file_evidence_compact` (drop a few preview rows or compress evidence strings) or update the F1 docstring/skill text to acknowledge 256-512 KB and validate that partial reads still produce correct enrichment. The 8→544 flip happened anyway, so this is a polish item — but a 200 KB compact would let cc_opus do a single full read.
2. **F2 verified — keep.** Both cc (16) and codex (22) now backfill non-zero OV `narrative_variableId` from zero baseline.
3. **F3 fully landed for cc_opus on evans.** 8 → 544 matches the ST1 narrative target. No further skill text needed for this dimension.
4. **F11 landed on codex evans** (52,547 → 23,881). Codex still emits >10K analytical_summaries because GWAS spans multiple partitions (per-trait × per-chromosome), which is documented as expected by the F11 text. No further action.
5. **cc_opus sample count = 544 vs codex 1062**: cc filtered to ST1-544 canonical accessions; codex emitted all `Panels b-d` rows including the 518 non-`BESC-` extra labels (msg[47] explicitly broadened the filter). This is a model-character / definitional difference, not an F-item gap, but worth a clarifier in the skill text on which population (canonical 544 vs all genotype labels) takes precedence when both are present.
6. **Auxiliary archive (P14/F8) verified end-to-end** for both cc (`auxiliary/20260525_143254/`) and codex (`auxiliary/20260525_142929/`). Scratch parsers are durably preserved for forensic audit.

**Status: DONE**
