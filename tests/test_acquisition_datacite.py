"""TDD for P2 #5: DataCite resolve-and-classify."""

import pytest


class _Resp:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400 and self.status_code != 404:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class _RoutedSession:
    """Fake session returning a response keyed by which DOI is in the URL."""
    def __init__(self, by_doi):
        self.by_doi = by_doi
        self.closed = False

    def get(self, url, **kwargs):
        for doi, resp in self.by_doi.items():
            if doi in url:
                return resp
        return _Resp({}, status_code=404)

    def close(self):
        self.closed = True


def _dataset_payload(pub="Oak Ridge National Laboratory"):
    return {"data": {"attributes": {"types": {"resourceTypeGeneral": "Dataset"},
                                     "publisher": pub, "url": "https://labkey.ornl.gov/x"}}}

def _software_payload():
    return {"data": {"attributes": {"types": {"resourceTypeGeneral": "Software"},
                                     "publisher": "Zenodo", "url": "https://zenodo.org/x"}}}


class TestClassifyDataciteResponse:
    def test_dataset_is_data_deposit(self):
        from harness.pipeline.artifact import classify_datacite_response
        c = classify_datacite_response(_dataset_payload())
        assert c["is_data_deposit"] is True
        assert c["resource_type_general"] == "Dataset"
        assert c["publisher"] == "Oak Ridge National Laboratory"
        assert c["url"] == "https://labkey.ornl.gov/x"

    def test_software_not_data_deposit(self):
        from harness.pipeline.artifact import classify_datacite_response
        c = classify_datacite_response(_software_payload())
        assert c["is_data_deposit"] is False
        assert c["resource_type_general"] == "Software"

    def test_collection_is_data_deposit(self):
        from harness.pipeline.artifact import classify_datacite_response
        c = classify_datacite_response({"data": {"attributes": {"types": {"resourceTypeGeneral": "Collection"}}}})
        assert c["is_data_deposit"] is True

    def test_empty_payload(self):
        from harness.pipeline.artifact import classify_datacite_response
        c = classify_datacite_response({})
        assert c["is_data_deposit"] is False
        assert c["resource_type_general"] is None


class TestResolveAndClassifyDoi:
    def setup_method(self):
        import harness.pipeline.artifact as art
        art._DATACITE_CACHE.clear()

    def test_dataset_doi(self):
        from harness.pipeline.artifact import resolve_and_classify_doi
        s = _RoutedSession({"10.25983/2263365": _Resp(_dataset_payload())})
        out = resolve_and_classify_doi("10.25983/2263365", session=s)
        assert out["status"] == "dataset"
        assert out["is_data_deposit"] is True
        assert out["publisher"] == "Oak Ridge National Laboratory"

    def test_software_doi(self):
        from harness.pipeline.artifact import resolve_and_classify_doi
        s = _RoutedSession({"10.5281/zenodo.6570228": _Resp(_software_payload())})
        out = resolve_and_classify_doi("10.5281/zenodo.6570228", session=s)
        assert out["status"] == "software"
        assert out["is_data_deposit"] is False

    def test_article_doi_404_is_not_a_deposit(self):
        from harness.pipeline.artifact import resolve_and_classify_doi
        s = _RoutedSession({})  # everything 404s
        out = resolve_and_classify_doi("10.1111/nph.15297", session=s)
        assert out["status"] == "not_a_deposit"
        assert out["is_data_deposit"] is False

    def test_network_error_degrades(self):
        from harness.pipeline.artifact import resolve_and_classify_doi

        class _Boom:
            def get(self, *a, **k):
                raise RuntimeError("down")
        out = resolve_and_classify_doi("10.1/x", session=_Boom())
        assert out["status"] == "error"
        assert out["is_data_deposit"] is False

    def test_empty_doi(self):
        from harness.pipeline.artifact import resolve_and_classify_doi
        out = resolve_and_classify_doi("", session=None)
        assert out["is_data_deposit"] is False


class TestClassifyDepositDois:
    def setup_method(self):
        import harness.pipeline.artifact as art
        art._DATACITE_CACHE.clear()

    def test_drops_software_and_article_keeps_dataset(self):
        from harness.pipeline.artifact import classify_deposit_dois
        data_links = [
            {"repository": "DataDeposit", "accession": "10.25983/2263365", "url": "https://doi.org/10.25983/2263365", "kind": "repository_landing"},
            {"repository": "DataDeposit", "accession": "10.5281/zenodo.6570228", "url": "https://doi.org/10.5281/zenodo.6570228", "kind": "repository_landing"},
            {"repository": "DataDeposit", "accession": "10.1111/nph.15297", "url": "https://doi.org/10.1111/nph.15297", "kind": "repository_landing"},
            {"repository": "Dryad", "accession": "10.5061/dryad.x", "url": "https://doi.org/10.5061/dryad.x", "kind": "repository_landing"},
        ]
        s = _RoutedSession({
            "10.25983/2263365": _Resp(_dataset_payload()),
            "10.5281/zenodo.6570228": _Resp(_software_payload()),
        })
        out = classify_deposit_dois(data_links, session=s)
        accs = [r["accession"] for r in out]
        assert "10.25983/2263365" in accs           # dataset kept
        assert "10.5281/zenodo.6570228" not in accs  # software dropped
        assert "10.1111/nph.15297" not in accs       # article 404 dropped
        assert "10.5061/dryad.x" in accs             # known repo untouched
        ornl = next(r for r in out if r["accession"] == "10.25983/2263365")
        assert ornl.get("resource_type_general") == "Dataset"
        assert ornl.get("datacite_publisher") == "Oak Ridge National Laboratory"
