"""Reader translation shares the personal ledger; all providers and materials are fixtures."""

import json
import uuid

import pytest

from app.analysis import control_settings, events, ownership, service
from app.db import connect
from app.reader import translation_service
from test_analysis_management import (
    BASE as MANAGE, PAPER_ID, HeldExecutor, config, drive, dump, harness,
    listing, preview, setup_user, submit as submit_analysis, usage,
)
from test_chat import BASE as CHAT, body, chat, create, finish, post_turn


BASE = "/api/v1/reader-translations"
NOW = "2026-12-18T12:00:00+00:00"
OLD = "2026-12-17T12:00:00+00:00"
VERSION = "html-" + "a" * 64
SOURCE = ("First fixture passage about the proposed method.", "Second fixture passage with evaluation.")
EMPTY_GROUPS = {"active": 0, "success": 0, "failed": 0, "other": 0}


@pytest.fixture
def translations(chat, monkeypatch):
    chat.app.state.translation_executor.shutdown(wait=True)
    chat.translation_executor = HeldExecutor()
    chat.app.state.translation_executor = chat.translation_executor
    chat.translation_calls = []
    chat.translation_response = None
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    document = {"format": "html", "version": VERSION, "blocks": [{"text": text} for text in SOURCE]}
    monkeypatch.setattr(translation_service, "_document",
                        lambda db, base, user_id, kind, paper_id, version: ({"id": paper_id}, document))

    def reply(settings, messages):
        chat.translation_calls.append(settings.analysis_owner_id)
        if chat.translation_response is not None:
            return chat.translation_response
        source = json.loads(messages[-1]["content"])
        if "text" in source:
            content = {"text": "离线选段译文"}
        else:
            content = {"translations": [{"page": row["page"], "text": "离线页面译文"}
                                        for row in source["pages"]]}
        return {"content": json.dumps(content), "usage": {"input_tokens": 23, "output_tokens": 17}}

    monkeypatch.setattr(translation_service, "reply", reply)
    return chat


def request(harness, user="alice", *, mode="page", page=1, quote=None, request_id=None):
    return harness.clients[user].post(f"{BASE}/cloud/{PAPER_ID}", json={
        "version": VERSION, "language": "zh", "mode": mode, "page": page, "quote": quote,
        "request_id": request_id or str(uuid.uuid4()),
    })


def submit(harness, user="alice", **value):
    response = request(harness, user, **value)
    assert response.status_code == 202, response.text
    return response.json()


def cancel(harness, job_id, user="alice"):
    response = harness.clients[user].post(f"{BASE}/jobs/{job_id}/cancel")
    assert response.status_code == 200, response.text
    return response.json()


def overview(harness, user="alice"):
    response = harness.clients[user].get(MANAGE + "/overview")
    assert response.status_code == 200, response.text
    return response.json()


def owner_versions(harness, user="alice"):
    return events.versions(harness.settings, harness.users[user]["id"])


def changed(before, after):
    return {key for key in before if before[key] != after[key]}


def test_translation_reservation_blocks_chat_and_analysis_until_unsent_cancel(translations):
    setup_user(translations, daily_requests=1)
    pending = submit(translations)
    assert pending["status"] == "queued"
    assert config(translations)["budget"]["used"] == config(translations)["budget"]["reserved"] == 1
    assert usage(translations, scope="translation")["reserved_requests"] == 1

    conversation = create(translations)
    response = translations.clients["alice"].post(f"{CHAT}/conversations/{conversation['id']}/turns",
                                                   json=body(translations))
    assert response.status_code == 429 and response.json()["detail"]["code"] == "daily_budget_exhausted"
    intent = preview(translations)
    confirmed = translations.clients["alice"].post(MANAGE + "/actions/confirm",
                                                   json={"preview_digest": intent["digest"]})
    assert confirmed.status_code in (200, 202), confirmed.text
    assert confirmed.json()["job"]["status"] == "budget_wait"
    assert not translations.calls and not translations.chat_calls and not translations.translation_calls

    assert cancel(translations, pending["id"])["status"] == "cancelled"
    assert config(translations)["budget"]["used"] == 0
    drive(translations)
    translations.translation_executor.run_all()
    assert len(translations.calls) == 1
    assert not translations.chat_calls and not translations.translation_calls
    assert usage(translations, scope="translation")["requests"] == 0
    assert config(translations)["budget"]["used"] == 1


@pytest.mark.parametrize("occupied_by", ("chat", "analysis"))
def test_other_model_work_blocks_translation_for_only_the_same_account(translations, occupied_by):
    setup_user(translations, daily_requests=1)
    setup_user(translations, "bob", daily_requests=1)
    if occupied_by == "chat":
        post_turn(translations, create(translations)["id"])
    else:
        submit_analysis(translations)
    before = dump(translations.settings.database_path)
    denied = request(translations)
    assert denied.status_code == 429 and denied.json()["detail"]["code"] == "daily_budget_exhausted"
    assert dump(translations.settings.database_path) == before
    assert usage(translations, scope="translation")["reserved_requests"] == 0

    assert submit(translations, "bob")["status"] == "queued"
    translations.translation_executor.run_all()
    assert translations.translation_calls == [translations.users["bob"]["id"]]
    assert usage(translations, scope="translation")["requests"] == 0
    assert usage(translations, "bob", scope="translation")["total_tokens"] == 40
    with connect(translations.settings.database_path) as db:
        assert not any(row["owner_type"] == "translation" for row in ownership.reservations(db))


def test_translation_events_do_not_invalidate_analysis_tasks_or_other_accounts(translations):
    setup_user(translations)
    setup_user(translations, "bob")
    initial, other = owner_versions(translations), owner_versions(translations, "bob")
    request_id = str(uuid.uuid4())
    pending = submit(translations, request_id=request_id)
    queued = owner_versions(translations)
    assert changed(initial, queued) == {"overview", "usage"}
    with connect(translations.settings.database_path) as db:
        db.execute("UPDATE reader_translation_jobs SET status='running' WHERE id=?", (pending["id"],))
    assert owner_versions(translations) == queued
    with connect(translations.settings.database_path) as db:
        db.execute("UPDATE reader_translation_jobs SET status='queued' WHERE id=?", (pending["id"],))
    translations.translation_executor.run_all()
    completed = owner_versions(translations)
    assert changed(queued, completed) == {"overview", "usage"}
    assert owner_versions(translations, "bob") == other
    assert overview(translations)["today"]["analyzed_papers"] == 0
    assert overview(translations)["groups"] == EMPTY_GROUPS
    assert listing(translations)["total"] == 0

    assert submit(translations, request_id=request_id)["id"] == pending["id"]
    assert submit(translations)["status"] == "completed"
    translations.translation_executor.run_all()
    assert len(translations.translation_calls) == 1
    assert owner_versions(translations) == completed

    with connect(translations.settings.database_path) as db:
        db.execute("UPDATE reader_translation_jobs SET text=?,source_text=? WHERE id=?",
                   ("Private fixture translation", "Private fixture original", pending["id"]))
    assert owner_versions(translations) == completed
    with connect(translations.settings.database_path) as db:
        db.execute("UPDATE reader_translation_jobs SET usage=? WHERE id=?",
                   (json.dumps({"input_tokens": 24, "output_tokens": 17}), pending["id"]))
    assert changed(completed, owner_versions(translations)) == {"usage"}
    before = dump(translations.settings.database_path)
    assert usage(translations, scope="translation")["total_tokens"] == 41
    assert dump(translations.settings.database_path) == before


def test_all_usage_counts_known_failed_and_uncertain_translation_calls_once(translations):
    setup_user(translations, daily_requests=8)
    submit(translations)
    translations.translation_executor.run_all()

    # A real send may return unusable output with measurable tokens.
    translations.translation_response = {"content": "{}", "usage": {"input_tokens": 7, "output_tokens": 3}}
    submit(translations, mode="selection", quote=SOURCE[0])
    translations.translation_executor.run_all()

    # Simulate interruption after dispatch as well as an unsent pending task.
    uncertain = submit(translations, mode="selection", page=2, quote=SOURCE[1])
    unsent = submit(translations, page=2)
    owner = translations.users["alice"]["id"]
    effective = control_settings.effective(translations.settings, owner)
    with connect(translations.settings.database_path) as db:
        db.execute("BEGIN IMMEDIATE")
        assert service.reserve_call(db, effective, "translation", uncertain["id"], start=True)
        db.execute("UPDATE reader_translation_jobs SET status='running',sent=1 WHERE id=?", (uncertain["id"],))
    translation_service.interrupt(translations.settings.database_path)
    with connect(translations.settings.database_path) as db:
        actual = {row["job_id"]: row["status"] for row in ownership.reservations(db, owner)}
        assert actual[uncertain["id"]] == "interrupted"
        assert actual[unsent["id"]] == "released"
    translations.translation_executor.run_all()
    assert len(translations.translation_calls) == 2

    submit_analysis(translations)
    drive(translations)
    post_turn(translations, create(translations)["id"])
    finish(translations)

    measured = usage(translations, scope="translation")
    assert measured["requests"] == 3 and measured["reserved_requests"] == 0
    assert measured["usage_known_requests"] == 2 and measured["usage_unknown_requests"] == 1
    assert (measured["input_tokens"], measured["output_tokens"], measured["total_tokens"]) == (30, 20, 50)
    assert measured["daily"] == [{"day": NOW[:10], "requests": 3, "input_tokens": 30,
                                  "output_tokens": 20, "total_tokens": 50,
                                  "usage_known_requests": 2, "usage_unknown_requests": 1}]
    assert measured["models"][0]["model"] == "fixture-alice-model"
    all_usage = usage(translations)
    assert all_usage["requests"] == 5 and all_usage["usage_unknown_requests"] == 1
    assert (all_usage["input_tokens"], all_usage["output_tokens"], all_usage["total_tokens"]) == (141, 67, 208)
    assert usage(translations, scope="personal")["requests"] == 1
    assert usage(translations, scope="chat")["requests"] == 1
    assert usage(translations, scope="private")["requests"] == 0
    assert usage(translations, "other-admin", scope="translation")["requests"] == 0
    assert overview(translations)["today"]["analyzed_papers"] == 1
    assert config(translations)["budget"]["used"] == 5


def test_translation_usage_follows_actual_utc_send_day_without_counting_old_reservations(translations, monkeypatch):
    setup_user(translations, daily_requests=1)
    monkeypatch.setattr(service, "stamp", lambda: OLD)
    pending = submit(translations)
    assert usage(translations, scope="translation", date_to=OLD[:10])["reserved_requests"] == 1

    monkeypatch.setattr(service, "stamp", lambda: NOW)
    translations.translation_executor.run_all()
    old = usage(translations, scope="translation", date_to=OLD[:10])
    assert old["requests"] == old["reserved_requests"] == 0
    current = usage(translations, scope="translation", date_from=NOW[:10])
    assert current["requests"] == 1 and current["total_tokens"] == 40

    # An imported historical job may have multiple actual ledger entries but
    # a single aggregate usage value. Keep all actual charge rows, token totals once.
    with connect(translations.settings.database_path) as db:
        db.execute("INSERT INTO analysis_call_reservations VALUES(?,?,?,?,?,?,?)",
                   (uuid.uuid4().hex, "translation", pending["id"], "historical", OLD[:10], "failed", OLD))
    before = dump(translations.settings.database_path)
    measured = usage(translations, scope="translation")
    assert measured["requests"] == 2 and measured["usage_unknown_requests"] == 1
    assert measured["total_tokens"] == 40
    older = usage(translations, scope="translation", date_to=OLD[:10])
    assert older["requests"] == older["usage_unknown_requests"] == 1
    assert older["total_tokens"] == 0
    assert dump(translations.settings.database_path) == before
