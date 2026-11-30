"""Guards on the file-enrichment prompt's internal consistency.

These assert on the PROMPT TEXT, not on model behavior. A prompt edit cannot be
unit-tested for effect; this only prevents silently re-introducing a rule that
contradicts another rule in the same file.
"""

from pathlib import Path

import pytest

PROMPT = Path(__file__).resolve().parents[1] / "harness" / "skills" / "file_enrichment.md"


@pytest.fixture(scope="module")
def prompt_text() -> str:
    return PROMPT.read_text(encoding="utf-8")


class TestNoFabricationContradiction:
    def test_prohibition_is_present(self, prompt_text):
        """The rule we keep: never synthesize placeholder rows to hit a count."""
        assert "Never fabricate rows to match a narrative count." in prompt_text
        assert "A known count is not a fabrication license." in prompt_text

    def test_synthetic_id_instruction_is_absent(self, prompt_text):
        """The rule we delete: 'emit synthetic row IDs of the form ...'.

        Both copies (the Extraction Rules one and the file-type one) instructed the
        subagent to invent `<docId>_<objectFamily>_<index>` rows, which is exactly
        what the prohibition forbids.
        """
        assert "emit synthetic row IDs of the form" not in prompt_text
        assert "generate synthetic row IDs of the form" not in prompt_text

    def test_no_instruction_to_record_synthetic_id_decisions(self, prompt_text):
        """The linkage_notes checklist must not ask for a decision that cannot occur."""
        assert "synthetic-ID\n  generation" not in prompt_text
        assert "synthetic-ID generation" not in prompt_text


class TestUnresolvedQuestionContract:
    def test_contract_section_exists(self, prompt_text):
        assert "#### What belongs in `unresolved_questions`" in prompt_text

    def test_requires_interrogative_form(self, prompt_text):
        assert "Write it as a question" in prompt_text

    def test_forbids_pipeline_state_questions(self, prompt_text):
        """suarez Q3 sent a curator after 178 files already on their disk."""
        assert "not a gap in the pipeline" in prompt_text
        assert "was not fetched" in prompt_text

    def test_requires_cross_reference_first(self, prompt_text):
        """Both nagle misses were a legends file in the same archive as its tables."""
        assert "check every other retrieved file first" in prompt_text

    def test_forbids_restating_a_linkage_note(self, prompt_text):
        assert "already stated in `linkage_notes`" in prompt_text

    def test_forbids_asking_the_pipeline_to_do_something(self, prompt_text):
        """The 2026-08-15 A/B audit found rule 2 being violated in its own output.

        Both post-fix wieghill-2018 questions were interrogative (rule 1 satisfied)
        and about a real missing roster, but each welded on a request for the
        pipeline to act — "can the Supplementary Material ... be fetched and re-run
        through file-enrichment", "can they be downloaded into this run's `files/`
        directory". Rule 2 banned pipeline-STATE descriptions; it did not ban
        pipeline-ACTION requests, so the model routed around it.
        """
        assert "Do not ask the pipeline to do something" in prompt_text
        assert "be fetched and re-run" in prompt_text
        assert "downloaded into this run" in prompt_text

    def test_forbids_compound_questions(self, prompt_text):
        """Both failures were compounds: a legitimate question welded to a request.
        A compound also defeats the validator, which judges one verdict per entry."""
        assert "Ask one thing per entry" in prompt_text
