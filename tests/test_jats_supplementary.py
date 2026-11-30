"""JATS <supplementary-material> hrefs were never parsed.

Two handoff docs named this gap (WILEY_UNLOCK_HANDOFF: "No JATS
<supplementary-material> parser exists"), and the 2026-08-14 question audit found
acquisition ignoring supplement manifests it had already downloaded.

8 of the 19 distinct corpus studies have a Europe PMC PMCID (bezemer-2016,
flores-renteria-2021, guerra-2019, mckown-2017, nagle-2023-regeneration,
nagle-2023-rooting, piot-2020, resende-2017), so `resolve_europepmc_files` emits a
fullTextXML for them on a live run — that XML is what this parses.
"""

import pytest

JATS = """<?xml version="1.0" encoding="UTF-8"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink">
  <body><p>Text.</p></body>
  <back>
    <sec sec-type="supplementary-material">
      <supplementary-material id="SD1" content-type="local-data"
          xlink:href="12864_2019_6160_MOESM1_ESM.xlsx" mimetype="application"
          mime-subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet">
        <caption><title>Additional file 1.</title><p>Per-accession roster.</p></caption>
      </supplementary-material>
      <supplementary-material id="SD2" xlink:href="12864_2019_6160_MOESM2_ESM.pdf"
          mimetype="application" mime-subtype="pdf">
        <caption><title>Additional file 2.</title></caption>
      </supplementary-material>
    </sec>
  </back>
</article>
"""

JATS_ABSOLUTE = """<?xml version="1.0"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink">
  <supplementary-material xlink:href="https://static-content.example.org/esm/Table_S1.xlsx"/>
</article>
"""

JATS_INLINE = """<?xml version="1.0"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink">
  <p>See <inline-supplementary-material xlink:href="inline_data.csv"/> for details.</p>
</article>
"""

NO_HREF = """<?xml version="1.0"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink">
  <supplementary-material id="SD1"><caption><title>Not a file.</title></caption></supplementary-material>
</article>
"""


# VERBATIM from Europe PMC's fullTextXML for PMC6997551 (piot-2020) — the form real
# JATS actually uses. An earlier version of this file invented the markup and put
# xlink:href on the <supplementary-material> element; the parser passed those tests
# and then found 0 of 5 supplements in the real document.
JATS_REAL_NESTED_MEDIA = """<?xml version="1.0"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink">
  <supplementary-material content-type="local-data" id="SM1" position="float" orientation="portrait"><media xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="Table_1.docx" position="float" orientation="portrait"><?suppdata-name Table_1.docx?><?suppdata-size 18333?></media></supplementary-material>
  <supplementary-material content-type="local-data" id="SM2" position="float" orientation="portrait"><media xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="Table_2.docx" position="float" orientation="portrait"><?suppdata-size 12948?></media></supplementary-material>
</article>
"""

# A PUBLISHER-hosted JATS base. Deliberately not a Europe PMC REST URL: PMC serves
# supplements only as a bundled zip, so relative hrefs are dropped for that base
# (see TestEuropePmcRelativeHrefsAreNotEmitted). Relative resolution is meaningful
# only for publisher-hosted full text, which is the case this parser exists for.
BASE = "https://api.wiley.com/onlinelibrary/tdm/v1/articles/10.1186%2Fs12864-019-6160-9"


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


class TestExtractSupplementaryMaterialHrefs:
    def test_relative_hrefs_resolve_against_the_base_url(self, tmp_path):
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        out = extract_supplementary_material_hrefs(_write(tmp_path, "ft.xml", JATS), BASE)
        urls = [r["url"] for r in out]
        assert len(urls) == 2
        assert all(u.startswith("https://") for u in urls)
        assert any(u.endswith("12864_2019_6160_MOESM1_ESM.xlsx") for u in urls)
        assert any(u.endswith("12864_2019_6160_MOESM2_ESM.pdf") for u in urls)

    def test_absolute_hrefs_are_preserved(self, tmp_path):
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        out = extract_supplementary_material_hrefs(_write(tmp_path, "a.xml", JATS_ABSOLUTE), BASE)
        assert [r["url"] for r in out] == ["https://static-content.example.org/esm/Table_S1.xlsx"]

    def test_inline_supplementary_material_is_captured(self, tmp_path):
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        out = extract_supplementary_material_hrefs(_write(tmp_path, "i.xml", JATS_INLINE), BASE)
        assert len(out) == 1
        assert out[0]["url"].endswith("inline_data.csv")

    def test_elements_without_an_href_are_skipped(self, tmp_path):
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        assert extract_supplementary_material_hrefs(_write(tmp_path, "n.xml", NO_HREF), BASE) == []

    def test_records_are_shaped_like_other_discovered_links(self, tmp_path):
        """Must flow through download_file_record unchanged, like html_scrape records."""
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        r = extract_supplementary_material_hrefs(_write(tmp_path, "ft.xml", JATS), BASE)[0]
        for key in ("url", "kind", "category", "source", "label"):
            assert key in r, f"missing {key}"
        assert r["source"] == "jats_supplementary"
        assert r["category"] == "supplemental"

    def test_missing_or_unreadable_file_returns_empty(self, tmp_path):
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        assert extract_supplementary_material_hrefs(tmp_path / "nope.xml", BASE) == []

    def test_binary_garbage_does_not_raise(self, tmp_path):
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        p = tmp_path / "b.xml"
        p.write_bytes(b"\xff\xfe\x00<<<not xml")
        assert isinstance(extract_supplementary_material_hrefs(p, BASE), list)

    def test_duplicate_hrefs_are_deduped(self, tmp_path):
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        dup = JATS.replace("</sec>", """
      <supplementary-material id="SD3" xlink:href="12864_2019_6160_MOESM1_ESM.xlsx"/>
    </sec>""")
        out = extract_supplementary_material_hrefs(_write(tmp_path, "d.xml", dup), BASE)
        assert len(out) == 2, "the repeated MOESM1 href must not be emitted twice"


    def test_real_jats_nests_the_href_in_a_media_child(self, tmp_path):
        """The regression that synthetic fixtures missed entirely.

        Real JATS marks the file on <media xlink:href>, not on the enclosing
        <supplementary-material>. The first implementation matched only the latter,
        passed every invented test, and recovered 0 of 5 supplements from the actual
        Europe PMC document for PMC6997551.
        """
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        out = extract_supplementary_material_hrefs(
            _write(tmp_path, "real.xml", JATS_REAL_NESTED_MEDIA), BASE)
        names = sorted(r["url"].rsplit("/", 1)[-1] for r in out)
        assert names == ["Table_1.docx", "Table_2.docx"], names


class TestXmlIsScannedDuringAcquisition:
    def test_xml_content_type_is_eligible_for_link_extraction(self):
        """The second pass previously keyed on content_type == 'text/html' only, so a
        Europe PMC fullTextXML (application/xml) was downloaded and never scanned."""
        from harness.pipeline.artifact import is_link_scannable_content_type
        assert is_link_scannable_content_type("application/xml") is True
        assert is_link_scannable_content_type("text/xml") is True
        assert is_link_scannable_content_type("text/html") is True
        assert is_link_scannable_content_type("text/html; charset=utf-8") is True
        assert is_link_scannable_content_type("application/pdf") is False
        assert is_link_scannable_content_type(None) is False


class TestEuropePmcRelativeHrefsAreNotEmitted:
    """Europe PMC names supplements by bare filename and serves them ONLY as one
    bundled /supplementaryFiles zip, which resolve_europepmc_files already fetches.

    Verified live against PMC6997551: the resolved per-file URL
    .../rest/PMC6997551/Table_1.docx returns 404, while .../supplementaryFiles
    returns 200 with a 519 KB zip containing Table_1.docx. Emitting the per-file
    record would add guaranteed-failing downloads for no gain.
    """

    PMC_BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC6997551/fullTextXML"

    def test_relative_hrefs_are_dropped_for_the_pmc_rest_base(self, tmp_path):
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        out = extract_supplementary_material_hrefs(
            _write(tmp_path, "pmc.xml", JATS_REAL_NESTED_MEDIA), self.PMC_BASE)
        assert out == []

    def test_absolute_hrefs_still_emitted_from_the_pmc_base(self, tmp_path):
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        out = extract_supplementary_material_hrefs(
            _write(tmp_path, "abs.xml", JATS_ABSOLUTE), self.PMC_BASE)
        assert [r["url"] for r in out] == ["https://static-content.example.org/esm/Table_S1.xlsx"]

    def test_publisher_hosted_jats_still_resolves_relative_hrefs(self, tmp_path):
        """The case this parser exists for: JATS obtained from a publisher (e.g. a
        Wiley TDM endpoint), where a relative href resolves to a real file."""
        from harness.pipeline.artifact import extract_supplementary_material_hrefs
        out = extract_supplementary_material_hrefs(
            _write(tmp_path, "pub.xml", JATS_REAL_NESTED_MEDIA),
            "https://api.wiley.com/onlinelibrary/tdm/v1/articles/10.1111%2Fnph.12601")
        assert sorted(r["url"].rsplit("/", 1)[-1] for r in out) == ["Table_1.docx", "Table_2.docx"]
