"""全来源候选预算的离线回归；仅临时数据库和合成平台页面。"""

import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.analysis import automatic, provider
from app.db import connect
from app.main import create_app
from app.sources import ingestion, scheduler, service
from app.sources.config import IngestionConfig
from test_ingestion import BASE_CONFIG, entry, feed, settings, sign_in, wait_for_job
from test_platform_paging import catalog, crossref_page, work


@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    for module in (scheduler, automatic):
        monkeypatch.setattr(module.Scheduler, "start", lambda self: None)
        monkeypatch.setattr(module.Scheduler, "stop", lambda self: None)
    monkeypatch.setattr(service, "fetch", lambda *args: pytest.fail("An upstream request needs an explicit fixture"))
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("Candidate limits must not call a model"))


def scope(limit=150, **changes):
    value = {key: item for key, item in BASE_CONFIG.items() if key not in {"page_size", "max_pages"}}
    value["max_candidates"] = limit
    value.update(changes)
    return value


def start(client, value, *, force=False):
    response = client.post("/api/v1/sources/refresh" + ("?force=true" if force else ""), json=value)
    assert response.status_code == 202, response.text
    return wait_for_job(client, response.json()["job_id"])


def resume(client, job):
    response = client.post(f"/api/v1/sources/jobs/{job['id']}/resume")
    assert response.status_code == 202, response.text
    return wait_for_job(client, job["id"])


def arxiv_pages(records, calls, *, include_total=True):
    def fetch(path, source):
        assert source["id"] == "arxiv" and source["kind"] != "official_atom_feed"
        query = parse_qs(urlsplit(source["url"]).query)
        offset, size = int(query["start"][0]), int(query["max_results"][0])
        selected = records[offset:offset + size]
        calls.append({"offset": offset, "size": size, "count": len(selected), "query": query})
        body = feed(selected, total=len(records), start=offset)
        if not include_total:
            body = body.replace(f"<opensearch:totalResults>{len(records)}</opensearch:totalResults>".encode(), b"")
        return body, None, None
    return fetch


def row_counts(path):
    with connect(path) as db:
        return {table: db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0] for table in (
            "papers", "source_jobs", "source_watermarks", "analysis_jobs", "paper_analysis_jobs", "analysis_call_reservations",
        )}


@pytest.mark.parametrize("value", [0, -1, 2001, True, False, 1.5, 75.0, "150", None])
def test_invalid_candidate_limits_do_not_queue_or_fetch(settings, value):
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        before = row_counts(settings.database_path)
        response = client.post("/api/v1/sources/refresh", json=scope(value))
        assert response.status_code == 422, response.text
        assert row_counts(settings.database_path) == before


def test_new_default_is_150_but_legacy_50_by_3_keeps_its_original_key():
    fresh = IngestionConfig(sources=["arxiv"])
    assert fresh.max_candidates == 150
    assert fresh.model_dump(mode="json")["max_candidates"] == 150
    old = {**BASE_CONFIG, "page_size": 50, "max_pages": 3}
    frozen = IngestionConfig.model_validate(old, context={"frozen_scope": True})
    legacy = IngestionConfig.model_validate(old)
    assert frozen.max_candidates is None and legacy.max_candidates is None
    assert "max_candidates" not in frozen.model_dump(mode="json")
    assert frozen.page_size * frozen.max_pages == 150
    expected = hashlib.sha256(json.dumps(old, sort_keys=True).encode()).hexdigest()
    assert frozen.key() == legacy.key() == expected
    previous_scope = {key: item for key, item in old.items() if key not in {"sources", "page_size", "max_pages"}}
    assert frozen.key(scope=True) == hashlib.sha256(json.dumps(previous_scope, sort_keys=True).encode()).hexdigest()


def test_candidate_and_new_paper_budgets_change_job_keys_but_not_watermark_scope():
    first = IngestionConfig(**scope(75))
    second = IngestionConfig(**scope(150))
    new_limit = IngestionConfig(**scope(75, max_new_papers=2))
    assert len({first.key(), second.key(), new_limit.key()}) == 3
    assert first.key(scope=True) == second.key(scope=True) == new_limit.key(scope=True)


@pytest.mark.parametrize("limit", [1, 75, 150])
def test_offset_pages_spend_exact_limit_and_resume_without_skipping_candidates(settings, monkeypatch, limit):
    records = [entry(60000 + index) for index in range(2 * limit + 1)]
    calls = []
    monkeypatch.setattr(service, "fetch", arxiv_pages(records, calls))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        first = start(client, scope(limit))
        assert first["status"] == "paused" and first["resumable"]
        assert first["stats"]["fetched"] == first["stats"]["inserted"] == limit
        assert first["checkpoints"]["arxiv"]["offset"] == limit
        assert not first["checkpoints"]["arxiv"]["complete"]
        second = resume(client, first)
        assert second["status"] == "paused" and second["stats"]["fetched"] == 2 * limit
        assert second["stats"]["fetched"] - first["stats"]["fetched"] == limit
        final = resume(client, second)
        assert final["status"] == "completed" and not final["resumable"]
        assert final["stats"]["inserted"] == final["stats"]["fetched"] == len(records)
        assert final["checkpoints"]["arxiv"]["offset"] == len(records)
        assert client.get("/api/v1/sources/status").json()["live_records"] == len(records)
    assert all(1 <= call["size"] <= min(50, limit) for call in calls)
    scanned = [index for call in calls for index in range(call["offset"], call["offset"] + call["count"])]
    assert scanned == list(range(len(records)))


def test_short_budget_tail_without_reported_total_is_not_false_exhaustion(settings, monkeypatch):
    calls = []
    monkeypatch.setattr(service, "fetch", arxiv_pages([entry(61000 + index) for index in range(76)], calls, include_total=False))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        first = start(client, scope(75))
        assert first["status"] == "paused" and first["stats"]["fetched"] == 75
        assert not first["checkpoints"]["arxiv"]["complete"]
        final = resume(client, first)
        assert final["status"] == "completed" and final["stats"]["inserted"] == 76
    assert [(call["offset"], call["size"]) for call in calls[:2]] == [(0, 50), (50, 25)]
    assert calls[2]["offset"] == 75


def test_exact_native_end_at_candidate_bound_completes(settings, monkeypatch):
    monkeypatch.setattr(service, "fetch", arxiv_pages([entry(62000 + index) for index in range(75)], []))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        job = start(client, scope(75))
        assert job["status"] == "completed" and not job["resumable"]
        assert job["stats"]["fetched"] == 75 and job["checkpoints"]["arxiv"]["complete"]


def test_invalid_filtered_and_duplicate_slots_all_consume_the_same_candidate_budget(settings, monkeypatch):
    records = [entry(63000, title="Fixture target already indexed"),
               entry(63001, title="Fixture unrelated botany"), entry(63002, title=""),
               entry(63003, title="Fixture target newly indexed")]
    monkeypatch.setattr(service, "fetch", arxiv_pages(records[:1], []))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        assert start(client, scope(1))["status"] == "completed"
        calls = []
        monkeypatch.setattr(service, "fetch", arxiv_pages(records, calls))
        first = start(client, scope(3, keywords=["target"]), force=True)
        assert first["status"] == "paused" and first["stats"]["fetched"] == 3
        assert first["stats"]["inserted"] == 0
        assert first["stats"]["unchanged"] == first["stats"]["filtered"] == first["stats"]["invalid"] == 1
        assert first["checkpoints"]["arxiv"]["offset"] == 3
        assert client.get("/api/v1/papers/2611.63003").status_code == 404
        final = resume(client, first)
        assert final["status"] == "completed" and final["stats"]["fetched"] == 4
        assert final["stats"]["inserted"] == 1


def test_global_budget_rotates_between_selected_sources_across_resume_and_restart(settings, monkeypatch):
    def fetch(path, source):
        query = parse_qs(urlsplit(source["url"]).query)
        if source["id"] == "arxiv":
            offset, size = int(query["start"][0]), int(query["max_results"][0])
            return feed([entry(64000 + index) for index in range(offset, offset + size)], total=100, start=offset), None, None
        if source["id"] == "crossref":
            cursor, size = query["cursor"][0], int(query["rows"][0])
            offset = 0 if cursor == "*" else int(cursor.split(":")[1])
            return crossref_page([work(64000 + index) for index in range(offset, offset + size)], 100, f"fixture:{offset + size}"), None, None
        assert source["id"] == "usenix_osdi25"
        return catalog("usenix_osdi25", 100), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        first = start(client, scope(3, sources=["arxiv", "crossref", "usenix_osdi25"]))
        second = resume(client, first)
        assert first["stats"]["fetched"] == 3 and second["stats"]["fetched"] == 6
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        third = resume(client, second)
        assert third["status"] == "paused" and third["stats"]["fetched"] == 9
        assert all(cp["offset"] == 3 and not cp["complete"] for cp in third["checkpoints"].values())
        assert len({cp["candidate_turn"] for cp in third["checkpoints"].values()}) == 3
        assert row_counts(settings.database_path)["source_watermarks"] == 0


def test_crossref_cursor_keeps_native_size_and_never_skips_an_unread_tail(settings, monkeypatch):
    calls = []
    def fetch(path, source):
        query = parse_qs(urlsplit(source["url"]).query)
        cursor, size = query["cursor"][0], int(query["rows"][0])
        offset = 0 if cursor == "*" else int(cursor.split(":")[1])
        calls.append((offset, size))
        selected = [work(65000 + index) for index in range(offset, min(offset + size, 151))]
        return crossref_page(selected, 151, f"fixture:{offset + len(selected)}"), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        job = start(client, scope(75, sources=["crossref"]))
        assert job["status"] == "paused" and 0 < job["stats"]["fetched"] <= 75
        assert not job["checkpoints"]["crossref"]["complete"]
        assert job["checkpoints"]["crossref"]["native_page_size"] == 50
        for _ in range(5):
            if job["status"] == "completed":
                break
            previous = job["stats"]["fetched"]
            job = resume(client, job)
            assert 0 < job["stats"]["fetched"] - previous <= 75
        assert job["status"] == "completed" and job["stats"]["inserted"] == 151
    assert calls == [(0, 50), (50, 50), (100, 50), (150, 50)]


def test_catalog_candidate_resume_keeps_frozen_directory_and_releases_it_only_at_end(settings, monkeypatch):
    calls = []
    def fetch(path, source):
        calls.append(source["id"])
        return catalog("usenix_osdi25", 151 if len(calls) == 1 else 1), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        job = start(client, scope(75, sources=["usenix_osdi25"]))
        assert job["status"] == "paused" and job["stats"]["inserted"] == 75
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_catalog_snapshots").fetchone()[0] == 1
        job = resume(client, job)
        assert job["status"] == "paused" and job["stats"]["inserted"] == 150
        job = resume(client, job)
        assert job["status"] == "completed" and job["stats"]["inserted"] == 151
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_catalog_snapshots").fetchone()[0] == 0
    assert calls == ["usenix_osdi25"]


def test_fallback_feed_cannot_import_more_than_the_remaining_candidate_budget(settings, monkeypatch):
    calls = []
    def fetch(path, source):
        calls.append(source["kind"])
        if source["kind"] != "official_atom_feed":
            raise RuntimeError("Official source returned HTTP 503.")
        return feed([entry(66000 + index) for index in range(8)]), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        job = start(client, scope(3))
        assert job["status"] == "degraded" and job["resumable"]
        assert job["stats"]["inserted"] <= 3 and job["stats"]["fetched"] <= 3
        assert job["checkpoints"]["arxiv"]["offset"] == 0
        assert not job["checkpoints"]["arxiv"]["complete"]
        assert row_counts(settings.database_path)["source_watermarks"] == 0
        assert job["errors"]
    assert calls[-1] == "official_atom_feed"


def test_new_paper_limit_is_independent_and_preserves_its_unprocessed_tail(settings, monkeypatch):
    calls = []
    monkeypatch.setattr(service, "fetch", arxiv_pages([entry(67000 + index) for index in range(5)], calls))
    value = scope(75, max_new_papers=2)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        first = start(client, value)
        assert first["status"] == "limited" and first["stats"]["inserted"] == 2
        assert first["checkpoints"]["arxiv"]["offset"] == 0 and first["stats"]["deferred"] == 3
        second = start(client, value, force=True)
        third = start(client, value, force=True)
        assert [item["stats"]["inserted"] for item in (first, second, third)] == [2, 2, 1]
        assert all(item["stats"]["fetched"] <= 75 for item in (first, second, third))
        assert third["status"] == "completed" and third["checkpoints"]["arxiv"]["offset"] == 5
        assert second["continuation_from_job_id"] == first["id"]
        assert client.get("/api/v1/sources/status").json()["live_records"] == 5


def test_candidate_pause_does_not_masquerade_as_new_paper_limit(settings, monkeypatch):
    monkeypatch.setattr(service, "fetch", arxiv_pages([entry(68000 + index) for index in range(5)], []))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        job = start(client, scope(2, max_new_papers=5))
        assert job["status"] == "paused" and job["resumable"] and not job["new_paper_limit_reached"]
        assert job["stats"]["inserted"] == job["stats"]["fetched"] == 2
        assert job["checkpoints"]["arxiv"]["reason"] == "candidate_budget"
        assert job["checkpoints"]["arxiv"]["offset"] == 2


def test_legacy_frozen_job_resumes_original_pages_after_global_schedule_save_and_restart(settings, monkeypatch):
    calls = []
    monkeypatch.setattr(service, "fetch", arxiv_pages([entry(69000 + index) for index in range(6)], calls))
    original = {**BASE_CONFIG, "page_size": 2, "max_pages": 1}
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        first = start(client, original)
        assert first["status"] == "paused" and first["checkpoints"]["arxiv"]["offset"] == 2
        with connect(settings.database_path) as db:
            row = dict(db.execute("SELECT config,config_key,window_start,window_end FROM source_jobs WHERE id=?", (first["id"],)).fetchone())
        assert "max_candidates" not in json.loads(row["config"])
        saved = client.put("/api/v1/sources/schedule", json={"enabled": False, "interval_minutes": 360,
            "config": scope(1, mode="incremental", date_from=None, date_to=None, research_topics=["inference"])})
        assert saved.status_code == 200, saved.text
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        second = resume(client, first)
        assert second["stats"]["fetched"] == 4 and second["checkpoints"]["arxiv"]["offset"] == 4
        with connect(settings.database_path) as db:
            current = dict(db.execute("SELECT config,config_key,window_start,window_end FROM source_jobs WHERE id=?", (first["id"],)).fetchone())
        assert current == row and second["config"] == first["config"]
        assert all(call["size"] == 2 and "cat:cs.DC" in call["query"]["search_query"][0] for call in calls)


def test_old_schedule_projection_is_read_only_and_new_budget_save_keeps_switches_independent(settings):
    old = {**BASE_CONFIG, "mode": "incremental", "date_from": None, "date_to": None,
           "page_size": 50, "max_pages": 3, "research_topics": ["inference"]}
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        with connect(settings.database_path) as db:
            db.execute("UPDATE source_schedule SET config=? WHERE id=1", (json.dumps(old),))
            before = db.execute("SELECT config FROM source_schedule WHERE id=1").fetchone()[0]
        projection = client.get("/api/v1/sources/schedule").json()
        assert projection["config"].get("max_candidates", projection["config"]["page_size"] * projection["config"]["max_pages"]) == 150
        with connect(settings.database_path) as db:
            assert db.execute("SELECT config FROM source_schedule WHERE id=1").fetchone()[0] == before
        saved = client.put("/api/v1/sources/schedule", json={"enabled": False, "interval_minutes": 720,
            "config": scope(75, mode="incremental", date_from=None, date_to=None, research_topics=["inference"], max_new_papers=17)})
        assert saved.status_code == 200, saved.text
        assert saved.json()["config"]["max_candidates"] == 75 and saved.json()["config"]["max_new_papers"] == 17
        assert not saved.json()["enabled"]
        assert client.patch("/api/v1/sources/schedule", json={"enabled": True}).status_code == 200
        disabled = client.patch("/api/v1/sources/schedule", json={"enabled": False})
        assert disabled.status_code == 200 and not disabled.json()["enabled"]
        assert disabled.json()["config"] == saved.json()["config"] and disabled.json()["interval_minutes"] == 720
        assert not client.get("/api/v1/sources/publications/status").json()["schedule"]["enabled"]
        assert not client.get("/api/v1/analysis/manage/config").json()["config"]["enabled"]
        assert scheduler.dispatch(client.app) is None
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM analysis_call_reservations").fetchone()[0] == 0
