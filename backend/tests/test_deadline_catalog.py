from datetime import datetime, timedelta, timezone
from importlib import import_module

deadlines_module = import_module("app.deadlines.routes")


def at_time(monkeypatch, value):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(value).astimezone(tz)

    monkeypatch.setattr(deadlines_module, "datetime", FixedDateTime)
    return {item["id"]: item for item in deadlines_module.deadlines()["items"]}


def test_submission_tracks_and_abstract_cutoff_remain_distinct(monkeypatch):
    venues = at_time(monkeypatch, "2026-12-02T13:00:00+00:00")
    isca = venues["isca"]["events"]
    regular = [event for event in isca if event["track"] == "regular" and event["type"] in {"abstract", "full"}]
    industry = [event for event in isca if event["track"] == "industry" and event["type"] in {"abstract", "full"}]
    assert len(regular) == len(industry) == 2
    assert all(event["status"] == "expired" for event in regular)
    assert all(event["status"] == "upcoming" for event in industry)
    osdi = {event["type"]: event for event in venues["osdi"]["events"]}
    assert osdi["abstract"]["status"] == "expired"
    assert osdi["full"]["status"] == "upcoming"


def test_date_only_aoe_deadline_does_not_invent_a_clock_time(monkeypatch):
    before = at_time(monkeypatch, "2026-09-26T05:00:00+00:00")
    event = next(event for event in before["iclr"]["events"] if event["type"] == "full")
    assert event["status"] == "date_only"
    assert event["utc"] is None and event["time"] is None
    after = at_time(monkeypatch, "2026-09-26T13:00:00+00:00")
    assert next(event for event in after["iclr"]["events"] if event["type"] == "full")["status"] == "expired"


def test_exact_utc_conversion_and_unverified_dates(monkeypatch):
    venues = at_time(monkeypatch, "2026-12-02T13:00:00+00:00")
    for venue in venues.values():
        for event in venue["events"]:
            assert event["source_url"].startswith("https://")
            if event["precision"] == "date":
                assert event["time"] is None and event["utc"] is None
            else:
                offset = -12 if "AoE" in event["timezone"] else -5
                local = datetime.fromisoformat(f"{event['date']}T{event['time']}").replace(tzinfo=timezone(timedelta(hours=offset)))
                assert local.astimezone(timezone.utc) == datetime.fromisoformat(event["utc"].replace("Z", "+00:00"))
    assert all(not venues[key]["confirmed"] and venues[key]["events"] == [] for key in ("mlsys", "sosp"))
