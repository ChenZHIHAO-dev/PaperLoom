"""对话与分析共用额度、删除/重启审计及纯文字传输的离线检查。"""

import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import control_settings as controls, provider as analysis_provider, service as analysis
from app.chat import events, provider, service
from app.auth.dependencies import COOKIE_NAME
from app.db import connect
from app.security import session_hash
from test_analysis_management import (
    BASE as MANAGE, PAPER_ID, config, drive, dump, full_material, harness, preview, save, setup_user,
    submit as analysis_submit, usage,
)
from test_analysis_streaming import ByteResponse, PRIVATE_THOUGHT, delta, event, stop
from test_analysis_automatic import put_paper
from test_chat import (
    BASE, PRIVATE_PROVIDER_ERROR, assert_safe, body, cancel, chat, conversation, create, finish,
    post_turn, turn,
)


def ledgers(chat):
    with connect(chat.settings.database_path) as db:
        return [dict(row) for row in db.execute("SELECT * FROM analysis_call_reservations ORDER BY id")]


def test_reserved_analysis_prevents_chat_from_exceeding_the_same_owner_quota(chat):
    setup_user(chat, daily_requests=1)
    own = create(chat)
    analysis_submit(chat)
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=body(chat))
    assert response.status_code == 429 and response.json()["detail"]["code"] == "daily_budget_exhausted"
    assert dump(chat.settings.database_path) == before
    assert config(chat)["budget"]["used"] == 1 and not chat.chat_calls and not chat.chat_executor.pending


def test_chat_reservation_blocks_analysis_and_cancel_restores_only_the_unsent_slot(chat):
    setup_user(chat, daily_requests=1)
    own = create(chat)
    sent, _ = post_turn(chat, own["id"])
    intent = preview(chat)
    rejected = chat.clients["alice"].post(MANAGE + "/actions/confirm", json={"preview_digest": intent["digest"]})
    assert rejected.status_code in (200, 202), rejected.text
    assert rejected.json()["job"]["status"] == "budget_wait"
    assert config(chat)["budget"]["used"] == 1 and not chat.calls and not chat.chat_calls
    assert cancel(chat, own["id"], sent["turn"]["id"]).status_code == 200
    assert config(chat)["budget"]["used"] == 0
    drive(chat)
    finish(chat)
    assert len(chat.calls) == 1 and not chat.chat_calls
    assert config(chat)["budget"]["used"] == 1


def test_concurrent_conversations_cannot_reserve_more_than_the_owner_daily_cap(chat):
    setup_user(chat, daily_requests=1)
    conversations = [create(chat), create(chat)]
    requests = [(item["id"], body(chat)) for item in conversations]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda item: chat.clients["alice"].post(
            f"{BASE}/conversations/{item[0]}/turns", json=item[1]), requests))
    assert sum(response.status_code in (200, 202) for response in responses) == 1
    assert sum(response.status_code == 429 for response in responses) == 1
    assert sum(len(conversation(chat, item["id"])["turns"]) for item in conversations) == 1
    assert config(chat)["budget"]["used"] == config(chat)["budget"]["reserved"] == 1
    finish(chat)
    assert len(chat.chat_calls) == 1 and config(chat)["budget"]["reserved"] == 0


def test_each_users_chat_allowance_and_usage_remain_independent(chat):
    for user in ("alice", "bob"):
        setup_user(chat, user, daily_requests=1)
        own = create(chat, user)
        post_turn(chat, own["id"], user)
    finish(chat)
    assert len(chat.chat_calls) == 2
    for user in ("alice", "bob"):
        assert config(chat, user)["budget"]["used"] == 1
        assert config(chat, user)["budget"]["remaining"] == 0
        measured = usage(chat, user)
        assert measured["requests"] == 1 and measured["input_tokens"] == 11
        assert measured["output_tokens"] == 7 and measured["total_tokens"] == 18
    assert usage(chat, "other-admin")["requests"] == 0
    from app.analysis import ownership
    with connect(chat.settings.database_path) as db:
        assert not any(row["owner_type"] == "chat" for row in ownership.reservations(db, None))


def test_lowering_cap_after_reservation_is_rechecked_before_actual_send(chat):
    setup_user(chat, daily_requests=2)
    first, second = create(chat), create(chat)
    a, _ = post_turn(chat, first["id"])
    b, _ = post_turn(chat, second["id"])
    save(chat, daily_requests=1)
    finish(chat)
    rows = [turn(chat, first["id"], a["turn"]["id"]), turn(chat, second["id"], b["turn"]["id"])]
    assert sorted(item["status"] for item in rows) == ["completed", "failed"]
    assert next(item for item in rows if item["status"] == "failed")["error_code"] == "daily_budget_exhausted"
    assert len(chat.chat_calls) == 1
    assert config(chat)["budget"]["used"] == 1 and config(chat)["budget"]["reserved"] == 0
    finish(chat)
    assert len(chat.chat_calls) == 1 and usage(chat)["requests"] == 1


def test_allowance_and_automation_edits_do_not_invalidate_a_confirmed_manual_chat(chat):
    setup_user(chat, daily_requests=2)
    own = create(chat)
    sent, _ = post_turn(chat, own["id"])
    owner = chat.users["alice"]["id"]
    controls.toggle(chat.settings, owner, True)
    controls.toggle(chat.settings, owner, False)
    save(chat, daily_requests=3)
    finish(chat)
    assert turn(chat, own["id"], sent["turn"]["id"])["status"] == "completed"
    assert len(chat.chat_calls) == 1 and config(chat)["budget"]["limit"] == 3
    assert not config(chat)["config"]["enabled"]


def test_deleting_paid_conversation_clears_transcript_but_preserves_quota_owner_and_usage(chat):
    setup_user(chat, daily_requests=2)
    own = create(chat, paper_id=PAPER_ID)
    question = "PRIVATE-QUESTION-CLEARED-ON-DELETE"
    sent, _ = post_turn(chat, own["id"], content=question)
    finish(chat)
    answer = turn(chat, own["id"], sent["turn"]["id"])["assistant_text"]
    charges, measured = ledgers(chat), usage(chat)
    deleted = chat.clients["alice"].delete(f"{BASE}/conversations/{own['id']}")
    assert deleted.status_code == 204
    assert chat.clients["alice"].get(f"{BASE}/conversations/{own['id']}").status_code == 404
    assert own["id"] not in json.dumps(chat.clients["alice"].get(BASE + "/conversations").json())
    assert ledgers(chat) == charges and usage(chat) == measured
    assert config(chat)["budget"]["used"] == 1
    with connect(chat.settings.database_path) as db:
        row = dict(db.execute("SELECT * FROM chat_conversations WHERE id=?", (own["id"],)).fetchone())
        saved = dict(db.execute("SELECT * FROM chat_turns WHERE id=?", (sent["turn"]["id"],)).fetchone())
    assert row["deleted_at"] and not row["context"] and not row["title"] and not row["paper_title"]
    assert saved["user_text"] == saved["assistant_text"] == ""
    assert saved["user_id"] == chat.users["alice"]["id"] and saved["usage"]
    assert question not in json.dumps(row) + json.dumps(saved) and answer not in json.dumps(saved)
    assert_safe(measured)
    assert len(chat.chat_calls) == 1


def test_deleting_failed_conversation_keeps_unknown_actual_usage_counted(chat):
    setup_user(chat)

    def fail(settings, messages, on_delta):
        raise analysis_provider.ProviderError("provider_timeout", {"private": PRIVATE_PROVIDER_ERROR})

    chat.chat_response_factory = fail
    own = create(chat)
    post_turn(chat, own["id"])
    finish(chat)
    measured = usage(chat)
    assert measured["requests"] == measured["usage_unknown_requests"] == 1
    assert measured["usage_known_requests"] == 0 and measured["total_tokens"] == 0
    assert chat.clients["alice"].delete(f"{BASE}/conversations/{own['id']}").status_code == 204
    assert usage(chat) == measured and config(chat)["budget"]["used"] == 1
    assert not usage(chat, "bob")["requests"]


@pytest.mark.parametrize("state,ledger_status,charged", [
    ("queued", "reserved", False), ("preparing", "reserved", False), ("running", "started", True),
])
def test_restart_interrupts_work_without_sending_again_and_only_releases_unsent_reservations(chat, state, ledger_status, charged):
    setup_user(chat)
    own = create(chat)
    sent, value = post_turn(chat, own["id"])
    identifier = sent["turn"]["id"]
    with connect(chat.settings.database_path) as db:
        db.execute("UPDATE chat_turns SET status=? WHERE id=?", (state, identifier))
        db.execute("UPDATE analysis_call_reservations SET status=? WHERE owner_type='chat' AND job_id=?", (ledger_status, identifier))
    service.initialize(chat.settings.database_path)
    current = turn(chat, own["id"], identifier)
    assert current["status"] == "interrupted" and current["error_code"] == "interrupted"
    assert config(chat)["budget"]["used"] == int(charged)
    before = dump(chat.settings.database_path)
    service.initialize(chat.settings.database_path)
    finish(chat)
    service.run(chat.settings, identifier)
    duplicate = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=value)
    assert duplicate.status_code in (200, 202) and duplicate.json()["duplicate"]
    assert dump(chat.settings.database_path) == before and not chat.chat_calls
    assert usage(chat)["requests"] == int(charged)


@pytest.fixture
def text_transport(harness, monkeypatch):
    setup_user(harness)
    save(harness, json_mode="json_object")
    state = SimpleNamespace(requests=[], responses=[], settings=controls.effective(harness.settings, harness.users["alice"]["id"]))

    class Opener:
        def open(self, request, timeout):
            state.requests.append({"payload": json.loads(request.data), "timeout": timeout})
            assert state.responses, "An unexpected retry exhausted the offline response"
            return state.responses.pop(0)

    monkeypatch.setattr(analysis_provider, "build_opener", lambda *args: Opener())
    state.messages = [{"role": "system", "content": "Answer in connected Chinese prose."},
                      {"role": "user", "content": "Explain this synthetic mechanism."}]
    return state


@pytest.mark.parametrize("stream", [False, True])
def test_plain_chat_json_transport_preserves_text_and_never_inherits_analysis_json_contract(text_transport, stream):
    text = "这是普通文字答案，不需要JSON结构。"
    raw = {"choices": [{"finish_reason": "stop", "message": {"content": text, "reasoning_content": PRIVATE_THOUGHT}}],
           "usage": {"prompt_tokens": 8, "completion_tokens": 13}}
    text_transport.responses.append(ByteResponse(json.dumps(raw, ensure_ascii=False).encode(), content_type="application/json"))
    received = []
    result = provider.reply(replace(text_transport.settings, analysis_stream=stream), text_transport.messages, on_delta=received.append)
    assert result["content"] == text and "".join(received) == text
    assert result["usage"] == {"input_tokens": 8, "output_tokens": 13}
    assert PRIVATE_THOUGHT not in json.dumps(result) + json.dumps(received)
    assert len(text_transport.requests) == 1
    payload = text_transport.requests[0]["payload"]
    assert payload["messages"] == text_transport.messages and "response_format" not in payload


def test_chat_stream_delivers_only_visible_utf8_text_and_uses_last_cumulative_usage(text_transport):
    text = "逐字可见中文🙂答案"
    wire = (event(delta(None, reasoning=True))
            + event({**delta(text[:4]), "usage": {"prompt_tokens": 1, "completion_tokens": 2}})
            + event(delta(text[4:], reasoning=True))
            + event({**stop(), "usage": {"prompt_tokens": 10, "completion_tokens": 20}})
            + event({"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 21}})
            + b"data: [DONE]\n\n")
    text_transport.responses.append(ByteResponse(b"", chunks=[wire[index:index + 1] for index in range(len(wire))]))
    received = []
    result = provider.reply(text_transport.settings, text_transport.messages, on_delta=received.append)
    assert result["content"] == "".join(received) == text
    assert result["usage"] == {"input_tokens": 11, "output_tokens": 21}
    assert PRIVATE_THOUGHT not in json.dumps(result) + json.dumps(received)
    assert len(text_transport.requests) == 1
    assert text_transport.requests[0]["payload"]["stream"] is True


@pytest.mark.parametrize("finish,done", [("length", True), ("stop", False)])
def test_incomplete_chat_stream_has_no_implicit_retry_or_reasoning_disclosure(text_transport, finish, done):
    wire = (event(delta("Partial visible response", reasoning=True))
            + event({"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}))
    if done:
        wire += b"data: [DONE]\n\n"
    text_transport.responses.append(ByteResponse(wire))
    received = []
    with pytest.raises(analysis_provider.ProviderError) as caught:
        provider.reply(text_transport.settings, text_transport.messages, on_delta=received.append)
    assert caught.value.code == "incomplete_model_output"
    assert PRIVATE_THOUGHT not in str(caught.value) + json.dumps(getattr(caught.value, "raw_response", {}))
    assert len(text_transport.requests) == 1


@pytest.mark.parametrize("action", ["revoke", "expire"])
def test_open_chat_stream_stops_when_its_original_session_is_revoked_or_expired(chat, monkeypatch, action):
    setup_user(chat)
    own = create(chat)
    post_turn(chat, own["id"])
    token = chat.clients["alice"].cookies.get(COOKIE_NAME)
    request = SimpleNamespace(app=chat.app, cookies={COOKIE_NAME: token})
    pauses = []

    async def disconnected():
        return False

    request.is_disconnected = disconnected

    async def pause(seconds):
        assert seconds > 0 and not pauses, "Invalidated session must terminate on the next probe"
        pauses.append(seconds)
        with connect(chat.settings.database_path) as db:
            if action == "revoke":
                db.execute("DELETE FROM sessions WHERE token_hash=?", (session_hash(token),))
            else:
                db.execute("UPDATE sessions SET expires_at=0 WHERE token_hash=?", (session_hash(token),))

    monkeypatch.setattr(events, "_pause", pause)

    async def consume():
        result = []
        async for frame in events.stream(request, chat.users["alice"], own["id"]):
            lines = frame.splitlines()
            name = next(line[6:].strip() for line in lines if line.startswith("event:"))
            value = json.loads(next(line[5:].strip() for line in lines if line.startswith("data:")))
            result.append((name, value))
            assert len(result) <= 2
        return result

    frames = asyncio.run(consume())
    assert [name for name, _ in frames] == ["turn", "auth_expired"]
    assert frames[1][1] == {} and len(pauses) == 1
    assert_safe(frames)
    assert not chat.chat_calls and not chat.chat_prepares


def test_canonical_paper_merge_migrates_chat_link_without_rewriting_frozen_context_or_owner(chat):
    from app.papers import identity

    setup_user(chat)
    alias = "fixture-chat-native-duplicate"
    with connect(chat.settings.database_path) as db:
        canonical = json.loads(db.execute("SELECT data FROM papers WHERE id=?", (PAPER_ID,)).fetchone()[0])
        db.execute("INSERT INTO library(user_id,paper_id,saved,note,updated_at) VALUES(?,?,?,?,?)",
                   (chat.users["alice"]["id"], PAPER_ID, 1, "Synthetic canonical selection note", 1))
    put_paper(chat.settings.database_path, alias, title=canonical["title"], arxiv_id=PAPER_ID,
              source_version=PAPER_ID + "v1")
    chat.material[alias] = full_material(alias)
    own = create(chat, paper_id=alias)
    sent, _ = post_turn(chat, own["id"])
    finish(chat)
    with connect(chat.settings.database_path) as db:
        before = dict(db.execute("SELECT * FROM chat_conversations WHERE id=?", (own["id"],)).fetchone())
        turn_before = dict(db.execute("SELECT * FROM chat_turns WHERE id=?", (sent["turn"]["id"],)).fetchone())
    charges = ledgers(chat)
    merged = identity.deduplicate(chat.settings.database_path)
    assert any(item["canonical_id"] == PAPER_ID and alias in item["merged_ids"] for item in merged["groups"])
    with connect(chat.settings.database_path) as db:
        after = dict(db.execute("SELECT * FROM chat_conversations WHERE id=?", (own["id"],)).fetchone())
        assert dict(db.execute("SELECT * FROM chat_turns WHERE id=?", (sent["turn"]["id"],)).fetchone()) == turn_before
        assert identity.resolve_id(db, alias) == PAPER_ID and not db.execute("PRAGMA foreign_key_check").fetchall()
    assert after == {**before, "paper_id": PAPER_ID}
    assert after["context"] and alias in after["context"]
    assert conversation(chat, own["id"])["paper_id"] == PAPER_ID
    assert ledgers(chat) == charges and len(chat.chat_calls) == 1


def test_catalog_sampling_and_authorized_fixture_prune_preserve_chat_transcript_and_accounting(chat, tmp_path):
    from app.papers import maintenance
    from app.papers.development import prune_abstract_scope

    def recovery_copy(name):
        # Both paths belong to this test's tmp_path fixture, never a deployed DB.
        destination = tmp_path / name
        with closing(sqlite3.connect(chat.settings.database_path)) as source, closing(sqlite3.connect(destination)) as saved:
            source.backup(saved)
        return destination

    setup_user(chat)
    own = create(chat, paper_id=PAPER_ID)
    sent, _ = post_turn(chat, own["id"])
    kept, _ = maintenance.select_sample(chat.settings.database_path, target=1)
    assert kept == {PAPER_ID}
    backup = recovery_copy("pending-chat-fixture-recovery.sqlite3")
    before = dump(chat.settings.database_path)
    with pytest.raises(ValueError, match="pending analysis"):
        prune_abstract_scope(chat.settings.database_path, backup_path=backup, apply=True)
    assert dump(chat.settings.database_path) == before and not chat.chat_calls
    finish(chat)
    with connect(chat.settings.database_path) as db:
        db.execute("UPDATE papers SET data=json_set(data,'$.abstract_is_excerpt',1) WHERE id=?", (PAPER_ID,))
        saved = dict(db.execute("SELECT * FROM chat_conversations WHERE id=?", (own["id"],)).fetchone())
        turn_before = dict(db.execute("SELECT * FROM chat_turns WHERE id=?", (sent["turn"]["id"],)).fetchone())
    charges, measured = ledgers(chat), usage(chat)
    backup = recovery_copy("completed-chat-fixture-recovery.sqlite3")
    report = prune_abstract_scope(chat.settings.database_path, backup_path=backup, apply=True)
    assert report["applied"]
    with connect(chat.settings.database_path) as db:
        assert not db.execute("SELECT 1 FROM papers WHERE id=?", (PAPER_ID,)).fetchone()
        current = dict(db.execute("SELECT * FROM chat_conversations WHERE id=?", (own["id"],)).fetchone())
        assert dict(db.execute("SELECT * FROM chat_turns WHERE id=?", (sent["turn"]["id"],)).fetchone()) == turn_before
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    assert current == {**saved, "paper_id": None} and current["context"]
    assert conversation(chat, own["id"])["turns"][0]["assistant_text"] == turn_before["assistant_text"]
    assert ledgers(chat) == charges and usage(chat) == measured and len(chat.chat_calls) == 1


def test_chat_lifecycle_invalidates_quota_and_usage_events_but_never_paper_tasks(chat, monkeypatch):
    from app.analysis import events as analysis_events

    monkeypatch.setattr(analysis, "stamp", lambda: "2026-12-16T12:00:00+00:00")
    setup_user(chat)
    owner = chat.users["alice"]["id"]

    def versions():
        return analysis_events.versions(chat.settings, owner)

    def assert_relevant_change(before, after):
        assert {key for key in before if before[key] != after[key]} == {"overview", "usage"}

    own = create(chat)
    initial = versions()
    post_turn(chat, own["id"])
    queued = versions()
    assert_relevant_change(initial, queued)
    finish(chat)
    completed = versions()
    assert_relevant_change(queued, completed)
    second = create(chat)
    pending, _ = post_turn(chat, second["id"])
    waiting = versions()
    assert_relevant_change(completed, waiting)
    assert cancel(chat, second["id"], pending["turn"]["id"]).status_code == 200
    cancelled = versions()
    assert_relevant_change(waiting, cancelled)
    snapshot = dump(chat.settings.database_path)
    finish(chat)
    assert versions() == cancelled
    assert dump(chat.settings.database_path) == snapshot and len(chat.chat_calls) == 1
