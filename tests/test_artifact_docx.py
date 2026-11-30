"""TDD for .docx supplemental parsing in artifact.py.

Motivation: knoch_2024's per-accession roster lives in tpj16524-sup-0002-datas1.docx,
which build_file_evidence skipped ("not a prioritized supplemental evidence file"),
so the LLM never saw it and synthesized 481 placeholder biological_materials.
A .docx supplemental must be parsed (text + embedded tables) and surfaced, not skipped.
"""

import json

import docx

from harness.pipeline.artifact import build_file_evidence, summarize_docx_file


def _make_docx(path, paragraphs, table_rows):
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    if table_rows:
        t = d.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for i, row in enumerate(table_rows):
            for j, val in enumerate(row):
                t.cell(i, j).text = str(val)
    d.save(str(path))


def test_summarize_docx_extracts_embedded_table_rows(tmp_path):
    p = tmp_path / "datas1.docx"
    _make_docx(
        p,
        paragraphs=["Supplementary Data S1. List of Brassica napus lines."],
        table_rows=[
            ["Line", "Type"],
            ["Pol 229", "spring"],
            ["Pol 396", "winter"],
            ["Pol 419", "spring"],
            ["Pol 467", "winter"],
        ],
    )
    out = summarize_docx_file(p)
    assert out["file_type"] == "docx"
    assert out["file_name"] == "datas1.docx"
    assert out.get("table_summaries"), "embedded table must be summarized"
    blob = json.dumps(out)
    # the per-line identifiers must be captured so the LLM can enumerate them
    assert "Pol 229" in blob
    assert "Pol 467" in blob


def test_summarize_docx_captures_paragraph_text(tmp_path):
    p = tmp_path / "supinfo.docx"
    _make_docx(p, paragraphs=["Methods: plants were grown in 1431 pots."], table_rows=[])
    out = summarize_docx_file(p)
    blob = json.dumps(out)
    assert "1431 pots" in blob


def test_build_file_evidence_routes_docx_to_documents_not_skipped(tmp_path):
    p = tmp_path / "roster.docx"
    _make_docx(p, paragraphs=["roster"], table_rows=[["ID"], ["Pol 229"], ["Pol 396"]])
    parsed = {
        "document_id": "knoch_2024",
        "source_path": "ingest.json",
        "files": {
            "downloaded_files": [
                {
                    "local_path": str(p),
                    "artifact_type": "supplemental_file",
                    "source_url": "https://example.org/datas1.docx",
                }
            ]
        },
    }
    ev = build_file_evidence(parsed)
    skipped_paths = [s["local_path"] for s in ev["skipped_files"]]
    assert str(p) not in skipped_paths, "docx must no longer be skipped"
    doc_names = [d["file_name"] for d in ev["supplemental_documents"]]
    assert "roster.docx" in doc_names
    # M23 source_url plumbing preserved for docx too
    entry = next(d for d in ev["supplemental_documents"] if d["file_name"] == "roster.docx")
    assert entry["source_url"] == "https://example.org/datas1.docx"
