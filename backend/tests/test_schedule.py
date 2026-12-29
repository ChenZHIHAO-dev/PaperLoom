"""用独立数据库和合成响应验证持久调度，不接触真实来源或管理员数据。"""

import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings
from app.db import connect
from app.sources import scheduler, service
from app.papers import enrichment
from test_ingestion import feed, entry


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "schedule.sqlite3", "fixture-scheduler", "fixture-scheduler-password")


def login(client):
    assert client.post("/api/v1/auth/login", json={"username": "fixture-scheduler",
        "password": "fixture-scheduler-password"}).status_code == 200


def scope(**changes):
    return {"enabled": False, "interval_minutes": 360,
        "config": {"sources": ["arxiv"], "categories": ["cs.LG"],
                   "research_topics": ["embodied_vla"], "page_size": 1, "max_pages": 1}, **changes}


def wait_idle(client):
    end = time.monotonic() + 4
    while time.monotonic() < end:
        state = client.get("/api/v1/sources/schedule").json()
        if not state["running"]:
            return state
        time.sleep(.01)
    raise AssertionError("Synthetic schedule did not finish")


def test_schedule_admin_contract_and_persistent_disabled_default(settings):
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/sources/schedule").status_code == 401
        assert client.put("/api/v1/sources/schedule", json=scope()).status_code == 401
        assert client.post("/api/v1/sources/schedule/run").status_code == 401
        assert client.post("/api/v1/sources/publications/refresh").status_code == 401
        login(client)
        state = client.get("/api/v1/sources/schedule").json()
        assert state["enabled"] is False and state["interval_minutes"] == 360
        assert {"inference", "moe", "systems", "reasoning", "quantization", "architecture", "embodied_vla", "embodied_navigation"} <= set(state["config"]["research_topics"])
        assert len(state["config"]["research_topics"]) == 14 and "embodied" not in state["config"]["research_topics"]
        assert "lease_token" not in state and "lease_until" not in state
        assert client.put("/api/v1/sources/schedule", json=scope(interval_minutes=720)).status_code == 200
    with TestClient(create_app(settings)) as client:
        login(client)
        state = client.get("/api/v1/sources/schedule").json()
        assert state["interval_minutes"] == 720 and state["config"]["sources"] == ["arxiv"]


@pytest.mark.parametrize("change", [
    {"interval_minutes": 1}, {"interval_minutes": 10081}, {"interval_minutes": 30.5},
    {"config": {"mode": "backfill"}}, {"config": {"date_to": "2026-11-30"}},
    {"config": {"research_topics": []}, "enabled": True},
])
def test_schedule_rejects_nonrolling_or_unbounded_configuration(settings, change):
    with TestClient(create_app(settings)) as client:
        login(client)
        value = scope()
        for key, item in change.items():
            if key == "config":
                value[key].update(item)
            else:
                value[key] = item
        assert client.put("/api/v1/sources/schedule", json=value).status_code == 422


def test_completed_collection_cycle_does_not_enable_publication_stage(settings, monkeypatch):
    checked = []
    monkeypatch.setattr(service, "fetch", lambda path, source: (feed([], total=0), None, None))
    monkeypatch.setattr(enrichment, "enrich_catalog", lambda path, limit=25: checked.append(limit))
    with TestClient(create_app(settings)) as client:
        login(client)
        client.put("/api/v1/sources/schedule", json=scope())
        result = client.post("/api/v1/sources/schedule/run")
        assert result.status_code == 202
        state = wait_idle(client)
        assert state["last_job_id"] == result.json()["job_id"] and state["last_error"] is None
        assert state["enabled"] is False and state["next_run_at"] is None and checked == []


def test_due_scheduler_resumes_same_frozen_job_before_next_increment(settings, monkeypatch):
    updated = (scheduler.utcnow() - timedelta(hours=1)).isoformat()
    records = [entry(77001, title="Vision-language-action robot policy", category="cs.LG", updated=updated),
               entry(77002, title="Vision-language-action robot policy two", category="cs.LG", updated=updated)]
    from urllib.parse import urlparse, parse_qs
    def fetched(path, source):
        offset = int(parse_qs(urlparse(source["url"]).query)["start"][0])
        return feed(records[offset:offset+1], total=2, start=offset), None, None
    monkeypatch.setattr(service, "fetch", fetched)
    monkeypatch.setattr(enrichment, "enrich_catalog", lambda *args, **kwargs: {})
    with TestClient(create_app(settings)) as client:
        login(client)
        client.put("/api/v1/sources/schedule", json=scope(enabled=True))
        app = client.app
        app.state.source_scheduler.tick()
        first = wait_idle(client)
        first_job = client.get(f"/api/v1/sources/jobs/{first['last_job_id']}").json()
        assert first_job["status"] == "paused" and first_job["stats"]["pages"] == 1
        assert scheduler.dispatch(app) is None  # 尚未到下一批时间，不能重复创建任务。
        with connect(settings.database_path) as db:
            db.execute("UPDATE source_schedule SET next_run_at=? WHERE id=1", ((scheduler.utcnow()-timedelta(seconds=1)).isoformat(),))
        app.state.source_scheduler.tick()
        second = wait_idle(client)
        job = client.get(f"/api/v1/sources/jobs/{second['last_job_id']}").json()
        assert second["last_job_id"] == first["last_job_id"]
        assert job["status"] == "completed" and job["stats"]["pages"] == 2
        assert second["next_run_at"] > (scheduler.utcnow()+timedelta(minutes=350)).isoformat()
        # 禁用只停止后续派发，已保存任务及其断点仍可读取。
        state = client.put("/api/v1/sources/schedule", json=scope(enabled=False)).json()
        assert state["next_run_at"] is None and scheduler.dispatch(app) is None


def test_lease_guards_duplicate_dispatch_and_expired_lease_recovers(settings):
    with TestClient(create_app(settings)) as client:
        login(client)
        client.put("/api/v1/sources/schedule", json=scope(enabled=True))
        first = scheduler._claim(settings.database_path)
        assert first and scheduler._claim(settings.database_path) is None
        with connect(settings.database_path) as db:
            db.execute("UPDATE source_schedule SET lease_until=?", ((scheduler.utcnow()-timedelta(seconds=1)).isoformat(),))
        second = scheduler._claim(settings.database_path)
        assert second and second[0] != first[0]
        scheduler._release(settings.database_path, first[0])
        assert scheduler.get_schedule(settings.database_path)["running"] is True
        scheduler._release(settings.database_path, second[0])


def test_job_failure_retains_error_and_retries_without_watermark(settings, monkeypatch):
    def unavailable(*args):
        raise RuntimeError("Official source returned HTTP 503.")
    monkeypatch.setattr(service, "fetch", unavailable)
    monkeypatch.setattr(enrichment, "enrich_catalog", lambda *args, **kwargs: {})
    with TestClient(create_app(settings)) as client:
        login(client)
        client.put("/api/v1/sources/schedule", json=scope(enabled=True))
        assert client.post("/api/v1/sources/schedule/run").status_code == 202
        state = wait_idle(client)
        assert "503" in state["last_error"]
        assert state["next_run_at"] < (scheduler.utcnow()+timedelta(minutes=6)).isoformat()
        with connect(settings.database_path) as db:
            assert db.execute("SELECT COUNT(*) FROM source_watermarks").fetchone()[0] == 0


def test_publication_refresh_queues_once_and_reports_status(settings, monkeypatch):
    import threading
    entered, release = threading.Event(), threading.Event()
    def refresh(*args, **kwargs):
        entered.set()
        release.wait(3)
    monkeypatch.setattr(enrichment, "enrich_catalog", refresh)
    with TestClient(create_app(settings)) as client:
        login(client)
        try:
            assert client.post("/api/v1/sources/publications/refresh").json()["status"] == "queued"
            assert entered.wait(2)
            assert client.post("/api/v1/sources/publications/refresh").json()["status"] == "queued"
            assert client.get("/api/v1/sources/publications/status").status_code == 200
        finally:
            release.set()


def test_enabled_publication_schedule_backfills_eligible_existing_records_during_interval(settings, monkeypatch):
    checked = []
    monkeypatch.setattr(enrichment, "get_enrichment_status", lambda path: {"running": False, "eligible": 5})
    monkeypatch.setattr(enrichment, "enrich_catalog", lambda path, limit=25: checked.append(limit))
    with TestClient(create_app(settings)) as client:
        login(client)
        client.put("/api/v1/sources/schedule", json=scope(enabled=True))
        from app.papers.publication_schedule import toggle
        toggle(settings.database_path, True)
        with connect(settings.database_path) as db:
            db.execute("UPDATE source_schedule SET next_run_at=?", ((scheduler.utcnow()+timedelta(hours=6)).isoformat(),))
        client.app.state.source_scheduler.tick()
        client.app.state.publication_future.result(timeout=2)
        client.app.state.source_scheduler.tick()
        assert checked == [25]  # 空闲队列可推进，但20秒轮询不能重复堆积任务。
