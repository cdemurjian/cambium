"""GitHub data/ recursion pulled goatools' Arabidopsis demo data into a Eucalyptus study."""

import pytest

GOATOOLS_LISTING = [
    {"name": "setup.py", "type": "file"},
    {"name": "goatools", "type": "dir"},
    {"name": "data", "type": "dir"},
    {"name": "README.md", "type": "file"},
]

DATA_ONLY_LISTING = [
    {"name": "data", "type": "dir"},
    {"name": "README.md", "type": "file"},
]


class TestCodeRepoDataDirsRejected:
    def test_code_repo_yields_no_data_dirs(self):
        from harness.pipeline.artifact import github_contents_classification
        c = github_contents_classification(GOATOOLS_LISTING)
        assert c["is_code_repo"] is True
        assert c["data_dirs"] == []

    def test_code_repo_records_a_reason(self):
        from harness.pipeline.artifact import github_contents_classification
        c = github_contents_classification(GOATOOLS_LISTING)
        assert c["rejected_reason"]
        assert "code repository" in c["rejected_reason"]

    def test_data_only_repo_still_harvested(self):
        """The fix must not close the legitimate case."""
        from harness.pipeline.artifact import github_contents_classification
        c = github_contents_classification(DATA_ONLY_LISTING)
        assert c["is_code_repo"] is False
        assert c["data_dirs"] == ["data"]
        assert c["rejected_reason"] is None

    def test_allowlisted_code_repo_is_harvested(self, monkeypatch):
        import harness.pipeline.artifact as art
        monkeypatch.setattr(
            art, "GITHUB_DATA_REPO_ALLOWLIST", {"https://github.com/someone/study-data"}
        )
        c = art.github_contents_classification(
            GOATOOLS_LISTING, repo_url="https://github.com/someone/study-data"
        )
        assert c["data_dirs"] == ["data"]
        assert c["rejected_reason"] is None

    def test_allowlist_is_empty_by_default(self):
        from harness.pipeline.config import GITHUB_DATA_REPO_ALLOWLIST
        assert GITHUB_DATA_REPO_ALLOWLIST == frozenset()
