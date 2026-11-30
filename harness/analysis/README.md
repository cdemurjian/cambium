# `harness/analysis/` — document index

Analysis, audit, and handoff documents accumulate here and **several older ones now contain claims
that have been disproven**. Read this index before trusting any document in this directory.

Currency as of **2026-08-06**.

---

## Read these first

| Doc | What it is | Currency |
|---|---|---|
| **`REPO_STATUS_260806.md`** | The canonical current state of the codebase — architecture as it actually exists, verified blockers, a 69-item open-items ledger, and a stale-doc table. Produced by a 7-reviewer survey with an adversarial verification pass; every claim re-checked against the working tree. | ✅ **Current** |
| **`MVP_TALK_ROADMAP_260806.md`** | Slide-by-slide gap analysis for the MVP/talk, the phased plan, model choice for the batch, and the open decisions. | ✅ **Current** |
| **`ASSESSMENT_RESULTS_260601.md`** | The 7-study quality evidence — verdicts, per-study before/after, and 6 follow-ups. The empirical justification for the fixes in `git stash@{0}`. Recovered from a transcript that was nearly lost to retention pruning. | ✅ Current (historical record) |
| **`QUESTION_QUALITY_SPEC_260814.md`** | Design for reducing the 63% bad-`unresolved_questions` rate found by the 8-study audit. Two phases: C (six root-cause fixes — prompt contradiction, archive caps, landing-page routing, GitHub precision) then A (a deterministic `question_quality.py` validator). Approved, not yet implemented. | ✅ Current (spec) |

---

## Handoffs — useful, but each contains verified errors

These were written to be read cold by a fresh agent, and mostly still are. `REPO_STATUS_260806.md` §8
lists every error found; the headline ones:

| Doc | Known errors |
|---|---|
| `CLI_RUNNER_STUDIES_HANDOFF_260603.md` | Says the skeleton crash hits **6 of 7** studies — it hits **2 of 7**. Picks `jordan-2017` as the discovery e2e "because non-Wiley" — it **is** Wiley (Mol Ecol 10.1111/mec.14341, `is_oa=False`). Names only knoch/le_floch as NER-pathological — 5 more runs exceed 50 MB vector files. Says "34 input PDFs" and "29 runner tests" — it's 35 PDFs / 32 unique papers and 27 tests. |
| `SESSION_HANDOFF_260601.md` | Its "ONE OPEN PROBLEM" (obsunits silently fails at runtime) was **never a bug** — it is `llm.py:1434-1437`'s deliberate skip-if-output-exists, hidden by a grep filter in the test script. The live consequence it misses: `cli.py --force` and `--only obsunits` silently no-op. |
| `ingest_acquisition_HANDOFF.md` | Says "~120 acquisition tests" — it's 174. Cites `outputs/acquisition_batch_260531` as current evidence; that batch **predates** the Dryad v2/OAuth + resolver merge. The 71% recovery figure is correct against the frozen denominator (the shipped compare script now prints an inflated 74%). |
| `WILEY_UNLOCK_HANDOFF.md` | Frames the fix as "set the token." Incomplete — `is_wiley_tdm_url` (`artifact.py:1836-1838`) only matches `api.wiley.com/*/tdm`; the supplements live on `onlinelibrary.wiley.com` and would not receive the header. No JATS `<supplementary-material>` parser exists. 0% implemented. |
| `pipeline_fixes_HANDOFF_260531.md` | Superseded by `SESSION_HANDOFF_260601.md`. |

---

## Specs and audits — historical, mostly shipped

| Doc | Status |
|---|---|
| `pipeline_quality_fixes_SPEC_260531.md` | All 18 fixes shipped (PR #7, #9). One commit each; SHAs in `REPO_STATUS_260806.md` §3. |
| `pipeline_quality_audit_260531.md` | **Reads as if none of the 18 fixes happened** — SPEC M6's required "fixes verified" section was never appended. |
| `pipeline_quality_audit_KICKOFF.md` | Historical kickoff for the above. |
| `ingest_acquisition_improvement_260529.md` | The acquisition design spec. P1/P1.5/P2/P3 all shipped. |
| `ingest_acquisition_KICKOFF.md` | Historical kickoff for the above. |
| `gold_scores_postfix_260531.md` | Gold scoring after F11. See `MVP_TALK_ROADMAP_260806.md` §5 for what still doesn't score and why. |
| `meta_analysis_260525.md` | Large cross-study analysis (58 KB), pre-dates the June work. |
| `ab_audit.md` | Early A/B audit, superseded. |

## Per-study review outputs (historical)

`claude/`, `codex/`, `model_prompt_4way/`, `phase2_alignment/`, `phase2_depth/`,
`phase2_5_followup/`, `phase2_5_hardened/` — per-study review markdown from earlier comparison
rounds. Historical; useful for methodology, not for current state.

## Tooling (not documents)

`evaluate.py`, `build_gold_from_isatab.py`, `isatab_gold_review.py`, `isatab_normalizer.py`,
`isatab_variants.py`, `report_skeletons.py`, `review_harness_runs.py`, `skeleton_summary.py`,
`visualize.py`, `acquisition_scripts/`.

⚠️ `evaluate.py` has two structural defects that pin specific sections at 0.000 regardless of
extraction quality — see `MVP_TALK_ROADMAP_260806.md` §5 before citing any score from it.

---

## Convention going forward

- Date-stamp new docs (`_YYMMDD`).
- When a doc is superseded, add a line to this index rather than deleting it.
- Handoffs are point-in-time; **verify before trusting**, especially file:line citations.
