"""TDD for P1 ingest-acquisition pure logic.

Covers:
- helpers.archive_kind_from_name (compound-suffix aware)
- helpers.sniff_magic_bytes (route octet-stream / reject mislabeled HTML)
- artifact.evaluate_download_gate (content-type / extension / archive acceptance)
- artifact.zenodo_skip_reason / figshare_skip_reason (non-data resource_type)
- artifact.build_publisher_links (Unpaywall oa_locations ranking)
- ingest.parse_unpaywall_response (full oa_locations passthrough)
"""

import pytest

from harness.pipeline.helpers import archive_kind_from_name, host_throttle_delay, sniff_magic_bytes


class TestHostThrottleDelay:
    def test_first_request_no_delay(self):
        assert host_throttle_delay({}, "api.crossref.org", now=100.0, min_interval=1.0) == 0.0

    def test_recent_request_returns_remaining_interval(self):
        last = {"api.wiley.com": 100.0}
        # 3s elapsed against a 10s interval → must wait 7s
        assert host_throttle_delay(last, "api.wiley.com", now=103.0, min_interval=10.0) == pytest.approx(7.0)

    def test_interval_elapsed_no_delay(self):
        last = {"api.crossref.org": 100.0}
        assert host_throttle_delay(last, "api.crossref.org", now=102.0, min_interval=1.0) == 0.0

    def test_unknown_host_no_delay(self):
        last = {"other.org": 100.0}
        assert host_throttle_delay(last, "api.crossref.org", now=100.5, min_interval=1.0) == 0.0


class TestArchiveKindFromName:
    @pytest.mark.parametrize("name,expected", [
        ("files-archive.zip", "zip"),
        ("data.TAR.GZ", "tar.gz"),
        ("data.tgz", "tar.gz"),
        ("reads.tar.bz2", "tar.bz2"),
        ("reads.tbz2", "tar.bz2"),
        ("bundle.tar", "tar"),
        ("parallel-20220522.tar.bz2", "tar.bz2"),
        ("genome.fasta.gz", "gz"),
        ("notes.bz2", "bz2"),
        ("https://zenodo.org/api/records/123/files-archive", None),
        ("table_s1.xlsx", None),
        ("paper.pdf", None),
        ("", None),
    ])
    def test_classifies_archive_suffix(self, name, expected):
        assert archive_kind_from_name(name) == expected

    def test_compound_suffix_beats_simple_suffix(self):
        # .tar.gz must NOT be classified as bare "gz"
        assert archive_kind_from_name("x.tar.gz") == "tar.gz"
        assert archive_kind_from_name("x.tar.bz2") == "tar.bz2"


class TestSniffMagicBytes:
    @pytest.mark.parametrize("data,expected", [
        (b"PK\x03\x04rest", "zip"),
        (b"PK\x05\x06", "zip"),
        (b"\x1f\x8b\x08", "gzip"),
        (b"BZh91AY", "bzip2"),
        (b"%PDF-1.6\n", "pdf"),
        (b"<!DOCTYPE html><html>", "html"),
        (b"<html lang=en>", "html"),
        (b"   \n<!doctype HTML>", "html"),
        (b'<?xml version="1.0"?><article>', "xml"),
        (b"\xef\xbb\xbf<html>", "html"),  # UTF-8 BOM then html
        (b"random text", None),
        (b"", None),
    ])
    def test_sniffs_known_signatures(self, data, expected):
        assert sniff_magic_bytes(data) == expected


class TestEvaluateDownloadGate:
    """Returns None when the download is accepted, else a short rejection reason."""

    def test_accepts_pdf_by_content_type(self):
        from harness.pipeline.artifact import evaluate_download_gate
        assert evaluate_download_gate(ext="", content_type="application/pdf", category="publisher") is None

    def test_accepts_octet_stream(self):
        from harness.pipeline.artifact import evaluate_download_gate
        # Zenodo files-archive arrives as octet-stream with no extension
        assert evaluate_download_gate(ext="", content_type="application/octet-stream", category="data") is None

    def test_accepts_zip_archive_extension(self):
        from harness.pipeline.artifact import evaluate_download_gate
        assert evaluate_download_gate(ext=".zip", content_type=None, category="data") is None

    def test_accepts_targz_extension(self):
        from harness.pipeline.artifact import evaluate_download_gate
        assert evaluate_download_gate(ext=".gz", content_type="application/gzip", category="data") is None

    def test_accepts_zip_in_data_category(self):
        from harness.pipeline.artifact import evaluate_download_gate
        # The old hard-block on zip-in-data must be relaxed
        assert evaluate_download_gate(ext=".zip", content_type="application/zip", category="data") is None

    def test_rejects_unknown_content_type_and_extension(self):
        from harness.pipeline.artifact import evaluate_download_gate
        reason = evaluate_download_gate(ext=".exe", content_type="application/x-msdownload", category="data")
        assert reason is not None
        assert "unsupported" in reason.lower()


class TestReconcileMagicBytes:
    """(reject_reason, effective_kind) from declared content-type vs sniffed bytes."""

    def test_octet_stream_sniffed_pdf_reclassified(self):
        from harness.pipeline.artifact import reconcile_magic_bytes
        reason, kind = reconcile_magic_bytes("application/octet-stream", "pdf")
        assert reason is None
        assert kind == "pdf"

    def test_octet_stream_sniffed_zip_reclassified(self):
        from harness.pipeline.artifact import reconcile_magic_bytes
        reason, kind = reconcile_magic_bytes("application/octet-stream", "zip")
        assert reason is None
        assert kind == "zip"

    def test_pdf_declared_but_html_body_rejected(self):
        from harness.pipeline.artifact import reconcile_magic_bytes
        reason, kind = reconcile_magic_bytes("application/pdf", "html")
        assert reason is not None
        assert "html" in reason.lower()
        assert kind is None

    def test_octet_stream_html_body_rejected(self):
        from harness.pipeline.artifact import reconcile_magic_bytes
        # An octet-stream that is really an HTML interstitial must be rejected.
        reason, kind = reconcile_magic_bytes("application/octet-stream", "html")
        assert reason is not None

    def test_legit_html_landing_page_kept(self):
        from harness.pipeline.artifact import reconcile_magic_bytes
        reason, kind = reconcile_magic_bytes("text/html", "html")
        assert reason is None
        assert kind == "html"

    def test_no_signature_is_passthrough(self):
        from harness.pipeline.artifact import reconcile_magic_bytes
        assert reconcile_magic_bytes("application/pdf", None) == (None, None)


class TestZenodoSkipReason:
    def test_software_is_skipped(self):
        from harness.pipeline.artifact import zenodo_skip_reason
        record = {"metadata": {"resource_type": {"type": "software", "title": "Software"}}}
        assert zenodo_skip_reason(record) == "software"

    @pytest.mark.parametrize("rtype", ["poster", "lesson", "presentation", "lecture", "video"])
    def test_other_non_data_types_skipped(self, rtype):
        from harness.pipeline.artifact import zenodo_skip_reason
        record = {"metadata": {"resource_type": {"type": rtype}}}
        assert zenodo_skip_reason(record) == rtype

    @pytest.mark.parametrize("rtype", ["dataset", "image", "other"])
    def test_data_types_not_skipped(self, rtype):
        from harness.pipeline.artifact import zenodo_skip_reason
        record = {"metadata": {"resource_type": {"type": rtype}}}
        assert zenodo_skip_reason(record) is None

    def test_missing_resource_type_not_skipped(self):
        from harness.pipeline.artifact import zenodo_skip_reason
        assert zenodo_skip_reason({"metadata": {}}) is None
        assert zenodo_skip_reason({}) is None


class _FakeGithubResp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class _FakeGithubSession:
    """Returns the same contents-listing payload for any GET — fetch_github_files
    only issues a second (data-dir) request when the repo is NOT rejected as code,
    which none of these round-trip tests exercise."""

    def __init__(self, payload):
        self._payload = payload

    def get(self, url, **kwargs):
        return _FakeGithubResp(self._payload)


class TestRejectedRepositoryRecord:
    """Non-data deposits (software) must not be re-fetched even when their file
    URLs are rediscovered by scraping the repository landing-page HTML."""

    @pytest.mark.parametrize("url,expected", [
        ("https://zenodo.org/api/records/6570228/files-archive", "zenodo:6570228"),
        ("https://zenodo.org/records/6570228/files/parallel-20220522.tar.bz2?download=1", "zenodo:6570228"),
        ("https://zenodo.org/record/6570228", "zenodo:6570228"),
        ("https://example.org/whatever", None),
        ("https://github.com/tanghaibao/goatools", "github.com/tanghaibao/goatools"),
        ("https://github.com/tanghaibao/goatools.git", "github.com/tanghaibao/goatools"),
        (
            "https://raw.githubusercontent.com/tanghaibao/goatools/main/data/study.txt",
            "github.com/tanghaibao/goatools",
        ),
        # api.github.com has a different path shape (/repos/<owner>/<repo>/...) and
        # must not be mistaken for a github.com/<owner>/<repo> URL.
        ("https://api.github.com/repos/tanghaibao/goatools/contents", None),
    ])
    def test_record_signature_from_url(self, url, expected):
        from harness.pipeline.artifact import record_signature_from_url
        assert record_signature_from_url(url) == expected

    def test_is_rejected_repository_url(self):
        from harness.pipeline.artifact import is_rejected_repository_url
        rejected = {"zenodo:6570228"}
        assert is_rejected_repository_url(
            "https://zenodo.org/records/6570228/files/parallel.tar.bz2", rejected) is True
        assert is_rejected_repository_url(
            "https://zenodo.org/records/9999999/files/data.zip", rejected) is False
        assert is_rejected_repository_url("https://example.org/x", rejected) is False

    def test_should_download_link_rejects_non_data_record(self):
        import harness.pipeline.artifact as art
        url = "https://zenodo.org/api/records/6570228/files-archive"
        record = {"url": url, "kind": "repository_file", "repository": "Zenodo"}
        art._NON_DATA_REPO_RECORDS.discard("zenodo:6570228")
        assert art.should_download_link(record) is True  # not yet rejected
        art._NON_DATA_REPO_RECORDS.add("zenodo:6570228")
        try:
            assert art.should_download_link(record) is False  # now rejected
        finally:
            art._NON_DATA_REPO_RECORDS.discard("zenodo:6570228")

    def test_should_download_link_rejects_rediscovered_github_repo(self):
        """The exact cross-route hole: a code repo's data/ file, rejected by
        fetch_github_files, must still be blocked if a landing-page HTML scrape
        turns up the same raw file URL by a different route."""
        import harness.pipeline.artifact as art
        url = "https://raw.githubusercontent.com/tanghaibao/goatools/main/data/study.txt"
        record = {"url": url, "kind": "repository_file", "repository": "GitHub"}
        signature = "github.com/tanghaibao/goatools"
        art._NON_DATA_REPO_RECORDS.discard(signature)
        assert art.should_download_link(record) is True  # not yet rejected
        art._NON_DATA_REPO_RECORDS.add(signature)
        try:
            assert art.should_download_link(record) is False  # now rejected
        finally:
            art._NON_DATA_REPO_RECORDS.discard(signature)

    def test_mixed_case_repo_round_trips_write_to_read(self):
        """Round-1 fix regression: the actual goatools repo is TangHaibao/GOATOOLS
        (mixed case), and GitHub owner/repo names are frequently mixed-case. The
        write side (fetch_github_files, extracting owner/repo from the original
        URL) and the read side (record_signature_from_url, which used to lowercase
        the whole URL first) used to disagree on case, so this exact repo would
        never round-trip and the cross-route guard would silently fail to fire for
        it — a false negative, not a false positive. Drives fetch_github_files
        itself (not just the signature helpers in isolation) through a fake
        session, then verifies a rediscovered raw-file URL for the same repo is
        blocked by should_download_link — the whole point is that both halves can
        look correct alone while disagreeing with each other."""
        import harness.pipeline.artifact as art

        listing = [
            {"name": "setup.py", "type": "file"},
            {"name": "goatools", "type": "dir"},
            {"name": "data", "type": "dir"},
            {"name": "README.md", "type": "file"},
        ]
        record = {"url": "https://github.com/TangHaibao/GOATOOLS"}
        signature = "github.com/tanghaibao/goatools"
        art._NON_DATA_REPO_RECORDS.discard(signature)
        try:
            files = art.fetch_github_files(record, _FakeGithubSession(listing))
            assert files == []  # code repo's data/ rejected, nothing harvested
            assert signature in art._NON_DATA_REPO_RECORDS  # write side recorded it

            rediscovered = {
                "url": "https://raw.githubusercontent.com/TangHaibao/GOATOOLS/main/data/study.txt",
                "kind": "repository_file",
                "repository": "GitHub",
            }
            assert art.is_rejected_repository_url(rediscovered["url"], art._NON_DATA_REPO_RECORDS) is True
            assert art.should_download_link(rediscovered) is False  # read side blocks it
        finally:
            art._NON_DATA_REPO_RECORDS.discard(signature)


class TestFigshareSkipReason:
    def test_software_defined_type_skipped(self):
        from harness.pipeline.artifact import figshare_skip_reason
        record = {"defined_type_name": "software"}
        assert figshare_skip_reason(record) == "software"

    def test_dataset_defined_type_not_skipped(self):
        from harness.pipeline.artifact import figshare_skip_reason
        assert figshare_skip_reason({"defined_type_name": "dataset"}) is None

    def test_missing_defined_type_not_skipped(self):
        from harness.pipeline.artifact import figshare_skip_reason
        assert figshare_skip_reason({}) is None


class TestParseUnpaywallResponse:
    def test_keeps_full_oa_locations_array(self):
        from harness.pipeline.ingest import parse_unpaywall_response
        raw = {
            "is_oa": True,
            "oa_status": "green",
            "best_oa_location": {"url_for_pdf": "https://osti.gov/servlets/purl/1468259",
                                 "url": "https://osti.gov/biblio/1468259",
                                 "host_type": "repository", "version": "publishedVersion"},
            "oa_locations": [
                {"url_for_pdf": "https://osti.gov/servlets/purl/1468259",
                 "url": "https://osti.gov/biblio/1468259",
                 "host_type": "repository", "version": "publishedVersion"},
                {"url_for_pdf": None,
                 "url": "https://nph.onlinelibrary.wiley.com/doi/10.1111/nph.15297",
                 "host_type": "publisher", "version": "publishedVersion"},
            ],
        }
        out = parse_unpaywall_response(raw)
        assert out["is_oa"] is True
        assert out["oa_status"] == "green"
        assert out["best_oa_url"] == "https://osti.gov/servlets/purl/1468259"
        assert len(out["oa_locations"]) == 2
        assert out["oa_locations"][0]["host_type"] == "repository"

    def test_handles_empty_response(self):
        from harness.pipeline.ingest import parse_unpaywall_response
        out = parse_unpaywall_response({})
        assert out["is_oa"] is False
        assert out["oa_locations"] == []
        assert out["best_oa_url"] is None


class TestBuildPublisherLinksOaLocations:
    def test_repository_pdf_ranked_ahead_of_publisher(self):
        from harness.pipeline.artifact import build_publisher_links
        unpaywall = {
            "is_oa": True,
            "oa_status": "green",
            "best_oa_url": "https://osti.gov/servlets/purl/1468259",
            "oa_locations": [
                {"url_for_pdf": None,
                 "url": "https://nph.onlinelibrary.wiley.com/doi/10.1111/nph.15297",
                 "host_type": "publisher", "version": "publishedVersion"},
                {"url_for_pdf": "https://osti.gov/servlets/purl/1468259",
                 "url": "https://osti.gov/biblio/1468259",
                 "host_type": "repository", "version": "publishedVersion"},
            ],
        }
        links = build_publisher_links([], unpaywall)
        urls = [l["url"] for l in links]
        # The OSTI repository PDF must be emitted, and ahead of the Wiley publisher URL
        assert "https://osti.gov/servlets/purl/1468259" in urls
        osti_idx = urls.index("https://osti.gov/servlets/purl/1468259")
        wiley_idx = next(i for i, u in enumerate(urls)
                         if "wiley.com" in u)
        assert osti_idx < wiley_idx

    def test_content_version_tagged(self):
        from harness.pipeline.artifact import build_publisher_links
        unpaywall = {
            "is_oa": True,
            "best_oa_url": "https://osti.gov/servlets/purl/1468259",
            "oa_locations": [
                {"url_for_pdf": "https://osti.gov/servlets/purl/1468259",
                 "url": "https://osti.gov/biblio/1468259",
                 "host_type": "repository", "version": "submittedVersion"},
            ],
        }
        links = build_publisher_links([], unpaywall)
        osti = next(l for l in links if "servlets/purl" in l["url"])
        assert osti.get("content_version") == "submittedVersion"

    def test_backward_compatible_with_best_oa_url_only(self):
        from harness.pipeline.artifact import build_publisher_links
        # Legacy shape: no oa_locations key, only best_oa_url
        unpaywall = {"best_oa_url": "https://example.org/paper.pdf"}
        links = build_publisher_links([], unpaywall)
        assert any(l["url"] == "https://example.org/paper.pdf" for l in links)
