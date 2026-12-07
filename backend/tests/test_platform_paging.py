"""Replayable platform pages; no live APIs, keys or deployed databases."""

import json
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.settings import Settings
from app.sources import service
from app.sources.adapters import parse_usenix
from app.sources.config import IngestionConfig


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "paging.sqlite3", "fixture-paging-admin", "fixture-paging-password")


def login(client):
    assert client.post("/api/v1/auth/login", json={"username": "fixture-paging-admin", "password": "fixture-paging-password"}).status_code == 200


def finished(client, identifier):
    until = time.monotonic() + 10
    while time.monotonic() < until:
        job = client.get("/api/v1/sources/jobs/" + identifier).json()
        if job["status"] not in {"queued", "running"}:
            return job
        time.sleep(.01)
    raise AssertionError("Fixture paging job did not finish")


def start(client, config, force=False):
    response = client.post("/api/v1/sources/refresh" + ("?force=true" if force else ""), json=config)
    assert response.status_code == 202, response.text
    return finished(client, response.json()["job_id"])


def resume(client, job):
    response = client.post("/api/v1/sources/jobs/" + job["id"] + "/resume")
    assert response.status_code == 202, response.text
    return finished(client, job["id"])


def catalog(source, count):
    if source == "icml2025":
        return "".join(f'<div class="paper"><p class="title">Fixture robot policy {i}</p><span class="authors">Fixture Author</span><a href="https://proceedings.mlr.press/v267/fixture{i}.html">abs</a></div>' for i in range(count)).encode()
    return "".join(f'<h2><a href="/conference/osdi25/presentation/fixture{i}">Fixture distributed systems {i}</a></h2>' for i in range(count)).encode()


@pytest.mark.parametrize("source", ["icml2025", "usenix_osdi25"])
def test_catalog_goes_beyond_twelve_and_resumes_a_frozen_snapshot(settings, monkeypatch, source):
    calls = []
    def fetch(path, spec):
        calls.append(spec["id"])
        return catalog(source, 23 if len(calls) == 1 else 1), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    config = {"sources": [source], "page_size": 7, "max_pages": 1}
    with TestClient(create_app(settings)) as client:
        login(client)
        job = start(client, config)
        assert job["status"] == "paused" and job["stats"]["inserted"] == 7
        assert job["checkpoints"][source]["coverage"] == "catalog_snapshot"
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_watermarks").fetchone()[0] == 0
        for count, state in [(14, "paused"), (21, "paused"), (23, "completed")]:
            job = resume(client, job)
            assert job["stats"]["inserted"] == count and job["status"] == state
            assert job["checkpoints"][source]["offset"] == count
        assert calls == [source]  # Same frozen body, not shifting directory offsets.
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_catalog_snapshots").fetchone()[0] == 0
            assert db.execute("SELECT source_id FROM source_watermarks").fetchone()[0] == source


def work(number, title=None):
    return {"DOI": f"10.9999/fixture-paging.{number}", "title": [title or f"Fixture model quantization {number}"],
            "container-title": ["Fixture Journal"], "type": "journal-article", "published": {"date-parts": [[2026, 11, 20]]},
            "author": [{"given": "Fixture", "family": "Author"}]}


def crossref_page(items, total, next_cursor):
    return json.dumps({"status": "ok", "message": {"items": items, "total-results": total, "next-cursor": next_cursor}}).encode()


def test_cursor_pages_keep_scanning_after_filtered_first_page_and_commit_watermark_only_at_end(settings, monkeypatch):
    queries = []
    def fetch(path, source):
        query = parse_qs(urlsplit(source["url"]).query)
        queries.append(query)
        cursor = query["cursor"][0]
        offset = 0 if cursor == "*" else int(cursor.split(":")[1])
        items = [work(i, "Fixture unrelated botany") if i < 5 else work(i) for i in range(13)]
        return crossref_page(items[offset:offset + 5], 13, f"fixture:{offset + 5}"), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    config = {"sources": ["crossref"], "research_topics": ["quantization"], "page_size": 5, "max_pages": 1}
    with TestClient(create_app(settings)) as client:
        login(client)
        job = start(client, config)
        assert job["stats"]["inserted"] == 0 and job["stats"]["filtered"] == 5
        assert job["checkpoints"]["crossref"]["cursor"] == "fixture:5"
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_watermarks").fetchone()[0] == 0
        job = resume(client, job)
        assert job["status"] == "paused" and job["stats"]["inserted"] == 5
        job = resume(client, job)
        assert job["status"] == "completed" and job["stats"]["inserted"] == 8
        assert job["stats"]["fetched"] == 13 and job["checkpoints"]["crossref"]["offset"] == 13
        assert [query["cursor"][0] for query in queries] == ["*", "fixture:5", "fixture:10"]
        assert "from-update-date:" in queries[0]["filter"][0] and "until-update-date:" in queries[0]["filter"][0]
        assert queries[0]["query"] == ["model quantization"]
        with connect(settings.database_path) as db:
            assert db.execute("SELECT value FROM source_watermarks WHERE source_id='crossref'").fetchone()[0] == job["window_end"]
            assert db.execute("SELECT COUNT(*) FROM source_response_cache").fetchone()[0] == 0


def test_crossref_failure_keeps_committed_cursor_and_previous_papers(settings, monkeypatch):
    calls, fail = [], [False]
    def fetch(path, source):
        cursor = parse_qs(urlsplit(source["url"]).query)["cursor"][0]
        calls.append(cursor)
        if cursor != "*" and fail[0]:
            raise RuntimeError("Official source returned HTTP 503.")
        return crossref_page([work(i) for i in range(5)] if cursor == "*" else [work(5)], 6, "fixture:5"), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        login(client)
        job = start(client, {"sources": ["crossref"], "page_size": 5, "max_pages": 1})
        fail[0] = True
        failed = resume(client, job)
        assert failed["status"] == "partial" and failed["stats"]["inserted"] == 5
        assert failed["checkpoints"]["crossref"]["cursor"] == "fixture:5" and failed["checkpoints"]["crossref"]["offset"] == 5
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_watermarks").fetchone()[0] == 0
        fail[0] = False
        job = resume(client, failed)
        assert job["status"] == "completed" and job["stats"]["inserted"] == 6
        assert calls == ["*", "fixture:5", "fixture:5"]


def test_crossref_expired_cursor_restarts_same_frozen_query_without_duplicate_records(settings, monkeypatch):
    expired = [False]
    def fetch(path, source):
        cursor = parse_qs(urlsplit(source["url"]).query)["cursor"][0]
        if cursor != "*" and not expired[0]:
            expired[0] = True
            raise RuntimeError("Official source returned HTTP 404.")
        return crossref_page([work(i) for i in range(3)] if cursor == "*" else [work(3)], 4, "fixture:3"), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        login(client)
        job = start(client, {"sources": ["crossref"], "page_size": 3, "max_pages": 1})
        job = resume(client, job)
        assert job["status"] == "paused" and job["stats"]["unchanged"] == 3
        assert job["checkpoints"]["crossref"]["cursor_restarts"] == 1
        job = resume(client, job)
        assert job["status"] == "completed" and job["stats"]["inserted"] == 4


def test_multiple_topics_use_separate_queries_without_anding_unrelated_keywords(settings, monkeypatch):
    queries = []
    def fetch(path, source):
        query = parse_qs(urlsplit(source["url"]).query)["query"][0]
        queries.append(query)
        return crossref_page([work(0, "Fixture model quantization for robot control")], 1, "*"), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        login(client)
        job = start(client, {"sources": ["crossref"], "research_topics": ["quantization", "embodied"], "max_pages": 1})
        assert job["status"] == "paused" and job["checkpoints"]["crossref"]["query_index"] == 1
        frozen_queries = job["checkpoints"]["crossref"]["query_plan"]
        assert len(frozen_queries) == 9  # Legacy parent expands into eight concrete directions.
        from app.sources import ingestion
        monkeypatch.setattr(ingestion, "topic_queries", lambda _: ["future changed query rule"])
        for _ in range(len(frozen_queries) - 1):
            job = resume(client, job)
        assert job["status"] == "completed" and job["stats"]["inserted"] == 1 and job["stats"]["unchanged"] == 8
        assert queries == frozen_queries
        assert {"vision language action", "vision language navigation", "humanoid robot", "model quantization"} <= set(queries)
        assert "robotics" not in queries


def test_osdi_inline_abstract_and_authors_exclude_affiliation_markup():
    body = b'''<article class="node node-paper"><h2><a href="/conference/osdi25/presentation/fixture">Fixture systems title</a></h2>
    <div class="field field-name-field-paper-people-text"><div><p>Fixture One and Fixture Two, <em>Fixture University;</em> Fixture Three, <em>Fixture Institute</em><strong><em>Awarded Best Paper!</em></strong></p></div></div>
    <div class="field field-name-field-paper-description-long"><p>A real-source <em>structure</em> fixture.</p><p>Second paragraph.</p></div></article>'''
    paper = parse_usenix(body)[0]
    assert paper["authors"] == ["Fixture One", "Fixture Two", "Fixture Three"]
    assert paper["abstract"] == "A real-source structure fixture. Second paragraph."
    assert paper["author_list_complete"] and not paper["bibliography_only"]


def test_aaai_bootstrap_is_whole_selected_year_then_next_run_uses_update_watermark(settings, monkeypatch):
    queries = []
    def fetch(path, source):
        queries.append(parse_qs(urlsplit(source["url"]).query))
        return crossref_page([], 0, "*"), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        login(client)
        first = start(client, {"sources": ["aaai2025"]})
        assert first["status"] == "completed" and first["checkpoints"]["aaai2025"]["bootstrap_catalog"]
        assert "from-update-date:" not in queries[0]["filter"][0]
        assert "from-pub-date:2025-01-01" in queries[0]["filter"][0]
        second = start(client, {"sources": ["aaai2025"]}, force=True)
        assert second["status"] == "completed" and not second["checkpoints"]["aaai2025"]["bootstrap_catalog"]
        assert "from-update-date:" in queries[1]["filter"][0] and "until-update-date:" in queries[1]["filter"][0]
        assert second["checkpoints"]["aaai2025"]["window_start"] < first["window_end"]


def test_missing_cursor_on_full_crossref_page_never_commits_or_claims_completion(settings, monkeypatch):
    monkeypatch.setattr(service, "fetch", lambda *args: (crossref_page([work(i) for i in range(3)], 10, None), None, None))
    with TestClient(create_app(settings)) as client:
        login(client)
        job = start(client, {"sources": ["crossref"], "page_size": 3})
        assert job["status"] == "failed" and job["stats"]["inserted"] == 0
        assert job["checkpoints"]["crossref"]["offset"] == 0
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_watermarks").fetchone()[0] == 0


def test_ieee_pages_use_total_and_one_based_offsets(settings, monkeypatch):
    monkeypatch.setenv("IEEE_XPLORE_API_KEY", "fixture-key")
    offsets = []
    def fetch(path, source):
        query = parse_qs(urlsplit(source["url"]).query)
        start = int(query["start_record"][0])
        offsets.append(start)
        articles = [{"article_number": str(1000 + i), "title": f"Fixture vision-language-action robot control {i}", "publication_year": 2026,
                     "publication_title": "IEEE Fixture Robotics Journal"} for i in range(start - 1, min(start + 3, 9))]
        return json.dumps({"total_records": 9, "articles": articles}).encode(), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        login(client)
        job = start(client, {"sources": ["ieee_xplore"], "research_topics": ["embodied"], "page_size": 4, "max_pages": 3})
        assert job["status"] == "completed" and job["stats"]["inserted"] == 9
        assert offsets == [1, 5, 9]
        assert job["checkpoints"]["ieee_xplore"]["coverage"] == "insert_date_incremental"


def arxiv_feed(numbers, total, start):
    entries = "".join(f'''<entry><id>https://arxiv.org/abs/2611.{90000 + number}v1</id>
      <title>Fixture Efficient Inference and Model Quantization {number}</title>
      <published>2026-11-20T00:00:00Z</published><updated>2026-11-21T00:00:00Z</updated>
      <summary>Fixture metadata.</summary><category term="cs.LG"/></entry>''' for number in numbers)
    return (f'''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">
      <opensearch:totalResults>{total}</opensearch:totalResults><opensearch:startIndex>{start}</opensearch:startIndex>{entries}</feed>''').encode()


def test_arxiv_topic_partitions_resume_per_query_and_deduplicate_across_topics(settings, monkeypatch):
    calls = []
    def fetch(path, source):
        query = parse_qs(urlsplit(source["url"]).query)
        start = int(query["start"][0])
        text = query["search_query"][0]
        calls.append((start, text))
        numbers = [0, 1, 2] if 'all:"efficient inference"' in text else [0]
        return arxiv_feed(numbers[start:start + 2], len(numbers), start), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    config = {"sources": ["arxiv"], "research_topics": ["inference", "quantization"], "categories": ["cs.LG"],
              "mode": "backfill", "date_from": "2026-11-01", "date_to": "2026-11-30", "page_size": 2, "max_pages": 1}
    with TestClient(create_app(settings)) as client:
        login(client)
        job = start(client, config)
        cp = job["checkpoints"]["arxiv"]
        assert job["status"] == "paused" and cp["query_index"] == 0 and cp["query_offset"] == 2 and cp["offset"] == 2
        assert len(cp["query_plan"]) == cp["query_count"] == 2
        from app.sources import ingestion
        monkeypatch.setattr(ingestion, "arxiv_query", lambda _: "future changed query rule")
        job = resume(client, job)
        cp = job["checkpoints"]["arxiv"]
        assert job["status"] == "paused" and cp["query_index"] == 1 and cp["query_offset"] == 0 and cp["offset"] == 3
        job = resume(client, job)
        assert job["status"] == "completed" and job["stats"]["inserted"] == 3 and job["stats"]["unchanged"] == 1
        assert job["checkpoints"]["arxiv"]["query_index"] == 2 and job["checkpoints"]["arxiv"]["offset"] == 4
        assert [offset for offset, _ in calls] == [0, 2, 0]
        assert all("future changed query rule" not in text for _, text in calls)
        assert 'all:"model quantization"' not in calls[0][1] and 'all:"efficient inference"' not in calls[2][1]


def test_arxiv_partition_failure_does_not_advance_query_or_watermark(settings, monkeypatch):
    failing = [False]
    def fetch(path, source):
        if failing[0]:
            raise RuntimeError("Official source returned HTTP 503.")
        return arxiv_feed([0], 1, 0), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        login(client)
        job = start(client, {"sources": ["arxiv"], "research_topics": ["inference", "quantization"], "page_size": 2, "max_pages": 1})
        assert job["status"] == "paused" and job["checkpoints"]["arxiv"]["query_index"] == 1
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_watermarks").fetchone()[0] == 0
        failing[0] = True
        job = resume(client, job)
        assert job["status"] == "partial" and job["checkpoints"]["arxiv"]["query_index"] == 1 and job["checkpoints"]["arxiv"]["query_offset"] == 0
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_watermarks").fetchone()[0] == 0
        failing[0] = False
        job = resume(client, job)
        assert job["status"] == "completed"
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_watermarks WHERE source_id='arxiv'").fetchone()[0] == 1
