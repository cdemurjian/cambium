"""Integration TDD for download_file_record gate + magic-byte routing.

Uses a fake requests-style session (not a mock of the function under test) so
the real streaming/gate/sniff code path runs against synthetic responses.
"""

from pathlib import Path

import pytest
import requests

from harness.pipeline.artifact import download_file_record


class _FakeResp:
    def __init__(self, *, url, content_type, body: bytes, status_code=200, content_length=None):
        self.url = url
        self.status_code = status_code
        headers = {"content-type": content_type}
        if content_length is not None:
            headers["content-length"] = str(content_length)
        self.headers = headers
        self._body = body

    def raise_for_status(self):
        if self.status_code >= 400:
            err = requests.HTTPError(f"HTTP {self.status_code}")
            err.response = self
            raise err

    def iter_content(self, chunk_size=8192):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i:i + chunk_size]


class _FakeSession:
    def __init__(self, resp):
        self._resp = resp

    def get(self, url, **kwargs):
        return self._resp


ZIP_MAGIC = b"PK\x03\x04" + b"\x00" * 64
PDF_MAGIC = b"%PDF-1.6\n" + b"trailer junk" * 8
HTML_BODY = b"<!DOCTYPE html><html><body>Access Denied</body></html>"
# A bot-challenge page that does NOT start with <html/<!doctype so sniff won't
# flag it, but carries a BOT_CHALLENGE_MARKER.
BOT_OCTET_BODY = b"<head><script>AwsWafIntegration; challenge.js</script></head><body>Validating...</body>"


def test_octet_stream_xlsx_keeps_xlsx_extension(tmp_path):
    # Office formats (xlsx/docx/ods) are ZIP-based, so sniff returns "zip".
    # When the file already has a real office extension it must NOT be rewritten
    # to .zip (that would break table/docx summarization downstream).
    record = {
        "url": "https://example.org/supp/Table_S1.xlsx",
        "category": "supplemental",
        "kind": "supplemental_candidate",
        "source": "crossref_links",
    }
    resp = _FakeResp(url=record["url"], content_type="application/octet-stream", body=ZIP_MAGIC)
    success, failure = download_file_record(_FakeSession(resp), record, tmp_path, "doc_1")
    assert failure is None
    assert success is not None
    assert Path(success["local_path"]).suffix.lower() == ".xlsx"
    assert success["artifact_type"] == "supplemental_file"


def test_octet_stream_bot_challenge_rejected(tmp_path):
    # A bot-challenge page served as octet-stream (doesn't sniff as html) must
    # still be caught by the bot-challenge marker scan, not saved as junk.
    record = {
        "url": "https://datadryad.org/stash/downloads/file_stream/123",
        "category": "supplemental",
        "kind": "supplemental_candidate",
        "source": "crossref_links",
    }
    resp = _FakeResp(url=record["url"], content_type="application/octet-stream", body=BOT_OCTET_BODY)
    success, failure = download_file_record(_FakeSession(resp), record, tmp_path, "doc_1")
    assert success is None
    assert failure is not None
    leftover = list((tmp_path / "supplemental").glob("*")) if (tmp_path / "supplemental").exists() else []
    assert leftover == []


def test_empty_body_is_failure(tmp_path):
    record = {
        "url": "https://osti.gov/servlets/purl/999.pdf",
        "category": "publisher",
        "kind": "publisher_pdf",
        "source": "unpaywall",
    }
    resp = _FakeResp(url=record["url"], content_type="application/pdf", body=b"")
    success, failure = download_file_record(_FakeSession(resp), record, tmp_path, "doc_1")
    assert success is None
    assert failure is not None
    assert "empty" in str(failure["error"]).lower()


def test_octet_stream_zip_in_data_is_accepted(tmp_path):
    # Zenodo files-archive: octet-stream zip in the data category. Previously
    # hard-blocked ("archive blocked for data category"); must now succeed.
    record = {
        "url": "https://zenodo.org/api/records/123/files-archive",
        "category": "data",
        "kind": "repository_file",
        "repository": "Zenodo",
        "source": "zenodo_api",
    }
    resp = _FakeResp(url=record["url"], content_type="application/octet-stream", body=ZIP_MAGIC)
    success, failure = download_file_record(_FakeSession(resp), record, tmp_path, "doc_1")
    assert failure is None
    assert success is not None
    assert success["artifact_type"] == "repository_file"
    assert Path(success["local_path"]).exists()


def test_octet_stream_zip_gets_zip_extension(tmp_path):
    # An ambiguous octet-stream that sniffs as zip should be saved with a .zip
    # extension so downstream archive extraction can find it.
    record = {
        "url": "https://zenodo.org/api/records/123/files-archive",
        "category": "data",
        "kind": "repository_file",
        "repository": "Zenodo",
        "source": "zenodo_api",
    }
    resp = _FakeResp(url=record["url"], content_type="application/octet-stream", body=ZIP_MAGIC)
    success, failure = download_file_record(_FakeSession(resp), record, tmp_path, "doc_1")
    assert success is not None
    assert Path(success["local_path"]).suffix.lower() == ".zip"
    assert success.get("archive_kind") == "zip"


def test_mislabeled_html_pdf_is_rejected(tmp_path):
    # Declared application/pdf but the body is an HTML interstitial → reject and
    # do not leave a junk file behind.
    record = {
        "url": "https://academic.oup.com/article-pdf/x.pdf",
        "category": "publisher",
        "kind": "publisher_pdf",
        "source": "crossref_links",
    }
    resp = _FakeResp(url=record["url"], content_type="application/pdf", body=HTML_BODY)
    success, failure = download_file_record(_FakeSession(resp), record, tmp_path, "doc_1")
    assert success is None
    assert failure is not None
    assert "html" in str(failure["error"]).lower()
    # No leftover file in the publisher dir
    leftover = list((tmp_path / "publisher").glob("*")) if (tmp_path / "publisher").exists() else []
    assert leftover == []


def test_osti_purl_pdf_typed_as_article(tmp_path):
    # OSTI green-OA PDF: the servlets/purl URL has no .pdf extension so it is
    # classified kind=landing_page, but the body is a real PDF in the publisher
    # category — it should be typed article_pdf, not generic_file.
    record = {
        "url": "https://www.osti.gov/servlets/purl/1468259",
        "category": "publisher",
        "kind": "landing_page",
        "source": "unpaywall",
    }
    resp = _FakeResp(url=record["url"], content_type="application/pdf", body=PDF_MAGIC)
    success, failure = download_file_record(_FakeSession(resp), record, tmp_path, "doc_1")
    assert failure is None
    assert success is not None
    assert success["artifact_type"] == "article_pdf"


def test_real_pdf_still_downloads(tmp_path):
    record = {
        "url": "https://osti.gov/servlets/purl/1468259",
        "category": "publisher",
        "kind": "publisher_pdf",
        "source": "unpaywall",
    }
    resp = _FakeResp(url=record["url"] + ".pdf", content_type="application/pdf", body=PDF_MAGIC)
    success, failure = download_file_record(_FakeSession(resp), record, tmp_path, "doc_1")
    assert failure is None
    assert success is not None
    assert success["artifact_type"] == "article_pdf"
    assert Path(success["local_path"]).exists()
