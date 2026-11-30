"""TDD for P2 #11: loosen artifact_type gate + .xls/.pptx/.doc parsers."""

from pathlib import Path

import pytest


def _make_docx(path: Path):
    import docx
    d = docx.Document()
    d.add_paragraph("Supplementary methods S1")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text = "genotype"; t.cell(0, 1).text = "height"
    t.cell(1, 0).text = "BESC-1"; t.cell(1, 1).text = "12.3"
    d.save(str(path))


def _make_pdf(path: Path):
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Supplementary Table S1\nBESC-1 12.3 BESC-2 9.8")
    doc.save(str(path))
    doc.close()


class TestLoosenedArtifactGate:
    def test_repository_file_docx_is_summarized(self, tmp_path):
        from harness.pipeline.artifact import build_file_evidence
        docx_path = tmp_path / "roster.docx"
        _make_docx(docx_path)
        parsed_doc = {
            "document_id": "doc", "source_path": "x.pdf",
            "files": {"downloaded_files": [
                {"local_path": str(docx_path), "artifact_type": "repository_file", "category": "data"}
            ]},
        }
        ev = build_file_evidence(parsed_doc)
        names = [d.get("file_name") for d in ev["supplemental_documents"]]
        assert "roster.docx" in names

    def test_repository_file_pdf_is_summarized(self, tmp_path):
        from harness.pipeline.artifact import build_file_evidence
        pdf_path = tmp_path / "deposit.pdf"
        _make_pdf(pdf_path)
        parsed_doc = {
            "document_id": "doc", "source_path": "x.pdf",
            "files": {"downloaded_files": [
                {"local_path": str(pdf_path), "artifact_type": "repository_file", "category": "data"}
            ]},
        }
        ev = build_file_evidence(parsed_doc)
        names = [d.get("file_name") for d in ev["supplemental_documents"]]
        assert "deposit.pdf" in names


class TestLargeFileSummarizeGuard:
    def test_large_table_file_skipped_not_summarized(self, tmp_path, monkeypatch):
        import harness.pipeline.artifact as art
        # Force a tiny threshold so a small file trips the "too large" guard.
        monkeypatch.setattr(art, "MAX_SUMMARIZE_BYTES", 5, raising=False)
        big = tmp_path / "genotypes.csv"
        big.write_text("a,b\n1,2\n3,4\n")  # > 5 bytes
        parsed_doc = {
            "document_id": "doc", "source_path": "x.pdf",
            "files": {"downloaded_files": [
                {"local_path": str(big), "artifact_type": "repository_file", "category": "data"}
            ]},
        }
        ev = art.build_file_evidence(parsed_doc)
        assert ev["supplemental_tables"] == []
        assert any("large file" in str(s.get("reason", "")).lower() for s in ev["skipped_files"])


class TestXlsReader:
    def test_corrupt_xls_degrades_to_note(self, tmp_path):
        # No xlwt to generate a real .xls; verify a non-.xls payload degrades to a
        # note instead of raising (and is no longer the hard "not supported" stub).
        from harness.pipeline.artifact import summarize_table_file
        bad = tmp_path / "legacy.xls"
        bad.write_bytes(b"not really an xls file")
        out = summarize_table_file(bad)
        assert out["file_type"] == "xls"
        assert isinstance(out.get("notes"), list)


class TestPptxDocNotes:
    def test_pptx_degrades_to_note(self, tmp_path):
        from harness.pipeline.artifact import summarize_pptx_file
        p = tmp_path / "slides.pptx"
        p.write_bytes(b"PK\x03\x04 not a real pptx")
        out = summarize_pptx_file(p)
        assert out["file_name"] == "slides.pptx"
        assert isinstance(out.get("notes"), list) and out["notes"]

    def test_doc_degrades_to_note(self, tmp_path):
        from harness.pipeline.artifact import summarize_doc_file
        p = tmp_path / "legacy.doc"
        p.write_bytes(b"\xd0\xcf\x11\xe0 old doc")
        out = summarize_doc_file(p)
        assert out["file_name"] == "legacy.doc"
        assert isinstance(out.get("notes"), list)
