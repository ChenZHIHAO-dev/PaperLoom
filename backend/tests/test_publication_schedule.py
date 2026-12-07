"""Independent publication checks use isolated databases and offline providers."""

import json
import time
from concurrent.futures import Future
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.papers import enrichment, publication_schedule
from app.security import hash_password
from app.settings import Settings
from app.sources import ingestion, scheduler, service
from test_publication_enrichment import path, paper, crossref, transport_with, TITLE


ENDPOINT = "/api/v1/sources/publications/schedule"
DAY = 86400


@pytest.fixture(autouse=True)
def offline_scheduler(monkeypatch):
    # Tests dispatch deliberately; the wall-clock polling thread must not race them.
    monkeypatch.setattr(scheduler.Scheduler, "start", lambda self: None)
    monkeypatch.setattr(scheduler.Scheduler, "stop", lambda self: None)
    monkeypatch.setattr(service, "fetch", lambda *args, **kwargs: pytest.fail("No live source calls in schedule fixtures"))
    monkeypatch.setattr(enrichment, "fetch_json", lambda *args, **kwargs: pytest.fail("No live publication calls in schedule fixtures"))


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "publication-schedule.sqlite3", "fixture-publication-admin", "fixture-publication-password")


def login(client, username="fixture-publication-admin", password="fixture-publication-password"):
    assert client.post("/api/v1/auth/login", json={"username": username, "password": password}).status_code == 200


def row(path, identifier="2501.90001"):
    with connect(path) as db:
        value = dict(db.execute("SELECT * FROM publication_records WHERE paper_id=?", (identifier,)).fetchone())
    return {**value, "data": json.loads(value["data"])}


def assert_delay(value, days):
    assert days * DAY - 5 <= value - time.time() <= days * DAY + 5


def test_schedule_defaults_off_and_interval_and_toggle_persist_independently(settings):
    with TestClient(create_app(settings)) as client:
        login(client)
        original_collection = scheduler.get_schedule(settings.database_path)
        initial = client.get(ENDPOINT).json()
        assert initial["enabled"] is False and initial["retry_interval_days"] == 7
        assert initial["updated_at"] and initial["next_check_at"] is None
        saved = client.put(ENDPOINT, json={"retry_interval_days": 11})
        assert saved.status_code == 200
        assert saved.json()["enabled"] is False and saved.json()["retry_interval_days"] == 11
        enabled = client.patch(ENDPOINT, json={"enabled": True})
        assert enabled.status_code == 200
        assert enabled.json()["enabled"] is True and enabled.json()["retry_interval_days"] == 11
        assert scheduler.get_schedule(settings.database_path) == original_collection
    with TestClient(create_app(settings)) as restarted:
        login(restarted)
        persisted = restarted.get(ENDPOINT).json()
        assert persisted["enabled"] is True and persisted["retry_interval_days"] == 11
        changed = restarted.put(ENDPOINT, json={"retry_interval_days": 20}).json()
        assert changed["enabled"] is True and changed["retry_interval_days"] == 20
        disabled = restarted.patch(ENDPOINT, json={"enabled": False}).json()
        assert disabled["enabled"] is False and disabled["retry_interval_days"] == 20
        assert disabled["next_check_at"] is None
        assert enrichment.get_enrichment_status(settings.database_path)["schedule"]["enabled"] is False


def test_schedule_endpoints_require_admin_and_rejected_requests_do_not_change_state(settings):
    with TestClient(create_app(settings)) as client:
        requests = (("GET", None), ("PUT", {"retry_interval_days": 3}), ("PATCH", {"enabled": True}))
        for method, body in requests:
            response = client.request(method, ENDPOINT, json=body) if body else client.get(ENDPOINT)
            assert response.status_code == 401
        with connect(settings.database_path) as db:
            db.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                       ("fixture-member", hash_password("fixture-member-password"), "member"))
        login(client, "fixture-member", "fixture-member-password")
        for method, body in requests:
            response = client.request(method, ENDPOINT, json=body) if body else client.get(ENDPOINT)
            assert response.status_code == 403
        saved = publication_schedule.get_schedule(settings.database_path)
        assert saved["enabled"] is False and saved["retry_interval_days"] == 7


@pytest.mark.parametrize("method,payload", [
    ("PUT", {"retry_interval_days": 0}), ("PUT", {"retry_interval_days": 366}),
    ("PUT", {"retry_interval_days": 1.5}), ("PUT", {"retry_interval_days": True}),
    ("PUT", {"retry_interval_days": "7"}), ("PUT", {"retry_interval_days": None}),
    ("PUT", {"retry_interval_days": 7, "enabled": True}),
    ("PATCH", {"enabled": "false"}), ("PATCH", {"enabled": 1}),
    ("PATCH", {"enabled": False, "retry_interval_days": 1}),
])
def test_invalid_schedule_mutations_are_atomic(settings, method, payload):
    with TestClient(create_app(settings)) as client:
        login(client)
        before = publication_schedule.get_schedule(settings.database_path)
        assert client.request(method, ENDPOINT, json=payload).status_code == 422
        assert publication_schedule.get_schedule(settings.database_path) == before


@pytest.mark.parametrize("collection_enabled", [False, True])
@pytest.mark.parametrize("publication_enabled", [False, True])
def test_automatic_publication_dispatch_uses_only_its_own_flag(settings, monkeypatch, collection_enabled, publication_enabled):
    checked = []
    monkeypatch.setattr(enrichment, "get_enrichment_status", lambda path: {"running": False, "eligible": 3, "eligible_ready": 3})
    monkeypatch.setattr(enrichment, "enrich_catalog", lambda path, limit=25: checked.append(limit))
    with TestClient(create_app(settings)) as client:
        scheduler.toggle_schedule(settings.database_path, collection_enabled)
        publication_schedule.toggle(settings.database_path, publication_enabled)
        client.app.state.source_scheduler.backfill_publications()
        future = getattr(client.app.state, "publication_future", None)
        if future is not None:
            future.result(timeout=2)
        assert checked == ([25] if publication_enabled else [])
        assert scheduler.get_schedule(settings.database_path)["enabled"] is collection_enabled
        assert publication_schedule.get_schedule(settings.database_path)["enabled"] is publication_enabled


class QueuedExecutor:
    """Hold an automatic callback until a later configuration change is committed."""
    def __init__(self):
        self.calls = []

    def submit(self, function, *args, **kwargs):
        future = Future()
        self.calls.append((function, args, kwargs, future))
        return future

    def run_next(self):
        function, args, kwargs, future = self.calls.pop(0)
        future.set_result(function(*args, **kwargs))


def test_disabling_after_queueing_prevents_an_unstarted_automatic_batch(settings, monkeypatch):
    checked = []
    monkeypatch.setattr(enrichment, "get_enrichment_status", lambda path: {"running": False, "eligible": 2, "eligible_ready": 2})
    monkeypatch.setattr(enrichment, "enrich_catalog", lambda path, limit=25: checked.append(limit))
    with TestClient(create_app(settings)) as client:
        publication_schedule.toggle(settings.database_path, True)
        app = client.app
        original, queued = app.state.source_executor, QueuedExecutor()
        app.state.source_executor = queued
        try:
            app.state.source_scheduler.backfill_publications()
            assert len(queued.calls) == 1 and checked == []
            publication_schedule.toggle(settings.database_path, False)
            queued.run_next()
            assert app.state.publication_future.done() and checked == []
        finally:
            app.state.source_executor = original


@pytest.mark.parametrize("publication_enabled", [False, True])
def test_collection_completion_releases_only_collection_lease(settings, monkeypatch, publication_enabled):
    monkeypatch.setattr(enrichment, "enrich_catalog", lambda *args, **kwargs: pytest.fail("Collection completion must not launch publication checks"))
    monkeypatch.setattr(ingestion, "get_job", lambda path, identifier: {"status": "completed", "errors": [], "resumable": False})
    with TestClient(create_app(settings)) as client:
        scheduler.toggle_schedule(settings.database_path, True)
        publication_schedule.toggle(settings.database_path, publication_enabled)
        token, _ = scheduler._claim(settings.database_path)
        scheduler._finish_cycle(client.app, token, "fixture-completed-collection")
        state = scheduler.get_schedule(settings.database_path)
        assert state["enabled"] and not state["running"] and state["last_error"] is None
        assert state["next_run_at"] > scheduler.utcnow().isoformat()
        assert publication_schedule.get_schedule(settings.database_path)["enabled"] is publication_enabled


def snapshot(path):
    with connect(path) as db:
        return {table: [tuple(value) for value in db.execute("SELECT * FROM " + table)]
                for table in ("papers", "library", "users", "sessions", "source_schedule", "source_gate", "publication_provider_state")}


def test_first_migration_and_interval_changes_reschedule_pending_but_preserve_evidence_and_other_state(path):
    enrichment.initialize(path)
    scheduler.initialize(path)
    checked = datetime(2026, 11, 1, 12, tzinfo=timezone.utc)
    kinds = (("2501.90001", "unknown", "no_match", None),
             ("2501.90002", "unknown", "incomplete", "Fixture lookup failed"),
             ("2501.90003", "review_required", "matched", None),
             ("2501.90004", "verified", "matched", None),
             ("2501.90005", "verified", "incomplete", "Fixture outage; saved evidence retained"))
    with connect(path) as db:
        db.execute("DROP TABLE publication_check_schedule")  # Simulates the schema before this feature.
        db.execute("UPDATE source_schedule SET enabled=1,next_run_at='2026-12-20T00:00:00+00:00'")
        db.execute("UPDATE publication_provider_state SET cooldown_until=?,requests=17,failures=3", (time.time() + 7200,))
        for identifier, status, outcome, error in kinds:
            value = paper(identifier)
            db.execute("INSERT OR IGNORE INTO papers VALUES(?,?)", (identifier, json.dumps(value)))
            record = {"status": status, "lookup_outcome": outcome, "checked_at": checked.isoformat(),
                      "evidence": [{"provider": "Fixture evidence", "url": "https://example.org/fixture"}],
                      "retained_prior": status == "verified" and bool(error)}
            deadline = checked.timestamp() + (30 * DAY if status == "verified" and not error else 3600)
            db.execute("INSERT INTO publication_records VALUES(?,?,?,?,?,?)",
                       (identifier, json.dumps(record), checked.isoformat(), deadline, enrichment.fingerprint(value), error))
    before = snapshot(path)
    publication_schedule.initialize(path)
    assert publication_schedule.get_schedule(path)["enabled"] is False
    assert snapshot(path) == before
    original_records = {identifier: row(path, identifier) for identifier, *_ in kinds}
    for identifier, status, outcome, error in kinds:
        days = 30 if status == "verified" and outcome == "matched" else 7
        assert original_records[identifier]["next_check_at"] == checked.timestamp() + days * DAY
    publication_schedule.toggle(path, True)
    publication_schedule.save_interval(path, 14)
    publication_schedule.initialize(path)  # Repeated initialization must preserve the chosen interval.
    assert publication_schedule.get_schedule(path)["enabled"] is True
    assert publication_schedule.get_schedule(path)["retry_interval_days"] == 14
    assert snapshot(path) == before
    for identifier, status, outcome, error in kinds:
        after = row(path, identifier)
        days = 30 if status == "verified" and outcome == "matched" else 14
        assert after["next_check_at"] == checked.timestamp() + days * DAY
        assert {key: value for key, value in after.items() if key != "next_check_at"} == {
            key: value for key, value in original_records[identifier].items() if key != "next_check_at"}


@pytest.mark.parametrize("outcome", ["no_match", "review", "error", "verified"])
def test_new_results_use_configured_retry_days_and_verified_results_keep_thirty_days(path, outcome):
    publication_schedule.save_interval(path, 5)
    if outcome == "error":
        def transport(*args):
            raise enrichment.ProviderFailure("timeout")
    elif outcome == "review":
        transport = transport_with(crossref(title=[TITLE + " Revisited"]))
    else:
        transport = transport_with(crossref()) if outcome == "verified" else transport_with()
    result = enrichment.enrich_catalog(path, transport=transport)
    assert result["checked"] == 1
    saved = row(path)
    assert_delay(saved["next_check_at"], 30 if outcome == "verified" else 5)
    assert publication_schedule.get_schedule(path)["enabled"] is False  # Manual checks remain possible.
    assert saved["data"]["status"] == ("verified" if outcome == "verified" else "review_required" if outcome == "review" else "unknown")


def test_failed_recheck_retains_verified_evidence_but_uses_pending_retry_interval(path):
    enrichment.enrich_catalog(path, transport=transport_with(crossref()))
    before = row(path)["data"]
    publication_schedule.save_interval(path, 9)
    def unavailable(*args):
        raise enrichment.ProviderFailure("timeout")
    result = enrichment.enrich_catalog(path, force=True, transport=unavailable)
    after = row(path)
    assert result["errors"] == 1
    assert after["data"]["status"] == "verified" and after["data"]["retained_prior"]
    assert after["data"]["evidence"] == before["evidence"]
    assert_delay(after["next_check_at"], 9)


def test_visible_next_check_accounts_for_schedule_and_provider_cooldown(path):
    enrichment.enrich_catalog(path, transport=transport_with())
    assert enrichment.get_enrichment_status(path)["schedule"]["next_check_at"] is None
    publication_schedule.toggle(path, True)
    state = enrichment.get_enrichment_status(path)
    assert_delay(datetime.fromisoformat(state["schedule"]["next_check_at"]).timestamp(), 7)
    cooldown = time.time() + 10 * DAY
    with connect(path) as db:
        db.execute("UPDATE publication_provider_state SET cooldown_until=?,error_code='challenge' WHERE id IN ('crossref','dblp')", (cooldown,))
    state = enrichment.get_enrichment_status(path)
    assert datetime.fromisoformat(state["schedule"]["next_check_at"]).timestamp() == pytest.approx(cooldown)
    publication_schedule.toggle(path, False)
    assert enrichment.get_enrichment_status(path)["schedule"]["next_check_at"] is None
