"""TDD for P2 #8: Dryad-v2 file types, SRA runinfo, GitHub data-dir, gate broadening."""

import pytest


class TestDownloadGateTextTypes:
    @pytest.mark.parametrize("ext,ct", [
        (".txt", "text/plain"),
        ("", "text/plain"),
        (".nwk", None),
        (".tsv", "text/tab-separated-values"),
    ])
    def test_text_data_files_accepted(self, ext, ct):
        from harness.pipeline.artifact import evaluate_download_gate
        assert evaluate_download_gate(ext=ext, content_type=ct, category="data") is None


class TestDryadDataFile:
    @pytest.mark.parametrize("url,ok", [
        ("https://datadryad.org/stash/downloads/file_stream/10479", True),
        ("https://datadryad.org/api/v2/files/12345/download", True),
        ("https://datadryad.org/x/README_for_genotype.txt", True),
        ("https://datadryad.org/x/sanger_7690067_ML.nwk", True),
        ("https://datadryad.org/x/alpha.zip", True),
        ("https://datadryad.org/stash/dataset/doi:10.5061/dryad.x", False),
        ("https://datadryad.org/x/banner.png", False),
    ])
    def test_is_dryad_data_file(self, url, ok):
        from harness.pipeline.artifact import is_dryad_data_file
        assert is_dryad_data_file(url) is ok


class TestDryadDoiFromLandingUrl:
    @pytest.mark.parametrize("url,expected", [
        ("https://datadryad.org/dataset/doi:10.5061/dryad.0817m", "10.5061/dryad.0817m"),
        ("https://datadryad.org/stash/dataset/doi:10.5061/dryad.0817m", "10.5061/dryad.0817m"),
        ("https://datadryad.org/dataset/doi%3A10.5061%2Fdryad.tj1ss", "10.5061/dryad.tj1ss"),
        ("https://example.org/nope", None),
    ])
    def test_extracts_canonical_doi(self, url, expected):
        from harness.pipeline.artifact import dryad_doi_from_landing_url
        assert dryad_doi_from_landing_url(url) == expected


class TestParseSraRuninfo:
    def test_parses_run_bioproject_biosample(self):
        from harness.pipeline.artifact import parse_sra_runinfo_csv
        csv_text = (
            "Run,ReleaseDate,LoadDate,spots,BioProject,BioSample,SampleName\n"
            "SRR5186395,2017-01-01,2017-01-02,1000,PRJNA341730,SAMN05727909,ind_01\n"
            "SRR5186396,2017-01-01,2017-01-02,2000,PRJNA341730,SAMN05727910,ind_02\n"
        )
        rows = parse_sra_runinfo_csv(csv_text)
        assert len(rows) == 2
        assert rows[0]["run"] == "SRR5186395"
        assert rows[0]["bioproject"] == "PRJNA341730"
        assert rows[0]["biosample"] == "SAMN05727909"
        assert rows[0]["sample_name"] == "ind_01"

    def test_empty_or_header_only(self):
        from harness.pipeline.artifact import parse_sra_runinfo_csv
        assert parse_sra_runinfo_csv("") == []
        assert parse_sra_runinfo_csv("Run,BioProject,BioSample\n") == []


class TestGithubContentsClassification:
    def test_r_package_is_code_repo(self):
        """A code repo's data/ is rejected outright (default-deny), not recursed.

        This used to assert `"data" in out["data_dirs"]` — that encoded the bug:
        recursing an R package's bundled data/ is exactly the goatools-into-a-
        Eucalyptus-study failure mode (see tests/test_github_precision.py). A
        code repo now yields no data_dirs and records why."""
        from harness.pipeline.artifact import github_contents_classification
        entries = [
            {"name": "DESCRIPTION", "type": "file"},
            {"name": "NAMESPACE", "type": "file"},
            {"name": "R", "type": "dir"},
            {"name": "man", "type": "dir"},
            {"name": "data", "type": "dir"},
        ]
        out = github_contents_classification(entries)
        assert out["is_code_repo"] is True
        assert out["data_dirs"] == []
        assert out["rejected_reason"]

    def test_data_repo_not_code(self):
        from harness.pipeline.artifact import github_contents_classification
        entries = [
            {"name": "phenotypes.csv", "type": "file"},
            {"name": "raw_data", "type": "dir"},
            {"name": "README.md", "type": "file"},
        ]
        out = github_contents_classification(entries)
        assert out["is_code_repo"] is False
        assert "raw_data" in out["data_dirs"]

    def test_code_repo_without_data_dir(self):
        from harness.pipeline.artifact import github_contents_classification
        entries = [{"name": "setup.py", "type": "file"}, {"name": "src", "type": "dir"}]
        out = github_contents_classification(entries)
        assert out["data_dirs"] == []
