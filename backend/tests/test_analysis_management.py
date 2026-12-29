"""个人模型配置与任务管理的离线验收。

所有账户、材料和返回值均为隔离样例。测试刻意拦截外网与真实模型，
关注权限、预算、状态竞争及持久化，不把样例内容当作真实论文质量验收。
"""

import hashlib
import json
import sqlite3
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.analysis import automatic, materials, provider, service
from app.db import connect
from app.main import create_app
from app.papers import enrichment
from app.security import hash_password
from app.settings import Settings
from app.sources import scheduler, service as source_service
from test_analysis_automatic import put_paper


BASE = "/api/v1/analysis/manage"
PAPER_ID = "2611.81000"
PASSWORD = "fixture-personal-management-password"
ENV_KEY = "fixture-maintainer-env-key-never-return"
ALICE_KEY = "fixture-alice-api-key-never-return"
BOB_KEY = "fixture-bob-api-key-never-return"
PRIVATE_TEXT = "PRIVATE-EXCERPT-NOT-A-TASK-LIST-OR-OTHER-ACCOUNT-INPUT"
PROVIDER_AUDIT = "PRIVATE-PROVIDER-ENVELOPE-NOT-A-MANAGEMENT-RESULT"
BODY_MARKER = "COMPLETE-ACQUIRED-BODY-NOT-THE-ABSTRACT"


class HeldExecutor:
    """API 可以排队；测试明确执行后才会运行离线任务。"""

    def __init__(self):
        self.pending = []

    def submit(self, function, *args, **kwargs):
        future = Future()
        self.pending.append((function, args, kwargs, future))
        return future

    def run_all(self):
        for _ in range(40):
            if not self.pending:
                return
            function, args, kwargs, future = self.pending.pop(0)
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result(function(*args, **kwargs))
                except BaseException as error:
                    future.set_exception(error)
                    raise
        raise AssertionError("Managed execution unexpectedly scheduled unbounded work")

    def shutdown(self, **kwargs):
        for _, _, _, future in self.pending:
            future.cancel()
        self.pending.clear()


def full_material(identifier=PAPER_ID, *, scope="full_text"):
    text = BODY_MARKER + "\n" + "Complete source context for mechanism and evaluation. " * 60
    blocks = [{"id": "pdf-page-2", "text": text, "label": "PDF page 2", "page": 2,
               "url": f"https://arxiv.org/pdf/{identifier}v1#page=2"}]
    if scope == "abstract":
        blocks = [{"id": "abstract", "text": "Complete original abstract about the fixture task.",
                   "label": "Original abstract", "url": f"https://arxiv.org/abs/{identifier}"}]
    return {"title": "Synthetic personal-analysis paper " + identifier,
            "authors": ["Fixture Author"], "scope": scope, "blocks": blocks,
            "source_hash": hashlib.sha256(json.dumps(blocks, sort_keys=True).encode()).hexdigest(),
            "paper_version": identifier + "v1", "abstract_is_excerpt": False,
            "metadata": {"source_url": blocks[0]["url"].split("#")[0],
                         "format": "pdf" if scope == "full_text" else "abstract", "coverage": scope,
                         "fallback_reason": None if scope == "full_text" else "access_denied",
                         "parser_version": "management-fixture-v1"}}


def generated_content(request):
    ids = [request["source_units"][0]["id"]] if request.get("source_units") else []
    return {"sections": {
        key: {"text_zh": "作者围绕给定问题介绍研究目标、方法机制及所报告的实验结果。未提供的信息保留未知。",
              "text_en": "The authors explain the stated problem, method mechanism and reported evaluation. Unreported information remains unknown.",
              "source_ids": list(ids)}
        for key in service.FIELDS}}


def _login(client, username):
    response = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()["user"]


@pytest.fixture
def harness(tmp_path, monkeypatch):
    for module in (scheduler, automatic):
        monkeypatch.setattr(module.Scheduler, "start", lambda self: None)
        monkeypatch.setattr(module.Scheduler, "stop", lambda self: None)
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("No live model transport"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No live material download"))
    monkeypatch.setattr(source_service, "fetch", lambda *args: pytest.fail("No live metadata collection"))
    monkeypatch.setattr(enrichment, "fetch_json", lambda *args: pytest.fail("No live bibliography query"))
    monkeypatch.setenv("ANALYSIS_THINKING", "true")
    monkeypatch.setenv("ANALYSIS_JSON_MODE", "prompt")
    settings = Settings(tmp_path / "management.sqlite3", "fixture-maintainer", PASSWORD,
                        analysis_enabled=False, analysis_api_base_url="https://model.fixture.invalid/v1",
                        analysis_api_key=ENV_KEY, analysis_model="fixture-managed-model",
                        analysis_timeout_seconds=900, analysis_daily_requests=30,
                        analysis_max_chars=None, analysis_max_output_tokens=None,
                        analysis_stream=True)
    app = create_app(settings)
    with TestClient(app) as primary:
        with connect(settings.database_path) as db:
            db.execute("UPDATE papers SET data=json_set(data,'$.abstract','')")
            for username, role in (("alice", "user"), ("bob", "user"), ("other-admin", "admin")):
                db.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                           (username, hash_password(PASSWORD), role))
            # A previously configured account has already completed the explicit
            # environment-to-personal migration before this management session.
            db.execute('INSERT INTO analysis_user_config VALUES(?,?,?,?,?)',
                       (1, 1, json.dumps({'api_base_url': settings.analysis_api_base_url,
                        'model': settings.analysis_model, 'daily_requests': 30, 'enabled': False,
                        'timeout_seconds': 900, 'thinking': True, 'json_mode': 'prompt', 'stream': True}),
                        ENV_KEY, service.stamp()))
        put_paper(settings.database_path, PAPER_ID, title="Synthetic personal-analysis paper " + PAPER_ID)
        app.state.analysis_executor.shutdown(wait=True)
        executor = HeldExecutor()
        app.state.analysis_executor = executor
        state = SimpleNamespace(settings=settings, app=app, primary=primary, executor=executor,
                                clients={}, users={}, material={PAPER_ID: full_material()}, calls=[],
                                response_factory=None)
        state.users["fixture-maintainer"] = _login(primary, "fixture-maintainer")
        state.clients["fixture-maintainer"] = primary
        for username in ("alice", "bob", "other-admin"):
            value = TestClient(app)
            state.clients[username] = value
            state.users[username] = _login(value, username)

        original_select = materials.select

        def select(config, paper):
            if paper["id"] in state.material:
                return deepcopy(state.material[paper["id"]])
            return original_select(config, paper)

        def generate(config, request, language):
            state.calls.append({"settings": config, "request": deepcopy(request), "language": language})
            if state.response_factory:
                return state.response_factory(config, request, language)
            return {"content": generated_content(request), "usage": {"input_tokens": 100, "output_tokens": 40},
                    "raw_response": {"audit": PROVIDER_AUDIT}}

        monkeypatch.setattr(materials, "select", select)
        monkeypatch.setattr(materials, "prepare", select)
        monkeypatch.setattr(materials, "preparation_due", lambda *args: False)
        monkeypatch.setattr(service, "generate", generate)
        yield state
        for username, value in state.clients.items():
            if username != "fixture-maintainer":
                value.close()


def config(harness, user="alice"):
    response = harness.clients[user].get(BASE + "/config")
    assert response.status_code == 200, response.text
    return response.json()


def save(harness, user="alice", **changes):
    current = config(harness, user)
    saved = current["config"]
    body = {"expected_revision": current["revision"],
            "api_base_url": saved.get("api_base_url") or "https://model.fixture.invalid/v1",
            "model": saved.get("model") or "fixture-managed-model",
            "daily_requests": saved["daily_requests"], "thinking": True,
            "stream": True, "timeout_seconds": 900, "json_mode": "prompt",
            "max_output_tokens": None, "read_paper_figures": False}
    body.update(changes)
    response = harness.clients[user].put(BASE + "/config", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def setup_user(harness, user="alice", **changes):
    return save(harness, user, api_key=ALICE_KEY if user == "alice" else BOB_KEY,
                model="fixture-" + user + "-model", **changes)


def preview(harness, user="alice", *, action="generate", scope="personal", paper_id=PAPER_ID, job_id=None):
    body = {"scope": scope, "action": action}
    if job_id:
        body["job_id"] = job_id
    else:
        body["paper_id"] = paper_id
    response = harness.clients[user].post(BASE + "/actions/preview", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def confirm(harness, value, user="alice"):
    response = harness.clients[user].post(BASE + "/actions/confirm", json={"preview_digest": value["digest"]})
    assert response.status_code in (200, 202), response.text
    return response.json()


def submit(harness, user="alice", *, paper_id=PAPER_ID, job_id=None):
    value = preview(harness, user, action="regenerate" if job_id else "generate", paper_id=paper_id, job_id=job_id)
    assert value["allowed"], value
    assert value["estimated_calls"] == 1
    return confirm(harness, value, user)["job"]


def drive(harness):
    from app.analysis import management
    harness.executor.run_all()
    management.process_pending(harness.settings, limit=20)
    harness.executor.run_all()


def detail(harness, identifier, user="alice", scope="personal"):
    response = harness.clients[user].get(f"{BASE}/tasks/{scope}/{identifier}")
    assert response.status_code == 200, response.text
    return response.json()


def listing(harness, user="alice", **params):
    response = harness.clients[user].get(BASE + "/tasks", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def usage(harness, user="alice", **params):
    response = harness.clients[user].get(BASE + "/usage", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def dump(path):
    with connect(path) as db:
        return "\n".join(db.iterdump())


def new_paper(harness, identifier, title):
    put_paper(harness.settings.database_path, identifier, title=title)
    harness.material[identifier] = full_material(identifier)
    return identifier


def private_job(harness, user="alice", status="completed", *, tokens=(7, 3)):
    identifier, now = uuid.uuid4().hex, service.stamp()
    data = {"language": "zh", "material_scope": "excerpt", "paper_version": PAPER_ID + "v1",
            "source_hash": "private-fixture-hash", "material_is_excerpt": True, "model": "private-" + user}
    result = {"material_blocks": [{"id": "excerpt", "text": PRIVATE_TEXT}],
              "usage": {"input_tokens": tokens[0], "output_tokens": tokens[1]}}
    with connect(harness.settings.database_path) as db:
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (identifier, harness.users[user]["id"], PAPER_ID, "fixture-private-" + identifier,
                    status, json.dumps(data), now, now, json.dumps(result) if status == "completed" else None, None))
        db.execute("INSERT INTO analysis_call_reservations VALUES(?,?,?,?,?,?,?)",
                   (uuid.uuid4().hex, "private", identifier, "0", now[:10],
                    "reserved" if status in ("queued", "budget_wait") else status, now))
    return identifier


def test_management_requires_sign_in_and_uses_only_each_saved_profile(harness):
    guest = TestClient(harness.app)
    try:
        for suffix in ("/config", "/tasks", "/usage", "/papers"):
            assert guest.get(BASE + suffix).status_code == 401
        assert guest.post(BASE + "/actions/preview", json={}).status_code == 401
    finally:
        guest.close()
    maintainer = config(harness, "fixture-maintainer")
    assert maintainer["config"]["has_api_key"] and maintainer["config"]["key_source"] == "ui"
    assert not maintainer["config"]["enabled"]
    assert maintainer["budget"]["limit"] == 30
    for user in ("alice", "bob", "other-admin"):
        value = config(harness, user)
        assert value["can_configure"] and value["config"] is not None
        assert not value["config"]["has_api_key"], user
        assert value["config"]["key_source"] == "none"
        assert ENV_KEY not in json.dumps(value)


def test_profile_save_is_personal_hot_and_does_not_enable_automation(harness):
    first = config(harness)
    saved = setup_user(harness, daily_requests=7, timeout_seconds=1200, thinking=False)
    assert saved["revision"] > first["revision"]
    assert saved["config"]["model"] == "fixture-alice-model"
    assert saved["config"]["daily_requests"] == 7
    assert saved["config"]["timeout_seconds"] == 1200
    assert saved["config"]["thinking"] is False
    assert not saved["config"]["enabled"] and saved["config"]["has_api_key"]
    assert saved["budget"]["limit"] == 7
    assert ALICE_KEY not in json.dumps(saved) and ENV_KEY not in json.dumps(saved)
    assert not config(harness, "bob")["config"]["has_api_key"]
    assert config(harness, "fixture-maintainer")["config"]["key_source"] == "ui"
    assert harness.app.state.settings.analysis_enabled is False
    assert not harness.calls


def test_saved_profile_survives_new_application_instance_without_key_echo(harness):
    setup_user(harness, daily_requests=11, stream=False)
    with TestClient(create_app(harness.settings)) as restarted:
        _login(restarted, "alice")
        response = restarted.get(BASE + "/config")
        assert response.status_code == 200
        value = response.json()
        assert value["config"]["daily_requests"] == 11
        assert value["config"]["stream"] is False and value["config"]["has_api_key"]
        assert value["config"]["model"] == "fixture-alice-model"
        assert ALICE_KEY not in response.text and ENV_KEY not in response.text
    assert not harness.calls


def test_blank_key_retains_own_secret_and_explicit_clear_stops_inheritance(harness):
    setup_user(harness)
    retained = save(harness, api_key="", daily_requests=4)
    assert retained["config"]["has_api_key"]
    cleared = save(harness, api_key="", clear_api_key=True)
    assert not cleared["config"]["has_api_key"]
    assert not preview(harness)["allowed"]
    assert not save(harness, "fixture-maintainer", api_key="", clear_api_key=True)["config"]["has_api_key"]
    assert not config(harness, "fixture-maintainer")["config"]["has_api_key"]
    assert not harness.calls


def test_stale_profile_save_is_rejected_without_overwriting_current_profile(harness):
    setup_user(harness)
    prior = config(harness)
    save(harness, daily_requests=8)
    response = harness.clients["alice"].put(BASE + "/config", json={
        "expected_revision": prior["revision"], "api_base_url": "https://model.fixture.invalid/v1",
        "model": "stale-model", "api_key": BOB_KEY, "daily_requests": 40,
        "thinking": True, "stream": True, "timeout_seconds": 900,
        "json_mode": "prompt", "max_output_tokens": None})
    assert response.status_code == 409
    assert config(harness)["config"]["daily_requests"] == 8
    assert config(harness)["config"]["model"] == "fixture-alice-model"
    assert ALICE_KEY not in response.text and BOB_KEY not in response.text


@pytest.mark.parametrize("changes", [
    {"daily_requests": 0}, {"daily_requests": 1001}, {"daily_requests": True},
    {"timeout_seconds": 4}, {"timeout_seconds": 3601},
    {"api_base_url": "https://user:private@model.fixture.invalid/v1"},
    {"json_mode": "unsupported"}, {"api_key": {"secret": ALICE_KEY}},
])
def test_invalid_profile_has_fixed_errors_without_secrets_or_model_calls(harness, changes):
    current = config(harness)
    body = {"expected_revision": current["revision"], "api_base_url": "https://model.fixture.invalid/v1",
            "model": "fixture-model", "api_key": ALICE_KEY, "daily_requests": 30,
            "thinking": True, "stream": True, "timeout_seconds": 900,
            "json_mode": "prompt", "max_output_tokens": None, **changes}
    before = dump(harness.settings.database_path)
    response = harness.clients["alice"].put(BASE + "/config", json=body)
    assert response.status_code in (400, 422), response.text
    assert ALICE_KEY not in response.text and ENV_KEY not in response.text
    assert "private@" not in response.text
    assert dump(harness.settings.database_path) == before
    assert not harness.calls


def test_personal_automation_toggle_is_independent_of_save_and_other_accounts(harness):
    setup_user(harness)
    value = config(harness)
    enabled = harness.clients["alice"].post(BASE + "/automation", json={"enabled": True, "expected_revision": value["revision"]})
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["config"]["enabled"]
    save(harness, daily_requests=5)
    assert config(harness)["config"]["enabled"]
    assert not config(harness, "bob")["config"]["enabled"]
    disabled = harness.clients["alice"].post(BASE + "/automation", json={"enabled": False})
    assert disabled.status_code == 200 and not disabled.json()["config"]["enabled"]
    assert config(harness)["config"]["daily_requests"] == 5
    assert harness.app.state.settings.analysis_enabled is False
    assert not harness.calls


@pytest.mark.parametrize("initial_enabled,final_enabled", [(False, True), (True, False)])
def test_switch_edit_after_manual_confirmation_keeps_the_authorized_execution(harness, initial_enabled, final_enabled):
    setup_user(harness)
    if initial_enabled:
        enabled = harness.clients["alice"].post(BASE + "/automation", json={"enabled": True})
        assert enabled.status_code == 200, enabled.text
    task = submit(harness)
    updated = harness.clients["alice"].post(BASE + "/automation", json={"enabled": final_enabled})
    assert updated.status_code == 200, updated.text
    assert updated.json()["config"]["enabled"] is final_enabled
    # The switch schedules future discovery; it does not revoke an already
    # confirmed manual request or change that request's model/API options.
    drive(harness)
    item = detail(harness, task["id"])
    assert item["status"] == "completed" and item["error_code"] is None
    assert len(harness.calls) == 1
    assert harness.calls[0]["settings"].analysis_api_key == ALICE_KEY
    assert config(harness)["config"]["enabled"] is final_enabled
    assert harness.app.state.settings.analysis_enabled is False


def test_generate_preview_is_read_only_and_confirm_is_idempotent(harness):
    setup_user(harness)
    before = dump(harness.settings.database_path)
    value = preview(harness)
    assert value["allowed"] and value["estimated_calls"] == 1 and value["expires_at"]
    assert dump(harness.settings.database_path) == before
    assert not harness.calls
    first = confirm(harness, value)
    second = confirm(harness, value)
    assert first["job"]["id"] == second["job"]["id"]
    assert second["duplicate"]
    assert listing(harness, scope="personal")["total"] == 1
    assert not harness.calls
    drive(harness)
    assert len(harness.calls) == 1
    assert detail(harness, first["job"]["id"])["status"] == "completed"


@pytest.mark.parametrize("control_status,reading_status", [
    ("queued", "queued"), ("preparing", "running"), ("budget_wait", "budget_wait"),
])
def test_reading_projects_owned_pending_control_before_an_actual_job_exists(harness, control_status, reading_status):
    setup_user(harness)
    task = submit(harness)
    with connect(harness.settings.database_path) as db:
        assert not db.execute("SELECT 1 FROM paper_analysis_jobs WHERE id=?", (task["id"],)).fetchone()
        # These are the three unsent lifecycle states before an actual model
        # job is created; reading must expose their safe progress projection.
        db.execute("UPDATE analysis_managed_tasks SET status=? WHERE id=?", (control_status, task["id"]))
    before = dump(harness.settings.database_path)
    for language in ("zh", "en", "zh", "en"):
        response = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}?language={language}")
        assert response.status_code == 200
        value = response.json()
        assert value["status"] == reading_status
        job = value["analysis"]
        assert job["id"] == task["id"] and job["paper_id"] == PAPER_ID
        assert job["status"] == reading_status and job["language"] == language
        assert job["analysis_stage"] == "preparing_material" and job["result"] is None
        assert job["api_progress"] == {"completed": 0, "total": 1}
        assert ALICE_KEY not in response.text and ENV_KEY not in response.text
    assert dump(harness.settings.database_path) == before
    assert not harness.calls


def test_cancelled_unsent_reading_stays_owner_isolated_and_reads_add_no_calls(harness):
    setup_user(harness)
    task = submit(harness)
    cancelled = confirm(harness, preview(harness, action="cancel", job_id=task["id"]))
    assert cancelled["job"]["status"] == "cancelled"
    with connect(harness.settings.database_path) as db:
        assert not db.execute("SELECT 1 FROM paper_analysis_jobs WHERE id=?", (task["id"],)).fetchone()
    before = dump(harness.settings.database_path)
    guest = TestClient(harness.app)
    try:
        for language in ("zh", "en", "zh", "en"):
            response = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}?language={language}")
            assert response.status_code == 200
            value = response.json()
            assert value["status"] == value["analysis"]["status"] == "cancelled"
            assert value["analysis"]["id"] == task["id"]
            assert value["analysis"]["language"] == language and value["analysis"]["result"] is None
            for client in (guest, harness.clients["bob"], harness.clients["other-admin"], harness.primary):
                hidden = client.get(f"/api/v1/analysis/reading/{PAPER_ID}?language={language}")
                assert hidden.status_code == 200
                assert task["id"] not in hidden.text
                assert ALICE_KEY not in hidden.text
    finally:
        guest.close()
    assert dump(harness.settings.database_path) == before
    assert not harness.calls and config(harness)["budget"]["used"] == 0


@pytest.mark.parametrize("change", ["profile", "paper", "tamper", "different_owner"])
def test_confirmation_binds_preview_to_owner_configuration_and_material(harness, change):
    setup_user(harness)
    setup_user(harness, "bob")
    value = preview(harness)
    user = "alice"
    if change == "profile":
        save(harness, model="changed-after-preview")
    elif change == "paper":
        with connect(harness.settings.database_path) as db:
            db.execute("UPDATE papers SET data=json_set(data,'$.source_version',?) WHERE id=?", (PAPER_ID + "v2", PAPER_ID))
    elif change == "tamper":
        value["digest"] = value["digest"][:-1] + ("a" if value["digest"][-1] != "a" else "b")
    else:
        user = "bob"
    response = harness.clients[user].post(BASE + "/actions/confirm", json={"preview_digest": value["digest"]})
    assert response.status_code in (400, 403, 409), response.text
    assert listing(harness, scope="personal")["total"] == 0
    assert not harness.calls


def test_concurrent_confirmation_cannot_create_two_chargeable_tasks(harness):
    setup_user(harness)
    value = preview(harness)
    peers = [TestClient(harness.app), TestClient(harness.app)]
    for peer in peers:
        peer.cookies.update(harness.clients["alice"].cookies)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda peer: peer.post(BASE + "/actions/confirm", json={"preview_digest": value["digest"]}), peers))
        assert all(response.status_code in (200, 202) for response in responses), [response.text for response in responses]
        assert len({response.json()["job"]["id"] for response in responses}) == 1
        assert listing(harness, scope="personal")["total"] == 1
        drive(harness)
        assert len(harness.calls) == 1
    finally:
        for peer in peers:
            peer.close()


def test_manual_personal_task_uses_own_key_full_body_and_cached_bilingual_reading(harness):
    setup_user(harness)
    task = submit(harness)
    assert not config(harness)["config"]["enabled"]
    drive(harness)
    assert len(harness.calls) == 1
    called = harness.calls[0]
    assert called["settings"].analysis_api_key == ALICE_KEY
    assert called["settings"].analysis_model == "fixture-alice-model"
    sent = "".join(unit["text"] for unit in called["request"]["source_units"])
    assert sent == "".join(block["text"] for block in harness.material[PAPER_ID]["blocks"])
    assert BODY_MARKER in sent and called["language"] == "zh"
    assert detail(harness, task["id"])["material_scope"] == "full_text"
    assert harness.app.state.settings.analysis_enabled is False
    for language in ("zh", "en", "zh"):
        reading = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}?language={language}")
        assert reading.status_code == 200
        result = reading.json()
        assert result["status"] == "completed"
        assert result["analysis"]["language"] == language
        assert set(result["analysis"]["result"]["sections"]) == set(service.FIELDS)
        assert PROVIDER_AUDIT not in reading.text and ALICE_KEY not in reading.text
    assert len(harness.calls) == 1


def test_fallback_reports_its_actual_complete_abstract_material(harness):
    setup_user(harness)
    harness.material[PAPER_ID] = full_material(scope="abstract")
    task = submit(harness)
    drive(harness)
    assert len(harness.calls) == 1
    assert BODY_MARKER not in json.dumps(harness.calls[0]["request"])
    item = detail(harness, task["id"])
    assert item["status"] == "completed" and item["material_scope"] == "abstract"
    reading = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()
    assert reading["analysis"]["material_metadata"]["coverage"] == "abstract"
    assert reading["analysis"]["material_metadata"]["fallback_reason"] == "access_denied"


def test_personal_tasks_and_reading_are_not_visible_to_other_users_or_guests(harness):
    setup_user(harness)
    task = submit(harness)
    drive(harness)
    for user in ("bob", "other-admin", "fixture-maintainer"):
        assert listing(harness, user, scope="personal")["total"] == 0
        denied = harness.clients[user].get(f"{BASE}/tasks/personal/{task['id']}")
        assert denied.status_code in (403, 404)
        reading = harness.clients[user].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()
        assert not reading.get("analysis") or reading["analysis"]["id"] != task["id"]
        assert usage(harness, user, scope="personal")["requests"] == 0
    guest = TestClient(harness.app)
    try:
        reading = guest.get(f"/api/v1/analysis/reading/{PAPER_ID}").json()
        assert not reading.get("analysis") or reading["analysis"]["id"] != task["id"]
    finally:
        guest.close()
    assert len(harness.calls) == 1


def test_identical_model_and_material_never_share_a_private_cache_or_unique_key(harness):
    # Identical policies make a missing owner predicate observable. Different
    # model names alone could accidentally hide a cross-user cache leak.
    setup_user(harness)
    setup_user(harness, "bob")
    save(harness, model=harness.settings.analysis_model)
    save(harness, "bob", model=harness.settings.analysis_model)
    first = submit(harness)
    drive(harness)
    before_bob = harness.clients["bob"].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()
    assert not before_bob.get("analysis") or before_bob["analysis"]["id"] != first["id"]
    guest = TestClient(harness.app)
    try:
        anonymous = guest.get(f"/api/v1/analysis/reading/{PAPER_ID}").json()
        assert not anonymous.get("analysis") or anonymous["analysis"]["id"] != first["id"]
    finally:
        guest.close()
    second = submit(harness, "bob")
    drive(harness)
    assert first["id"] != second["id"] and len(harness.calls) == 2
    for user, own in (("alice", first), ("bob", second)):
        selected = harness.clients[user].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()
        assert selected["status"] == "completed" and selected["analysis"]["id"] == own["id"]
        assert listing(harness, user, scope="personal")["total"] == 1
        assert config(harness, user)["budget"]["used"] == 1


def test_each_users_quota_is_independent_and_lowering_it_keeps_real_calls(harness):
    setup_user(harness, daily_requests=1)
    setup_user(harness, "bob", daily_requests=1)
    alice = submit(harness)
    bob = submit(harness, "bob")
    drive(harness)
    assert len(harness.calls) == 2
    assert {called["settings"].analysis_api_key for called in harness.calls} == {ALICE_KEY, BOB_KEY}
    assert detail(harness, alice["id"])["status"] == "completed"
    assert detail(harness, bob["id"], "bob")["status"] == "completed"
    assert config(harness)["budget"]["used"] == 1 and config(harness, "bob")["budget"]["used"] == 1
    save(harness, daily_requests=2)
    assert config(harness)["budget"]["used"] == 1 and config(harness)["budget"]["remaining"] == 1
    assert config(harness, "bob")["budget"]["remaining"] == 0


def test_pending_intents_reserve_own_quota_before_material_preparation(harness):
    setup_user(harness, daily_requests=1)
    first = submit(harness)
    pending_usage = usage(harness, scope="personal")
    assert pending_usage["reserved_requests"] == 1 and pending_usage["requests"] == 0
    assert config(harness)["budget"]["used"] == 1
    second_paper = new_paper(harness, "2611.81004", "A second paper must wait for an independent allowance")
    second = submit(harness, paper_id=second_paper)
    assert config(harness)["budget"]["used"] == 1
    drive(harness)
    assert len(harness.calls) == 1
    assert detail(harness, first["id"])["status"] == "completed"
    assert detail(harness, second["id"])["status"] in ("queued", "budget_wait")
    assert usage(harness, scope="personal")["requests"] == 1


def test_lowering_cap_after_two_reservations_still_limits_actual_requests(harness):
    setup_user(harness, daily_requests=2)
    first = submit(harness)
    other_paper = new_paper(harness, "2611.81005", "A reserved task subject to a subsequently lowered cap")
    second = submit(harness, paper_id=other_paper)
    budget = config(harness)["budget"]
    assert budget["used"] == budget["reserved"] == 2
    assert usage(harness, scope="personal")["reserved_requests"] == 2
    assert not harness.calls
    # Save only a lower quota, retaining the exact endpoint/key/model/options.
    # Both old reservations exist, so merely checking new reservations would
    # let them bypass the smaller actual-call ceiling at dispatch time.
    save(harness, daily_requests=1)
    drive(harness)
    items = [detail(harness, task["id"]) for task in (first, second)]
    assert sorted(item["status"] for item in items) == ["budget_wait", "completed"]
    assert all(item["error_code"] is None for item in items)
    assert len(harness.calls) == 1
    measured = usage(harness, scope="personal")
    assert measured["requests"] == measured["reserved_requests"] == 1
    assert config(harness)["budget"]["remaining"] == 0
    drive(harness)
    assert len(harness.calls) == 1
    assert sorted(detail(harness, task["id"])["status"] for task in (first, second)) == ["budget_wait", "completed"]


def test_no_budget_waits_without_recalling_old_success_and_can_be_cancelled(harness):
    setup_user(harness, daily_requests=1)
    first = submit(harness)
    drive(harness)
    saved = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()
    value = preview(harness, action="regenerate", job_id=first["id"])
    assert value["allowed"] and value["budget"]["remaining"] == 0
    second = confirm(harness, value)["job"]
    drive(harness)
    assert len(harness.calls) == 1
    assert detail(harness, second["id"])["status"] in ("queued", "budget_wait")
    current = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()
    assert current["status"] == "completed" and current["analysis"]["result"] == saved["analysis"]["result"]
    cancelled = confirm(harness, preview(harness, action="cancel", job_id=second["id"]))
    assert cancelled["job"]["status"] == "cancelled"
    assert config(harness)["budget"]["used"] == 1
    drive(harness)
    assert len(harness.calls) == 1


def test_regeneration_preserves_last_success_until_new_success_and_old_audit(harness):
    setup_user(harness)
    first = submit(harness)
    drive(harness)
    original = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()["analysis"]
    with connect(harness.settings.database_path) as db:
        old_row = dict(db.execute("SELECT * FROM paper_analysis_jobs WHERE id=?", (first["id"],)).fetchone())
        old_attempts = [dict(row) for row in db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=?", (first["id"],))]
    second = submit(harness, job_id=first["id"])
    pending = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()
    assert pending["status"] == "completed" and pending["analysis"]["id"] == original["id"]
    drive(harness)
    updated = harness.clients["alice"].get(f"/api/v1/analysis/reading/{PAPER_ID}").json()
    assert updated["status"] == "completed" and updated["analysis"]["id"] == second["id"]
    assert len(harness.calls) == 2
    with connect(harness.settings.database_path) as db:
        assert dict(db.execute("SELECT * FROM paper_analysis_jobs WHERE id=?", (first["id"],)).fetchone()) == old_row
        assert [dict(row) for row in db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=?", (first["id"],))] == old_attempts


def test_queued_cancellation_releases_only_unsent_allowance_and_never_calls_model(harness):
    setup_user(harness)
    task = submit(harness)
    with connect(harness.settings.database_path) as db:
        sent_before = [dict(row) for row in db.execute("SELECT * FROM analysis_call_reservations WHERE status<>'reserved'")]
    value = preview(harness, action="cancel", job_id=task["id"])
    assert value["allowed"] and value["estimated_calls"] == 0
    cancelled = confirm(harness, value)
    assert cancelled["job"]["status"] == "cancelled"
    drive(harness)
    assert not harness.calls
    assert detail(harness, task["id"])["status"] == "cancelled"
    assert config(harness)["budget"]["used"] == 0
    with connect(harness.settings.database_path) as db:
        assert [dict(row) for row in db.execute("SELECT * FROM analysis_call_reservations WHERE status NOT IN ('reserved','released','cancelled')")] == sent_before


def test_material_preparation_can_be_cancelled_before_any_model_request(harness, monkeypatch):
    setup_user(harness)
    entered, release = threading.Event(), threading.Event()
    original = materials.prepare
    def prepare(config, paper):
        entered.set()
        assert release.wait(5), "Test did not release material preparation"
        return original(config, paper)
    monkeypatch.setattr(materials, "prepare", prepare)
    task = submit(harness)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(drive, harness)
        try:
            assert entered.wait(5), "Managed task did not prepare its full text"
            item = detail(harness, task["id"])
            assert item["status"] == "preparing" and item["can_cancel"]
            value = preview(harness, action="cancel", job_id=task["id"])
            assert value["allowed"]
            assert confirm(harness, value)["job"]["status"] == "cancelled"
        finally:
            release.set()
        pending.result(timeout=5)
    assert not harness.calls and config(harness)["budget"]["used"] == 0


def test_running_request_rejects_stale_cancel_and_preserves_started_charge(harness):
    setup_user(harness)
    task = submit(harness)
    cancel = preview(harness, action="cancel", job_id=task["id"])
    started, release = threading.Event(), threading.Event()
    def model(config, request, language):
        started.set()
        assert release.wait(5), "Test did not release running model"
        return {"content": generated_content(request), "usage": {"input_tokens": 100, "output_tokens": 40}}
    harness.response_factory = model
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(drive, harness)
        try:
            assert started.wait(5)
            assert detail(harness, task["id"])["status"] == "running"
            assert not detail(harness, task["id"])["can_cancel"]
            assert not preview(harness, action="cancel", job_id=task["id"])["allowed"]
            response = harness.clients["alice"].post(BASE + "/actions/confirm", json={"preview_digest": cancel["digest"]})
            assert response.status_code == 409, response.text
            assert config(harness)["budget"]["used"] == 1
        finally:
            release.set()
        pending.result(timeout=5)
    assert len(harness.calls) == 1 and detail(harness, task["id"])["status"] == "completed"


def test_task_list_filters_before_pagination_and_never_exposes_audit_or_other_users(harness):
    setup_user(harness)
    setup_user(harness, "bob")
    first = submit(harness)
    drive(harness)
    second_paper = new_paper(harness, "2611.81001", "Needle second personal paper")
    second = submit(harness, paper_id=second_paper)
    bob = submit(harness, "bob")
    items = listing(harness, scope="personal", limit=1, offset=0)
    assert items["total"] == 2 and len(items["items"]) == 1 and items["has_more"]
    other = listing(harness, scope="personal", limit=1, offset=1)
    assert other["total"] == 2 and len(other["items"]) == 1 and not other["has_more"]
    assert {row["id"] for row in items["items"] + other["items"]} == {first["id"], second["id"]}
    assert listing(harness, scope="personal", q="Needle")["items"][0]["id"] == second["id"]
    assert listing(harness, scope="personal", status="completed")["items"][0]["id"] == first["id"]
    assert listing(harness, scope="personal", date_to="2000-01-01")["total"] == 0
    assert listing(harness, scope="personal", offset=99)["items"] == []
    text = json.dumps(items) + json.dumps(detail(harness, first["id"]))
    assert ALICE_KEY not in text and BOB_KEY not in text and PROVIDER_AUDIT not in text
    assert bob["id"] not in text and PRIVATE_TEXT not in text


def test_legacy_private_tasks_and_token_usage_are_owner_isolated(harness):
    alice = private_job(harness)
    bob = private_job(harness, "bob", tokens=(99999, 99999))
    own = listing(harness, scope="private")
    assert own["total"] == 1 and own["items"][0]["id"] == alice
    assert PRIVATE_TEXT not in json.dumps(own)
    assert bob not in json.dumps(own)
    for user in ("bob", "other-admin", "fixture-maintainer"):
        assert harness.clients[user].get(f"{BASE}/tasks/private/{alice}").status_code in (403, 404)
    measured = usage(harness, scope="private")
    assert measured["requests"] == 1 and measured["input_tokens"] == 7
    assert measured["output_tokens"] == 3 and measured["total_tokens"] == 10
    assert measured["usage_known_requests"] == 1 and measured["usage_unknown_requests"] == 0
    assert not harness.calls


def test_pending_task_survives_sampling_and_canonical_identity_merge(harness, tmp_path):
    from app.papers import identity, maintenance
    from app.papers.development import prune_abstract_scope

    setup_user(harness)
    alias = "fixture-formal-duplicate-with-pending-analysis"
    with connect(harness.settings.database_path) as db:
        canonical = json.loads(db.execute("SELECT data FROM papers WHERE id=?", (PAPER_ID,)).fetchone()[0])
    put_paper(harness.settings.database_path, alias, title=canonical["title"], arxiv_id=PAPER_ID,
              # An old timestamp makes this a poor ordinary sampling candidate.
              # Its pending reference, rather than its recency, must protect it.
              published_at="2001-01-01", source_version=PAPER_ID + "v1")
    harness.material[alias] = full_material(alias)
    task = submit(harness, paper_id=alias)
    kept, report = maintenance.select_sample(harness.settings.database_path, target=1)
    assert kept == {alias} and report["target"] == 1
    with connect(harness.settings.database_path) as db:
        pending_before = dict(db.execute("SELECT * FROM analysis_managed_tasks WHERE id=?", (task["id"],)).fetchone())
    assert pending_before["status"] == "queued" and not harness.calls

    # Destructive development pruning must refuse the pending foreign key,
    # even with an otherwise consistent recovery snapshot available.
    backup = tmp_path / "pending-analysis-recovery.sqlite3"
    with closing(sqlite3.connect(harness.settings.database_path)) as source, closing(sqlite3.connect(backup)) as saved:
        source.backup(saved)
    before_prune = dump(harness.settings.database_path)
    with pytest.raises(ValueError, match="pending analysis"):
        prune_abstract_scope(harness.settings.database_path, backup_path=backup, apply=True)
    assert dump(harness.settings.database_path) == before_prune

    # Make the existing arXiv record the unambiguous canonical identity. The
    # public deduplication service must migrate every pending task dependency
    # before removing the duplicate; private content never enters task output.
    with connect(harness.settings.database_path) as db:
        db.execute("INSERT INTO library(user_id,paper_id,saved,note,updated_at) VALUES(?,?,?,?,?)",
                   (harness.users["alice"]["id"], PAPER_ID, 1, PRIVATE_TEXT, 1))
    merged = identity.deduplicate(harness.settings.database_path)
    assert any(group["canonical_id"] == PAPER_ID and alias in group["merged_ids"] for group in merged["groups"])
    with connect(harness.settings.database_path) as db:
        pending_after = dict(db.execute("SELECT * FROM analysis_managed_tasks WHERE id=?", (task["id"],)).fetchone())
        assert pending_after == {**pending_before, "paper_id": PAPER_ID, "catalog_paper_id": PAPER_ID}
        assert not db.execute("SELECT 1 FROM papers WHERE id=?", (alias,)).fetchone()
        assert identity.resolve_id(db, alias) == PAPER_ID
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    kept, _ = maintenance.select_sample(harness.settings.database_path, target=1)
    assert kept == {PAPER_ID}
    item = detail(harness, task["id"])
    assert item["paper_id"] == PAPER_ID and item["status"] == "queued"
    assert PRIVATE_TEXT not in json.dumps(item) and not harness.calls


def test_usage_counts_failed_attempts_once_and_marks_missing_provider_usage_unknown(harness):
    setup_user(harness)
    submit(harness)
    drive(harness)
    second_paper = new_paper(harness, "2611.81002", "Invalid format with returned usage")
    harness.response_factory = lambda *args: {"content": {"invalid": True}, "usage": {"input_tokens": 200, "output_tokens": 80}}
    second = submit(harness, paper_id=second_paper)
    drive(harness)
    assert detail(harness, second["id"])["status"] == "failed"
    third_paper = new_paper(harness, "2611.81003", "No returned usage after provider timeout")
    def fail(*args):
        raise provider.ProviderError("provider_timeout")
    harness.response_factory = fail
    third = submit(harness, paper_id=third_paper)
    drive(harness)
    assert detail(harness, third["id"])["status"] == "failed"
    measured = usage(harness, scope="personal")
    assert measured["requests"] == 3
    assert measured["input_tokens"] == 300 and measured["output_tokens"] == 120
    assert measured["total_tokens"] == 420
    assert measured["usage_known_requests"] == 2 and measured["usage_unknown_requests"] == 1
    assert sum(row["requests"] for row in measured["daily"]) == 3
    assert sum(row["total_tokens"] for row in measured["models"]) == 420
    assert measured["timezone"] == "UTC"
    assert config(harness)["budget"]["used"] == 3 and len(harness.calls) == 3
    drive(harness)
    assert len(harness.calls) == 3


def test_reused_no_network_seed_does_not_add_a_request_or_double_count_tokens(harness):
    setup_user(harness)
    task = submit(harness)
    drive(harness)
    with connect(harness.settings.database_path) as db:
        first = dict(db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=?", (task["id"],)).fetchone())
        db.execute("UPDATE paper_analysis_attempts SET request=?,response=? WHERE job_id=?",
                   (json.dumps({"no_network": True}), json.dumps({"reused_no_network": True, "usage": {"input_tokens": 0, "output_tokens": 0}}), task["id"]))
        db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                   (task["id"], 0, 1, first["request"], first["response"], None, "completed", first["created_at"], first["updated_at"]))
    measured = usage(harness, scope="personal")
    assert measured["requests"] == 1 and measured["total_tokens"] == 140
    assert measured["usage_known_requests"] == 1 and measured["usage_unknown_requests"] == 0
    assert len(harness.calls) == 1


@pytest.fixture
def usage_database(tmp_path):
    """小型历史账本可独立验证统计，不依赖任务执行器或模型。"""
    from app.analysis import ownership
    path = tmp_path / "usage-only.sqlite3"
    with connect(path) as db:
        db.executescript("""CREATE TABLE users(id INTEGER PRIMARY KEY);
            INSERT INTO users VALUES(1); INSERT INTO users VALUES(2);
            CREATE TABLE paper_analysis_jobs(id TEXT PRIMARY KEY,status TEXT,data TEXT,result TEXT,created_at TEXT,updated_at TEXT);
            CREATE TABLE analysis_jobs(id TEXT PRIMARY KEY,user_id INTEGER,status TEXT,data TEXT,result TEXT,created_at TEXT,updated_at TEXT);
            CREATE TABLE paper_analysis_attempts(job_id TEXT,part_index INTEGER,attempt_index INTEGER,request TEXT,response TEXT,status TEXT,created_at TEXT,updated_at TEXT);
            CREATE TABLE analysis_call_reservations(id TEXT PRIMARY KEY,owner_type TEXT,job_id TEXT,part_id TEXT,day TEXT,status TEXT,created_at TEXT);""")
        ownership.initialize(db)
    return SimpleNamespace(path=path, base=SimpleNamespace(database_path=path))


def usage_job(fixture, *, user=1, scope="personal", status="completed", measured=None,
              created="2026-12-14T01:00:00+00:00", ledger_status="completed", visibility="personal"):
    identifier = uuid.uuid4().hex
    data = json.dumps({"model": "fixture-recorded-model"})
    result = json.dumps({"usage": measured}) if measured is not None else None
    with connect(fixture.path) as db:
        if scope == "private":
            db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?)", (identifier, user, status, data, result, created, created))
        else:
            db.execute("INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?)", (identifier, status, data, result, created, created))
            db.execute("INSERT INTO analysis_job_owners VALUES(?,?,?)", (identifier, user, visibility))
        if ledger_status:
            db.execute("INSERT INTO analysis_call_reservations VALUES(?,?,?,?,?,?,?)",
                       (uuid.uuid4().hex, "private" if scope == "private" else "public", identifier, "0", created[:10], ledger_status, created))
    return identifier


def usage_attempt(fixture, identifier, *, measured=None, status="completed", index=0,
                  created="2026-12-14T01:00:00+00:00", no_network=False):
    response = {"usage": measured, "raw_response": {"private": PROVIDER_AUDIT}}
    request = {"no_network": no_network, "private": PRIVATE_TEXT}
    with connect(fixture.path) as db:
        db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?)",
                   (identifier, 0, index, json.dumps(request), json.dumps(response), status, created, created))


@pytest.mark.parametrize("measured,incoming,outgoing,total,known", [
    ({"input_tokens": 0, "output_tokens": 0}, 0, 0, 0, True),
    ({"input_tokens": 12, "output_tokens": 3}, 12, 3, 15, True),
    ({"input_tokens": 12}, 12, None, 12, False),
    ({"input_tokens": True, "output_tokens": 3}, None, 3, 3, False),
    ({"input_tokens": -1, "output_tokens": "3"}, None, None, None, False),
    ({"total_tokens": 19}, None, None, 19, False),
    ({}, None, None, None, False),
])
def test_usage_row_distinguishes_zero_partial_invalid_and_unknown_counts(usage_database, measured, incoming, outgoing, total, known):
    from app.analysis import usage as measured_usage
    identifier = usage_job(usage_database, scope="private", measured=measured)
    with connect(usage_database.path) as db:
        row = db.execute("SELECT * FROM analysis_jobs WHERE id=?", (identifier,)).fetchone()
        assert measured_usage.for_job(db, "private", row) == {
            "input_tokens": incoming, "output_tokens": outgoing, "total_tokens": total, "usage_known": known}


def test_usage_attempt_is_authoritative_over_result_totals_and_duplicate_ledgers(usage_database):
    from app.analysis import usage as measured_usage
    identifier = usage_job(usage_database, measured={"input_tokens": 999999, "output_tokens": 999999})
    usage_attempt(usage_database, identifier, measured={"input_tokens": 12, "output_tokens": 3})
    with connect(usage_database.path) as db:
        db.execute("INSERT INTO analysis_call_reservations VALUES(?,?,?,?,?,?,?)",
                   (uuid.uuid4().hex, "public", identifier, "0", "2026-12-13", "completed", "2026-12-13T01:00:00+00:00"))
        job = db.execute("SELECT * FROM paper_analysis_jobs WHERE id=?", (identifier,)).fetchone()
        safe = measured_usage.attempts(db, "personal", job)
        assert len(safe) == 1 and safe[0]["total_tokens"] == 15
        assert PRIVATE_TEXT not in json.dumps(safe) and PROVIDER_AUDIT not in json.dumps(safe)
    result = measured_usage.summary(usage_database.base, 1)
    assert result["requests"] == 1 and result["total_tokens"] == 15
    assert result["usage_known_requests"] == 1 and result["usage_unknown_requests"] == 0


def test_usage_seed_and_not_sent_rows_never_become_real_calls(usage_database):
    from app.analysis import usage as measured_usage
    identifier = usage_job(usage_database, measured={"input_tokens": 900, "output_tokens": 900}, ledger_status="reserved")
    usage_attempt(usage_database, identifier, measured={"input_tokens": 0, "output_tokens": 0}, no_network=True)
    usage_attempt(usage_database, identifier, measured={"input_tokens": 900, "output_tokens": 900}, index=1, status="not_sent")
    result = measured_usage.summary(usage_database.base, 1)
    assert result["requests"] == result["total_tokens"] == result["reserved_requests"] == 0
    with connect(usage_database.path) as db:
        row = db.execute("SELECT * FROM paper_analysis_jobs WHERE id=?", (identifier,)).fetchone()
        assert measured_usage.for_job(db, "personal", row) == {
            "input_tokens": None, "output_tokens": None, "total_tokens": None, "usage_known": False}


def test_usage_reserved_and_released_rows_remain_distinct_from_actual_requests(usage_database):
    from app.analysis import usage as measured_usage
    identifier = usage_job(usage_database, scope="private", status="queued", ledger_status="reserved")
    before = measured_usage.summary(usage_database.base, 1)
    assert before["requests"] == 0 and before["reserved_requests"] == 1
    with connect(usage_database.path) as db:
        row = db.execute("SELECT * FROM analysis_jobs WHERE id=?", (identifier,)).fetchone()
        assert measured_usage.for_job(db, "private", row)["input_tokens"] is None
        db.execute("UPDATE analysis_call_reservations SET status='released' WHERE job_id=?", (identifier,))
    after = measured_usage.summary(usage_database.base, 1)
    assert after["requests"] == after["reserved_requests"] == 0


def test_usage_counts_utc_attempt_dates_and_limits_reservations_by_ledger_day(usage_database):
    from app.analysis import usage as measured_usage
    identifier = usage_job(usage_database, created="2026-12-14T01:00:00+00:00")
    usage_attempt(usage_database, identifier, measured={"input_tokens": 11, "output_tokens": 2},
                  created="2026-12-14T01:30:00+08:00")
    reserved = usage_job(usage_database, scope="private", status="queued", ledger_status="reserved")
    yesterday = measured_usage.summary(usage_database.base, 1, date_from="2026-12-13", date_to="2026-12-13")
    today = measured_usage.summary(usage_database.base, 1, date_from="2026-12-14", date_to="2026-12-14")
    assert yesterday["requests"] == 1 and yesterday["total_tokens"] == 13 and yesterday["reserved_requests"] == 0
    assert today["requests"] == 0 and today["reserved_requests"] == 1
    assert reserved != identifier


def test_usage_ownership_and_scope_do_not_expose_other_accounts(usage_database):
    from app.analysis import usage as measured_usage
    personal = usage_job(usage_database, measured={"input_tokens": 4, "output_tokens": 2}, visibility="shared")
    usage_attempt(usage_database, personal, measured={"input_tokens": 4, "output_tokens": 2})
    usage_job(usage_database, scope="private", measured={"input_tokens": 8, "output_tokens": 3})
    other = usage_job(usage_database, user=2, measured={"input_tokens": 99999, "output_tokens": 99999})
    usage_attempt(usage_database, other, measured={"input_tokens": 99999, "output_tokens": 99999})
    usage_job(usage_database, user=2, scope="private", measured={"input_tokens": 99999, "output_tokens": 99999})
    own = measured_usage.summary(usage_database.base, 1)
    assert own["requests"] == 2 and own["total_tokens"] == 17
    assert measured_usage.summary(usage_database.base, 1, scope="personal")["total_tokens"] == 6
    assert measured_usage.summary(usage_database.base, 1, scope="private")["total_tokens"] == 11
    assert PRIVATE_TEXT not in json.dumps(own) and PROVIDER_AUDIT not in json.dumps(own)


@pytest.mark.parametrize("arguments", [
    {"scope": "public"}, {"scope": "private-other-owner"}, {"date_from": "bad-date"},
    {"date_from": "20261214"},
    {"date_from": "2026-12-15", "date_to": "2026-12-14"},
])
def test_usage_rejects_invalid_scope_and_date_ranges_with_fixed_error(usage_database, arguments):
    from app.analysis import usage as measured_usage
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as caught:
        measured_usage.summary(usage_database.base, 1, **arguments)
    assert caught.value.status_code == 400 and caught.value.detail["code"] == "invalid_management_request"


def test_editorial_scheduler_never_enqueues_catalog_even_with_legacy_switch(harness, monkeypatch):
    from app.analysis import automatic, management
    setup_user(harness)
    assert harness.clients["alice"].post(BASE + "/automation", json={"enabled": True}).status_code == 200
    monkeypatch.setattr(automatic, "enqueue_due", lambda *a, **kw: pytest.fail("unexpected catalog scan"))
    assert not management.needs_work(harness.settings)
    assert management.process_tick(harness.settings) == []
    assert not harness.calls
