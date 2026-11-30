"""TDD for P1.5 ingest-acquisition logic: Europe PMC resolver + archive extraction."""

import io
import tarfile
import zipfile
from pathlib import Path

import pytest


# --- Europe PMC search parsing (pure) -------------------------------------

class TestParseEuropePmcSearch:
    def test_extracts_pmcid_and_open_access(self):
        from harness.pipeline.artifact import parse_europepmc_search
        search = {
            "hitCount": 1,
            "resultList": {"result": [
                {"id": "38xxxxx", "source": "MED", "pmcid": "PMC10989874", "isOpenAccess": "Y"},
            ]},
        }
        out = parse_europepmc_search(search)
        assert out == {"pmcid": "PMC10989874", "is_open_access": True}

    def test_non_open_access_flagged_false(self):
        from harness.pipeline.artifact import parse_europepmc_search
        search = {"resultList": {"result": [{"pmcid": "PMC123", "isOpenAccess": "N"}]}}
        out = parse_europepmc_search(search)
        assert out["pmcid"] == "PMC123"
        assert out["is_open_access"] is False

    def test_no_pmcid_returns_none(self):
        from harness.pipeline.artifact import parse_europepmc_search
        search = {"resultList": {"result": [{"id": "x", "isOpenAccess": "N"}]}}
        assert parse_europepmc_search(search) is None

    def test_empty_result_returns_none(self):
        from harness.pipeline.artifact import parse_europepmc_search
        assert parse_europepmc_search({}) is None
        assert parse_europepmc_search({"resultList": {"result": []}}) is None


class TestEuropePmcFileRecords:
    def test_emits_fulltext_and_supplementary_records(self):
        from harness.pipeline.artifact import europepmc_file_records
        recs = europepmc_file_records("PMC10989874")
        urls = [r["url"] for r in recs]
        assert "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC10989874/fullTextXML" in urls
        assert "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC10989874/supplementaryFiles" in urls
        assert all(r["repository"] == "EuropePMC" for r in recs)
        assert all(r["source"] == "europepmc_api" for r in recs)


class _FakeResp:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class _FakeSession:
    def __init__(self, resp):
        self._resp = resp
        self.closed = False

    def get(self, url, **kwargs):
        return self._resp

    def close(self):
        self.closed = True


class TestResolveEuropePmcFiles:
    def test_open_access_doi_yields_two_records(self):
        from harness.pipeline.artifact import resolve_europepmc_files
        resp = _FakeResp({"resultList": {"result": [
            {"pmcid": "PMC10989874", "isOpenAccess": "Y"}]}})
        recs = resolve_europepmc_files("10.1093/g3journal/jkae026", session=_FakeSession(resp))
        assert len(recs) == 2

    def test_gated_doi_yields_no_records(self):
        from harness.pipeline.artifact import resolve_europepmc_files
        resp = _FakeResp({"resultList": {"result": [
            {"pmcid": None, "isOpenAccess": "N"}]}})
        recs = resolve_europepmc_files("10.1111/nph.15297", session=_FakeSession(resp))
        assert recs == []

    def test_network_error_degrades_to_empty(self):
        from harness.pipeline.artifact import resolve_europepmc_files

        class _BoomSession:
            def get(self, *a, **k):
                raise RuntimeError("network down")

        assert resolve_europepmc_files("10.1/x", session=_BoomSession()) == []

    def test_empty_doi_returns_empty(self):
        from harness.pipeline.artifact import resolve_europepmc_files
        assert resolve_europepmc_files("", session=None) == []


# --- Bounded archive extraction -------------------------------------------

def _make_zip(path: Path, members: dict):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)


class TestExtractArchive:
    def test_extracts_parseable_members(self, tmp_path):
        from harness.pipeline.artifact import extract_archive
        arc = tmp_path / "supp.zip"
        _make_zip(arc, {
            "table_s1.csv": b"a,b\n1,2\n",
            "readme.txt": b"data readme",  # .txt is now a parseable data type (Dryad READMEs)
            "fig.png": b"\x89PNG",          # not parseable
            "notes.md": b"# ignore",        # not parseable
        })
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest, max_uncompressed_bytes=10_000_000, max_members=100)
        names = sorted(Path(p).name for p in extracted)
        assert names == ["readme.txt", "table_s1.csv"]
        assert (dest / "table_s1.csv").exists()
        assert not (dest / "fig.png").exists()

    def test_rejects_path_traversal_member(self, tmp_path):
        from harness.pipeline.artifact import extract_archive
        arc = tmp_path / "evil.zip"
        _make_zip(arc, {"../../etc/evil.csv": b"x,y\n1,2\n"})
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest, max_uncompressed_bytes=10_000_000, max_members=100)
        # Nothing escapes the destination directory
        assert extracted == []
        assert not (tmp_path.parent / "etc" / "evil.csv").exists()

    def test_rejects_absolute_path_member(self, tmp_path):
        from harness.pipeline.artifact import extract_archive
        arc = tmp_path / "abs.zip"
        # zipfile normalizes leading slashes; emulate an absolute-ish member.
        with zipfile.ZipFile(arc, "w") as zf:
            info = zipfile.ZipInfo("/tmp/abs_evil.csv")
            zf.writestr(info, b"a,b\n1,2\n")
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest, max_uncompressed_bytes=10_000_000, max_members=100)
        assert not Path("/tmp/abs_evil.csv").exists()

    def test_enforces_total_uncompressed_cap(self, tmp_path):
        from harness.pipeline.artifact import extract_archive
        arc = tmp_path / "bomb.zip"
        big = b"0" * 1_000_000  # 1 MB highly compressible
        _make_zip(arc, {f"part_{i}.csv": big for i in range(20)})  # 20 MB uncompressed
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest, max_uncompressed_bytes=5_000_000, max_members=100)
        # Stops before extracting all 20 MB
        total = sum(Path(p).stat().st_size for p in extracted)
        assert total <= 5_000_000

    def test_enforces_member_count_cap(self, tmp_path):
        from harness.pipeline.artifact import extract_archive
        arc = tmp_path / "many.zip"
        _make_zip(arc, {f"t_{i}.csv": b"a,b\n1,2\n" for i in range(50)})
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest, max_uncompressed_bytes=10_000_000, max_members=5)
        assert len(extracted) <= 5

    def test_extracts_from_tar_gz(self, tmp_path):
        from harness.pipeline.artifact import extract_archive
        arc = tmp_path / "supp.tar.gz"
        with tarfile.open(arc, "w:gz") as tf:
            data = b"a,b\n1,2\n"
            info = tarfile.TarInfo("inner/table.csv")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest, max_uncompressed_bytes=10_000_000, max_members=100)
        assert any(Path(p).name == "table.csv" for p in extracted)

    def test_nested_zip_in_zip_extracted(self, tmp_path):
        from harness.pipeline.artifact import extract_archive
        # The OUP supplement is a zip-within-zip. Inner archives must be recursed.
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as zf:
            zf.writestr("table_s1.csv", b"a,b\n1,2\n")
        arc = tmp_path / "outer.zip"
        _make_zip(arc, {"jkae026_supplementary_data.zip": inner.getvalue()})
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest, max_uncompressed_bytes=10_000_000, max_members=100)
        assert any(Path(p).name == "table_s1.csv" for p in extracted)


class TestArchiveNodeCap:
    def test_node_cap_truncates_wide_nested_tree(self, tmp_path):
        # A wide tree of nested archives (each carrying one parseable leaf) does
        # not trip the member/byte caps quickly enough; the node cap must bound
        # the number of archives opened, truncating extraction.
        from harness.pipeline.artifact import extract_archive
        import zipfile, io

        def child_zip(idx):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr(f"leaf_{idx}.csv", b"a,b\n1,2\n")
            return buf.getvalue()

        arc = tmp_path / "wide.zip"
        with zipfile.ZipFile(arc, "w") as zf:
            for i in range(30):
                zf.writestr(f"child_{i}.zip", child_zip(i))
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest, max_uncompressed_bytes=10_000_000,
                                    max_members=200, max_nodes=10)
        # Bounded by the node cap → strictly fewer than the full 30 leaves.
        assert 0 < len(extracted) < 30
        assert len(extracted) <= 10


class TestBareCompressedExtraction:
    def test_bare_gzip_csv_extracted(self, tmp_path):
        from harness.pipeline.artifact import extract_archive
        import gzip
        arc = tmp_path / "table.csv.gz"
        with gzip.open(arc, "wb") as gz:
            gz.write(b"genotype,height\nBESC-1,12.3\n")
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest)
        assert any(Path(p).name == "table.csv" for p in extracted)
        assert (dest / "table.csv").read_text().startswith("genotype")

    def test_bare_bzip2_tsv_extracted(self, tmp_path):
        from harness.pipeline.artifact import extract_archive
        import bz2
        arc = tmp_path / "data.tsv.bz2"
        with bz2.open(arc, "wb") as bz:
            bz.write(b"a\tb\n1\t2\n")
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest)
        assert any(Path(p).name == "data.tsv" for p in extracted)

    def test_bare_gzip_nonparseable_skipped(self, tmp_path):
        from harness.pipeline.artifact import extract_archive
        import gzip
        arc = tmp_path / "reads.fastq.gz"
        with gzip.open(arc, "wb") as gz:
            gz.write(b"@read1\nACGT\n")
        dest = tmp_path / "out"
        extracted = extract_archive(arc, dest)
        # .fastq is not a parseable extension → nothing kept
        assert extracted == []


class TestCompactDocumentTrimming:
    def test_docx_table_summaries_preview_rows_trimmed(self):
        from harness.pipeline.artifact import build_file_evidence_compact
        full = {
            "supplemental_tables": [],
            "supplemental_documents": [
                {"file_name": "T.docx", "table_summaries": [
                    {"table_index": 0, "preview_rows": [{"a": str(i)} for i in range(50)]}
                ]}
            ],
            "skipped_files": [],
            "summary": {"table_file_count": 0, "document_file_count": 1, "skipped_file_count": 0},
        }
        out = build_file_evidence_compact(full, max_preview_rows=3)
        rows = out["supplemental_documents"][0]["table_summaries"][0]["preview_rows"]
        assert len(rows) == 3
        # Original must be unchanged.
        assert len(full["supplemental_documents"][0]["table_summaries"][0]["preview_rows"]) == 50


class TestBuildFileEvidenceArchiveExpansion:
    def test_archive_members_summarized_as_tables(self, tmp_path):
        from harness.pipeline.artifact import build_file_evidence
        arc = tmp_path / "doc_1.zip"
        _make_zip(arc, {
            "table_s1.csv": b"genotype,height\nBESC-1,12.3\nBESC-2,9.8\n",
            "readme.txt": b"notes",
        })
        parsed_doc = {
            "document_id": "doc",
            "source_path": "x.pdf",
            "files": {"downloaded_files": [
                {
                    "local_path": str(arc),
                    "artifact_type": "repository_file",
                    "category": "data",
                    "archive_kind": "zip",
                    "source_url": "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC1/supplementaryFiles",
                }
            ]},
        }
        evidence = build_file_evidence(parsed_doc)
        table_files = [t.get("file_name") for t in evidence["supplemental_tables"]]
        assert any("table_s1.csv" in str(f) for f in table_files)

    def test_corrupt_member_does_not_crash_stage(self, tmp_path):
        # A malformed extracted member (e.g. a truncated .docx) must not crash
        # the whole file-evidence stage — it should land in skipped_files.
        from harness.pipeline.artifact import build_file_evidence
        arc = tmp_path / "doc_1.zip"
        _make_zip(arc, {
            "good_table.csv": b"a,b\n1,2\n",
            "broken.docx": b"not really a docx, will fail to parse",
        })
        parsed_doc = {
            "document_id": "doc",
            "source_path": "x.pdf",
            "files": {"downloaded_files": [
                {"local_path": str(arc), "artifact_type": "repository_file",
                 "category": "data", "archive_kind": "zip"}
            ]},
        }
        evidence = build_file_evidence(parsed_doc)  # must not raise
        assert any("good_table.csv" in str(t.get("file_name")) for t in evidence["supplemental_tables"])
