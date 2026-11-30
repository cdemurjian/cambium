"""Deterministic quality annotation for `unresolved_questions`.

Pure functions: no network, no LLM, no imports from skeleton.py. Design and
rationale: harness/analysis/QUESTION_QUALITY_SPEC_260814.md.

An 8-study audit judged 41 of the corpus's 86 unresolved_questions and found 63%
were not clean gaps — declarative statements, questions describing acquisition
state rather than the study, and questions already answered elsewhere in the same
skeleton. These checks catch the mechanically-detectable subset.

Checks are split by trustworthiness and that split is part of the contract:
  Tier 1 (is_interrogative, pipeline_state_match) is deterministic and stated as
    fact.
  Tier 2 (answered_elsewhere_candidate) is a recall-oriented heuristic and is
    stated as a pointer for a human, never as a verdict. A check that confidently
    mislabels a real gap as already-answered is the same failure mode this
    pipeline exists to prevent.

ROUND-1 CORRECTION (2026-08-15): a full read of the 44-study corpus's 25
pipeline_state hits found only 1 (a RASPberry.zip partial-archive-expansion row)
matched the design's motivating scenario — "files already fetched, sitting on
disk, just not parsed". The other ~24 were genuinely unfetched *external*
deposits (SRA accessions, Wiley/journal Supporting Information behind a
paywall, ORNL DAAC/Dryad deposits never downloaded) — real, curator-actionable
gaps that were being told "files already on disk", which was false for them.
The defect was generalizing from one audit example (suarez Q3) to "any question
containing a not-fetched phrase". `pipeline_state_match` itself is unchanged
(it is still exactly "does this text use acquisition-state language", and its
own tests still hold it to that bar). What changed is `annotate_question_quality`:
it now also requires `_archive_in_hand_signal` — independent, stronger evidence
that an archive/deposit was already fetched and only partially expanded/parsed
(e.g. "expanded from ...zip", "only N of M ... files") — before it will emit the
"pipeline_state" verdict. A phrase-only hit with no in-hand evidence falls
through to the remaining checks instead of asserting a fact that is usually
false on real data.
"""

from __future__ import annotations

import re
from typing import Optional

QUALITY_CHECK_VERSION = "qq-1"

_INTERROGATIVE_STARTS = (
    "what", "which", "where", "when", "who", "whom", "whose", "why", "how",
    "is", "are", "was", "were", "do", "does", "did", "can", "could", "should",
    "would", "will", "has", "have", "had",
)

# Phrases using PIPELINE-acquisition-state language ("not fetched", "not
# downloaded", "the acquisition stage", etc). A match here is NOT by itself
# evidence that the described files are already sitting on disk: see the
# ROUND-1 CORRECTION note in the module docstring above — a 44-study corpus
# read found 24 of 25 hits on these patterns were genuinely unfetched
# EXTERNAL deposits (real, curator-actionable gaps), and only 1 matched the
# original suarez-Q3 "archive already downloaded, just not fully expanded"
# scenario that motivated this list. annotate_question_quality() additionally
# requires _archive_in_hand_signal before it will call a hit "pipeline_state".
# Some patterns (marked _SPECIFIC) are unambiguous acquisition-state phrasing
# and fire unconditionally. Others (marked _GENERIC) are narrowed to fire
# only when file/data context is present, to avoid false positives on
# domain-specific uses (e.g., botanical staging, experimental runs).
_SPECIFIC_PATTERNS = (
    r"\bwas not fetched\b",
    r"\bwere not fetched\b",
    r"\bnot downloaded\b",
    r"\bduring acquisition\b",
    r"\bthe acquisition stage\b",
)
_GENERIC_PATTERNS = (
    r"\bnot retrieved\b",
    r"\bnot staged\b",
    r"\bin this run\b",
)


def is_interrogative(text: Optional[str]) -> bool:
    """True when the entry is actually phrased as a question."""
    if not text or not str(text).strip():
        return False
    stripped = str(text).strip()
    if "?" in stripped:
        return True
    first = re.split(r"[^A-Za-z]+", stripped.lower(), maxsplit=1)[0]
    if first in _INTERROGATIVE_STARTS:
        # Wh-word initial, but no question mark. If it ends with a period, it is
        # likely a declarative topic-fronting (e.g., "Why the samples were pooled
        # remains unknown."), not a question. No punctuation is ambiguous, so
        # treat as interrogative to avoid false negatives on actual questions.
        if stripped.endswith("."):
            return False
        return True
    return False


def pipeline_state_match(text: Optional[str]) -> Optional[str]:
    """Return the matched acquisition-state phrase, or None.

    Specific patterns (fetched, downloaded, acquisition stage) fire unconditionally.
    Generic patterns (retrieved, staged, in this run) require file/data/acquisition
    context to avoid false positives on domain uses (e.g., botanical staging,
    experimental run context).

    A truthy return is necessary but NOT sufficient for the "pipeline_state"
    verdict in annotate_question_quality(). Real-corpus evidence (see the
    ROUND-1 CORRECTION note in the module docstring) found most matches here
    describe a genuinely unfetched *external* deposit, not files already on
    disk. The caller must also confirm _archive_in_hand_signal(text) before
    treating a match as proof the described files are already in hand.
    """
    if not text:
        return None
    lowered = str(text).lower()

    # Specific patterns — unambiguous about acquisition state
    for pattern in _SPECIFIC_PATTERNS:
        found = re.search(pattern, lowered)
        if found:
            return found.group(0)

    # Generic patterns — require file/data context to avoid false positives.
    # Note: "retriev" is excluded from keywords because "not retrieved" itself contains
    # "retriev", making the gate self-satisfying. Must require genuine context like
    # "file" or "acquisit" that doesn't come from the matched pattern.
    has_file_context = any(
        keyword in lowered for keyword in [
            "file", "data", "fetch", "download", "deposit",
            "acquisit", "supplement",
        ]
    )
    if has_file_context:
        for pattern in _GENERIC_PATTERNS:
            found = re.search(pattern, lowered)
            if found:
                return found.group(0)

    return None


# ROUND-1 CORRECTION: patterns that indicate an archive/deposit was already
# fetched and partially expanded or parsed — the design's actual motivating
# scenario (suarez Q3: 178 of 204 files sitting inside an already-downloaded
# archive). This is deliberately narrower than "mentions acquisition
# language": on a full 44-study corpus read, 24 of 25 pipeline_state_match
# hits were genuinely unfetched EXTERNAL deposits (SRA accessions, paywalled
# Wiley/journal Supporting Information, ORNL DAAC/Dryad records never
# downloaded) — real curator-actionable gaps, not pipeline noise. Bare
# "not fetched" / "not downloaded" / "not retrieved" phrasing alone is NOT
# sufficient signal that files are already on disk; require one of these
# additional, more specific phrasings before believing that.
_ARCHIVE_IN_HAND_PATTERNS = (
    r"\bexpanded from\b",
    r"\bwere expanded\b",
    r"\bpartially expanded\b",
    r"\bin the archive\b",
    r"\bextracted but\b",
    # "only 21 of the 204 ... files" — a partial-count phrasing that only
    # makes sense when some of the files in question are already in hand.
    r"\bonly\s+(?:the\s+)?\d[\d,]*\b[^.?!]{0,40}\bof\b[^.?!]{0,30}\d[\d,]*\b[^.?!]{0,30}\bfiles?\b",
)


def _archive_in_hand_signal(text: Optional[str]) -> bool:
    """True when text has specific evidence an archive/deposit is already in
    hand and only partially expanded/parsed, as opposed to merely describing
    acquisition-state language in the abstract (see _ARCHIVE_IN_HAND_PATTERNS
    docstring above for the corpus finding that motivated this split).
    """
    if not text:
        return False
    lowered = str(text).lower()
    return any(re.search(pattern, lowered) for pattern in _ARCHIVE_IN_HAND_PATTERNS)


# Words too common to carry signal when comparing a question to a note.
_STOPWORDS = frozenset({
    "that", "this", "these", "those", "there", "their", "them", "then", "than",
    "with", "from", "which", "what", "where", "when", "were", "was", "have",
    "has", "had", "the", "and", "for", "are", "but", "not", "any", "all",
    "given", "used", "using", "into", "onto", "each", "some", "only", "also",
    "study", "paper", "file", "files", "data", "row", "rows", "table", "tables",
    "value", "values", "does", "did", "can", "could", "should", "would", "will",
})

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_.\-]{3,}")


def _content_tokens(text: Optional[str]) -> set:
    """Distinctive lowercase tokens of 4+ chars, stopwords removed."""
    if not text:
        return set()
    return {t for t in _TOKEN_RE.findall(str(text).lower()) if t not in _STOPWORDS}


def answered_elsewhere_candidate(
    question: Optional[str],
    linkage_notes: Optional[list],
    threshold: float = 0.34,
) -> Optional[dict]:
    """Find a linkage_note that may already answer this question.

    HEURISTIC, tuned for recall. Returns the best-overlapping note and its score,
    or None. The score is the fraction of the QUESTION's distinctive tokens that
    appear in the note (an overlap coefficient, not Jaccard) — a long note should
    not be penalised for covering a short question.

    Never treat a hit as proof. The caller must present it as a pointer for a
    human to confirm, because a false positive here would dismiss a real gap.

    threshold default is 0.34, verified against the bezemer-2016 Q6 fixture
    (measured overlap 0.444) — do not tune below 0.25.
    """
    q_tokens = _content_tokens(question)
    if len(q_tokens) < 4:
        return None
    best: Optional[dict] = None
    for note in linkage_notes or []:
        if not isinstance(note, dict):
            continue
        text = note.get("note")
        n_tokens = _content_tokens(text)
        if not n_tokens:
            continue
        overlap = len(q_tokens & n_tokens) / len(q_tokens)
        if overlap >= threshold and (best is None or overlap > best["overlap"]):
            best = {"note": str(text), "overlap": round(overlap, 3)}
    return best


def annotate_question_quality(skeleton: dict) -> dict:
    """Annotate every unresolved_questions row with a quality verdict.

    Annotates in place and returns the skeleton. NOTHING IS DROPPED: this project's
    central claim is that it does not silently remove or invent data, and a
    validator that deleted evidence of its own judgement would undercut exactly
    that. Consumers (the curator handoff artifact) filter on `quality`.

    Check precedence, most to least certain:
      1. pipeline_state              (Tier 1, deterministic)
      2. not_interrogative           (Tier 1, deterministic)
      3. possibly_answered_elsewhere (Tier 2, heuristic — a pointer, not a verdict)

    pipeline_state requires BOTH pipeline_state_match (acquisition-state
    language) AND _archive_in_hand_signal (specific evidence the archive/deposit
    is already in hand and only partially expanded/parsed) before it fires — see
    the ROUND-1 CORRECTION note in the module docstring. A phrase-only hit with
    no in-hand evidence is usually a genuinely unfetched external deposit, which
    is a real, curator-actionable gap, not pipeline noise; it falls through to
    the remaining checks instead.
    """
    questions = skeleton.get("unresolved_questions")
    if not isinstance(questions, list):
        skeleton["unresolved_questions"] = []
        return skeleton
    notes = skeleton.get("linkage_notes")
    notes = notes if isinstance(notes, list) else []

    for row in questions:
        if not isinstance(row, dict):
            continue
        text = row.get("question")

        if not text or not str(text).strip():
            # Nothing to assess. A missing/empty question is neither a
            # confirmed statement nor a confirmed question, so don't assert
            # anything false about it (e.g. do NOT stamp not_interrogative,
            # which would imply an author wrote a declarative statement).
            row["quality"] = None
            row["quality_reason"] = None
            row["quality_check_version"] = QUALITY_CHECK_VERSION
            continue

        verdict = None
        reason = None

        phrase = pipeline_state_match(text)
        if phrase and _archive_in_hand_signal(text):
            verdict = "pipeline_state"
            reason = (
                f"Describes acquisition state, not a gap in the study (matched "
                f"{phrase!r}). A curator may be sent after files already on disk."
            )
        elif not is_interrogative(text):
            verdict = "not_interrogative"
            reason = (
                "Recorded as a statement rather than a question; this belongs in "
                "linkage_notes."
            )
        else:
            hit = answered_elsewhere_candidate(text, notes)
            if hit:
                verdict = "possibly_answered_elsewhere"
                reason = (
                    f"HEURISTIC (verify before acting): a linkage_note overlaps "
                    f"{hit['overlap']:.0%} of this question's distinctive terms — "
                    f"\"{hit['note'][:240]}\""
                )

        row["quality"] = verdict
        row["quality_reason"] = reason
        row["quality_check_version"] = QUALITY_CHECK_VERSION

    return skeleton
