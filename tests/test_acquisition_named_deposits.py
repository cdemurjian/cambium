"""TDD for P2 #7: named_data_deposits surfacing + structured UnresolvedQuestion."""

import pytest


class TestBuildNamedDataDeposits:
    def test_surfaces_named_with_fetched_flags(self):
        from harness.pipeline.artifact import build_named_data_deposits
        parsed_doc = {
            "files": {
                "data_links": [
                    {"repository": "ORNL", "accession": "10.25983/2263365",
                     "url": "https://doi.org/10.25983/2263365", "type": "repository_landing",
                     "resource_type_general": "Dataset", "is_data_deposit": True,
                     "context_sentence": "SNP dataset at ORNL.", "source": "data_availability_statement"},
                    {"repository": "SRA", "accession": "SRP097016",
                     "url": "http://www.ncbi.nlm.nih.gov/sra/?term=SRP097016", "type": "external_link"},
                ],
                "downloaded_files": [
                    {"accession": "10.25983/2263365", "source_url": "https://labkey.ornl.gov/file.csv"},
                ],
            }
        }
        deposits = build_named_data_deposits(parsed_doc)
        by_acc = {d["accession"]: d for d in deposits}
        assert by_acc["10.25983/2263365"]["fetched"] is True
        assert by_acc["10.25983/2263365"]["doi"] == "10.25983/2263365"
        assert by_acc["10.25983/2263365"]["resource_type_general"] == "Dataset"
        assert by_acc["SRP097016"]["fetched"] is False
        assert by_acc["SRP097016"]["repository"] == "SRA"

    def test_empty(self):
        from harness.pipeline.artifact import build_named_data_deposits
        assert build_named_data_deposits({"files": {}}) == []
        assert build_named_data_deposits({}) == []


class TestUnresolvedQuestionDepositFields:
    def test_accepts_new_optional_deposit_fields(self):
        from harness.pipeline.file_enrichment_models import UnresolvedQuestion
        uq = UnresolvedQuestion(
            question="Where are per-individual genotypes?",
            deposit_id="SRP097016",
            deposit_type="sequence_archive",
            deposit_url="https://www.ncbi.nlm.nih.gov/sra/SRP097016",
            resolved=False,
        )
        assert uq.deposit_id == "SRP097016"
        assert uq.resolved is False

    def test_still_rejects_unknown_field(self):
        from harness.pipeline.file_enrichment_models import UnresolvedQuestion
        with pytest.raises(Exception):
            UnresolvedQuestion(question="x", totally_unknown_field=1)

    def test_backward_compatible_without_deposit_fields(self):
        from harness.pipeline.file_enrichment_models import UnresolvedQuestion
        uq = UnresolvedQuestion(question="still works")
        assert uq.deposit_id is None
        assert uq.resolved is None


class TestEvidenceAndContextPropagation:
    def test_build_file_evidence_includes_named_data_deposits(self):
        from harness.pipeline.artifact import build_file_evidence
        parsed_doc = {
            "document_id": "doc", "source_path": "x.pdf",
            "files": {"downloaded_files": [], "data_links": [
                {"repository": "SRA", "accession": "SRP097016", "url": "https://x/SRP097016", "type": "external_link"},
            ]},
        }
        ev = build_file_evidence(parsed_doc)
        assert "named_data_deposits" in ev
        assert any(d["accession"] == "SRP097016" for d in ev["named_data_deposits"])

    def test_build_file_context_propagates_named_data_deposits(self):
        from harness.pipeline.file_context import build_file_context
        file_evidence = {
            "document_id": "doc",
            "supplemental_tables": [], "supplemental_documents": [], "skipped_files": [],
            "named_data_deposits": [{"accession": "SRP097016", "repository": "SRA", "fetched": False}],
        }
        ctx = build_file_context(file_evidence)
        assert ctx.get("named_data_deposits")
        assert ctx["named_data_deposits"][0]["accession"] == "SRP097016"
