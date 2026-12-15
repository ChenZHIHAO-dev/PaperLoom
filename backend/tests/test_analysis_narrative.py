"""单次连贯解读的离线流程验收；合成响应不代表真实模型的科学质量。

检查全文范围、一次计费、双语缓存、可选来源及基本格式边界。特意不把
字数、逐数字匹配或第二次模型审阅重新引入新流程。
"""

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import automatic, evidence, materials, narrative, provider, routes, service
from app.db import connect
from app.settings import get_settings
from test_analysis_automatic import PAPER_ID, app, offline, rows, settings
from test_analysis_fulltext import cached, full_material
from test_analysis_streaming import ByteResponse, stream_bytes


PRIVATE = "PRIVATE-NOTE-AND-PRIVATE-EXCERPT-NOT-AN-ANALYSIS-INPUT"
PRIVATE_AUDIT = "PRIVATE-PROVIDER-AUDIT-NOT-PUBLIC-READING"
BODY_MARKER = "NARRATIVE-ORIGINAL-BODY-MUST-OCCUR-ONLY-IN-USER-DATA"
ZH = {
    "problem": "作者关心连续运动中的抓取问题。已有方法需要在执行过程与控制要求之间权衡，因此本文研究相应的方法设计。",
    "evidence": "文中以所报告的观察说明这一问题。理解这些观察时，需要保留原有的实验对象和运动主体，避免改变问题设定。",
    "method": "方法使用具有渐缩结构的机械臂，沿 380 mm 的长度从 35 mm 变化到 7 mm。\n\n在此基础上，作者说明抓取如何在机器人不停顿的情况下完成。",
    "validation": "实验围绕给定抓取任务比较所述控制器和基线。结果应结合实际任务条件理解；未报告的测量继续保留为未知。",
}
EN = {
    "problem": "The authors study grasping during continuous motion. Existing methods trade execution requirements against control requirements, motivating the proposed design.",
    "evidence": "The reported observations motivate this problem. Their interpretation retains the original experimental object and moving actor rather than changing the task.",
    "method": "The method uses a tapered arm that changes from 35 mm to 7 mm along a length of 380 mm.\n\nThe authors then explain how grasping proceeds without stopping the robot.",
    "validation": "Experiments compare the described controller with a baseline on the stated grasping task. Results retain the reported task conditions, and unreported measurements remain unknown.",
}


@pytest.fixture(autouse=True)
def no_live_transport(monkeypatch):
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("Use an offline model transport"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No live body retrieval in tests"))


@pytest.fixture
def narrative_app(app, monkeypatch):
    app.state.settings = replace(app.state.settings, analysis_enabled=True, analysis_max_chars=None,
        analysis_max_output_tokens=None, analysis_daily_requests=30)
    material = full_material([
        {"id": "pdf-page-7", "label": "PDF page 7", "page": 7,
         "url": f"https://arxiv.org/pdf/{PAPER_ID}v1#page=7",
         "text": BODY_MARKER + "\nThe tapered geometry changes from 35 mm to 7 mm over 380 mm. "
                 "The robot grasps without stopping.\n" + "Complete acquired method context.\n" * 700},
        {"id": "pdf-page-8", "label": "PDF page 8", "page": 8,
         "url": f"https://arxiv.org/pdf/{PAPER_ID}v1#page=8",
         "text": "Experiments compare the described controller with a baseline.\n"
                 + "Complete acquired evaluation context, including its qualifications.\n" * 700},
    ])
    app.state.fixture_material = cached(monkeypatch, material)
    return app


def config(app):
    return app.state.settings


def content_for(request=None):
    ids = [request["source_units"][0]["id"]] if request else []
    return {"sections": {field: {"text_zh": ZH[field], "text_en": EN[field], "source_ids": list(ids)}
                         for field in service.FIELDS}}


def offline_model(monkeypatch, *, mutate=None, on_call=None, error=None):
    calls = []

    def generate(settings, request, language):
        calls.append({"request": deepcopy(request), "language": language})
        if on_call:
            on_call(settings, request)
        if error:
            raise error
        content = content_for(request)
        if mutate:
            mutate(content)
        return {"content": content, "usage": {"input_tokens": 100, "output_tokens": 40},
                "raw_response": {"finish_reason": "stop", "content": json.dumps(content),
                                 "audit_fixture": PRIVATE_AUDIT}}

    monkeypatch.setattr(service, "generate", generate)
    return calls


def run(app, entry="background"):
    pending = automatic.enqueue_due(config(app))
    worker = automatic.run_queued if entry == "background" else narrative.run_queued
    return [job_id for job_id in pending if worker(config(app), job_id)]


def dump(path):
    with connect(path) as db:
        return "\n".join(db.iterdump())


def frozen_part(app):
    parts = automatic.parts_for(config(app), app.state.fixture_material)
    assert len(parts) == 1
    return parts[0]


@pytest.mark.parametrize("entry", ["background", "worker"])
def test_one_call_publishes_coherent_bilingual_sections_without_review(narrative_app, monkeypatch, entry):
    calls = offline_model(monkeypatch)
    run(narrative_app, entry)
    path = config(narrative_app).database_path
    jobs, attempts = rows(path), rows(path, "paper_analysis_attempts")
    assert len(jobs) == len(attempts) == len(calls) == 1
    assert jobs[0]["status"] == "completed" and attempts[0]["attempt_index"] == 0
    assert json.loads(jobs[0]["data"])["prompt_version"] == narrative.PROMPT_VERSION
    assert len(rows(path, "analysis_call_reservations")) == 1
    assert calls[0]["language"] == "zh"
    assert calls[0]["request"]["analysis_workflow"] == narrative.WORKFLOW == "narrative-v1"
    assert calls[0]["request"]["analysis_phase"] == "generate"
    assert "draft" not in calls[0]["request"] and "program_diagnostics" not in calls[0]["request"]
    assert "facts" not in json.dumps(json.loads(attempts[0]["response"])["content"])
    for language, expected in (("zh", ZH), ("en", EN)):
        state = automatic.reading_status(config(narrative_app), PAPER_ID, language)
        job = state["analysis"]
        assert state["status"] == "completed" and job["review_status"] == "ai_generated"
        assert job["api_progress"] == {"completed": 1, "total": 1}
        assert job["chunk_progress"] == {"completed": 1, "total": 1}
        for field in service.FIELDS:
            item = job["result"]["sections"][field]
            assert item["text"] == expected[field]
            assert not item.get("fragments")
        assert "\n\n" in job["result"]["sections"]["method"]["text"]
        assert "automated_review" not in job


def test_whole_acquired_body_is_sent_once_without_abstract_substitution(narrative_app, monkeypatch):
    calls = offline_model(monkeypatch)
    run(narrative_app)
    request = calls[0]["request"]
    original = "".join(block["text"] for block in narrative_app.state.fixture_material["blocks"])
    assert len(original) > 50000
    assert "blocks" not in request and request["scope"] == "full_text"
    assert "".join(unit["text"] for unit in request["source_units"]) == original
    assert json.dumps(request).count(BODY_MARKER) == 1
    state = automatic.reading_status(config(narrative_app), PAPER_ID, "zh")
    assert state["analysis"]["material_metadata"]["coverage"] == "full_text"
    assert state["analysis"]["material_metadata"]["format"] == "pdf"


def test_unknown_optional_sources_do_not_discard_prose_or_invent_quotes(narrative_app, monkeypatch):
    def unknown(content):
        for item in content["sections"].values():
            item["source_ids"] += [PRIVATE_AUDIT + "-missing-source"]
    calls = offline_model(monkeypatch, mutate=unknown)
    run(narrative_app)
    path = config(narrative_app).database_path
    assert len(calls) == 1 and rows(path)[0]["status"] == "completed"
    state = automatic.reading_status(config(narrative_app), PAPER_ID, "zh")
    assert PRIVATE_AUDIT not in json.dumps(state)
    for field in service.FIELDS:
        item = state["analysis"]["result"]["sections"][field]
        assert item["text"] == ZH[field]
        assert item["evidence"]
        for quote in item["evidence"]:
            block = next(block for block in narrative_app.state.fixture_material["blocks"]
                         if block["id"] == quote["block_id"])
            assert quote["quote"] == block["text"][quote["start"]:quote["end"]]
            assert quote["page"] == block["page"] and quote["url"] == block["url"]
    assert json.loads(rows(path, "paper_analysis_attempts")[0]["diagnostics"])


@pytest.mark.parametrize("references", ["omitted", "empty"])
def test_optional_sources_may_be_absent_with_no_repair_call(narrative_app, monkeypatch, references):
    def remove(content):
        for item in content["sections"].values():
            if references == "omitted":
                item.pop("source_ids")
            else:
                item["source_ids"] = []
    calls = offline_model(monkeypatch, mutate=remove)
    run(narrative_app)
    state = automatic.reading_status(config(narrative_app), PAPER_ID, "en")
    assert state["status"] == "completed" and len(calls) == 1
    assert all(not item["evidence"] for item in state["analysis"]["result"]["sections"].values())


def test_basic_format_does_not_invoke_old_numeric_comparison_or_depth_gates(narrative_app, monkeypatch):
    part = frozen_part(narrative_app)
    wire = narrative.request(part)
    content = content_for(wire)
    content["sections"]["problem"].update(text_zh="研究动机。", text_en="Research motivation.")
    before = deepcopy(content)
    monkeypatch.setattr(service, "validate_language", lambda *args, **kwargs: pytest.fail("No strict language-ratio gate"))
    result = narrative.finalize(content, part)
    assert content == before
    assert result["localized"]["zh"]["sections"]["problem"]["text"] == "研究动机。"
    assert result["localized"]["en"]["sections"]["method"]["text"] == EN["method"]


@pytest.mark.parametrize("damage", ["missing_section", "missing_zh", "blank_en", "non_text"])
def test_missing_required_content_fails_once_without_publishing_partial_fields(narrative_app, monkeypatch, damage):
    def corrupt(content):
        item = content["sections"]["method"]
        if damage == "missing_section":
            content["sections"].pop("validation")
        elif damage == "missing_zh":
            item.pop("text_zh")
        elif damage == "blank_en":
            item["text_en"] = " \n\t"
        else:
            item["text_zh"] = {"unexpected": "object"}
    calls = offline_model(monkeypatch, mutate=corrupt)
    run(narrative_app)
    path = config(narrative_app).database_path
    assert len(calls) == 1 and rows(path)[0]["status"] == "failed" and rows(path)[0]["result"] is None
    for language in ("zh", "en"):
        assert automatic.reading_status(config(narrative_app), PAPER_ID, language)["analysis"]["result"] is None
    automatic.initialize(path)
    monkeypatch.setattr(service, "stamp", lambda: "2099-10-09T00:00:01+00:00")
    run(narrative_app)
    run(narrative_app, "worker")
    assert len(calls) == 1 and len(rows(path)) == len(rows(path, "analysis_call_reservations")) == 1


@pytest.mark.parametrize("code", ["invalid_model_response", "incomplete_model_output", "provider_timeout"])
def test_transport_failure_retains_one_attempt_and_never_retries_after_restart(narrative_app, monkeypatch, code):
    error = provider.ProviderError(code)
    error.raw_response = {"content": PRIVATE_AUDIT, "finish_reason": "length"}
    calls = offline_model(monkeypatch, error=error)
    run(narrative_app)
    path = config(narrative_app).database_path
    state = automatic.reading_status(config(narrative_app), PAPER_ID, "zh")
    assert state["status"] == "failed" and state["analysis"]["error_code"] == code
    assert state["analysis"]["analysis_stage"] == "generation_failed"
    assert state["analysis"]["result"] is None and PRIVATE_AUDIT not in json.dumps(state)
    original = {table: rows(path, table) for table in ("paper_analysis_jobs", "paper_analysis_attempts", "analysis_call_reservations")}
    automatic.initialize(path)
    monkeypatch.setattr(service, "stamp", lambda: "2099-10-10T00:00:01+00:00")
    run(narrative_app)
    run(narrative_app, "worker")
    assert len(calls) == 1
    assert {table: rows(path, table) for table in original} == original


def test_one_remaining_daily_call_can_complete_a_whole_reading(narrative_app, monkeypatch):
    narrative_app.state.settings = replace(config(narrative_app), analysis_daily_requests=1)
    calls = offline_model(monkeypatch)
    run(narrative_app)
    assert len(calls) == 1
    assert rows(config(narrative_app).database_path)[0]["status"] == "completed"
    run(narrative_app)
    assert len(calls) == 1


@pytest.mark.parametrize("entry", ["background", "worker"])
def test_a_split_input_plan_is_rejected_before_any_charge_or_request(narrative_app, monkeypatch, entry):
    narrative_app.state.settings = replace(config(narrative_app), analysis_max_chars=1000)
    calls = offline_model(monkeypatch)
    with pytest.raises(provider.ProviderError) as caught:
        run(narrative_app, entry)
    assert caught.value.code == "single_part_required"
    path = config(narrative_app).database_path
    assert calls == [] and rows(path) == []
    assert rows(path, "paper_analysis_attempts") == rows(path, "analysis_call_reservations") == []


def test_restart_while_a_call_is_uncertain_does_not_publish_or_resend(narrative_app, monkeypatch):
    def restart(settings, request):
        automatic.initialize(settings.database_path)
    calls = offline_model(monkeypatch, on_call=restart)
    run(narrative_app)
    path = config(narrative_app).database_path
    job = rows(path)[0]
    assert job["status"] == "interrupted" and job["result"] is None
    original = {table: rows(path, table) for table in ("paper_analysis_jobs", "paper_analysis_parts",
        "paper_analysis_attempts", "analysis_call_reservations")}
    monkeypatch.setattr(service, "stamp", lambda: "2099-10-11T00:00:01+00:00")
    run(narrative_app)
    run(narrative_app, "worker")
    assert len(calls) == 1
    assert {table: rows(path, table) for table in original} == original


def test_get_language_switch_refresh_and_disabled_read_reuse_persisted_output(narrative_app, monkeypatch):
    calls = offline_model(monkeypatch)
    run(narrative_app)
    path = config(narrative_app).database_path
    automatic.initialize(path)
    original = dump(path)
    request = SimpleNamespace(app=narrative_app)
    identifier = rows(path)[0]["id"]
    for language in ("zh", "en", "zh", "en"):
        state = routes.reading(PAPER_ID, request, language=language)
        assert state["status"] == "completed" and state["analysis"]["id"] == identifier
        assert state["analysis"]["language"] == language
        assert state["analysis"]["result"]["sections"]["method"]["text"] == (ZH if language == "zh" else EN)["method"]
    assert dump(path) == original
    disabled = replace(config(narrative_app), analysis_enabled=False, analysis_api_key="")
    assert automatic.reading_status(disabled, PAPER_ID, "en")["status"] == "completed"
    run(narrative_app)
    run(narrative_app, "worker")
    assert len(calls) == 1 and dump(path) == original


def test_private_notes_results_and_provider_audits_stay_out_of_public_results(narrative_app, monkeypatch):
    path = config(narrative_app).database_path
    with connect(path) as db:
        user_id = db.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO library VALUES(?,?,?,?,?)", (user_id, PAPER_ID, 1, PRIVATE, 12345))
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("private-narrative-fixture", user_id, PAPER_ID, "private-key", "completed",
             json.dumps({"scope": "excerpt", "excerpt": PRIVATE}), service.stamp(), service.stamp(),
             json.dumps({"private_result": PRIVATE}), None))
    protected = {table: rows(path, table) for table in ("papers", "library", "analysis_jobs", "paper_analysis_reviews")}
    calls = offline_model(monkeypatch)
    run(narrative_app)
    assert PRIVATE not in json.dumps(calls)
    public = json.dumps(automatic.reading_status(config(narrative_app), PAPER_ID, "zh"))
    assert PRIVATE not in public and PRIVATE_AUDIT not in public
    assert config(narrative_app).analysis_api_key not in public
    assert config(narrative_app).analysis_api_base_url not in public
    assert {table: rows(path, table) for table in protected} == protected
    assert PRIVATE_AUDIT in rows(path, "paper_analysis_attempts")[0]["response"]


def test_two_workers_cannot_send_the_same_single_call(narrative_app, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    def while_running(settings, request):
        entered.set()
        assert release.wait(8)
    calls = offline_model(monkeypatch, on_call=while_running)
    identifier = automatic.enqueue_due(config(narrative_app))[0]
    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(automatic.run_queued, config(narrative_app), identifier)
        try:
            assert entered.wait(5)
            second = workers.submit(automatic.run_queued, config(narrative_app), identifier)
            second.result(timeout=5)
            assert len(calls) == 1
        finally:
            release.set()
        first.result(timeout=5)
    path = config(narrative_app).database_path
    assert rows(path)[0]["status"] == "completed"
    assert len(rows(path, "paper_analysis_attempts")) == len(rows(path, "analysis_call_reservations")) == 1


def test_material_change_during_request_cannot_publish_under_the_old_version(narrative_app, monkeypatch):
    def change_source(settings, request):
        material = narrative_app.state.fixture_material
        material["blocks"][0]["text"] += " New source revision."
        material["source_hash"] = hashlib.sha256(json.dumps(material["blocks"], sort_keys=True).encode()).hexdigest()
    calls = offline_model(monkeypatch, on_call=change_source)
    identifier = automatic.enqueue_due(config(narrative_app))[0]
    automatic.run_queued(config(narrative_app), identifier)
    job = rows(config(narrative_app).database_path)[0]
    assert job["status"] != "completed" and job["result"] is None
    assert len(calls) == 1


def test_complete_abstract_fallback_keeps_scope_reason_and_has_no_fabricated_pages(narrative_app, monkeypatch):
    material = full_material([{"id": "abstract-1", "label": "Complete original abstract",
        "text": "The robot grasps without stopping. The tapered geometry extends over 380 mm."}], scope="abstract")
    material["metadata"].update(format="abstract", coverage="abstract", fallback_reason="access_denied")
    narrative_app.state.fixture_material = cached(monkeypatch, material)
    calls = offline_model(monkeypatch)
    run(narrative_app)
    state = automatic.reading_status(config(narrative_app), PAPER_ID, "zh")
    assert state["status"] == "completed" and len(calls) == 1
    assert state["analysis"]["material_scope"] == "abstract"
    assert state["analysis"]["material_metadata"]["fallback_reason"] == "access_denied"
    assert calls[0]["request"]["scope"] == "abstract"
    assert all("page" not in unit for unit in calls[0]["request"]["source_units"])


@pytest.mark.parametrize("legacy_status", ["automated_review_passed", "source_reviewed", "failed", "interrupted"])
def test_historical_successes_failures_and_charges_are_read_without_old_execution(narrative_app, monkeypatch, legacy_status):
    settings = config(narrative_app)
    path, now, job_id = settings.database_path, service.stamp(), "historical-paid-fixture"
    material, part = narrative_app.state.fixture_material, frozen_part(narrative_app)
    policy = automatic.policy_for(settings, "zh")
    policy.pop("narrative")
    policy.update(prompt="historical-rules", auto_review={"workflow": "api-review-v1"})
    success = legacy_status in {"automated_review_passed", "source_reviewed"}
    status = "completed" if success else legacy_status
    if legacy_status == "source_reviewed":
        policy["auto_review"] = None
    data = {"material_scope": "full_text", "material_metadata": material["metadata"],
            "material_is_excerpt": False, "language": "zh", "source_hash": material["source_hash"],
            "paper_version": material["paper_version"], "api_progress": {"completed": 2 if success else 0, "total": 2}}
    if success:
        data["review_status"] = legacy_status
    saved = narrative.result_for(narrative.finalize(content_for(narrative.request(part)), part), part, {}) if success else None
    with connect(path) as db:
        db.execute("INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (
            job_id, PAPER_ID, "zh", "historical-cache", status, json.dumps(data), json.dumps(material),
            json.dumps(policy), now, now, json.dumps(saved) if saved else None, None if success else "provider_timeout"))
        db.execute("INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)", (
            job_id, 0, status, json.dumps(part), json.dumps(saved) if saved else None, None, now))
        for index in range(2 if success else 1):
            db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)", (
                job_id, 0, index, "{}", "{}", None, status, now, now))
            assert service.reserve_call(db, settings, "public", job_id, index, start=True)
            service.finish_call(db, "public", job_id, index, status)
    job = rows(path)[0]
    original = {table: rows(path, table) for table in ("paper_analysis_jobs", "paper_analysis_parts",
        "paper_analysis_attempts", "paper_analysis_reviews", "analysis_call_reservations")}
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("A workflow change must not silently regenerate a paid paper"))
    for language in ("zh", "en"):
        state = automatic.reading_status(config(narrative_app), PAPER_ID, language)
        assert state["status"] == job["status"] and state["analysis"]["id"] == job["id"]
        if not success:
            assert state["analysis"]["result"] is None
        else:
            assert state["analysis"]["review_status"] == legacy_status
            assert state["analysis"]["result"]["sections"]["method"]["text"]
    run(narrative_app)
    run(narrative_app, "worker")
    assert {table: rows(path, table) for table in original} == original


@pytest.mark.parametrize("stream", [False, True])
def test_actual_provider_messages_carry_narrative_system_rules_and_one_complete_body(narrative_app, monkeypatch, stream):
    monkeypatch.setenv("ANALYSIS_JSON_MODE", "prompt")
    monkeypatch.setenv("ANALYSIS_THINKING", "true")
    part = frozen_part(narrative_app)
    wire = narrative.request(part)
    output = content_for(wire)
    raw = json.dumps(output, ensure_ascii=False)
    requests = []
    class Opener:
        def open(self, request, timeout):
            requests.append({"payload": json.loads(request.data), "timeout": timeout})
            if stream:
                return ByteResponse(stream_bytes(raw, usage={"prompt_tokens": 100, "completion_tokens": 40}))
            return ByteResponse(json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": raw}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 40}}).encode(), content_type="application/json")
    monkeypatch.setattr(provider, "build_opener", lambda *args: Opener())
    effective = replace(config(narrative_app), analysis_stream=stream, analysis_timeout_seconds=900,
                        analysis_thinking=True, analysis_json_mode="prompt")
    result = provider.generate(effective, wire, "zh")
    assert result["content"] == output and len(requests) == 1
    payload = requests[0]["payload"]
    assert payload["stream"] is stream and payload["chat_template_kwargs"] == {"thinking": True}
    assert "max_tokens" not in payload and "max_completion_tokens" not in payload
    system, user = payload["messages"]
    assert system["role"] == "system" and user["role"] == "user"
    assert any("\u3400" <= char <= "\u9fff" for char in system["content"])
    assert "论断1" in system["content"] or "论断" in system["content"]
    assert BODY_MARKER not in system["content"] and PRIVATE not in user["content"]
    sent = json.loads(user["content"])
    assert "blocks" not in sent and sent["analysis_workflow"] == "narrative-v1"
    assert "".join(unit["text"] for unit in sent["source_units"]) == "".join(block["text"] for block in part["blocks"])
    assert user["content"].count(BODY_MARKER) == 1


def test_environment_defaults_to_narrative_even_with_old_auto_review_flag(tmp_path, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "fixture-narrative-password")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "must-not-be-created.sqlite3"))
    monkeypatch.delenv("ANALYSIS_WORKFLOW", raising=False)
    monkeypatch.setenv("ANALYSIS_BILINGUAL", "true")
    monkeypatch.setenv("ANALYSIS_AUTO_REVIEW", "true")
    configured = get_settings()
    assert automatic.policy_for(configured, "zh")["narrative"]["workflow"] == "narrative-v1"
    assert not configured.database_path.exists()


def test_removing_environment_model_config_keeps_shared_success_readable_without_calls(narrative_app, monkeypatch):
    calls = offline_model(monkeypatch)
    run(narrative_app)
    settings = config(narrative_app)
    identifier = rows(settings.database_path)[0]["id"]
    original = dump(settings.database_path)
    cleared = replace(settings, analysis_enabled=False, analysis_model="", analysis_api_base_url="", analysis_api_key="")
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Cached reading must never call the model"))
    monkeypatch.setattr(materials, "prepare", lambda *args: pytest.fail("Cached reading must never fetch text"))
    for language in ("zh", "en", "zh"):
        state = automatic.reading_status(cleared, PAPER_ID, language)
        assert state["status"] == "completed" and state["analysis"]["id"] == identifier
        assert state["analysis"]["review_status"] == "ai_generated"
        assert state["analysis"]["result"]["sections"]["method"]["text"] == (ZH if language == "zh" else EN)["method"]
    assert dump(settings.database_path) == original and len(calls) == 1
