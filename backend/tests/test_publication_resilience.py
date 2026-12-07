"""Publication-provider and local-catalog acceptance tests; all providers are offline fixtures."""

import io
import json
import time
from email.message import Message
from urllib.error import HTTPError

import pytest

from app.db import connect
from app.papers import enrichment as module
from app.papers import identity
from app.sources import service
from test_publication_enrichment import path, paper, crossref, transport_with, TITLE


def providers(path):
    return {provider["id"]: provider for provider in module.get_enrichment_status(path)["providers"]}


def stored(path):
    with connect(path) as db:
        return json.loads(db.execute("SELECT data FROM publication_records WHERE paper_id='2501.90001'").fetchone()[0])


def formal(**extra):
    return {"id": "pmlr-v267-fixture25a", "arxiv_id": "", "title": TITLE,
            "authors": ["Alice Example", "Bob Fixture"], "author_list_complete": True,
            "year": 2025, "venue": "ICML 2025", "publication_type": "proceedings-article",
            "source": "PMLR", "import_source": "icml2025", "fetch_channel": "official_proceedings",
            "url": "https://proceedings.mlr.press/v267/fixture25a.html",
            "source_url": "https://proceedings.mlr.press/v267/fixture25a.html", **extra}


def add_formal(path, **extra):
    value = formal(**extra)
    with connect(path) as db:
        db.execute("INSERT INTO papers VALUES(?,?)", (value["id"], json.dumps(value)))
    return value


def test_challenge_circuit_persists_across_batches_without_repeating_per_paper(path):
    calls = []
    def transport(database, url):
        calls.append(url)
        if "dblp.org" in url:
            raise module.ProviderFailure("challenge")
        return {"message": {"items": []}}
    first = module.enrich_catalog(path, transport=transport)
    second = module.enrich_catalog(path, force=True, transport=transport)
    assert first["errors"] == second["errors"] == 1
    assert first["provider_errors"] == 1 and second["provider_errors"] == 0
    assert len([url for url in calls if "dblp.org" in url]) == 1
    health = providers(path)
    assert health["dblp"]["status"] == "blocked" and health["dblp"]["error_code"] == "challenge"
    assert health["dblp"]["requests"] == health["dblp"]["failures"] == 1
    assert health["dblp"]["skipped"] == 1 and health["dblp"]["cooldown_seconds"] > 5 * 3600
    assert health["crossref"]["successes"] == health["crossref"]["no_matches"] == 2
    record = stored(path)
    assert record["lookup_outcome"] == "incomplete" and record["status"] == "unknown"
    assert any(value["provider"] == "crossref" and value["outcome"] == "no_match" for value in record["provider_outcomes"])
    assert any(value["provider"] == "dblp" and value["status"] == "cooldown" for value in record["provider_outcomes"])


def test_successful_no_match_is_healthy_and_separate_from_provider_outage(path):
    stats = module.enrich_catalog(path, transport=transport_with())
    assert stats["unknown"] == 1 and stats["errors"] == stats["provider_errors"] == 0
    assert stored(path)["lookup_outcome"] == "no_match"
    health = providers(path)
    assert all(health[name]["status"] == "ready" and health[name]["last_outcome"] == "no_match" for name in ("crossref", "dblp"))
    assert all(health[name]["failures"] == 0 and health[name]["successes"] == 1 for name in ("crossref", "dblp"))
    state = module.get_enrichment_status(path)
    assert state["lookup_outcomes"] == {"matched": 0, "no_match": 1, "incomplete": 0, "not_checked": 0}


def test_expired_circuit_allows_a_probe_and_success_resets_failure_state(path):
    def unavailable(*args):
        raise OSError("private-proxy-fixture-not-for-public-errors")
    module.enrich_catalog(path, transport=unavailable)
    with connect(path) as db:
        db.execute("UPDATE publication_provider_state SET cooldown_until=?", (time.time() - 1,))
    result = module.enrich_catalog(path, force=True, transport=transport_with(crossref()))
    assert result["verified"] == 1 and result["errors"] == 0
    health = providers(path)["crossref"]
    assert health["status"] == "ready" and health["consecutive_failures"] == 0 and health["last_outcome"] == "matched"
    assert health["message"] is None and health["error_code"] is None and health["requests"] == 2
    assert "private-proxy" not in json.dumps(module.get_enrichment_status(path))


def test_saved_verified_evidence_survives_outage_but_latest_lookup_is_incomplete(path):
    module.enrich_catalog(path, transport=transport_with(crossref()))
    before = stored(path)
    def unavailable(*args):
        raise module.ProviderFailure("timeout")
    module.enrich_catalog(path, force=True, transport=unavailable)
    after = stored(path)
    assert after["status"] == "verified" and after["evidence"] == before["evidence"]
    assert after["retained_prior"] and after["lookup_outcome"] == "incomplete"
    assert after["provider_outcomes"] and after["lookup_errors"] > 0
    state = module.get_enrichment_status(path)
    assert state["linked"] == 1 and state["lookup_outcomes"]["incomplete"] == 1


class Response:
    def __init__(self, body, content_type="application/json", status=200):
        self.body = body
        self.status = status
        self.headers = {"Content-Type": content_type}
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, size):
        return self.body[:size]


def test_actual_transport_rejects_dblp_202_challenge_and_breaker_suppresses_following_lookup(path, monkeypatch):
    calls = []
    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            if "dblp.org" in request.full_url:
                return Response(b"<html><title>Access challenge</title>captcha</html>", "text/html", 202)
            return Response(b'{"message":{"items":[]}}')
    monkeypatch.setattr(module, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(service, "reserve_request", lambda path: None)
    first = module.resolve_publication(path, paper())
    second = module.resolve_publication(path, paper())
    assert first["lookup_outcome"] == second["lookup_outcome"] == "incomplete"
    assert len([url for url in calls if "dblp.org" in url]) == 1
    assert providers(path)["dblp"]["error_code"] == "challenge"


def test_retry_after_cools_provider_without_blocking_on_long_sleep(path, monkeypatch):
    calls = []
    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            if "crossref" in request.full_url:
                headers = Message()
                headers["Retry-After"] = "120"
                raise HTTPError(request.full_url, 429, "private upstream fixture", headers, io.BytesIO(b"private token"))
            return Response(b'{"result":{"hits":{"hit":[]}}}')
    monkeypatch.setattr(module, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(service, "reserve_request", lambda path: None)
    monkeypatch.setattr(module.time, "sleep", lambda seconds: pytest.fail("A long Retry-After must become persisted cooldown, not a blocking sleep"))
    module.enrich_catalog(path)
    health = providers(path)["crossref"]
    assert health["error_code"] == "rate_limited" and 100 <= health["cooldown_seconds"] <= 120
    assert len([url for url in calls if "crossref" in url]) == 1
    assert "private" not in json.dumps(health)


def test_transient_http_retries_are_bounded_and_doi_404_is_not_a_provider_outage(path, monkeypatch):
    module.initialize(path)
    calls, sleeps = [], []
    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            code = 404 if "/works/" in request.full_url else 503
            raise HTTPError(request.full_url, code, "fixture", None, io.BytesIO(b""))
    monkeypatch.setattr(module, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(service, "reserve_request", lambda path: None)
    monkeypatch.setattr(module.time, "sleep", sleeps.append)
    assert module.fetch_json(path, "https://api.crossref.org/works/10.9999%2Fmissing") == {}
    with pytest.raises(module.ProviderFailure) as caught:
        module.fetch_json(path, "https://api.crossref.org/works?query.title=fixture")
    assert caught.value.code == "server_error" and len(calls) == 3 and sleeps == [2]
    with pytest.raises(module.ProviderFailure):
        module.fetch_json(path, "https://dblp.org/search/publ/api?format=json")


def test_local_registered_catalog_match_avoids_network_and_preserves_original_records(path):
    native = add_formal(path)
    def forbidden(*args):
        pytest.fail("Existing source-backed local publication must be used before providers")
    stats = module.enrich_catalog(path, transport=forbidden)
    assert stats["verified"] == stats["local_matches"] == 1 and stats["provider_requests"] == 0
    record = stored(path)
    assert record["method"] == "local_catalog_exact_title_authors" and record["evidence"][0]["provider"] == "Local catalog"
    assert record["evidence"][0]["native_id"] == native["id"] and record["source_url"] == native["url"]
    with connect(path) as db:
        assert json.loads(db.execute("SELECT data FROM papers WHERE id='2501.90001'").fetchone()[0])["source"] == "arXiv"
        assert db.execute("SELECT note FROM library").fetchone()[0] == "Private fixture note"
    assert all(value["requests"] == 0 for value in providers(path).values())


def test_native_bibliography_snapshot_is_used_even_after_canonical_merge(path):
    native = formal()
    identity.initialize(path)
    with connect(path) as db:
        identity.record_ingest(db, native, canonical_id="2501.90001")
    assert len(module.local_publication_candidates(path, paper())) == 1
    result = module.enrich_catalog(path, transport=lambda *args: pytest.fail("Native source snapshot should prevent network"))
    assert result["local_matches"] == 1 and stored(path)["status"] == "verified"


@pytest.mark.parametrize("values", [
    {"authors": ["Different Author"]}, {"doi": "10.9999/different"},
])
def test_title_collision_or_contradictory_doi_is_reviewed_not_automatically_attached(path, values):
    add_formal(path, **values)
    incoming = paper(doi="10.9999/reported") if "doi" in values else paper()
    result = module.resolve_publication(path, incoming, transport=transport_with())
    assert result["status"] == "review_required" and result["venue"] is None


def test_venue_hint_or_unregistered_acquisition_is_not_local_publication_evidence(path):
    assert module.local_publication_candidates(path, paper(), [paper(venue="ICML 2025")]) == []
    assert module.local_publication_candidates(path, paper(), [formal(import_source="unregistered")]) == []
    assert module.local_publication_candidates(path, paper(), [formal(url="https://user:private@proceedings.mlr.press/v267/fixture25a.html", source_url="")]) == []
    assert module.local_publication_candidates(path, paper(), [formal(url="https://ieeexplore.ieee.org/document/123", source_url="")]) == []


def test_local_match_invalidates_a_negative_cache_and_ready_blocked_partition_is_exact(path):
    module.enrich_catalog(path, transport=transport_with())
    module.initialize(path)
    with connect(path) as db:
        db.execute("UPDATE publication_provider_state SET cooldown_until=?,error_code='challenge',message='Access challenge' WHERE id IN ('crossref','dblp')", (time.time() + 3600,))
        db.execute("UPDATE publication_records SET next_check_at=0")
    state = module.get_enrichment_status(path)
    assert state["eligible"] == state["eligible_blocked"] == 1 and state["eligible_ready"] == 0
    add_formal(path)
    with connect(path) as db:
        db.execute("UPDATE publication_records SET next_check_at=?", (time.time() + 7 * 86400,))
    state = module.get_enrichment_status(path)
    assert state["eligible"] == state["eligible_ready"] == 1 and state["eligible_blocked"] == 0
    stats = module.enrich_catalog(path, transport=lambda *args: pytest.fail("Cooling providers must not prevent local matching"))
    assert stats["local_matches"] == 1 and stats["verified"] == 1
    state = module.get_enrichment_status(path)
    assert sum(state["lookup_outcomes"].values()) == state["total"] == 1


def test_batch_response_cache_does_not_inflate_actual_provider_lookup_counters(path):
    with connect(path) as db:
        second = paper("2501.90002")
        db.execute("INSERT INTO papers VALUES(?,?)", (second["id"], json.dumps(second)))
    calls = []
    raw = transport_with()
    def transport(database, url):
        calls.append(url)
        return raw(database, url)
    stats = module.enrich_catalog(path, transport=transport)
    assert stats["checked"] == 2 and stats["provider_requests"] == len(calls) == 2
    assert providers(path)["crossref"]["successes"] == providers(path)["dblp"]["successes"] == 1


def test_local_catalog_preparation_failure_releases_batch_lease_without_erasing_data(path, monkeypatch):
    def broken(*args):
        raise ValueError("private-local-fixture-error")
    monkeypatch.setattr(module, "build_local_catalog", broken)
    with pytest.raises(ValueError):
        module.enrich_catalog(path, transport=transport_with())
    with connect(path) as db:
        state = db.execute("SELECT running_until,lease_token,last_error FROM publication_enrichment_state").fetchone()
        assert state["running_until"] == 0 and state["lease_token"] is None
        assert state["last_error"] and "private" not in state["last_error"]
        assert db.execute("SELECT COUNT(*) FROM papers").fetchone()[0] == 1
