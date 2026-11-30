"""TDD for P3 #12/#13: env-gated Wiley TDM + Springer/Elsevier adapters."""

import pytest


class TestWileyTdm:
    def test_is_wiley_tdm_url(self):
        from harness.pipeline.artifact import is_wiley_tdm_url
        assert is_wiley_tdm_url("https://api.wiley.com/onlinelibrary/tdm/v1/articles/10.1111%2Fnph.15297") is True
        assert is_wiley_tdm_url("https://onlinelibrary.wiley.com/doi/pdf/10.1111/nph.15297") is False
        assert is_wiley_tdm_url("https://osti.gov/x.pdf") is False

    def test_wiley_tdm_request_headers(self):
        from harness.pipeline.artifact import wiley_tdm_request_headers
        url = "https://api.wiley.com/onlinelibrary/tdm/v1/articles/10.1111%2Fnph.15297"
        assert wiley_tdm_request_headers(url, "SECRET") == {"Wiley-TDM-Client-Token": "SECRET"}
        assert wiley_tdm_request_headers(url, None) == {}
        assert wiley_tdm_request_headers("https://osti.gov/x", "SECRET") == {}

    def test_manual_pull_reason_for_wiley_without_token(self, monkeypatch):
        import harness.pipeline.artifact as art
        monkeypatch.setattr(art, "WILEY_TDM_TOKEN", None, raising=False)
        failure = {
            "category": "publisher",
            "kind": "landing_page",
            "source_url": "https://api.wiley.com/onlinelibrary/tdm/v1/articles/10.1111%2Fnph.15297",
            "final_url": "https://api.wiley.com/onlinelibrary/tdm/v1/articles/10.1111%2Fnph.15297",
            "status_code": 403,
            "error": "forbidden",
        }
        out = art.classify_manual_pull_candidate(failure)
        assert out is not None
        assert "wiley" in out["manual_pull_reason"].lower()


class TestDryadBearer:
    def test_dryad_bearer_headers(self):
        from harness.pipeline.artifact import dryad_bearer_headers
        url = "https://datadryad.org/api/v2/files/10479/download"
        assert dryad_bearer_headers(url, "DTOK") == {"Authorization": "Bearer DTOK"}
        assert dryad_bearer_headers(url, None) == {}
        assert dryad_bearer_headers("https://osti.gov/x", "DTOK") == {}

    def test_manual_pull_reason_for_dryad_without_token(self, monkeypatch):
        import harness.pipeline.artifact as art
        monkeypatch.setattr(art, "DRYAD_TOKEN", None, raising=False)
        failure = {
            "category": "data", "kind": "repository_file", "repository": "Dryad",
            "source_url": "https://datadryad.org/api/v2/files/10479/download",
            "final_url": "https://datadryad.org/api/v2/files/10479/download",
            "status_code": 401, "error": "unauthorized",
        }
        out = art.classify_manual_pull_candidate(failure)
        assert out is not None
        assert "dryad" in out["manual_pull_reason"].lower()


class TestDryadOAuth:
    def setup_method(self):
        import harness.pipeline.artifact as art
        art._DRYAD_TOKEN_CACHE["token"] = None

    def test_direct_token_takes_precedence(self, monkeypatch):
        import harness.pipeline.artifact as art
        monkeypatch.setattr(art, "DRYAD_TOKEN", "DIRECT", raising=False)
        monkeypatch.setattr(art, "DRYAD_CLIENT_ID", None, raising=False)
        monkeypatch.setattr(art, "DRYAD_CLIENT_SECRET", None, raising=False)
        assert art.get_dryad_bearer_token() == "DIRECT"

    def test_no_creds_returns_none(self, monkeypatch):
        import harness.pipeline.artifact as art
        monkeypatch.setattr(art, "DRYAD_TOKEN", None, raising=False)
        monkeypatch.setattr(art, "DRYAD_CLIENT_ID", None, raising=False)
        monkeypatch.setattr(art, "DRYAD_CLIENT_SECRET", None, raising=False)
        assert art.get_dryad_bearer_token() is None

    def test_mints_and_caches_from_client_credentials(self, monkeypatch):
        import harness.pipeline.artifact as art
        monkeypatch.setattr(art, "DRYAD_TOKEN", None, raising=False)
        monkeypatch.setattr(art, "DRYAD_CLIENT_ID", "cid", raising=False)
        monkeypatch.setattr(art, "DRYAD_CLIENT_SECRET", "csec", raising=False)
        calls = {}

        class _R:
            status_code = 200
            def raise_for_status(self): pass
            def json(self): return {"access_token": "MINTED", "expires_in": 3600}

        def fake_post(url, **kw):
            calls["url"] = url
            calls["data"] = kw.get("data")
            return _R()

        monkeypatch.setattr(art.requests, "post", fake_post)
        assert art.get_dryad_bearer_token() == "MINTED"
        assert "oauth/token" in calls["url"]
        assert calls["data"]["grant_type"] == "client_credentials"

        def boom(*a, **k):
            raise AssertionError("should be cached, not re-minted")
        monkeypatch.setattr(art.requests, "post", boom)
        assert art.get_dryad_bearer_token() == "MINTED"

    def test_mint_failure_returns_none(self, monkeypatch):
        import harness.pipeline.artifact as art
        monkeypatch.setattr(art, "DRYAD_TOKEN", None, raising=False)
        monkeypatch.setattr(art, "DRYAD_CLIENT_ID", "cid", raising=False)
        monkeypatch.setattr(art, "DRYAD_CLIENT_SECRET", "csec", raising=False)

        def fake_post(*a, **k):
            raise RuntimeError("network down")
        monkeypatch.setattr(art.requests, "post", fake_post)
        assert art.get_dryad_bearer_token() is None


class TestPublisherTdmAdapters:
    def test_springer_oa_url(self):
        from harness.pipeline.artifact import springer_oa_url
        u = springer_oa_url("10.1186/s12870-024-01", "KEY123")
        assert "doi:10.1186/s12870-024-01" in u
        assert "api_key=KEY123" in u

    def test_elsevier_fulltext_url(self):
        from harness.pipeline.artifact import elsevier_fulltext_url
        assert elsevier_fulltext_url("10.1016/j.x.2020.01") == \
            "https://api.elsevier.com/content/article/doi/10.1016/j.x.2020.01"

    def test_resolve_publisher_tdm_springer_when_key_set(self, monkeypatch):
        import harness.pipeline.artifact as art
        monkeypatch.setattr(art, "SPRINGER_OA_KEY", "KEY123", raising=False)
        monkeypatch.setattr(art, "ELSEVIER_API_KEY", None, raising=False)
        recs = art.resolve_publisher_tdm("10.1186/s12870-024-01", "Springer Nature")
        assert any("api.springernature.com" in str(r.get("url")) for r in recs)

    def test_resolve_publisher_tdm_elsevier_when_key_set(self, monkeypatch):
        import harness.pipeline.artifact as art
        monkeypatch.setattr(art, "SPRINGER_OA_KEY", None, raising=False)
        monkeypatch.setattr(art, "ELSEVIER_API_KEY", "ELSKEY", raising=False)
        recs = art.resolve_publisher_tdm("10.1016/j.x.2020.01", "Elsevier BV")
        assert any("api.elsevier.com" in str(r.get("url")) for r in recs)

    def test_resolve_publisher_tdm_noop_without_keys(self, monkeypatch):
        import harness.pipeline.artifact as art
        monkeypatch.setattr(art, "SPRINGER_OA_KEY", None, raising=False)
        monkeypatch.setattr(art, "ELSEVIER_API_KEY", None, raising=False)
        assert art.resolve_publisher_tdm("10.1186/x", "Springer Nature") == []
        assert art.resolve_publisher_tdm("10.1016/x", "Elsevier BV") == []


class TestArchiveCapsCoverTheCorpus:
    """The caps were raised against a measured corpus, not guessed.

    RASPberry.zip (suarez-gonzalez-2016) is 355 members / 1060 MB uncompressed and
    is the ONLY corpus archive over the old caps. 178 of its members were the
    evidence for three unresolved_questions the audit judged MISSED.
    """

    def test_member_cap_admits_the_largest_corpus_archive(self):
        from harness.pipeline.config import MAX_ARCHIVE_MEMBERS
        assert MAX_ARCHIVE_MEMBERS >= 355

    def test_uncompressed_cap_admits_the_largest_corpus_archive(self):
        from harness.pipeline.config import MAX_ARCHIVE_UNCOMPRESSED_BYTES
        assert MAX_ARCHIVE_UNCOMPRESSED_BYTES >= 1060 * 1024 * 1024

    def test_uncompressed_cap_still_excludes_the_multi_gigabyte_archives(self):
        """Association_SNPfiles_Plink.zip is 1557 MB and must stay closed."""
        from harness.pipeline.config import MAX_ARCHIVE_UNCOMPRESSED_BYTES
        assert MAX_ARCHIVE_UNCOMPRESSED_BYTES < 1557 * 1024 * 1024

    def test_node_cap_unchanged(self):
        """355 < 500, so MAX_ARCHIVE_NODES did not need to move."""
        from harness.pipeline.config import MAX_ARCHIVE_NODES
        assert MAX_ARCHIVE_NODES == 500
