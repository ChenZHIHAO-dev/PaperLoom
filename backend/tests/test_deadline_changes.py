"""用隔离快照模拟连续校准，不连接真实会议源。"""

from datetime import datetime, timedelta, timezone

import pytest

from app.deadlines import service
from app.deadlines.changes import MAX_CHANGES

NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def community(day, *, year=2027, track="Main", zone="AoE", link="https://example.org/"):
    return [{"title": "TEST", "sub": "ai", "confs": [{
        "year": year, "link": link, "timezone": zone,
        "timeline": [{"comment": track, "deadline": day}],
    }]}]


def official(clock):
    return {"id": "test", "name": "TEST", "year": 2027, "events": [{
        "type": "full", "date": "2027-01-04", "time": clock, "timezone": "UTC",
        "precision": "minute", "track": "Main", "source_url": "https://example.org/",
    }]}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    directory = [{"id": "test", "name": "TEST", "kind": "conference",
                  "ccf_rank": "A", "ccf_field_id": "ai"}]
    monkeypatch.setattr(service, "_load", lambda name, default: directory if name == "directory.json" else [])
    path = tmp_path / "db"

    def sync(feed, *, website=None, now=NOW):
        def fetch():
            if isinstance(feed, Exception):
                raise feed
            return feed

        monkeypatch.setattr(service, "fetch_community", fetch)
        fetchers = {"official_test": lambda: website} if website else {}
        monkeypatch.setattr(service, "official_fetchers", lambda: fetchers)
        service.refresh(path, now)
        return service.query_records(path, status="all", now=now)["items"][0]

    return sync, path


def test_changes_persist_without_duplicates_and_badge_expires(setup):
    sync, path = setup
    assert "date_changes" not in sync(community("2027-01-02 23:59:59"))
    item = sync(community("2027-01-07 23:59:59"))
    assert item["recent_date_change"]
    [change] = item["date_changes"]
    assert change["before"] == "2027-01-02" and change["after"] == "2027-01-07"
    assert change["precision"] == "date" and change["source_kind"] == "community"
    assert change["track"] == "2027 · Main" and change["edition_year"] == 2027
    assert change["detected_at"] == NOW.isoformat()
    assert sync(community("2027-01-07"))["date_changes"] == [change]
    assert sync(TimeoutError("private"))["date_changes"] == [change]
    later = service.records(path, NOW + timedelta(days=14))[0]
    assert later["date_changes"] == [change] and not later.get("recent_date_change")


def test_official_source_switch_is_not_a_change_then_minute_shift_is_tracked(setup):
    sync, _ = setup
    sync(community("2027-01-04 11:35", zone="UTC"))
    assert "date_changes" not in sync(community("2027-01-08"), website=official("12:20"))
    item = sync(TimeoutError(), website=official("13:30"))
    [change] = item["date_changes"]
    assert change["source_kind"] == "official" and change["precision"] == "minute"
    assert change["before"] == "2027-01-04 12:20" and change["after"] == "2027-01-04 13:30"


@pytest.mark.parametrize("feed", [
    community("2027-01-09", year=2028),
    community("2027-01-09", track="Late"),
    community("2027-01-09", zone="UTC"),
    community("2027-01-09", link="https://other.example.org/"),
    community("2027-01-09 12:30"),
    community("TBD"),
])
def test_different_or_missing_basis_never_generates_change(setup, feed):
    sync, _ = setup
    sync(community("2027-01-01"))
    assert "date_changes" not in sync(feed)


@pytest.mark.parametrize("track", ["Main", ""])
def test_ambiguous_or_unnamed_multiple_rounds_never_generate_changes(setup, track):
    sync, _ = setup
    for day in ("2027-01-01", "2027-01-12"):
        feed = community(day, track=track)
        feed[0]["confs"][0]["timeline"].append({"comment": track, "deadline": "2027-01-13"})
        assert "date_changes" not in sync(feed)


def test_per_venue_limit_and_public_fields(setup):
    sync, path = setup
    for day in range(1, 17):
        sync(community(f"2027-01-{day:02d}"), now=NOW + timedelta(days=day))
    data = service.read_cache(path)
    rows = data["date_changes"]["test"]
    assert len(rows) == MAX_CHANGES and rows[0]["after"] == "2027-01-16"
    rows[0]["error"] = "private"
    rows[1]["before"] = "private"
    rows[2]["detected_at"] = "private"
    rows[3]["source_url"] = "javascript:private"
    service._save(path, data)
    output = service.records(path, NOW + timedelta(days=18))[0]["date_changes"]
    assert len(output) == MAX_CHANGES - 3 and "private" not in str(output)


def test_invalid_next_snapshot_preserves_good_data_and_history(setup):
    sync, path = setup
    sync(community("2027-01-02"))
    saved = sync(community("2027-01-08"))
    broken = community("2027-01-09")
    broken[0]["confs"][0]["timeline"] = 123
    item = sync(broken)
    assert service.sync_status(path)["provider_status"]["community"]["status"] == "error"
    assert item["date_changes"] == saved["date_changes"]
    assert item["next_deadline"]["date"] == "2027-01-08"


def test_interruption_keeps_new_history_and_successful_provider_together(setup, monkeypatch):
    sync, path = setup
    sync(community("2027-01-02"))

    def interrupt():
        raise KeyboardInterrupt

    monkeypatch.setattr(service, "official_fetchers", lambda: {"official_test": interrupt})
    monkeypatch.setattr(service, "fetch_community", lambda: community("2027-01-11"))
    with pytest.raises(KeyboardInterrupt):
        service.refresh(path, NOW + timedelta(days=1))
    assert service.sync_status(path)["status"] == "interrupted"
    assert service.sync_status(path)["provider_status"]["community"]["status"] == "ok"
    item = service.records(path, NOW + timedelta(days=1))[0]
    assert item["date_changes"][0]["after"] == item["next_deadline"]["date"] == "2027-01-11"
