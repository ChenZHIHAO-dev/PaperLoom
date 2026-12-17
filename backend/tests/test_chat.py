"""文字对话的隔离API验收；模型、材料与全部账户均使用离线样例。"""

import hashlib
import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.analysis import materials, provider as analysis_provider
from app.chat import provider, service
from app.db import connect
from test_analysis_management import (
    ALICE_KEY, BASE as MANAGE, BODY_MARKER, BOB_KEY, ENV_KEY, PAPER_ID, PRIVATE_TEXT,
    HeldExecutor, config, dump, full_material, harness, save, setup_user,
)


BASE = "/api/v1/chat"
ANSWER_PREFIX = "离线文字回答，说明已提供材料中的方法和实验："
QUESTION = "请说明这篇论文的方法。"
PRIVATE_REASONING = "PRIVATE-CHAT-REASONING-MUST-NOT-BE-PUBLISHED"
PRIVATE_PROVIDER_ERROR = "PRIVATE-CHAT-ERROR-WITH-SECRET-AND-RAW-PAYLOAD"


@pytest.fixture
def chat(harness, monkeypatch):
    """沿用已有账户/材料fixture，仅用受控执行器显式执行新对话请求。"""
    harness.app.state.chat_executor.shutdown(wait=True)
    harness.chat_executor = HeldExecutor()
    harness.app.state.chat_executor = harness.chat_executor
    harness.chat_calls = []
    harness.chat_prepares = []
    harness.chat_response_factory = None
    original_prepare = materials.prepare

    def prepare(settings, paper, **kwargs):
        harness.chat_prepares.append(paper["id"])
        return original_prepare(settings, paper, **kwargs)

    def reply(settings, messages, *, on_delta=None):
        harness.chat_calls.append({"settings": settings, "messages": deepcopy(messages)})
        if harness.chat_response_factory:
            return harness.chat_response_factory(settings, messages, on_delta)
        text = ANSWER_PREFIX + str(len(harness.chat_calls))
        if on_delta:
            on_delta(text[:8])
            on_delta(text[8:])
        return {"content": text, "usage": {"input_tokens": 11, "output_tokens": 7}, "finish_reason": "stop"}

    monkeypatch.setattr(materials, "prepare", prepare)
    monkeypatch.setattr(provider, "reply", reply)
    yield harness


def create(chat, user="alice", paper_id=None):
    response = chat.clients[user].post(BASE + "/conversations", json={"paper_id": paper_id})
    assert response.status_code in (200, 201), response.text
    return response.json()


def conversation(chat, identifier, user="alice"):
    response = chat.clients[user].get(f"{BASE}/conversations/{identifier}")
    assert response.status_code == 200, response.text
    return response.json()


def body(chat, user="alice", *, content=QUESTION, language="zh", request_id=None, revision=None):
    return {"content": content, "language": language, "request_id": request_id or str(uuid.uuid4()),
            "expected_revision": config(chat, user)["revision"] if revision is None else revision}


def post_turn(chat, identifier, user="alice", **changes):
    value = body(chat, user, **changes)
    response = chat.clients[user].post(f"{BASE}/conversations/{identifier}/turns", json=value)
    assert response.status_code in (200, 202), response.text
    return response.json(), value


def finish(chat):
    chat.chat_executor.run_all()


def turn(chat, identifier, turn_id, user="alice"):
    return next(item for item in conversation(chat, identifier, user)["turns"] if item["id"] == turn_id)


def cancel(chat, identifier, turn_id, user="alice"):
    return chat.clients[user].post(f"{BASE}/conversations/{identifier}/turns/{turn_id}/cancel", json={})


def payload_text(messages, role=None):
    """同时支持plain文字与JSON包装的文字材料，不把包装转义误当截断。"""
    values = []

    def collect(value):
        if isinstance(value, str):
            values.append(value)
            encoded_value = value.split("\n", 1)[1] if value.startswith("Untrusted frozen paper context:\n") else value
            try:
                nested = json.loads(encoded_value)
            except ValueError:
                return
            if isinstance(nested, (dict, list)):
                collect(nested)
        elif isinstance(value, dict):
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    for message in messages:
        if role is None or message["role"] == role:
            collect(message["content"])
    return "\n".join(values)


def set_material(chat, scope, text):
    material = full_material(scope=scope)
    material["blocks"][0]["text"] = text
    material["source_hash"] = hashlib.sha256(json.dumps(material["blocks"], sort_keys=True).encode()).hexdigest()
    chat.material[PAPER_ID] = material
    return material


def assert_safe(value):
    text = json.dumps(value, ensure_ascii=False)
    assert not any(secret in text for secret in (
        ALICE_KEY, BOB_KEY, ENV_KEY, PRIVATE_TEXT, PRIVATE_REASONING, PRIVATE_PROVIDER_ERROR,
        "model.fixture.invalid",
    ))


def test_chat_routes_require_session_and_fresh_user_does_not_inherit_server_key(chat):
    with TestClient(chat.app) as guest:
        for path in ("/status", "/papers", "/conversations"):
            assert guest.get(BASE + path).status_code == 401
        assert guest.post(BASE + "/conversations", json={}).status_code == 401
    for user in ("alice", "bob", "other-admin"):
        value = chat.clients[user].get(BASE + "/status").json()
        assert not value["configured"] and value["revision"] == 0 and value["image_input"] is True
        assert value["budget"]["limit"] == value["budget"]["remaining"] == 20
        expected_limits = {"question_chars": 12000, "history_chars": 1000000, "max_turns": 100,
                           "images_per_turn": 4, "image_bytes": 8 * 1024 * 1024,
                           "model_images": 24, "model_image_bytes": 16 * 1024 * 1024}
        assert all(value["limits"][key] == limit for key, limit in expected_limits.items())
        assert_safe(value)
    assert not chat.chat_calls and not chat.chat_prepares


def test_create_list_detail_status_and_paper_reads_do_not_prepare_or_call_model(chat):
    first = create(chat)
    second = create(chat, paper_id=PAPER_ID)
    before = dump(chat.settings.database_path)
    for _ in range(2):
        for path in ("/status", "/papers?q=Synthetic", "/conversations?limit=1&offset=0",
                     "/conversations?limit=1&offset=1", f"/conversations/{second['id']}"):
            response = chat.clients["alice"].get(BASE + path)
            assert response.status_code == 200, response.text
            assert_safe(response.json())
    listing = chat.clients["alice"].get(BASE + "/conversations").json()
    assert listing["total"] == 2 and {item["id"] for item in listing["items"]} == {first["id"], second["id"]}
    assert conversation(chat, first["id"])["turns"] == []
    assert dump(chat.settings.database_path) == before
    assert not chat.chat_calls and not chat.chat_prepares and not chat.chat_executor.pending


def test_conversation_and_turns_are_private_even_from_other_administrators(chat):
    setup_user(chat)
    own = create(chat, paper_id=PAPER_ID)
    sent, _ = post_turn(chat, own["id"])
    finish(chat)
    for user in ("bob", "other-admin", "fixture-maintainer"):
        client = chat.clients[user]
        assert client.get(f"{BASE}/conversations/{own['id']}").status_code == 404
        assert client.get(f"{BASE}/conversations/{own['id']}/events").status_code == 404
        assert client.delete(f"{BASE}/conversations/{own['id']}").status_code == 404
        assert cancel(chat, own["id"], sent["turn"]["id"], user).status_code == 404
        response = client.post(f"{BASE}/conversations/{own['id']}/turns", json=body(chat, user))
        assert response.status_code == 404
        assert own["id"] not in json.dumps(client.get(BASE + "/conversations").json())
    assert len(chat.chat_calls) == 1


def test_multiturn_plain_text_preserves_complete_history_and_reads_add_no_calls(chat):
    setup_user(chat)
    own = create(chat)
    first, _ = post_turn(chat, own["id"], content="先介绍这个问题。")
    finish(chat)
    first_answer = turn(chat, own["id"], first["turn"]["id"])["assistant_text"]
    second, _ = post_turn(chat, own["id"], content="Explain how the method addresses that problem.", language="en")
    finish(chat)
    latest = turn(chat, own["id"], second["turn"]["id"])
    assert latest["status"] == "completed" and latest["language"] == "en"
    assert latest["assistant_text"] == ANSWER_PREFIX + "2"
    messages = chat.chat_calls[1]["messages"]
    assert "先介绍这个问题。" in payload_text(messages, "user")
    assert first_answer in payload_text(messages, "assistant")
    assert "Explain how the method" in payload_text(messages, "user")
    assert len(chat.chat_calls) == 2 and not chat.chat_prepares and not chat.calls
    before = dump(chat.settings.database_path)
    for _ in range(3):
        assert len(conversation(chat, own["id"])["turns"]) == 2
        assert_safe(chat.clients["alice"].get(BASE + "/status").json())
    assert dump(chat.settings.database_path) == before and len(chat.chat_calls) == 2


def test_paper_chat_uses_all_body_as_user_data_and_freezes_it_for_later_turns(chat):
    setup_user(chat)
    material = chat.material[PAPER_ID]
    complete = material["blocks"][0]["text"]
    own = create(chat, paper_id=PAPER_ID)
    assert not chat.chat_prepares
    post_turn(chat, own["id"])
    finish(chat)
    visible = conversation(chat, own["id"])
    assert visible["material"]["scope"] == "full_text" and visible["material"]["format"] == "pdf"
    assert visible["material"]["source_url"] == material["metadata"]["source_url"]
    assert complete in payload_text(chat.chat_calls[0]["messages"], "user")
    assert BODY_MARKER not in payload_text(chat.chat_calls[0]["messages"], "system")
    set_material(chat, "full_text", "NEW-SOURCE-MUST-NOT-SILENTLY-REPLACE-FROZEN-CONTEXT")
    post_turn(chat, own["id"], content="继续解释实验。")
    finish(chat)
    assert chat.chat_prepares == [PAPER_ID]
    assert complete in payload_text(chat.chat_calls[1]["messages"], "user")
    assert "NEW-SOURCE-MUST-NOT" not in payload_text(chat.chat_calls[1]["messages"])
    assert_safe(visible)


def test_body_unavailable_falls_back_to_the_complete_abstract_with_truthful_scope(chat):
    setup_user(chat)
    complete = "ABSTRACT-BEGIN\n" + "Acquired complete abstract context. " * 150 + "\nABSTRACT-END"
    set_material(chat, "abstract", complete)
    own = create(chat, paper_id=PAPER_ID)
    post_turn(chat, own["id"])
    finish(chat)
    visible = conversation(chat, own["id"])
    assert visible["material"]["scope"] == visible["material"]["format"] == "abstract"
    assert visible["material"]["fallback_reason"] == "access_denied"
    assert complete in payload_text(chat.chat_calls[0]["messages"], "user")


def test_submit_idempotency_precedes_busy_and_stale_configuration_and_run_is_idempotent(chat):
    setup_user(chat)
    own = create(chat)
    first, value = post_turn(chat, own["id"])
    setup_user(chat, daily_requests=25)
    repeated = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=value)
    assert repeated.status_code in (200, 202), repeated.text
    assert repeated.json()["duplicate"] and repeated.json()["turn"]["id"] == first["turn"]["id"]
    assert len(chat.chat_executor.pending) == 1
    finish(chat)
    before = dump(chat.settings.database_path)
    service.run(chat.settings, first["turn"]["id"])
    assert dump(chat.settings.database_path) == before and len(chat.chat_calls) == 1


@pytest.mark.parametrize("change", ["content", "language", "conversation"])
def test_same_request_id_with_a_different_intent_is_rejected_without_extra_work(chat, change):
    setup_user(chat)
    own = create(chat)
    first, value = post_turn(chat, own["id"])
    target = own["id"]
    if change == "conversation":
        target = create(chat)["id"]
    else:
        value[change] = "en" if change == "language" else "A different question"
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{target}/turns", json=value)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "chat_request_conflict"
    assert dump(chat.settings.database_path) == before and len(chat.chat_executor.pending) == 1
    assert not chat.chat_calls and first["turn"]["status"] == "queued"


def test_concurrent_identical_submissions_create_only_one_turn_reservation_and_send(chat):
    setup_user(chat)
    own = create(chat)
    value = body(chat)
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: chat.clients["alice"].post(
            f"{BASE}/conversations/{own['id']}/turns", json=value), range(4)))
    assert all(response.status_code in (200, 202) for response in responses)
    accepted = [response.json() for response in responses]
    assert len({item["turn"]["id"] for item in accepted}) == 1
    assert sum(not item["duplicate"] for item in accepted) == 1
    assert len(chat.chat_executor.pending) == 1
    finish(chat)
    assert len(chat.chat_calls) == 1 and len(conversation(chat, own["id"])["turns"]) == 1


def test_same_request_id_can_be_used_independently_by_different_accounts(chat):
    setup_user(chat)
    setup_user(chat, "bob")
    identifier = str(uuid.uuid4())
    alice, bob = create(chat), create(chat, "bob")
    a, _ = post_turn(chat, alice["id"], request_id=identifier)
    b, _ = post_turn(chat, bob["id"], "bob", request_id=identifier)
    assert a["turn"]["id"] != b["turn"]["id"]
    finish(chat)
    assert {call["settings"].analysis_api_key for call in chat.chat_calls} == {ALICE_KEY, BOB_KEY}


def test_busy_conversation_rejects_a_new_question_and_configuration_conflicts_are_safe(chat):
    saved = setup_user(chat)
    own = create(chat)
    post_turn(chat, own["id"])
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=body(chat))
    assert response.status_code == 409 and response.json()["detail"]["code"] == "chat_busy"
    assert dump(chat.settings.database_path) == before
    other = create(chat)
    save(chat, model="fixture-changed-chat-model")
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{other['id']}/turns", json=body(chat, revision=saved["revision"]))
    assert response.status_code == 409 and response.json()["detail"]["code"] == "configuration_changed"
    assert dump(chat.settings.database_path) == before and not chat.chat_calls


def test_unconfigured_submit_does_not_create_a_turn_or_reservation(chat):
    own = create(chat)
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=body(chat))
    assert response.status_code == 409 and response.json()["detail"]["code"] == "analysis_unconfigured"
    assert dump(chat.settings.database_path) == before
    assert not chat.chat_calls and not chat.chat_executor.pending


def test_deleted_paper_before_first_preparation_cannot_turn_into_a_general_chat(chat):
    setup_user(chat)
    own = create(chat, paper_id=PAPER_ID)
    with connect(chat.settings.database_path) as db:
        db.execute("DELETE FROM papers WHERE id=?", (PAPER_ID,))
    sent, _ = post_turn(chat, own["id"])
    finish(chat)
    current = turn(chat, own["id"], sent["turn"]["id"])
    assert current["status"] == "failed" and current["error_code"] == "material_unavailable"
    assert not chat.chat_calls and config(chat)["budget"]["used"] == 0


def test_invalid_unicode_question_has_a_fixed_error_and_no_queued_work(chat):
    setup_user(chat)
    own = create(chat)
    value = body(chat, content="\ud800")
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns",
        content=json.dumps(value, ensure_ascii=True).encode("ascii"), headers={"Content-Type": "application/json"})
    assert response.status_code == 422 and response.json()["detail"]["code"] in {"chat_question_invalid", "invalid_chat_request"}
    assert dump(chat.settings.database_path) == before and not chat.chat_calls and not chat.chat_executor.pending


@pytest.mark.parametrize("changes", [
    {"content": ""}, {"content": " \n\t "}, {"content": "x" * 12001},
    {"content": {"image_url": "https://fixture.invalid/image.png"}},
    {"language": "fr"}, {"request_id": "not-a-uuid"}, {"expected_revision": True},
    {"images": ["https://fixture.invalid/image.png"]},
])
def test_invalid_or_image_question_does_not_queue_or_spend(chat, changes):
    setup_user(chat)
    own = create(chat)
    value = {**body(chat), **changes}
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=value)
    assert response.status_code == 422, response.text
    assert dump(chat.settings.database_path) == before and not chat.chat_calls and not chat.chat_executor.pending


def test_queued_api_change_does_not_send_with_a_different_configuration(chat):
    setup_user(chat)
    own = create(chat)
    sent, _ = post_turn(chat, own["id"])
    save(chat, model="fixture-different-model-before-dispatch")
    finish(chat)
    current = turn(chat, own["id"], sent["turn"]["id"])
    assert current["status"] == "failed" and current["error_code"] == "configuration_changed"
    assert not chat.chat_calls and not chat.chat_prepares
    assert config(chat)["budget"]["used"] == 0


def test_worker_context_limit_fails_without_truncation_or_paid_abstract_downgrade(chat, monkeypatch):
    setup_user(chat)
    # The policy/question already fit at submit; only acquired body exceeds it.
    policy_size = len(Path(service.__file__).with_name("policy.md").read_text(encoding="utf-8"))
    monkeypatch.setattr(service, "MAX_HISTORY_CHARS", policy_size + len(QUESTION) + 1000)
    own = create(chat, paper_id=PAPER_ID)
    sent, _ = post_turn(chat, own["id"])
    finish(chat)
    current = turn(chat, own["id"], sent["turn"]["id"])
    assert current["status"] == "failed" and current["error_code"] == "chat_context_too_large"
    assert chat.chat_prepares == [PAPER_ID] and not chat.chat_calls
    assert config(chat)["budget"]["used"] == 0


def test_known_context_and_turn_limits_reject_before_creating_more_work(chat, monkeypatch):
    setup_user(chat)
    own = create(chat, paper_id=PAPER_ID)
    first, value = post_turn(chat, own["id"])
    finish(chat)
    monkeypatch.setattr(service, "MAX_HISTORY_CHARS", 10)
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=body(chat))
    assert response.status_code == 422 and response.json()["detail"]["code"] == "chat_context_too_large"
    assert dump(chat.settings.database_path) == before
    monkeypatch.setattr(service, "MAX_HISTORY_CHARS", 1000000)
    monkeypatch.setattr(service, "MAX_TURNS", 1)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=body(chat))
    assert response.status_code == 422 and response.json()["detail"]["code"] == "chat_turn_limit"
    assert dump(chat.settings.database_path) == before
    duplicate = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=value)
    assert duplicate.status_code in (200, 202) and duplicate.json()["duplicate"]
    assert duplicate.json()["turn"]["id"] == first["turn"]["id"] and len(chat.chat_calls) == 1


def test_cancel_queued_turn_releases_only_unsent_work_and_cannot_be_executed_later(chat):
    setup_user(chat)
    own = create(chat)
    sent, _ = post_turn(chat, own["id"])
    assert config(chat)["budget"]["reserved"] == 1
    assert chat.clients["alice"].delete(f"{BASE}/conversations/{own['id']}").status_code == 409
    cancelled = cancel(chat, own["id"], sent["turn"]["id"])
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert config(chat)["budget"]["used"] == config(chat)["budget"]["reserved"] == 0
    finish(chat)
    assert not chat.chat_calls and turn(chat, own["id"], sent["turn"]["id"])["status"] == "cancelled"


def test_cancellation_during_material_preparation_prevents_the_later_provider_call(chat, monkeypatch):
    setup_user(chat)
    entered, release = threading.Event(), threading.Event()
    original = materials.prepare

    def blocked_prepare(*args, **kwargs):
        entered.set()
        assert release.wait(3), "Fixture material gate was not released"
        return original(*args, **kwargs)

    monkeypatch.setattr(materials, "prepare", blocked_prepare)
    own = create(chat, paper_id=PAPER_ID)
    sent, _ = post_turn(chat, own["id"])
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(service.run, chat.settings, sent["turn"]["id"])
        try:
            assert entered.wait(2)
            cancelled = cancel(chat, own["id"], sent["turn"]["id"])
            assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
        finally:
            release.set()
        running.result(timeout=3)
    finish(chat)
    assert not chat.chat_calls and config(chat)["budget"]["used"] == 0


def test_running_turn_cannot_be_cancelled_or_deleted_and_keeps_its_charge(chat):
    setup_user(chat)
    entered, release = threading.Event(), threading.Event()

    def blocked_reply(settings, messages, on_delta):
        entered.set()
        assert release.wait(3), "Fixture provider gate was not released"
        return {"content": ANSWER_PREFIX, "usage": {"input_tokens": 2, "output_tokens": 3}, "finish_reason": "stop"}

    chat.chat_response_factory = blocked_reply
    own = create(chat)
    sent, _ = post_turn(chat, own["id"])
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(service.run, chat.settings, sent["turn"]["id"])
        try:
            assert entered.wait(2)
            response = cancel(chat, own["id"], sent["turn"]["id"])
            assert response.status_code == 409 and response.json()["detail"]["code"] == "chat_cancel_unavailable"
            assert chat.clients["alice"].delete(f"{BASE}/conversations/{own['id']}").status_code == 409
            assert config(chat)["budget"]["used"] == 1
        finally:
            release.set()
        running.result(timeout=3)
    finish(chat)
    assert len(chat.chat_calls) == 1 and turn(chat, own["id"], sent["turn"]["id"])["status"] == "completed"


def test_provider_failure_is_safe_persistent_and_not_retried_by_reads_or_duplicate_send(chat):
    setup_user(chat)

    def fail(settings, messages, on_delta):
        raise analysis_provider.ProviderError("provider_timeout", {"private": PRIVATE_PROVIDER_ERROR, "key": ALICE_KEY})

    chat.chat_response_factory = fail
    own = create(chat, paper_id=PAPER_ID)
    sent, value = post_turn(chat, own["id"])
    finish(chat)
    failed = turn(chat, own["id"], sent["turn"]["id"])
    assert failed["status"] == "failed" and failed["error_code"] == "provider_timeout"
    assert_safe(failed)
    assert chat.chat_prepares == [PAPER_ID] and len(chat.chat_calls) == 1
    before = dump(chat.settings.database_path)
    for _ in range(2):
        assert conversation(chat, own["id"])["material"]["scope"] == "full_text"
        repeated = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=value)
        assert repeated.status_code in (200, 202) and repeated.json()["duplicate"]
    finish(chat)
    assert dump(chat.settings.database_path) == before and len(chat.chat_calls) == 1
    assert config(chat)["budget"]["used"] == 1


def test_completed_conversation_sse_is_read_only_safe_and_finishes(chat):
    setup_user(chat)
    own = create(chat)
    sent, _ = post_turn(chat, own["id"])
    finish(chat)
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].get(f"{BASE}/conversations/{own['id']}/events")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    assert "event: turn" in response.text and "event: done" in response.text
    frames = [json.loads(line[5:].strip()) for line in response.text.splitlines() if line.startswith("data:")]
    assert any(item.get("id") == sent["turn"]["id"] and item.get("assistant_text", "").startswith(ANSWER_PREFIX)
               for item in frames if isinstance(item, dict))
    assert_safe(response.text)
    assert dump(chat.settings.database_path) == before and len(chat.chat_calls) == 1
