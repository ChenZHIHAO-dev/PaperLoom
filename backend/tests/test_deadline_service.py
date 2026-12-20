from datetime import datetime, timezone
import json
import threading

import pytest

from app.deadlines import icml, service
from app.deadlines.routes import _venue_matches
from app.main import create_app
from app.settings import Settings
from fastapi.testclient import TestClient


def instant(value="2026-12-09T00:00:00+00:00"):
    return datetime.fromisoformat(value)


def entry(name="ICML", rank="A", field="ai", kind="conference", **extra):
    return {"id": name.lower(), "name": name, "full_name": f"Full {name}", "ccf_rank": rank,
            "ccf_field_id": field, "ccf_field_zh": field, "ccf_field_en": field, "kind": kind, **extra}


def event(day="2027-01-22", event_type="full", **extra):
    return {"type": event_type, "date": day, "time": None, "timezone": "AoE", "precision": "date", "track": "main", **extra}


def catalog(monkeypatch, directory, official):
    monkeypatch.setattr(service, "_load", lambda name, fallback: directory if name == "directory.json" else official)


def test_filters_total_and_rank_precede_page(monkeypatch):
    directory = [entry("A2"), entry("A1"), entry("B1", "B"), entry("C1", "C"), entry("SYS", field="ds")]
    official = [{"id": e["id"], "name": e["name"], "year": 2027, "events": [event()]} for e in directory]
    catalog(monkeypatch, directory, official)
    first = service.query_records(now=instant(), limit=2)
    second = service.query_records(now=instant(), offset=2, limit=2)
    assert first["total"] == second["total"] == 3
    assert [i["name"] for i in first["items"] + second["items"]] == ["A1", "A2", "B1"]
    assert service.query_records(now=instant(), query="b1")["items"][0]["ccf_rank"] == "B"
    assert {f["id"] for f in first["fields"]} == {"ai", "ds"}


def test_unknown_and_journal_do_not_become_rolling(monkeypatch):
    catalog(monkeypatch, [entry(), entry("J", kind="journal")], [])
    assert service.query_records(now=instant())["total"] == 0
    journals = service.query_records(now=instant(), kind="journal", status="all")["items"]
    assert journals[0]["status"] == "unknown"
    assert journals[0]["events"] == []


def test_date_only_unknown_zone_uses_no_invented_clock():
    uncertain = event("2026-12-09", timezone=None)
    near = service.project_event(uncertain, instant("2026-12-10T05:00:00+00:00"))
    assert near["status"] == "unknown" and near["time"] is None and near.get("utc") is None
    after_all_zones = service.project_event(uncertain, instant("2026-12-10T13:00:00+00:00"))
    assert after_all_zones["status"] == "expired" and after_all_zones["days_remaining"] is None


def test_aoe_and_pt_use_local_calendar_and_dst():
    aoe = service.project_event(event("2026-12-09"), instant("2026-12-10T05:00:00+00:00"))
    assert aoe["status"] == "date_only" and aoe["days_remaining"] == 0
    pt = service.project_event(event("2027-07-01", time="17:00", precision="minute", timezone="PT"), instant("2027-07-02T00:01:00+00:00"))
    assert pt["status"] == "expired" and pt["utc"] == "2027-07-02T00:00:00+00:00"


def test_community_default_time_is_not_reported_as_official_minute():
    row = {"title": "ICML", "confs": [{"year": 2027, "link": "https://icml.cc/", "timezone": "AoE", "timeline": [{"deadline": "2027-01-22 23:59:59"}]}]}
    result = service._community_item(row, "2026-12-09")
    e = result["events"][0]
    assert e["precision"] == "date" and e["time"] is None
    assert e["source_kind"] == "community" and e["verified_at"] is None


def test_official_same_year_wins_and_newer_year_is_separate(monkeypatch, tmp_path):
    path = tmp_path / "papers.db"
    catalog(monkeypatch, [entry()], [{"id": "icml", "name": "ICML", "year": 2027, "events": [event("2027-01-22")]}])
    row = {"title": "ICML", "sub": "AI", "confs": [{"year": 2027, "timeline": [{"deadline": "2027-01-25 23:59:59"}], "timezone": "AoE"}]}
    service._save(path, {"schema_version": 1, "community": [row]})
    first = service.records(path, instant())[0]
    assert first["events"][0]["date"] == "2027-01-22" and first["source_kind"] == "official"
    assert first["date_conflict"] and first["conflicting_events"][0]["community_date"] == "2027-01-25"
    row["confs"][0]["year"] = 2028
    service._save(path, {"schema_version": 1, "community": [row]})
    assert service.records(path, instant())[0]["source_kind"] == "community"


def test_same_acronym_different_ccf_fields_never_cross_merge(monkeypatch, tmp_path):
    directory = [entry("FSE", field="sc", id="fse-sc"), entry("FSE", field="se", id="fse-se")]
    catalog(monkeypatch, directory, [])
    service._save(tmp_path / "db", {"schema_version": 1, "community": [{"title": "FSE", "sub": "SE", "confs": [{"year": 2027, "timeline": [{"deadline": "2027-01-22 23:59:59"}], "timezone": "AoE"}]}]})
    rows = {r["id"]: r for r in service.records(tmp_path / "db", instant())}
    assert rows["fse-sc"]["events"] == []
    assert rows["fse-se"]["events"]


def test_closed_abstract_marks_only_matching_full_track(monkeypatch):
    snapshot = {"id": "icml", "name": "ICML", "year": 2027, "events": [event("2026-12-01", "abstract"), event("2026-12-15"), event("2026-12-16", track="other")]}
    catalog(monkeypatch, [entry()], [snapshot])
    result = service.records(now=instant())[0]
    assert result["events"][1]["requires_existing_abstract"] is True
    assert not result["events"][2].get("requires_existing_abstract")
    assert result["eligibility_note_en"]


def test_refresh_failure_preserves_previous_provider_and_success(monkeypatch, tmp_path):
    path = tmp_path / "db"
    previous = {"schema_version": 1, "community": [{"title": "previous"}], "last_success": "2026-12-01T00:00:00+00:00"}
    service._save(path, previous)
    monkeypatch.setattr(service, "fetch_community", lambda: (_ for _ in ()).throw(ValueError("invalid private details")))
    monkeypatch.setattr(icml, "fetch_icml", lambda: {"id": "icml", "events": []})
    monkeypatch.setattr(service, "official_fetchers", lambda: {"official_icml": icml.fetch_icml})
    result = service.refresh(path, instant())
    saved = service.read_cache(path)
    assert saved["community"] == previous["community"]
    assert result["last_success"] == previous["last_success"]
    assert result["status"] == "degraded" and "private details" not in json.dumps(result)
    assert result["next_check"] == "2026-12-10T00:00:00+00:00"


def test_reserved_manual_refresh_rejects_overlap_then_cooldown(monkeypatch, tmp_path):
    entered, released = threading.Event(), threading.Event()
    def blocking():
        entered.set()
        released.wait(3)
        return []
    monkeypatch.setattr(service, "fetch_community", blocking)
    monkeypatch.setattr(icml, "fetch_icml", lambda: {"id": "icml", "events": []})
    monkeypatch.setattr(service, "official_fetchers", lambda: {"official_icml": icml.fetch_icml})
    path = tmp_path / "db"
    assert service.begin_refresh(path, instant()) == "queued"
    assert entered.wait(2)
    assert service.begin_refresh(path, instant()) == "running"
    released.set()
    assert service._lock(path).acquire(timeout=3)
    service._lock(path).release()
    assert service.begin_refresh(path, instant()) == "cooldown"


def test_related_papers_need_evidenced_venue_and_matching_kind():
    venue = entry("WWW")
    assert _venue_matches({"publication": {"status": "source_record", "venue": "WWW 2026", "kind": "conference"}}, venue)
    assert not _venue_matches({"publication": {"status": "author_reported", "venue": "WWW"}}, venue)
    assert not _venue_matches({"publication": {"status": "verified", "venue": "WWW", "kind": "journal"}}, venue)
    assert not _venue_matches({"publication": {"status": "verified", "venue": "WWW"}}, venue, ambiguous=True)
    assert not _venue_matches({"publication": {"status": "verified", "venue": "NAACL"}}, entry("ACL"))


def test_scheduler_respects_explicit_offline_configuration(monkeypatch, tmp_path):
    monkeypatch.setenv("DEADLINES_AUTO_REFRESH", "false")
    scheduler = service.DeadlineScheduler(tmp_path / "db")
    scheduler.start()
    assert scheduler.thread is None
    scheduler.stop()


def test_interrupted_running_cache_becomes_due_without_claiming_success(tmp_path):
    path = tmp_path / "db"
    service._save(path, {"schema_version": 1, "status": "running", "last_attempt": "2026-12-08T23:59:00+00:00", "last_success": "2026-12-07T00:00:00+00:00"})
    state = service.sync_status(path, instant())
    assert state["status"] == "interrupted" and state["next_check"] == "2026-12-09T00:00:00+00:00"
    assert state["last_success"] == "2026-12-07T00:00:00+00:00"


def test_all_rank_is_not_a_literal_rank_filter(monkeypatch):
    catalog(monkeypatch, [entry(), entry("B", rank="B"), entry("J", rank="C", kind="journal")], [])
    result = service.query_records(now=instant(), rank="all", field="all", kind="all", status="all")
    assert result["total"] == 3


def test_api_directory_paging_filters_and_invalid_bounds(tmp_path):
    settings = Settings(database_path=tmp_path / "db", admin_username="test", admin_password="test-deadline-password")
    with TestClient(create_app(settings)) as client:
        query = {"rank": "all", "field": "all", "kind": "all", "status": "all", "limit": 12}
        first = client.get("/api/v1/deadlines", params=query).json()
        second = client.get("/api/v1/deadlines", params={**query, "offset": 12}).json()
        assert first["total"] >= 681 and len(first["items"]) == len(second["items"]) == 12
        assert {r["id"] for r in first["items"]}.isdisjoint(r["id"] for r in second["items"])
        assert len(first["fields"]) == 10
        ai = client.get("/api/v1/deadlines", params={"status": "all", "field": "ai", "rank": "A,B"}).json()
        assert ai["total"] > 10 and all(r["ccf_rank"] in {"A", "B"} and r["ccf_field_id"] == "ai" for r in ai["items"])
        assert client.get("/api/v1/deadlines?limit=101").status_code == 422
        assert client.get("/api/v1/deadlines?offset=-1").status_code == 422
        assert client.get("/api/v1/deadlines?status=garbage").status_code == 422
        assert client.get("/api/v1/deadlines/not-a-venue/papers").status_code == 404


def test_refresh_api_requires_admin_and_preserves_rate_feedback(monkeypatch, tmp_path):
    settings = Settings(database_path=tmp_path / "db", admin_username="test", admin_password="test-deadline-password")
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/v1/deadlines/refresh").status_code == 401
        assert client.post("/api/v1/auth/login", json={"username": "test", "password": "test-deadline-password"}).status_code == 200
        monkeypatch.setattr(service, "begin_refresh", lambda path: "queued")
        assert client.post("/api/v1/deadlines/refresh").status_code == 202
        monkeypatch.setattr(service, "begin_refresh", lambda path: "running")
        assert client.post("/api/v1/deadlines/refresh").status_code == 409
        monkeypatch.setattr(service, "begin_refresh", lambda path: "cooldown")
        assert client.post("/api/v1/deadlines/refresh").status_code == 429
