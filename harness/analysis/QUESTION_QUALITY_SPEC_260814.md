# Design — Reducing CAMBIUM's bad-question rate

**Date:** 2026-08-14
**Status:** approved, ready for implementation planning
**Scope:** two sequential phases — C (root causes) then A (deterministic validator)

---

## 1. Problem

An 8-study audit judged 41 of CAMBIUM's 86 `unresolved_questions` against the source PDF,
the parsed text, the supplemental files, and the final skeleton. Result:

| Verdict | Count | Share |
|---|--:|--:|
| GENUINE — the refusal was correct | 15 | 37% |
| PARTIAL — overstates the gap | 7 | 17% |
| MISSED — the answer was retrievable | 13 | 32% |
| MALFORMED — not a real question | 6 | 15% |

**63% of reported gaps are not clean gaps.**

The *no-fabrication* claim survives: no synthesized value or placeholder row was found
standing in for missing data anywhere in the audit. What fails is the weaker claim that
every recorded gap is real.

Causes, from the audit:

- **9 of 13 misses** were files already staged on disk, not read deeply enough.
- **0 of 13** were PDF text-extraction losses. Parsing is not the bottleneck.
- **4 of 13** were already answered elsewhere in CAMBIUM's own output.
- The 6 malformed entries trace to `unresolved_questions` having exactly **one line** of
  definition in the subagent prompt (`file_enrichment.md:167`).

Two severe individual defects surfaced alongside and are in scope:

- **jordan-2017**: 310 of 338 `analytical_summaries` rows (92%) are Arabidopsis gene IDs
  from the `goatools` package's bundled demo data, in a *Eucalyptus microcarpa* study.
  Verified directly: `study.txt` contains `AT2G25340`, `AT4G32150`, `AT2G23970`…
- **suarez-gonzalez-2016**: the RASPberry ancestry index polarity was inferred backwards
  from README prose (r=+0.769 where the join gives −0.752), propagating inverted labels
  through 2,100 observations. *Not independently re-verified — see §6.*

---

## 2. Decisions taken

| Decision | Choice | Rationale |
|---|---|---|
| Target | Both existing corpus and future runs | The talk needs the current corpus defensible; the pipeline needs the root causes gone |
| Validator behavior | Annotate in place, drop nothing | Deleting evidence in a no-fabrication project is itself a risk; counts stay auditable |
| Retrieval aggressiveness | Raise the caps properly | Measurement showed the blast radius is one archive (§3, C3) |
| Sequencing | C first, then A | C is the higher-confidence diff; A builds on it |

---

## 3. Phase C — root causes

All six only take effect on a re-run. None improves what is on disk today.

### C1 · Resolve the fabrication contradiction

**File:** `harness/skills/file_enrichment.md`

The prompt contradicts itself on the same situation:

- Lines 288–308 (prohibition): narrative cites N individuals, no retrieved file enumerates
  them → *"emit ZERO … Do NOT synthesize sequential placeholder IDs (`<study>_BM_0001…`) …
  Emitting zero is the correct, honest outcome."*
- Lines 406–410 (instruction): *"the paper says 'Table S1 lists 86 accessions' but Table S1
  itself was not downloaded"* → *"emit synthetic row IDs of the form
  `<docId>_<objectFamily>_<index>` (e.g. `geraldes-2015_BM_0001`)."*
- Lines 188–195 are a third copy of the instruction.

The prohibition is the newer text: it references the F12b `expected_counts` threading, the
`deposit_id`/`resolved` structured fields, and the skeleton's honest-zero backfill, none of
which existed when the synthetic-ID text was written.

**Change:** delete lines 188–195 and 406–410; remove "synthetic-ID generation" from the
`linkage_notes` list at line 163. The prohibition block (288–328) becomes the single rule.

**⚠️ Behavior change.** Studies that previously emitted synthetic rows will emit zero on
re-run. knoch-2024's 477 synthetic `biological_materials` become 0. This is the intended
behavior, but it moves counts and must be stated rather than discovered.

### C2 · Give `unresolved_questions` a real definition

**File:** `harness/skills/file_enrichment.md:167`

Currently one sentence: *"Use `unresolved_questions` for ambiguities you cannot resolve
confidently."* Replace with a definition encoding what the audit found. A valid entry must:

1. be **interrogative** — a question, not a declarative statement or a policy proposal;
2. describe a gap in the **source**, not in pipeline state — *"was not fetched in this run"*
   is not a question about the study;
3. not be answerable from files already provided;
4. not restate an existing `linkage_note`;
5. carry `evidence_text` quoting the source that establishes the gap.

Targets the 6 malformed and the 4 already-answered.

### C3 · Raise the archive caps

**File:** `harness/pipeline/config.py:265-266`

```
MAX_ARCHIVE_MEMBERS             200    → 2000
MAX_ARCHIVE_UNCOMPRESSED_BYTES  100 MB → 1.2 GB
```

**Measured blast radius: one archive.** Every archive in the corpus was enumerated:

| archive | members | uncompressed |
|---|--:|--:|
| RASPberry.zip | **355** | **1,060 MB** |
| LD_Haploview.zip | 56 | 3,204 MB |
| Tajima_NucleotideDiversity.zip | 21 | 3,995 MB |
| Original_data_set_ch6_12_15.zip | 4 | 9,385 MB |
| 19 others | ≤23 | ≤92 MB |

Only RASPberry.zip exceeds the member cap. The uncompressed distribution has a clean gap —
nothing between 92 MB and 1,060 MB — so 1.2 GB unlocks RASPberry and nothing else; the next
archive up is 1,557 MB and stays closed. Note 500 MB would not have unlocked it at all.

`MAX_ARCHIVE_NODES = 500` stays (355 < 500). The 50 MB per-member `MAX_SUMMARIZE_BYTES` stays,
so no single huge member is read.

Recovers 3 suarez misses, including the material for the polarity defect.

### C4 · Stop discarding landing pages and publisher HTML

**File:** `harness/pipeline/artifact.py:1053-1058`

Repository landing pages and publisher full-text HTML land in `skipped_files` with reason
*"not a prioritized supplemental evidence file"*. They carry per-file download URLs, licences,
and supplement manifests:

- `dryad.ms580.html` states verbatim *"SNP data were available only for 768 trees of these
  856 phenotyped trees"* — the answer to resende Q1 — plus `contentUrl` values and the CC0
  licence that leaves `investigation.license` null.
- wieghill's `full.html` names DataSheet1.pdf / DataSheet1.xlsx / DataSheet2.xlsx with MIME
  types — the answer to its supplement-location question.

Recovers resende ×2, wieghill ×1.

### C5 · Require cross-referencing before declaring a gap

**File:** `harness/skills/file_enrichment.md`

Instruct: before writing an `unresolved_questions` entry, check whether another retrieved file
answers it — legends ↔ tables, README ↔ data, workbook ↔ its own other sheets. Both nagle
misses were a legends DOCX sitting in the same archive as the tables it explains, one of them
already present in `file_evidence_compact.json` which the harness demonstrably read.

Recovers nagle ×2.

### C6 · Extend software-rejection to GitHub

**File:** `harness/pipeline/artifact.py:1329` (`github_contents_classification`)

The function deliberately recurses `data/` even when `is_code_repo` is true — its docstring
says *"A repo can be both code AND carry a data/ dir — recurse only the data dirs in that
case."* `goatools` trips `is_code_repo` (setup.py) **and** ships `data/`, so its demo files
were harvested into a Eucalyptus study.

**Change: default-deny.** When `is_code_repo` is true, do not harvest `data/` at all. Record
the rejection in `_NON_DATA_REPO_RECORDS` so a later HTML-scrape route cannot re-discover the
same files as data — the identical cross-route guard the Zenodo path already needs.

An earlier draft made this conditional on the repository being named in the paper's
data-availability statement. That is **rejected as unimplementable**: the DAS is detected in
only 3 of 23 corpus studies (`ingest.py:982-984` gates on a literal `"Data Availability"`
section key, and 10 of 23 studies produce `detected_sections == []`), so the condition would
almost never be satisfiable and an implementer would have to invent the behavior.

**Escape hatch:** an explicit `GITHUB_DATA_REPO_ALLOWLIST` constant in `config.py`, empty by
default. A genuine code-repo-that-also-hosts-the-study's-data can be added by URL. Deliberate
and visible beats inferred.

This mirrors the existing `zenodo_skip_reason` / `NON_DATA_ZENODO_TYPES` /
`_NON_DATA_REPO_RECORDS` machinery, which already rejects software deposits — so it is an
extension of an established pattern, not a new mechanism.

**Cost of default-deny:** a code repo that genuinely carries the study's data is now missed
until allowlisted. Judged acceptable — the corpus has one known instance of GitHub `data/`
recursion and it was harmful in that instance.

**Remediation, required separately:** `input_pdfs/files/jordan-2017/data/` still holds
`goatools.html` and `association.txt`. The staged tree feeds every future `--use-staged-files`
run regardless of the code fix, so these must be purged or the study re-staged.

---

## 4. Phase A — deterministic validator

**New file:** `harness/pipeline/question_quality.py`

One public function. Pure, no network, no LLM, idempotent:

```python
annotate_question_quality(skeleton: dict) -> dict
```

Placed in its own module rather than inside `skeleton.py` because `skeleton.py` is already
143 KB / ~3,300 lines / 36 post-processing steps at 52% coverage, and because these checks
read `unresolved_questions` against `linkage_notes` against emitted values — an auditing
concern, not an assembly concern. A separate module also lets the planned curator-handoff
exporter reuse it without importing skeleton assembly.

### Checks, split by trustworthiness

The tiers are part of the contract, not an implementation detail. A check that confidently
mislabels a real gap as "already answered" is the same failure mode this project exists to
prevent, so Tier 2 output is explicitly a suggestion.

**Tier 1 — deterministic, high precision. Stated as fact.**

| `quality` | Rule | Audit evidence |
|---|---|---|
| `not_interrogative` | No question mark and no leading interrogative word | Declarative entries in 5 of 8 studies (resende 3/7, bezemer 4/6, evans 4/5) |
| `pipeline_state` | Matches a phrase set describing acquisition state: *"was not fetched"*, *"not retrieved in this run"*, *"not downloaded"* | suarez Q3 — a curator would re-request 178 files already on their disk |

**Tier 2 — heuristic, tuned for recall. Stated as a pointer.**

| `quality` | Rule | Audit evidence |
|---|---|---|
| `possibly_answered_elsewhere` | Lexical overlap between the question and this skeleton's `linkage_notes` or populated fields; the candidate note is **quoted** in `quality_reason` | bezemer Q6 — the coordinate-datum question, answered at High confidence in its own linkage notes |

Tier 2 will produce false positives. That is acceptable because nothing is dropped: its job is
to turn "read all 86 questions" into "read the 10 flagged ones."

### Output

Two fields written onto each `unresolved_questions` row:

- `quality` — one of the enum values above, or `null` when no check fires
- `quality_reason` — human-readable, quoting the matched evidence

No date field: a timestamp makes every `--only skeleton` re-run produce a diff even when
nothing changed, and this repo re-runs across 40 dirs routinely. A check-version constant is
used instead.

No change to `file_enrichment_output_schema.json` — these are skeleton-level annotations, not
subagent output.

### Wiring

One call late in `skeleton.py`'s post-processing chain. Applied to the existing corpus with
`--only skeleton` across all 23 run dirs — no LLM spend, same mechanism as the taxonomy
backfill in `50b09db`.

---

## 5. Testing and verification

### What can be unit-tested

| Item | Test |
|---|---|
| C3 | Real-archive test against RASPberry.zip asserting >200 members expand |
| C4 | Dryad landing HTML no longer appears in `skipped_files` |
| C6 | A code-repo-with-`data/` fixture is rejected and recorded in `_NON_DATA_REPO_RECORDS`; a data-only repo is still harvested; an allowlisted code repo is harvested |
| A (Tier 1) | Verbatim fixtures from the audit — suarez Q3's exact wording, the resende declaratives |
| A (Tier 2) | bezemer Q6 against its own linkage note; plus a negative case that must NOT flag |

All TDD'd red→green. Suite baseline: **581 passed, 1 pre-existing unrelated failure**
(`tests/test_build_gold_from_isatab.py`).

### What cannot be unit-tested

**C1, C2, and C5 are prompt edits. No unit test can prove a prompt change worked.** Stating
this plainly rather than writing a test that asserts the file contains a string.

Verification requires a paid re-run. Minimum useful set is two studies:

- **suarez-gonzalez-2016** — exercises C3 and C4
- **jordan-2017** — exercises C6; must run live, without `--use-staged-files`

### Measuring the headline number

The 63% can only be re-measured by re-running the audit workflow over the same 8 studies with
the same prompts. Anything else is inference. Phase A's contribution is measurable immediately
and for free via `--only skeleton` + a re-count.

---

## 6. Known risks and open items

1. **The suarez polarity defect is unverified.** The audit's claim that ancestry labels are
   inverted across 2,100 observations came from one agent and was not independently re-checked.
   It must be confirmed before that study is used for anything, and it is a data-correctness
   bug distinct from question quality.
2. **C1 moves counts.** Any figure quoted from a pre-fix run may not reproduce post-fix.
3. **C3 expands ~1 GB to disk for one study.** `outputs/` is already 24 GB. NER behavior on the
   expanded suarez evidence should be watched — the corpus has prior NER pathologies
   (knoch-2024 has never completed).
4. **Tier 2 precision is unmeasured** until it runs against all 86 questions and a human reads
   the flags.
5. **`mckown-2018` has cross-document ingest bleed** — its `section_text_plain.References` is
   Jordan et al. 2017. Out of scope here; needs its own investigation into how far it spreads.

---

## 7. Out of scope

- The samplesheet exporter and the SRA accession fixes (separate workstream, deferred).
- The observed-variable naming defect — 43% of OVs share a `variableName`; ruled as a naming
  fix, not a count fix, and tracked separately.
- The four structurally-unfillable MIAPPE fields (`sampleType`, `collectionMethod`,
  `storageMethod`, `altitude`) absent from the enrichment schema entirely.
- The gold-standard evaluation repair.
