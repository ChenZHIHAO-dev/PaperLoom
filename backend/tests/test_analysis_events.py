"""个人事件流验收：有限异步消费，不真实等待、不联网、不复制生产数据库。"""

import asyncio
import json
import re
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.analysis import events, service
from app.auth.dependencies import COOKIE_NAME
from app.db import connect
from app.security import session_hash
from test_analysis_management import (
    ALICE_KEY, BASE, BOB_KEY, ENV_KEY, PRIVATE_TEXT, PROVIDER_AUDIT,
    dump, harness, setup_user,
)
from test_analysis_overview import NOW, recorded_job


SLICES = {"overview", "config", "tasks", "usage"}


def versions(harness, user="alice"):
    value = events.versions(harness.settings, harness.users[user]["id"])
    assert set(value) == SLICES
    assert all(isinstance(item, str) and re.fullmatch(r"[a-f0-9]{64}", item) for item in value.values())
    return value


def changed(before, after):
    return {key for key in SLICES if before[key] != after[key]}


class StreamRequest:
    """保持实际会话cookie，仅用有界探针控制浏览器断连时点。"""

    def __init__(self, harness, user="alice"):
        self.app = harness.app
        self.cookies = {COOKIE_NAME: harness.clients[user].cookies.get(COOKIE_NAME)}
        self.disconnected = False
        self.disconnection_checks = 0

    async def is_disconnected(self):
        self.disconnection_checks += 1
        assert self.disconnection_checks < 40, "Event stream is busy-looping without a bounded pause"
        return self.disconnected


def parse_event(frame):
    if isinstance(frame, bytes):
        frame = frame.decode("utf-8")
    lines = frame.splitlines()
    names = [line.split(":", 1)[1].strip() for line in lines if line.startswith("event:")]
    data = [line.split(":", 1)[1].lstrip() for line in lines if line.startswith("data:")]
    if not data:
        assert any(line.startswith(":") for line in lines), frame
        return "heartbeat", None
    assert len(names) == 1, frame
    return names[0], json.loads("\n".join(data))


def collect(harness, request, user="alice"):
    async def run():
        frames = []
        async for frame in events.stream(request, harness.users[user]):
            frames.append(parse_event(frame))
            assert len(frames) < 20, "A stable stream must not repeatedly emit data"
        return frames
    return asyncio.run(run())


def finite_clock(monkeypatch, request, *, stop_after=5, on_pause=None):
    state = SimpleNamespace(now=0.0, pauses=[])
    monkeypatch.setattr(events, "POLL_SECONDS", 1)
    monkeypatch.setattr(events, "HEARTBEAT_SECONDS", 2)
    # Patch only this module's clock, not asyncio/TestClient's process-wide clock.
    monkeypatch.setattr(events, "time", SimpleNamespace(monotonic=lambda: state.now, time=events.time.time))

    async def pause(seconds):
        assert seconds > 0, "A connected event stream must yield before checking again"
        state.pauses.append(seconds)
        assert len(state.pauses) <= stop_after, "Disconnected stream must stop polling"
        state.now += seconds
        if on_pause:
            on_pause(len(state.pauses))
        if len(state.pauses) >= stop_after:
            request.disconnected = True

    monkeypatch.setattr(events, "_pause", pause)
    return state


def test_event_versions_are_stable_private_owner_scoped_and_read_only(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    setup_user(harness)
    setup_user(harness, "bob")
    recorded_job(harness)
    before = dump(harness.settings.database_path)
    first = versions(harness)
    assert versions(harness) == versions(harness) == first
    assert versions(harness, "bob") != first
    serialized = json.dumps(first)
    assert not any(secret in serialized for secret in (
        ALICE_KEY, BOB_KEY, ENV_KEY, PRIVATE_TEXT, PROVIDER_AUDIT, "model.fixture.invalid",
    ))
    assert dump(harness.settings.database_path) == before and not harness.calls


def test_saving_personal_configuration_changes_only_configuration_and_overview_slices(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    before = versions(harness)
    setup_user(harness, daily_requests=7)
    after = versions(harness)
    assert changed(before, after) == {"overview", "config"}
    assert not harness.calls


def test_other_owners_configuration_calls_and_session_edits_produce_no_own_version_change(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    setup_user(harness)
    before = versions(harness)
    setup_user(harness, "bob", daily_requests=9)
    recorded_job(harness, user="bob")
    token = harness.clients["bob"].cookies.get(COOKIE_NAME)
    with connect(harness.settings.database_path) as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (session_hash(token),))
    assert versions(harness) == before
    assert not harness.calls


def test_only_task_slice_changes_for_progress_with_no_status_budget_or_usage_change(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    job = recorded_job(harness, scope="private", status="queued", ledger_status="reserved")
    before = versions(harness)
    with connect(harness.settings.database_path) as db:
        db.execute("UPDATE analysis_jobs SET data=json_set(data,'$.analysis_stage','preparing_material') WHERE id=?", (job,))
    assert changed(before, versions(harness)) == {"tasks"}


def test_token_usage_change_updates_tasks_and_usage_without_invalidating_configuration(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    job = recorded_job(harness)
    before = versions(harness)
    with connect(harness.settings.database_path) as db:
        db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=?",
                   (json.dumps({"usage": {"input_tokens": 20, "output_tokens": 30}}), job))
    assert changed(before, versions(harness)) == {"tasks", "usage"}


def test_utc_day_rollover_updates_overview_and_usage_without_changing_config_or_tasks(harness, monkeypatch):
    clock = {"now": "2026-12-15T23:59:59+00:00"}
    monkeypatch.setattr(service, "stamp", lambda: clock["now"])
    before = versions(harness)
    snapshot = dump(harness.settings.database_path)
    clock["now"] = "2026-12-16T00:00:00+00:00"
    assert changed(before, versions(harness)) == {"overview", "usage"}
    assert dump(harness.settings.database_path) == snapshot and not harness.calls


def test_events_http_requires_session_and_exposes_a_nonbuffered_sse_response(harness, monkeypatch):
    seen_users = []

    async def finite_stream(request, user):
        seen_users.append(user["id"])
        yield "event: change\ndata: " + json.dumps({key: "fixture-version" for key in SLICES}) + "\n\n"

    monkeypatch.setattr(events, "stream", finite_stream)
    with TestClient(harness.app) as guest:
        assert guest.get(BASE + "/events").status_code == 401
    response = harness.clients["alice"].get(BASE + "/events")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    cache = response.headers.get("cache-control", "")
    assert "no-cache" in cache or "no-store" in cache
    assert response.headers.get("x-accel-buffering") == "no"
    assert parse_event(response.text)[0] == "change"
    assert seen_users == [harness.users["alice"]["id"]]
    assert not harness.calls


def test_unchanged_stream_emits_initial_versions_then_only_comment_heartbeats(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    request = StreamRequest(harness)
    clock = finite_clock(monkeypatch, request)
    before = dump(harness.settings.database_path)
    frames = collect(harness, request)
    data = [(name, payload) for name, payload in frames if name != "heartbeat"]
    assert data == [("change", versions(harness))]
    assert any(name == "heartbeat" for name, _ in frames)
    assert len(clock.pauses) == 5
    assert dump(harness.settings.database_path) == before and not harness.calls


def test_unrelated_owner_change_does_not_emit_data_on_an_existing_stream(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    request = StreamRequest(harness)

    def edit_bob(tick):
        if tick == 1:
            recorded_job(harness, user="bob", scope="private")

    finite_clock(monkeypatch, request, on_pause=edit_bob)
    frames = collect(harness, request)
    assert [name for name, _ in frames if name != "heartbeat"] == ["change"]
    assert not harness.calls


def test_relevant_change_emits_one_additional_version_event_without_raw_content(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    request = StreamRequest(harness)

    def edit_own_task(tick):
        if tick == 1:
            recorded_job(harness, scope="private", status="queued", ledger_status="reserved")

    finite_clock(monkeypatch, request, on_pause=edit_own_task)
    frames = collect(harness, request)
    data = [payload for name, payload in frames if name == "change"]
    assert len(data) == 2 and changed(data[0], data[1]) == {"overview", "tasks", "usage"}
    assert all(set(payload) == SLICES for payload in data)
    text = json.dumps(frames)
    assert not any(secret in text for secret in (ALICE_KEY, BOB_KEY, ENV_KEY, PRIVATE_TEXT, PROVIDER_AUDIT, "model.fixture.invalid"))
    assert not harness.calls


@pytest.mark.parametrize("action", ["revoke", "expire"])
def test_session_revocation_or_expiry_ends_original_stream_even_if_owner_has_another_session(harness, monkeypatch, action):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    request = StreamRequest(harness)
    token_hash = session_hash(request.cookies[COOKIE_NAME])
    with connect(harness.settings.database_path) as db:
        db.execute("INSERT INTO sessions VALUES(?,?,?)", (
            session_hash("fixture-another-alice-session"), harness.users["alice"]["id"], 4102444800,
        ))

    def invalidate_original(tick):
        if tick != 1:
            return
        with connect(harness.settings.database_path) as db:
            if action == "revoke":
                db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
            else:
                db.execute("UPDATE sessions SET expires_at=0 WHERE token_hash=?", (token_hash,))

    clock = finite_clock(monkeypatch, request, on_pause=invalidate_original)
    frames = collect(harness, request)
    assert [(name, payload) for name, payload in frames if name != "heartbeat"] == [
        ("change", frames[0][1]), ("auth_expired", {}),
    ]
    assert len(clock.pauses) == 1 and not harness.calls


def test_an_already_disconnected_stream_does_not_compute_versions_or_poll(harness, monkeypatch):
    request = StreamRequest(harness)
    request.disconnected = True
    monkeypatch.setattr(events, "versions", lambda *args: pytest.fail("Disconnected stream must not query another snapshot"))

    async def forbidden_pause(seconds):
        pytest.fail("Disconnected stream must not wait or loop")

    monkeypatch.setattr(events, "_pause", forbidden_pause)
    assert collect(harness, request) == []
    assert not harness.calls


def test_cancelling_a_waiting_stream_stops_it_without_swallowing_cancellation(harness, monkeypatch):
    request = StreamRequest(harness)
    before = dump(harness.settings.database_path)

    async def scenario():
        entered = asyncio.Event()
        gate = asyncio.Event()

        async def blocking_pause(seconds):
            assert seconds > 0
            entered.set()
            await gate.wait()

        monkeypatch.setattr(events, "_pause", blocking_pause)
        iterator = events.stream(request, harness.users["alice"])
        assert parse_event(await iterator.__anext__())[0] == "change"
        pending = asyncio.create_task(iterator.__anext__())
        await asyncio.wait_for(entered.wait(), timeout=1)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        await iterator.aclose()

    asyncio.run(scenario())
    assert dump(harness.settings.database_path) == before and not harness.calls


def track_monitors(monkeypatch):
    """保留只读连接引用，验证lease退出确实关闭而非仅丢失对象引用。"""
    monitors = []
    original = events._ChangeMonitor

    class TrackedMonitor(original):
        def __init__(self, path):
            super().__init__(path)
            self.close_calls = 0
            self.connection_before_close = None
            monitors.append(self)

        def close(self):
            self.close_calls += 1
            self.connection_before_close = self.connection
            super().close()

    monkeypatch.setattr(events, "_ChangeMonitor", TrackedMonitor)
    return monitors


def assert_monitors_closed(monitors, count):
    assert len(monitors) == count
    for monitor in monitors:
        assert monitor.closed and monitor.connection is None and monitor.close_calls == 1
        assert monitor.connection_before_close is not None
        with pytest.raises(sqlite3.ProgrammingError):
            monitor.connection_before_close.execute("SELECT 1")


def test_stream_lease_ends_before_disconnect_and_closes_its_read_only_monitor(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    monkeypatch.setattr(events, "MAX_STREAM_SECONDS", 3)
    recorded_job(harness, scope="private", status="queued", ledger_status="reserved")
    request = StreamRequest(harness)
    monitors = track_monitors(monkeypatch)
    clock = finite_clock(monkeypatch, request, stop_after=10)
    before = dump(harness.settings.database_path)
    pending = len(harness.executor.pending)
    frames = collect(harness, request)
    assert not request.disconnected and clock.now == 3 and len(clock.pauses) == 3
    assert frames == [("change", versions(harness)), ("heartbeat", None)]
    assert_monitors_closed(monitors, 1)
    assert dump(harness.settings.database_path) == before
    assert not harness.calls and len(harness.executor.pending) == pending


def test_native_reconnection_after_lease_repeats_same_versions_without_new_business_work(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    monkeypatch.setattr(events, "MAX_STREAM_SECONDS", 3)
    recorded_job(harness)
    monitors = track_monitors(monkeypatch)
    before = dump(harness.settings.database_path)
    pending = len(harness.executor.pending)
    initial_versions = []
    for _ in range(2):
        request = StreamRequest(harness)
        clock = finite_clock(monkeypatch, request, stop_after=10)
        frames = collect(harness, request)
        assert not request.disconnected and clock.now == 3 and len(clock.pauses) == 3
        changes = [payload for name, payload in frames if name == "change"]
        assert len(changes) == 1 and all(name in {"change", "heartbeat"} for name, _ in frames)
        initial_versions.append(changes[0])
    assert initial_versions[0] == initial_versions[1] == versions(harness)
    assert_monitors_closed(monitors, 2)
    assert dump(harness.settings.database_path) == before
    assert not harness.calls and len(harness.executor.pending) == pending
