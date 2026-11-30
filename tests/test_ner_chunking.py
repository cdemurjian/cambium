"""TDD for bounded-memory NER chunking.

The old _chunked_nlp built every chunk Doc into a list and concatenated them with
Doc.from_docs() — so peak memory scaled with TOTAL text (the combined Doc holds all
tokens), which OOMs on the 35M-char codex inputs. iter_nlp_chunks streams ONE Doc at
a time (no concat) and yields the global char/token offset for each chunk, so callers
can extract plain results per chunk, discard the Doc, and merge — bounding peak memory
to ~one chunk while keeping global positions identical to a single combined Doc.
"""
import inspect
import json

import spacy

from harness.pipeline.ner import (
    NER_MAX_INPUT_CHARS,
    VECTOR_SENTENCE_MAX_CHARS,
    _shift_offsets,
    _vector_result,
    extract_file_enrichment_text,
    iter_nlp_chunks,
)


def test_iter_nlp_chunks_is_a_generator():
    nlp = spacy.blank("en")
    g = iter_nlp_chunks(nlp, "a b c", chunk_size=1000)
    assert inspect.isgenerator(g), "must stream (generator), not return a list of all docs"


def test_single_chunk_yields_one_doc_at_offset_zero():
    nlp = spacy.blank("en")
    text = "Hello world. Foo bar baz."
    out = list(iter_nlp_chunks(nlp, text, chunk_size=10_000))
    assert len(out) == 1
    doc, char_off, tok_off = out[0]
    assert char_off == 0
    assert tok_off == 0
    assert doc.text == text  # small input == identical to plain nlp(text)


def test_multi_chunk_offsets_contiguous_and_reconstruct_text():
    nlp = spacy.blank("en")
    text = "\n".join(f"line number {i} with several words here." for i in range(300))
    chunks = list(iter_nlp_chunks(nlp, text, chunk_size=500))
    assert len(chunks) > 1, "expected multiple chunks for this input + small chunk_size"
    rebuilt = ""
    expected_char = 0
    expected_tok = 0
    for doc, char_off, tok_off in chunks:
        assert char_off == expected_char, "char offsets must be contiguous (no gap/overlap)"
        assert tok_off == expected_tok, "token offset must be the cumulative token count"
        rebuilt += doc.text
        expected_char += len(doc.text)
        expected_tok += len(doc)
    assert rebuilt == text, "streaming must lose no text (no overlap, no gap)"


def test_no_newline_giant_line_still_chunks_without_infinite_loop():
    nlp = spacy.blank("en")
    text = "x" * 2500  # single token-ish blob, no newline
    chunks = list(iter_nlp_chunks(nlp, text, chunk_size=1000))
    assert len(chunks) == 3  # hard split at 1000/1000/500
    assert sum(len(d.text) for d, _, _ in chunks) == len(text)


def test_shift_offsets_globalizes_positions():
    items = [
        {"text": "x", "start_char": 5, "end_char": 6, "start_token": 1, "end_token": 2},
        {"text": "y", "start_char": 0, "end_char": 3},  # no token keys present
    ]
    out = _shift_offsets(items, char_off=100, token_off=50)
    assert out[0]["start_char"] == 105 and out[0]["end_char"] == 106
    assert out[0]["start_token"] == 51 and out[0]["end_token"] == 52
    assert out[1]["start_char"] == 100 and out[1]["end_char"] == 103


def test_shift_offsets_zero_is_noop():
    items = [{"start_char": 7, "end_char": 9, "start_token": 3, "end_token": 4}]
    out = _shift_offsets(items, 0, 0)
    assert out[0] == {"start_char": 7, "end_char": 9, "start_token": 3, "end_token": 4}


def test_vector_result_truncates_long_sentence():
    # On concatenated tabular file_enrichment dumps, spaCy finds no sentence boundary,
    # so sent_span.text is a multi-KB blob. Storing it raw on every vector result blew
    # ner_vectors.json to 2.7 GB (and ~5-6 GB RSS). The sentence must be truncated.
    long_sentence = "leaf area measurement " * 1000  # ~22 KB, no sentence boundary
    r = _vector_result("TRAIT", "leaf area", "leaf area", 0.9, 10, 19, long_sentence)
    assert len(r["sentence"]) <= VECTOR_SENTENCE_MAX_CHARS
    assert r["sentence"] == long_sentence[:VECTOR_SENTENCE_MAX_CHARS]
    # the actual match fields are preserved exactly
    assert r["label"] == "TRAIT"
    assert r["term"] == "leaf area"
    assert r["span_text"] == "leaf area"
    assert r["similarity"] == 0.9
    assert r["start_char"] == 10
    assert r["end_char"] == 19


def test_vector_sentence_cap_is_bounded():
    assert 0 < VECTOR_SENTENCE_MAX_CHARS <= 500  # a snippet, never the full blob


# ---------------------------------------------------------------------------
# F7 tests: analytical raw rows dropped from NER text + NER_MAX_INPUT_CHARS cap
# ---------------------------------------------------------------------------

def test_extract_file_enrichment_text_drops_analytical_raw_rows(tmp_path):
    """context + raw_row_excerpt must NOT appear in NER text; variableName/statisticName MUST."""
    # Build synthetic enrichment JSON: 50,000 analytical rows with bulk sentinel fields
    RAW_SENTINEL = "X" * 500   # raw_row_excerpt value per row
    CTX_SENTINEL = "C" * 200   # context value per row
    analytical_rows = [
        {
            "variableName": "h2",
            "statisticName": "heritability",
            "context": CTX_SENTINEL,
            "raw_row_excerpt": RAW_SENTINEL,
            "evidence_text": "",
            "notes": "",
        }
        for _ in range(50_000)
    ]
    # One biological_materials row — must survive in output
    bio_rows = [{"organism": "Populus trichocarpa", "notes": "field grown"}]

    payload = {
        "biological_materials": bio_rows,
        "analytical_summaries": analytical_rows,
    }
    # Approximate raw bulk: 50_000 * (500 + 200) = 35 MB
    enrichment_file = tmp_path / "study_llm_file_enrichment.json"
    enrichment_file.write_text(json.dumps(payload), encoding="utf-8")

    output = extract_file_enrichment_text(enrichment_file)

    # raw_row_excerpt and context sentinels must be absent
    assert RAW_SENTINEL not in output, "raw_row_excerpt sentinel leaked into NER text"
    assert CTX_SENTINEL not in output, "context sentinel leaked into NER text"

    # useful fields from analytical rows must still appear (de-duped, but ≥1 each)
    assert "heritability" in output, "statisticName missing from NER text"
    assert "h2" in output, "variableName missing from NER text"

    # biological_materials row must survive
    assert "Populus trichocarpa" in output, "biological_materials organism missing"

    # total output must be far smaller than raw bulk (~35 MB)
    assert len(output) < 2_000_000, f"NER text still too large: {len(output):,} chars"


def test_ner_max_input_chars_is_defined_and_bounded():
    """NER_MAX_INPUT_CHARS must exist and be a sensible total-input cap (defense-in-depth)."""
    assert isinstance(NER_MAX_INPUT_CHARS, int), "NER_MAX_INPUT_CHARS must be an int"
    assert 0 < NER_MAX_INPUT_CHARS <= 20_000_000, (
        f"NER_MAX_INPUT_CHARS={NER_MAX_INPUT_CHARS} is outside (0, 20_000_000]"
    )
