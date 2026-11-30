"""TDD for P2 ingest-acquisition logic: broadened discovery, DAS parsing, token cleaning."""

import pytest

from harness.pipeline.helpers import clean_repository_token


class TestCleanRepositoryTokenMarkup:
    @pytest.mark.parametrize("raw,expected", [
        ("dryad.0817<ucode><ucodep>&thinsp;</ucodep></ucode>", "dryad.0817"),
        # markup wedged BETWEEN chars must be removed + rejoined, not truncated
        # (real Dryad DOI is dryad.0817m, not dryad.0817 — the suarez bug).
        ("10.5061/dryad.0817<ucode>&thinsp;</ucode>m", "10.5061/dryad.0817m"),
        ("dryad.<i>0817</i>m", "dryad.0817m"),
        ("10.5061/dryad.0817&thinsp;", "10.5061/dryad.0817"),
        ("10.5061/dryad.abc123", "10.5061/dryad.abc123"),
        ("PRJNA341730 and more", "PRJNA341730"),
        ("https://datadryad.org/dataset/doi:10.5061/dryad.x", "https://datadryad.org/dataset/doi:10.5061/dryad.x"),
    ])
    def test_strips_markup_and_trailing_junk(self, raw, expected):
        assert clean_repository_token(raw) == expected


class TestBroadenedAccessions:
    @pytest.mark.parametrize("text,repo,token", [
        ("Data are at BioProject PRJEB12345.", "BioProject", "PRJEB12345"),
        ("reads under PRJDB6789 were used", "BioProject", "PRJDB6789"),
        ("Experiment SRX1234567 was deposited", "SRA", "SRX1234567"),
        ("sample SAMN01234567 from the panel", "BioSample", "SAMN01234567"),
        ("microarray GSM123456 normalized", "GEO", "GSM123456"),
        ("platform GPL10999 used", "GEO", "GPL10999"),
        ("assembly GCA_000001405.2 (GRCh38)", "Assembly", "GCA_000001405.2"),
        ("analysis ERZ123456 archived", "ENA", "ERZ123456"),
    ])
    def test_extract_repository_accessions_finds_new_types(self, text, repo, token):
        from harness.pipeline.artifact import extract_repository_accessions
        recs = extract_repository_accessions(text)
        found = [(r["repository"], r["accession"]) for r in recs]
        assert (repo, token) in found

    def test_article_doi_not_swept_as_generic_deposit_in_body(self):
        # The whole-body scan must NOT treat every DOI as a data deposit.
        from harness.pipeline.artifact import extract_repository_accessions
        text = "This study (doi:10.1111/nph.15297) cites Smith 2019 doi:10.1234/abcd."
        recs = extract_repository_accessions(text)
        accs = [r["accession"] for r in recs]
        assert "10.1111/nph.15297" not in accs
        assert "10.1234/abcd" not in accs


class TestStripReferenceSpan:
    def test_removes_references_section(self):
        from harness.pipeline.artifact import strip_reference_span
        text = (
            "Methods. Data at PRJNA111111.\n"
            "References\n"
            "Smith et al. dryad.99999 doi:10.5061/dryad.zzzzz\n"
        )
        out = strip_reference_span(text)
        assert "PRJNA111111" in out
        assert "dryad.zzzzz" not in out

    def test_no_references_returns_text(self):
        from harness.pipeline.artifact import strip_reference_span
        text = "Methods only, no bibliography here."
        assert strip_reference_span(text) == text


class TestDataAvailabilityReferences:
    def test_extracts_generic_data_doi_from_das(self):
        from harness.pipeline.artifact import extract_data_availability_references
        das = ("Data Availability: The SNP dataset is deposited at "
               "Oak Ridge (https://doi.org/10.25983/2263365). Raw reads: SRP097016.")
        recs = extract_data_availability_references(das)
        accs = {r["accession"] for r in recs}
        assert "10.25983/2263365" in accs
        assert "SRP097016" in accs
        assert all(r.get("source") == "data_availability_statement" for r in recs)
        # context sentence captured for at least one
        assert any(r.get("context_sentence") for r in recs)

    def test_empty_das_returns_empty(self):
        from harness.pipeline.artifact import extract_data_availability_references
        assert extract_data_availability_references("") == []
