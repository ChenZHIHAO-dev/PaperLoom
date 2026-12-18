"""图文对话的实际像素、完整历史、计费及重命名离线验收。"""

import base64
import io
import random
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import pytest
from PIL import Image

from app.analysis import provider as analysis_provider, visuals
from app.chat import service
from app.db import connect
from app.vision import images, storage
from test_analysis_management import (
    BODY_MARKER, PAPER_ID, config, dump, harness, save, setup_user, usage,
)
from test_chat import (
    BASE, assert_safe, body, cancel, chat, conversation, create, finish, payload_text, turn,
)
from test_chat_accounting import ledgers
from test_vision import BASE as VISION, image_bytes, upload


def send(chat, identifier, image_ids, *, user="alice", content="请结合图像说明。", **changes):
    value = body(chat, user, content=content, **changes) | {"image_ids": list(image_ids)}
    response = chat.clients[user].post(f"{BASE}/conversations/{identifier}/turns", json=value)
    assert response.status_code == 202, response.text
    return response.json(), value


def urls(messages):
    return [part["image_url"]["url"] for message in messages if isinstance(message["content"], list)
            for part in message["content"] if part.get("type") == "image_url"]


def decoded_images(chat, index=-1):
    return [base64.b64decode(url.split(",", 1)[1]) for url in urls(chat.chat_calls[index]["messages"])]


def counts(chat):
    with connect(chat.settings.database_path) as db:
        return tuple(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                     for table in ("chat_turns", "chat_turn_images", "analysis_call_reservations"))


def paper_pages(chat, *, count=8, partial=True):
    """完整正文之外的真实合成页面像素；不伪造外部论文的图表内容。"""
    normalized = images.normalize_image(image_bytes())
    rendered = {"status": "partial" if partial else "ready", "total_pages": count + int(partial),
        "candidate_pages": list(range(1, count + 1 + int(partial))),
        "selected_pages": list(range(1, count + 1)), "omitted_pages": [count + 1] if partial else [],
        "failed_pages": [], "reason": "page_limit" if partial else None,
        "images": [dict(normalized, page=index, label=f"Synthetic Figure {index}")
                   for index in range(1, count + 1)]}
    return storage.save_paper_cache(chat.settings, PAPER_ID, "chat-synthetic-page-cache", rendered,
                                   "https://arxiv.org/pdf/" + PAPER_ID + "v1", "fixture-page-hash")


def test_image_only_send_is_one_paid_request_and_reads_keep_actual_pixels(chat):
    image = upload(chat)
    own = create(chat)
    assert not chat.chat_calls and config(chat)["budget"]["used"] == 0
    setup_user(chat)
    sent, _ = send(chat, own["id"], [image["id"]], content="")
    assert sent["turn"]["images"] == [image] and sent["turn"]["status"] == "queued"
    assert config(chat)["budget"]["reserved"] == 1 and not chat.chat_calls
    finish(chat)
    assert len(chat.chat_calls) == 1 and turn(chat, own["id"], sent["turn"]["id"])["status"] == "completed"
    assert decoded_images(chat) == [chat.clients["alice"].get(image["url"]).content]
    messages = chat.chat_calls[0]["messages"]
    assert isinstance(messages[0]["content"], str) and messages[0]["role"] == "system"
    assert all(message["role"] == "user" for message in messages if isinstance(message["content"], list))
    before = dump(chat.settings.database_path)
    for _ in range(2):
        saved = conversation(chat, own["id"])
        assert saved["turns"][0]["images"] == [image]
        events = chat.clients["alice"].get(f"{BASE}/conversations/{own['id']}/events")
        assert events.status_code == 200 and "event: done" in events.text
        assert chat.clients["alice"].get(image["url"]).status_code == 200
        assert_safe(saved)
    assert dump(chat.settings.database_path) == before
    assert len(chat.chat_calls) == 1 and config(chat)["budget"]["used"] == 1


def test_no_images_keeps_the_existing_plain_string_provider_contract(chat):
    setup_user(chat, read_paper_figures=False)
    own = create(chat, paper_id=PAPER_ID)
    sent, _ = send(chat, own["id"], [], content="说明完整正文的方法。")
    finish(chat)
    assert turn(chat, own["id"], sent["turn"]["id"])["status"] == "completed"
    assert all(isinstance(item["content"], str) for item in chat.chat_calls[0]["messages"])
    assert BODY_MARKER in payload_text(chat.chat_calls[0]["messages"])
    assert not urls(chat.chat_calls[0]["messages"])


def test_multiturn_preserves_all_questions_answers_and_image_order(chat):
    setup_user(chat)
    first, second = upload(chat), upload(chat, raw=image_bytes(color=(3, 40, 90)))
    own = create(chat)
    sent, _ = send(chat, own["id"], [second["id"], first["id"]], content="第一轮完整问题")
    finish(chat)
    answer = turn(chat, own["id"], sent["turn"]["id"])["assistant_text"]
    send(chat, own["id"], [first["id"]], content="Second complete question", language="en")
    finish(chat)
    expected = [chat.clients["alice"].get(image["url"]).content for image in (second, first, first)]
    assert decoded_images(chat) == expected and len(chat.chat_calls) == 2
    visible = payload_text(chat.chat_calls[-1]["messages"])
    assert "第一轮完整问题" in visible and "Second complete question" in visible and answer in visible
    assert "English." in chat.chat_calls[-1]["messages"][0]["content"]


def test_image_request_id_is_idempotent_and_image_order_is_part_of_the_intent(chat):
    setup_user(chat)
    first, second = upload(chat), upload(chat, raw=image_bytes(color=(20, 90, 10)))
    own = create(chat)
    sent, value = send(chat, own["id"], [first["id"], second["id"]])
    before = counts(chat)
    # A retry after a lost POST response must resolve before revision/busy checks.
    same = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=value | {"expected_revision": 0})
    assert same.status_code == 202 and same.json()["duplicate"] is True
    assert same.json()["turn"]["id"] == sent["turn"]["id"] and counts(chat) == before
    rejected = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns",
        json=value | {"image_ids": [second["id"], first["id"]]})
    assert rejected.status_code == 409 and rejected.json()["detail"]["code"] == "chat_request_conflict"
    finish(chat)
    assert len(chat.chat_calls) == 1 and counts(chat) == before


def test_concurrent_image_retries_bind_and_send_once(chat):
    setup_user(chat)
    image, own = upload(chat), create(chat)
    value = body(chat) | {"image_ids": [image["id"]]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: chat.clients["alice"].post(
            f"{BASE}/conversations/{own['id']}/turns", json=value), range(2)))
    assert all(item.status_code == 202 for item in responses)
    assert sorted(item.json()["duplicate"] for item in responses) == [False, True]
    assert counts(chat) == (1, 1, 1)
    finish(chat)
    assert len(chat.chat_calls) == 1 and config(chat)["budget"]["used"] == 1


def test_foreign_image_ids_and_external_url_strings_cannot_be_sent(chat):
    image = upload(chat)
    setup_user(chat, "bob")
    own = create(chat, "bob")
    before = counts(chat)
    for identifier in (image["id"], "https://169.254.169.254/private.png", "missing-asset"):
        value = body(chat, "bob") | {"image_ids": [identifier]}
        response = chat.clients["bob"].post(f"{BASE}/conversations/{own['id']}/turns", json=value)
        assert response.status_code == 404 and response.json()["detail"]["code"] == "image_not_found"
        assert_safe(response.json())
    assert counts(chat) == before and not chat.chat_calls and config(chat, "bob")["budget"]["used"] == 0


@pytest.mark.parametrize("duplicate", [False, True])
def test_per_turn_image_selection_is_bounded_before_reservation(chat, duplicate):
    setup_user(chat)
    selected = [upload(chat) for _ in range(5 if not duplicate else 1)]
    ids = [item["id"] for item in selected] if not duplicate else [selected[0]["id"]] * 2
    own = create(chat)
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=body(chat) | {"image_ids": ids})
    assert response.status_code == 422 and dump(chat.settings.database_path) == before
    assert not chat.chat_calls and config(chat)["budget"]["used"] == 0


def test_full_history_counts_repeated_image_occurrences_and_never_drops_old_frames(chat):
    setup_user(chat, daily_requests=10)
    selected = [upload(chat) for _ in range(4)]
    ids = [item["id"] for item in selected]
    own = create(chat)
    for _ in range(6):
        send(chat, own["id"], ids)
        finish(chat)
    assert len(urls(chat.chat_calls[-1]["messages"])) == 24 and len(chat.chat_calls) == 6
    before = counts(chat)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns",
        json=body(chat) | {"image_ids": ids[:1]})
    assert response.status_code == 422 and response.json()["detail"]["code"] == "chat_images_too_large"
    assert counts(chat) == before and config(chat)["budget"]["used"] == 6 and len(chat.chat_calls) == 6


def test_history_binary_budget_is_checked_before_base64_and_exact_boundary_fits(chat, monkeypatch):
    setup_user(chat)
    selected, own = upload(chat), create(chat)
    monkeypatch.setattr(storage, "MAX_MODEL_IMAGE_BYTES", selected["byte_size"] * 2)
    for _ in range(2):
        send(chat, own["id"], [selected["id"]])
        finish(chat)
    parts = urls(chat.chat_calls[-1]["messages"])
    assert len(parts) == 2 and sum(len(item) for item in parts) > storage.MAX_MODEL_IMAGE_BYTES
    before = counts(chat)
    response = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns",
        json=body(chat) | {"image_ids": [selected["id"]]})
    assert response.status_code == 422 and response.json()["detail"]["code"] == "chat_images_too_large"
    assert counts(chat) == before and len(chat.chat_calls) == config(chat)["budget"]["used"] == 2


def test_semantic_history_character_limit_does_not_count_image_base64(chat, monkeypatch):
    setup_user(chat)
    output = io.BytesIO()
    with Image.frombytes("RGB", (500, 500), random.Random(7).randbytes(500 * 500 * 3)) as original:
        original.save(output, format="PNG")
    selected, own = upload(chat, raw=output.getvalue()), create(chat)
    monkeypatch.setattr(service, "MAX_HISTORY_CHARS", 10000)
    sent, _ = send(chat, own["id"], [selected["id"]])
    finish(chat)
    assert turn(chat, own["id"], sent["turn"]["id"])["status"] == "completed"
    assert len(urls(chat.chat_calls[-1]["messages"])[0]) > service.MAX_HISTORY_CHARS


def test_provider_image_rejection_is_one_failure_without_text_fallback_or_retry(chat):
    setup_user(chat)
    selected, own = upload(chat), create(chat)

    def unsupported(settings, messages, on_delta):
        assert urls(messages)
        raise analysis_provider.ProviderError("provider_image_not_supported")

    chat.chat_response_factory = unsupported
    sent, value = send(chat, own["id"], [selected["id"]])
    finish(chat)
    failed = turn(chat, own["id"], sent["turn"]["id"])
    assert failed["status"] == "failed" and failed["error_code"] == "provider_image_not_supported"
    assert not failed["usage_known"] and len(chat.chat_calls) == config(chat)["budget"]["used"] == 1
    assert usage(chat)["requests"] == 1 and usage(chat)["usage_unknown_requests"] == 1
    same = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns", json=value)
    assert same.status_code == 202 and same.json()["duplicate"] is True
    finish(chat)
    assert len(chat.chat_calls) == 1 and assert_safe(failed) is None


def test_cancel_unsent_image_releases_quota_then_delete_clears_pixels_not_ledger(chat):
    setup_user(chat, daily_requests=1)
    selected, own = upload(chat), create(chat)
    sent, _ = send(chat, own["id"], [selected["id"]])
    assert chat.clients["alice"].delete(VISION + "/uploads/" + selected["id"]).status_code == 409
    assert cancel(chat, own["id"], sent["turn"]["id"]).status_code == 200
    assert config(chat)["budget"]["used"] == 0 and ledgers(chat)[0]["status"] == "released"
    before = ledgers(chat)
    assert chat.clients["alice"].delete(f"{BASE}/conversations/{own['id']}").status_code == 204
    assert chat.clients["alice"].get(selected["url"]).status_code == 404 and ledgers(chat) == before
    finish(chat)
    assert not chat.chat_calls


def test_shared_private_upload_is_removed_only_when_last_conversation_reference_is_deleted(chat):
    setup_user(chat)
    selected = upload(chat)
    first, second = create(chat), create(chat)
    for own in (first, second):
        send(chat, own["id"], [selected["id"]])
        finish(chat)
    charges, measured = ledgers(chat), usage(chat)
    assert chat.clients["alice"].delete(f"{BASE}/conversations/{first['id']}").status_code == 204
    assert chat.clients["alice"].get(selected["url"]).status_code == 200
    assert conversation(chat, second["id"])["turns"][0]["images"] == [selected]
    assert chat.clients["alice"].delete(f"{BASE}/conversations/{second['id']}").status_code == 204
    assert chat.clients["alice"].get(selected["url"]).status_code == 404
    assert ledgers(chat) == charges and usage(chat) == measured and measured["requests"] == 2


def test_image_send_and_unused_deletion_are_atomic(chat):
    setup_user(chat)
    selected, own = upload(chat), create(chat)
    value = body(chat) | {"image_ids": [selected["id"]]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        deleting = pool.submit(chat.clients["alice"].delete, VISION + "/uploads/" + selected["id"])
        sending = pool.submit(chat.clients["alice"].post, f"{BASE}/conversations/{own['id']}/turns", json=value)
        deleted, sent = deleting.result(), sending.result()
    if sent.status_code == 202:
        assert deleted.status_code == 409 and chat.clients["alice"].get(selected["url"]).status_code == 200
        finish(chat)
        assert len(chat.chat_calls) == 1
    else:
        assert deleted.status_code == 204 and sent.status_code == 404
        assert not conversation(chat, own["id"])["turns"] and config(chat)["budget"]["used"] == 0
        assert not chat.chat_calls


def test_frozen_paper_pages_and_all_uploaded_history_share_one_image_budget(chat, monkeypatch):
    setup_user(chat, daily_requests=10, read_paper_figures=True)
    manifest, prepared = paper_pages(chat), []

    def prepare(settings, paper, material):
        assert settings.analysis_read_paper_figures and BODY_MARKER in str(material)
        prepared.append(paper["id"])
        return deepcopy(manifest)

    monkeypatch.setattr(visuals, "prepare", prepare)
    selected = [upload(chat) for _ in range(4)]
    ids = [image["id"] for image in selected]
    own = create(chat, paper_id=PAPER_ID)
    sent, _ = send(chat, own["id"], ids)
    finish(chat)
    first = conversation(chat, own["id"])
    assert first["material"]["scope"] == "full_text" and first["material"]["visuals"] == manifest
    assert turn(chat, own["id"], sent["turn"]["id"])["visuals"] == manifest
    assert len(urls(chat.chat_calls[-1]["messages"])) == 12
    assert BODY_MARKER in payload_text(chat.chat_calls[-1]["messages"])
    # Disabling future extraction must not silently discard the already frozen pages.
    save(chat, read_paper_figures=False)
    for _ in range(3):
        send(chat, own["id"], ids)
        finish(chat)
    assert len(urls(chat.chat_calls[-1]["messages"])) == 24
    assert prepared == chat.chat_prepares == [PAPER_ID]
    assert chat.clients["alice"].get(manifest["images"][0]["url"]).status_code == 200
    assert chat.clients["bob"].get(manifest["images"][0]["url"]).status_code == 404
    before = counts(chat)
    rejected = chat.clients["alice"].post(f"{BASE}/conversations/{own['id']}/turns",
        json=body(chat) | {"image_ids": ids[:1]})
    assert rejected.status_code == 422 and rejected.json()["detail"]["code"] == "chat_images_too_large"
    assert counts(chat) == before and config(chat)["budget"]["used"] == len(chat.chat_calls) == 4


def test_unavailable_paper_pixels_preserve_complete_body_and_honest_manifest(chat, monkeypatch):
    setup_user(chat, read_paper_figures=True)
    unavailable = visuals.empty("unavailable", "network_error")
    monkeypatch.setattr(visuals, "prepare", lambda *args: deepcopy(unavailable))
    own = create(chat, paper_id=PAPER_ID)
    sent, _ = send(chat, own["id"], [])
    finish(chat)
    saved = conversation(chat, own["id"])
    assert saved["material"]["scope"] == "full_text" and saved["material"]["visuals"] == unavailable
    assert turn(chat, own["id"], sent["turn"]["id"])["status"] == "completed"
    assert BODY_MARKER in payload_text(chat.chat_calls[-1]["messages"])
    assert not urls(chat.chat_calls[-1]["messages"]) and len(chat.chat_calls) == 1


def test_rename_is_independent_of_model_config_and_manual_title_survives_sends(chat):
    own = create(chat, paper_id=PAPER_ID)
    before = config(chat)
    renamed = chat.clients["alice"].patch(f"{BASE}/conversations/{own['id']}",
        json={"title": "  手动命名的技术讨论  ", "expected_title_revision": own["title_revision"]})
    assert renamed.status_code == 200 and renamed.json()["title"] == "手动命名的技术讨论"
    assert renamed.json()["title_revision"] == own["title_revision"] + 1 and config(chat) == before
    setup_user(chat)
    sent, _ = send(chat, own["id"], [], content="不会覆盖手工标题")
    again = chat.clients["alice"].patch(f"{BASE}/conversations/{own['id']}",
        json={"title": "排队时也可命名", "expected_title_revision": renamed.json()["title_revision"]})
    assert again.status_code == 200 and not chat.chat_calls
    finish(chat)
    send(chat, own["id"], [], content="English follow-up", language="en")
    finish(chat)
    assert conversation(chat, own["id"])["title"] == "排队时也可命名"
    assert turn(chat, own["id"], sent["turn"]["id"])["status"] == "completed" and len(chat.chat_calls) == 2


def test_concurrent_renames_use_a_separate_optimistic_revision(chat):
    own = create(chat)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda title: chat.clients["alice"].patch(
            f"{BASE}/conversations/{own['id']}", json={"title": title, "expected_title_revision": 0}), ["标题甲", "标题乙"]))
    assert sorted(item.status_code for item in responses) == [200, 409]
    assert next(item for item in responses if item.status_code == 409).json()["detail"]["code"] == "chat_title_conflict"
    assert conversation(chat, own["id"])["title_revision"] == 1 and not chat.chat_calls
    assert config(chat)["revision"] == 0 and config(chat)["budget"]["used"] == 0


@pytest.mark.parametrize("title", ["", "  ", "x" * 121, "unsafe\nline", "unsafe\ttab", "unsafe\x7fcontrol"])
def test_invalid_titles_do_not_mutate_or_call_models(chat, title):
    own = create(chat)
    before = dump(chat.settings.database_path)
    response = chat.clients["alice"].patch(f"{BASE}/conversations/{own['id']}", json={"title": title})
    assert response.status_code == 422 and dump(chat.settings.database_path) == before
    assert not chat.chat_calls and assert_safe(response.json()) is None


def test_default_paper_title_uses_short_paper_and_first_question_without_model(chat):
    paper_title = "UsefulMethod: A Very Long Description That Does Not Belong In A Sidebar " * 3
    with connect(chat.settings.database_path) as db:
        db.execute("UPDATE papers SET data=json_set(data,'$.title',?) WHERE id=?", (paper_title, PAPER_ID))
    setup_user(chat)
    own = create(chat, paper_id=PAPER_ID)
    sent, _ = send(chat, own["id"], [], content="分析该方法与实验设置" * 8)
    title = sent["conversation"]["title"]
    assert title.startswith("UsefulMethod · 分析该方法与实验设置") and len(title) <= 120
    assert paper_title not in title and not chat.chat_calls
    for user in ("bob", "other-admin", "fixture-maintainer"):
        assert chat.clients[user].patch(f"{BASE}/conversations/{own['id']}", json={"title": "other"}).status_code == 404
    assert config(chat)["budget"]["reserved"] == 1
