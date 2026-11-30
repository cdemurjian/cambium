"""Landing pages and publisher HTML carry answers; they were being discarded."""

import json

import pytest

DRYAD_LANDING = """<!doctype html>
<html><head><title>Data from: Genomic selection in Eucalyptus</title>
<script type="application/ld+json">
{"@type": "Dataset", "license": "https://creativecommons.org/publicdomain/zero/1.0/",
 "distribution": [{"contentUrl": "https://datadryad.org/downloads/file_stream/73928"}]}
</script>
<style>body { color: red; }</style>
</head>
<body>
<h1>Usage notes</h1>
<p>SNP data were available only for 768 trees of these 856 phenotyped trees.</p>
<a href="/downloads/file_stream/73928">Pedigree_data.txt</a>
<a href="/downloads/file_stream/73929">Phenotypic_data.txt</a>
<script>var tracking = 1;</script>
</body></html>
"""


@pytest.fixture()
def dryad_html(tmp_path):
    p = tmp_path / "dryad.ms580.html"
    p.write_text(DRYAD_LANDING, encoding="utf-8")
    return p


class TestSummarizeHtmlFile:
    def test_extracts_visible_prose(self, dryad_html):
        from harness.pipeline.artifact import summarize_html_file
        out = summarize_html_file(dryad_html)
        assert "SNP data were available only for 768 trees" in out["text_excerpt"]

    def test_excludes_script_and_style_content(self, dryad_html):
        from harness.pipeline.artifact import summarize_html_file
        out = summarize_html_file(dryad_html)
        assert "var tracking" not in out["text_excerpt"]
        assert "color: red" not in out["text_excerpt"]

    def test_collects_links_with_their_text(self, dryad_html):
        from harness.pipeline.artifact import summarize_html_file
        out = summarize_html_file(dryad_html)
        hrefs = {l["href"]: l["text"] for l in out["links"]}
        assert hrefs["/downloads/file_stream/73928"] == "Pedigree_data.txt"
        assert hrefs["/downloads/file_stream/73929"] == "Phenotypic_data.txt"

    def test_parses_json_ld_blocks(self, dryad_html):
        from harness.pipeline.artifact import summarize_html_file
        out = summarize_html_file(dryad_html)
        assert out["json_ld"], "JSON-LD carries contentUrl and licence"
        assert out["json_ld"][0]["@type"] == "Dataset"

    def test_malformed_html_degrades_to_a_note(self, tmp_path):
        p = tmp_path / "broken.html"
        p.write_bytes(b"\xff\xfe<<<not really html")
        from harness.pipeline.artifact import summarize_html_file
        out = summarize_html_file(p)
        assert out["file_type"] == "html"
        assert isinstance(out["links"], list)

    def test_content_before_an_unclosed_script_tag_survives_truncation(self, tmp_path):
        """html.parser buffers an unterminated <script>/<style> indefinitely and
        never flushes it via handle_data unless the parser is closed. Without
        parser.close(), everything — including content BEFORE the break —
        silently vanished from text_excerpt and links, with no note at all.

        Contract (Route 2, round 3): content recovered before an unclosed tag
        is kept; nothing after the break is ever trusted or emitted, because
        html.parser cannot distinguish "real markup that resumed after a
        mangled break" from "a tag-like substring sitting inside JS/CSS source"
        (see test_does_not_leak_js_that_contains_a_tag_like_string_literal).
        A truthful note explains the document was truncated.
        """
        p = tmp_path / "truncated.html"
        p.write_text(
            """<html><body>
<p>Real prose before the truncation point.</p>
<script>var broken = 1;
<p>Trailing paragraph after the unclosed script.</p>
<a href="/downloads/file_stream/99999">Trailing_file.txt</a>
</body></html>
""",
            encoding="utf-8",
        )
        from harness.pipeline.artifact import summarize_html_file
        out = summarize_html_file(p)
        assert "Real prose before the truncation point" in out["text_excerpt"]
        assert "Trailing paragraph after the unclosed script" not in out["text_excerpt"]
        assert "var broken" not in out["text_excerpt"]
        assert out["links"] == []
        assert any("truncated" in n and "not recovered" in n for n in out["notes"])

    def test_unclosed_script_with_no_trailing_markup_does_not_leak_js_source(self, tmp_path):
        """An unclosed <script> that simply runs to EOF (no follow-on markup at
        all) is genuinely truncated JS, not a mangled-but-recoverable page —
        that raw JS source must never reach text_excerpt as if it were prose.
        """
        p = tmp_path / "truncated_no_markup.html"
        p.write_text(
            """<html><body>
<p>Real prose before the truncation point.</p>
<script>
var trackingId = "UA-123456-1";
ga('create', trackingId, 'auto');
ga('send', 'pageview');
function reportOutbound(url) {
  ga('send', 'event', 'outbound', 'click', url);
  return true;
}
""",
            encoding="utf-8",
        )
        from harness.pipeline.artifact import summarize_html_file
        out = summarize_html_file(p)
        assert "Real prose before the truncation point" in out["text_excerpt"]
        assert "trackingId" not in out["text_excerpt"]
        assert "ga(" not in out["text_excerpt"]
        assert "reportOutbound" not in out["text_excerpt"]
        assert out["links"] == []
        assert any("truncated" in n and "not recovered" in n for n in out["notes"])

    def test_does_not_leak_js_that_contains_a_tag_like_string_literal(self, tmp_path):
        """Round-2's tail-recovery mechanism was fooled by any tag-like substring
        inside the truncated JS itself: a JS string literal such as
        `var s = "<p>hello injected</p>";` made a 'has real markup resumed?'
        heuristic latch true on the fake <p>, leaking everything after it
        (including further JS source) into text_excerpt. Route 2 removes that
        heuristic entirely — nothing after an unclosed script/style tag is
        ever emitted, so this specific bypass has no path to succeed.
        """
        p = tmp_path / "truncated_string_literal.html"
        p.write_text(
            """<html><body>
<p>Real prose before the truncation point.</p>
<script>
var s = "<p>hello injected</p>";
console.log(s);
document.write("<img src='tracker.gif'>");
""",
            encoding="utf-8",
        )
        from harness.pipeline.artifact import summarize_html_file
        out = summarize_html_file(p)
        assert "Real prose before the truncation point" in out["text_excerpt"]
        assert "hello injected" not in out["text_excerpt"]
        assert "console.log" not in out["text_excerpt"]
        assert "document.write" not in out["text_excerpt"]
        assert "tracker.gif" not in out["text_excerpt"]
        assert out["links"] == []
        assert any("truncated" in n and "not recovered" in n for n in out["notes"])


class TestHtmlReachesFileEvidence:
    def test_html_is_not_skipped(self, dryad_html):
        """The whole point: it must stop landing in skipped_files."""
        from harness.pipeline.artifact import build_file_evidence
        parsed = {
            "document_id": "resende-2017",
            "source_path": "x",
            "files": {"downloaded_files": [
                {"local_path": str(dryad_html), "artifact_type": "landing_page"},
            ]},
        }
        ev = build_file_evidence(parsed)
        reasons = [s.get("reason") for s in ev["skipped_files"]]
        assert "not a prioritized supplemental evidence file" not in reasons
        assert len(ev["supplemental_documents"]) == 1
        assert "768 trees" in ev["supplemental_documents"][0]["text_excerpt"]


class TestHtmlReachesFileContext:
    """Regression for the C4 gap: file_evidence.json had the HTML payload but
    file_context.json — the inventory the harness subagent reads first — did
    not, because summarize_html_file omitted local_path and file_context.py
    silently `continue`d on the missing key with no skipped_files record.
    """

    def test_html_entry_carries_local_path(self, dryad_html):
        from harness.pipeline.artifact import summarize_html_file
        out = summarize_html_file(dryad_html)
        assert out["local_path"] == str(dryad_html)

    def test_html_landing_page_appears_in_file_context_inventory(self, dryad_html):
        from harness.pipeline.artifact import build_file_evidence
        from harness.pipeline.file_context import build_file_context

        parsed = {
            "document_id": "resende-2017",
            "source_path": "x",
            "files": {"downloaded_files": [
                {"local_path": str(dryad_html), "artifact_type": "landing_page"},
            ]},
        }
        evidence = build_file_evidence(parsed)
        ctx = build_file_context(evidence)

        # Must not silently vanish: not in skipped_files, and counted.
        assert ctx["skipped_files"] == []
        assert ctx["summary"]["document_file_count"] == 1
        assert len(ctx["supplemental_documents"]) == 1
        doc = ctx["supplemental_documents"][0]
        assert doc["file_type"] == "html"
        assert "768 trees" in doc["text_excerpt"]

    def test_html_landing_page_does_not_crash_file_context_stage(self, dryad_html):
        """Naively adding local_path would route .html into preprocess_pdf_file
        -> fitz.open and crash the stage; this must not raise."""
        from harness.pipeline.artifact import build_file_evidence
        from harness.pipeline.file_context import build_file_context

        parsed = {
            "document_id": "resende-2017",
            "source_path": "x",
            "files": {"downloaded_files": [
                {"local_path": str(dryad_html), "artifact_type": "landing_page"},
            ]},
        }
        evidence = build_file_evidence(parsed)
        build_file_context(evidence)  # must not raise


class TestHtmlCompactDensity:
    """The compact builder's 3->2->1->0 density loop trims table_summaries but
    previously had no lever on HTML supplemental_documents entries (no
    table_summaries to trim), so each shipped its full ~20 KB text_excerpt +
    up to 300 links regardless of density. This corpus has been burned by
    oversized compacts before (evans 274 KB, le_floch 629 KB); give the loop
    something to squeeze on HTML too.
    """

    @staticmethod
    def _html_doc(text_len=20_000, n_links=300):
        return {
            "file_name": "landing.html",
            "file_type": "html",
            "local_path": "/tmp/landing.html",
            "text_excerpt": "x" * text_len,
            "links": [{"href": f"/f{i}", "text": f"file{i}"} for i in range(n_links)],
            "json_ld": [],
            "notes": [],
        }

    def _full_evidence(self):
        return {
            "supplemental_tables": [],
            "supplemental_documents": [self._html_doc()],
            "skipped_files": [],
            "summary": {"table_file_count": 0, "document_file_count": 1, "skipped_file_count": 0},
        }

    def test_html_text_excerpt_shrinks_as_density_drops(self):
        from harness.pipeline.artifact import build_file_evidence_compact
        full = self._full_evidence()
        sizes = [
            len(build_file_evidence_compact(full, max_preview_rows=d)["supplemental_documents"][0]["text_excerpt"])
            for d in (3, 2, 1, 0)
        ]
        assert sizes == sorted(sizes, reverse=True)
        assert sizes[0] > sizes[-1], "density=0 must be strictly smaller than density=3"
        # Original must be unchanged.
        assert len(full["supplemental_documents"][0]["text_excerpt"]) == 20_000

    def test_html_links_capped_as_density_drops(self):
        from harness.pipeline.artifact import build_file_evidence_compact
        full = self._full_evidence()
        counts = [
            len(build_file_evidence_compact(full, max_preview_rows=d)["supplemental_documents"][0]["links"])
            for d in (3, 2, 1, 0)
        ]
        assert counts == sorted(counts, reverse=True)
        assert counts[0] > counts[-1], "density=0 must cap links well below density=3"
        # Original must be unchanged.
        assert len(full["supplemental_documents"][0]["links"]) == 300

    def test_dynamic_targeting_loop_can_shrink_an_html_heavy_payload(self):
        """Six ~20 KB landing pages (corpus max per the review) must still be
        squeezable under a tight target via the existing 3->2->1->0 loop."""
        from harness.pipeline.artifact import build_file_evidence_compact
        full = {
            "supplemental_tables": [],
            "supplemental_documents": [self._html_doc() for _ in range(6)],
            "skipped_files": [],
            "summary": {"table_file_count": 0, "document_file_count": 6, "skipped_file_count": 0},
        }
        out = build_file_evidence_compact(full, target_bytes=50_000, max_bytes=60_000)
        size = len(json.dumps(out, ensure_ascii=False).encode("utf-8"))
        assert size <= 60_000
