"""Replayable source fixtures exercise DATA-01 through its public API.

The XML below is synthetic parser input, not real papers or research evidence.
No test makes requests to an upstream service or uses a deployed database.
"""

import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from xml.sax.saxutils import escape

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings
from app.sources import service
from app.sources import ingestion
from app.db import connect


BASE_CONFIG = {
    "sources": ["arxiv"],
    "mode": "backfill",
    "categories": ["cs.DC"],
    "date_from": "2026-11-01",
    "date_to": "2026-11-30",
    "page_size": 15,
    "max_pages": 3,
    "keywords": [],
    "exclude_keywords": [],
}


def entry(number, version="v1", title=None, abstract="Synthetic fixture abstract.",
          authors=True, published="2026-11-20T00:00:00Z", category="cs.DC", updated="2026-11-21T00:00:00Z"):
    identifier = f"2611.{number:05d}{version}"
    title = f"Fixture ingestion paper {number}" if title is None else title
    author = "<author><name>Fixture Author</name></author>" if authors else ""
    return (
        f"<entry><id>https://arxiv.org/abs/{identifier}</id>"
        f"<title>{escape(title)}</title><published>{published}</published>"
        f"<updated>{updated}</updated>"
        f"<summary>{escape(abstract)}</summary>{author}"
        f'<category term="{category}"/></entry>'
    )


def feed(entries, *, total=None, start=0):
    total = len(entries) if total is None else total
    return (
        '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" '
        'xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">'
        f"<opensearch:totalResults>{total}</opensearch:totalResults>"
        f"<opensearch:startIndex>{start}</opensearch:startIndex>"
        f"<opensearch:itemsPerPage>{len(entries)}</opensearch:itemsPerPage>"
        + "".join(entries) + "</feed>"
    ).encode()


def paged_fetch(records, calls):
    def fetch(path, source):
        query = parse_qs(urlparse(source["url"]).query)
        start = int(query.get("start", [0])[0])
        size = int(query.get("max_results", [15])[0])
        calls.append((start, query))
        return feed(records[start:start + size], total=len(records), start=start), None, None
    return fetch


def sign_in(client):
    response = client.post("/api/v1/auth/login", json={
        "username": "fixture-ingestion-admin", "password": "fixture-ingestion-password",
    })
    assert response.status_code == 200


def wait_for_job(client, job_id):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/sources/jobs/{job_id}")
        assert response.status_code == 200, response.text
        job = response.json()
        if job["status"] not in {"queued", "running"}:
            return job
        time.sleep(0.01)
    raise AssertionError("Synthetic ingestion job did not finish within 10 seconds")


def run(client, config=None, *, force=False):
    response = client.post(
        "/api/v1/sources/refresh" + ("?force=true" if force else ""),
        json={**BASE_CONFIG, **(config or {})},
    )
    assert response.status_code == 202, response.text
    return wait_for_job(client, response.json()["job_id"])


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "ingestion.sqlite3", "fixture-ingestion-admin", "fixture-ingestion-password")


def test_multiple_pages_import_all_entries_and_report_new_counts(settings, monkeypatch):
    calls = []
    records = [entry(10000 + index) for index in range(27)]
    monkeypatch.setattr(service, "fetch", paged_fetch(records, calls))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        job = run(client)
        assert job["status"] == "completed"
        assert [start for start, _ in calls] == [0, 15]
        assert job["stats"]["fetched"] == 27
        assert job["stats"]["inserted"] == 27
        assert job["stats"]["updated"] == 0
        assert job["stats"]["pages"] == 2
        assert job["checkpoints"]["arxiv"]["complete"] is True
        assert client.get("/api/v1/sources/status").json()["live_records"] == 27
        assert client.get("/api/v1/papers/2611.10026").status_code == 200


def test_page_budget_and_restart_resume_without_refetching_committed_pages(settings, monkeypatch):
    calls = []
    records = [entry(11000 + index) for index in range(8)]
    monkeypatch.setattr(service, "fetch", paged_fetch(records, calls))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        job = run(client, {"page_size": 3, "max_pages": 1})
        job_id = job["id"]
        assert job["status"] == "paused" and job["resumable"]
        assert job["checkpoints"]["arxiv"]["offset"] == 3
        assert job["stats"]["inserted"] == 3

    with TestClient(create_app(settings)) as restarted:
        assert restarted.post(f"/api/v1/sources/jobs/{job_id}/resume").status_code == 401
        sign_in(restarted)
        for expected_offset, expected_status in ((6, "paused"), (8, "completed")):
            response = restarted.post(f"/api/v1/sources/jobs/{job_id}/resume")
            assert response.status_code == 202, response.text
            continued = wait_for_job(restarted, job_id)
            assert continued["status"] == expected_status
            assert continued["checkpoints"]["arxiv"]["offset"] == expected_offset
            assert continued["stats"]["inserted"] == expected_offset
        assert continued["stats"]["fetched"] == 8
        assert continued["stats"]["unchanged"] == 0
        assert not continued["resumable"]
    assert [start for start, _ in calls] == [0, 3, 6]


def test_valid_empty_result_completes_without_becoming_a_parser_error(settings, monkeypatch):
    monkeypatch.setattr(service, "fetch", lambda path, source: (feed([], total=0), None, None))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        job = run(client)
        assert job["status"] == "completed"
        assert job["stats"]["fetched"] == job["stats"]["inserted"] == 0
        assert job["errors"] == []
        assert job["checkpoints"]["arxiv"]["complete"]
        assert client.get("/api/v1/papers").json()["total"] == 14


def test_feed_fallback_is_degraded_and_does_not_complete_the_primary_query(settings, monkeypatch):
    urls = []

    def fetch(path, source):
        urls.append(source["url"])
        if "/api/query" in source["url"]:
            raise RuntimeError("Official source returned HTTP 403.")
        body = feed([entry(12000)]).replace(b"https://arxiv.org/abs/", b"oai:arXiv.org:")
        return body, None, None

    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        job = run(client, {"categories": ["cs.DC", "cs.LG"]})
        assert job["status"] == "degraded" and job["resumable"]
        assert job["checkpoints"]["arxiv"]["offset"] == 0
        assert not job["checkpoints"]["arxiv"]["complete"]
        source = client.get("/api/v1/sources/status").json()["sources"][0]
        assert source["channel"] == "official_atom_feed"
        assert source["warning"]
        assert "https://rss.arxiv.org/atom/cs.DC" in urls


def test_counters_separate_duplicates_old_versions_filters_and_bad_records(settings, monkeypatch):
    records = [entry(13000, version="v3", title="Fixture target existing"),
               entry(13001, title="Fixture target unchanged")]
    calls = []
    monkeypatch.setattr(service, "fetch", paged_fetch(records, calls))
    config = {"keywords": ["target"], "exclude_keywords": ["CPU"]}
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        assert run(client, config)["stats"]["inserted"] == 2
        response = client.patch("/api/v1/library/2611.13000/note", json={"note": "Keep this personal note"})
        assert response.status_code == 200
        records[:] = [
            entry(13000, version="v2", title="Fixture target older"),
            entry(13001, title="Fixture target unchanged"),
            entry(13002, title="Fixture target GPU"),
            entry(13003, title="Fixture target CPU"),
            entry(13004, title="Fixture target invalid date", published="2026-99-99T00:00:00Z"),
            entry(13005, title=""),
        ]
        job = run(client, config, force=True)
        stats = job["stats"]
        assert stats["fetched"] == 6
        assert stats["inserted"] == 1 and stats["updated"] == 0
        assert stats["unchanged"] == stats["older_skipped"] == stats["filtered"] == 1
        assert stats["invalid"] == 2
        paper = client.get("/api/v1/papers/2611.13000").json()
        assert paper["source_version"] == "2611.13000v3"
        assert paper["saved"] and paper["note"] == "Keep this personal note"
        assert client.get("/api/v1/papers/2611.13003").status_code == 404


def test_sparse_responses_preserve_verified_fields_and_known_version(settings, monkeypatch):
    records = [entry(14000, version="v3", abstract="Reliable existing abstract.")]
    monkeypatch.setattr(service, "fetch", paged_fetch(records, []))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        run(client)
        records[:] = [entry(14000, version="v3", abstract="", authors=False)]
        run(client, force=True)
        paper = client.get("/api/v1/papers/2611.14000").json()
        assert paper["abstract"] == "Reliable existing abstract."
        assert paper["authors"] == ["Fixture Author"] and paper["author_list_complete"]
        assert not paper["bibliography_only"]
        records[:] = [entry(14000, version="", abstract="", authors=False)]
        run(client, force=True)
        paper = client.get("/api/v1/papers/2611.14000").json()
        assert paper["source_version"] == "2611.14000v3"
        assert paper["abstract"] == "Reliable existing abstract."


@pytest.mark.parametrize("change", [
    {"sources": ["https://example.com/arbitrary.xml"]},
    {"sources": ["unknown"]},
    {"categories": ["*"]},
    {"page_size": 0},
    {"page_size": 101},
    {"max_pages": 0},
    {"max_pages": 21},
    {"date_from": "2026-13-01"},
    {"date_from": "2026-12-01", "date_to": "2026-11-01"},
    {"mode": "unbounded"},
])
def test_invalid_scope_never_starts_a_fetch(settings, monkeypatch, change):
    calls = []
    monkeypatch.setattr(service, "fetch", paged_fetch([], calls))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        response = client.post("/api/v1/sources/refresh", json={**BASE_CONFIG, **change})
        assert response.status_code == 422, response.text
        assert calls == []
        assert client.get("/api/v1/sources/status").json()["job"] is None


def test_completed_job_reuse_is_scoped_to_the_requested_configuration(settings, monkeypatch):
    calls = []
    monkeypatch.setattr(service, "fetch", paged_fetch([], calls))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        first = run(client)
        repeated = client.post("/api/v1/sources/refresh", json=BASE_CONFIG)
        assert repeated.status_code == 202
        assert repeated.json()["cached"] and repeated.json()["job_id"] == first["id"]
        assert len(calls) == 1
        changed = run(client, {"categories": ["cs.LG"]})
        assert changed["id"] != first["id"]
        assert len(calls) == 2
        assert "cat:cs.LG" in calls[-1][1]["search_query"][0]


def test_incremental_scans_updates_to_old_papers_and_advances_only_completed_watermark(settings, monkeypatch):
    updated = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    records = [entry(16000, published="2020-01-01T00:00:00Z").replace("2026-11-21T00:00:00Z", updated)]
    calls = []
    monkeypatch.setattr(service, "fetch", paged_fetch(records, calls))
    config = {"mode": "incremental", "date_from": None, "date_to": None}
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        first = run(client, config)
        assert first["status"] == "completed" and first["stats"]["inserted"] == 1
        assert calls[-1][1]["sortBy"] == ["lastUpdatedDate"]
        assert "submittedDate:" not in calls[-1][1]["search_query"][0]
        second = run(client, config, force=True)
        assert second["stats"]["unchanged"] == 1
        assert datetime.fromisoformat(second["window_start"]) == datetime.fromisoformat(first["window_end"]) - timedelta(days=2)


def test_page_write_failure_rolls_back_records_stats_and_checkpoint_together(settings, monkeypatch):
    records = [entry(17000), entry(17001)]
    monkeypatch.setattr(service, "fetch", paged_fetch(records, []))
    original_cache = ingestion.cache_response
    def broken_cache(*args):
        raise OSError("Synthetic failure after paper writes")
    monkeypatch.setattr(ingestion, "cache_response", broken_cache)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        failed = run(client)
        assert failed["status"] == "failed" and failed["resumable"]
        assert failed["stats"]["inserted"] == failed["stats"]["fetched"] == 0
        assert failed["stats"]["failed"] == 1
        assert failed["checkpoints"]["arxiv"]["offset"] == 0
        assert client.get("/api/v1/papers/2611.17000").status_code == 404
        monkeypatch.setattr(ingestion, "cache_response", original_cache)
        response = client.post(f"/api/v1/sources/jobs/{failed['id']}/resume")
        assert response.status_code == 202
        completed = wait_for_job(client, failed["id"])
        assert completed["status"] == "completed" and completed["stats"]["inserted"] == 2


def test_new_version_archives_previous_material_and_preserves_private_notes(settings, monkeypatch):
    records = [entry(18000, version="v2", abstract="Original material")]
    monkeypatch.setattr(service, "fetch", paged_fetch(records, []))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        run(client)
        client.patch("/api/v1/library/2611.18000/note", json={"note": "Keep my note"})
        records[:] = [entry(18000, version="v3", abstract="New version material")]
        updated = run(client, force=True)
        assert updated["stats"]["updated"] == 1
        paper = client.get("/api/v1/papers/2611.18000").json()
        assert paper["note"] == "Keep my note" and paper["saved"]
        assert paper["field_provenance"]["abstract"]["version"] == "2611.18000v3"
        with connect(settings.database_path) as db:
            archived = db.execute("SELECT data FROM source_versions WHERE paper_id=? AND source_version=?", (paper["id"], "2611.18000v2")).fetchone()
        assert archived and "Original material" in archived[0]


def test_legacy_job_does_not_invent_zero_classified_counts(settings):
    with TestClient(create_app(settings)) as client:
        with connect(settings.database_path) as db:
            db.execute("INSERT INTO source_jobs(id,status,started_at,finished_at,imported) VALUES(?,?,?,?,?)", ("legacy-fixture", "completed", "2026-11-20T00:00:00+00:00", "2026-11-20T00:01:00+00:00", 24))
        job = client.get("/api/v1/sources/status").json()["job"]
        assert job["imported"] == 24
        assert job["config"] is None and job["stats"] is None
        assert not job["resumable"]
