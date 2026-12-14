"""The two-phase API workflow uses offline models and immutable public sources.

Passing these checks establishes lifecycle, billing and source boundaries. It
does not establish scientific correctness of an actual provider's review.
"""

import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import automatic, evidence, materials, provider, review, routes, runtime, service, smoke
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_fulltext import cached


INITIAL_ZH = "初稿阶段描述："
FINAL_ZH = "复核阶段描述："
FINAL_EN = "Reviewed final explanation: "
PRIVATE = "PRIVATE-BOOKMARK-EXCERPT-AND-REVIEW-NOTE"
PRIVATE_THOUGHT = "PRIVATE-PROVIDER-REASONING-MUST-STAY-IN-AUDIT"
ZH_TEXTS = [
    "作者从所给原文解释观测数据的处理问题，并明确区分方法设计与报告结果的适用条件；这些说明以被引用的来源段落为边界，保留原文的限定内容。",
    "该说明进一步交代输入信息如何经过方法处理，以及评价结果应在什么条件下理解；没有报告的条件继续保留为缺失，不能从方法名称推断额外的实验或结论。",
]
EN_TEXTS = [
    "The authors explain the processing of observation data using the cited source context, describe the stated operating assumptions, and retain the qualifications and limitations actually expressed in the available text.",
    "The explanation describes how the stated input is processed and the conditions under which the reported observations should be interpreted, while leaving unreported conditions missing rather than inferring additional experiments or conclusions.",
]


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("Only an offline API fixture is allowed"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No source network in pipeline tests"))


def public_material(scope="full_text"):
    if scope == "full_text":
        blocks = [{"id": f"pdf-page-{page}", "label": f"PDF page {page}", "page": page,
            "url": f"https://arxiv.org/pdf/{PAPER_ID}v1#page={page}",
            "text": ("The controller processes observation data using the described method. "
                     "The authors evaluate the observations under stated operating conditions.\n") +
                    ("Exact acquired context and qualifications are retained in source order. \n" * 240)}
            for page in (7, 8)]
    else:
        blocks = [{"id": "abstract-1", "label": "Complete original abstract",
                   "text": "The controller processes observation data using the described method. The authors evaluate the reported observations."}]
    return {"title": "Synthetic API review fixture", "authors": ["Fixture Author"], "scope": scope,
        "blocks": blocks, "paper_version": PAPER_ID + "v1", "abstract_is_excerpt": False,
        "source_hash": hashlib.sha256(json.dumps(blocks, sort_keys=True).encode()).hexdigest(),
        "metadata": {"format": "pdf" if scope == "full_text" else "abstract", "coverage": scope,
            "source_url": f"https://arxiv.org/pdf/{PAPER_ID}v1" if scope == "full_text" else f"https://arxiv.org/abs/{PAPER_ID}",
            "parser_version": "fixture-api-review-v1", "fallback_reason": None if scope == "full_text" else "access_denied"}}


def rich_content(request, *, final=False):
    content = {group: {field: {"status": "not_reported", "claims": []} for field in fields}
               for group, fields in evidence.FIELDS.items()}
    fields = service.FIELDS if request["scope"] == "full_text" else ("method",)
    for field in fields:
        claims = []
        for index in range(2 if request["scope"] == "full_text" else 1):
            claims.append({"text_zh": (FINAL_ZH if final else INITIAL_ZH) + ZH_TEXTS[index],
                "text_en": (FINAL_EN if final else "Initial draft explanation: ") + EN_TEXTS[index],
                "source_ids": [request["source_units"][0]["id"]], "facts": []})
        content["sections"][field] = {"status": "supported", "claims": claims}
    return content


def reviewed_content(request):
    analysis = rich_content(request, final=True)
    checks = [{"group": group, "field": field, "claim_index": index, "verdict": "supported",
               "source_ids": deepcopy(claim["source_ids"]),
               **({"support_zh": "所引原文描述了该方法处理观测数据的步骤和适用条件，支持此处保留限定条件的论断。",
                   "support_en": "The selected source describes the processing steps and operating conditions, supporting this qualified claim."}
                  if request.get("review_contract") == runtime.REVIEW_CONTRACT else {})}
        for group in evidence.FIELDS for field, item in analysis[group].items()
        for index, claim in enumerate(item["claims"])]
    return {"analysis": analysis, "review": {"checks": checks, "issues": []}}


def offline_model(monkeypatch, *, initial=None, final=None, error_phase=None, error_code="provider_connection", on_review=None):
    calls = []
    def generate(settings, request, language):
        phase = request["analysis_phase"]
        assert phase in {"generate", "review"} and request["analysis_workflow"] == "api-review-v1"
        assert language == "zh" and "blocks" not in request
        calls.append({"phase": phase, "request": deepcopy(request), "language": language})
        if phase == "review" and on_review:
            on_review(settings, request)
        if phase == error_phase:
            raise provider.ProviderError(error_code)
        content = rich_content(request) if phase == "generate" else reviewed_content(request)
        mutator = initial if phase == "generate" else final
        if mutator:
            mutator(content)
        return {"content": content, "usage": {"input_tokens": 100, "output_tokens": 50},
                "raw_response": {"finish_reason": "stop", "content": json.dumps(content), "reasoning_content": PRIVATE_THOUGHT}}
    monkeypatch.setattr(service, "generate", generate)
    return calls


@pytest.fixture
def api_app(app, monkeypatch):
    assert app.state.settings.analysis_auto_review is False
    app.state.settings = replace(app.state.settings, analysis_auto_review=True, analysis_bilingual=True,
        analysis_enabled=True, analysis_max_chars=None, analysis_max_output_tokens=None, analysis_daily_requests=10)
    app.state.fixture_material = cached(monkeypatch, public_material())
    monkeypatch.setattr(materials, "prepare", lambda settings, paper: materials.select(settings, paper))
    return app


def config(app):
    return app.state.settings


def run(app, entry="background", **kwargs):
    if entry == "background":
        return automatic.process_batch(config(app))
    return smoke.run(replace(config(app), analysis_enabled=False), PAPER_ID, max_calls=config(app).analysis_daily_requests, **kwargs)


def dump(path):
    with connect(path) as db:
        return "\n".join(db.iterdump())


def dictionaries(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from dictionaries(item)
    elif isinstance(value, list):
        for item in value:
            yield from dictionaries(item)


def assert_full_source(material, request):
    units = request["source_units"]
    assert "blocks" not in request
    if units and "block_id" not in units[0]:
        # Model-facing aliases omit internal offsets; all original characters still
        # appear exactly once in order, and the frozen part retains the locators.
        assert "".join(unit["text"] for unit in units) == "".join(block["text"] for block in material["blocks"])
        assert len({unit["id"] for unit in units}) == len(units)
        assert all(item["source_ids"] and set(item["source_ids"]) <= {unit["id"] for unit in units}
                   for item in request["source_aliases"])
        return
    for block in material["blocks"]:
        selected = sorted((unit for unit in units if unit["block_id"] == block["id"]), key=lambda unit: unit["start"])
        cursor = 0
        for unit in selected:
            assert unit["start"] == cursor and unit["text"] == block["text"][unit["start"]:unit["end"]]
            cursor = unit["end"]
        assert cursor == len(block["text"])
        assert "".join(unit["text"] for unit in selected) == block["text"]


@pytest.mark.parametrize("entry", ["background", "smoke"])
def test_a_valid_initial_draft_still_gets_one_review_and_only_final_output_is_published(api_app, monkeypatch, entry):
    def while_reviewing(settings, request):
        assert len(rows(settings.database_path, "paper_analysis_attempts")) == 2
        for language in ("zh", "en"):
            state = automatic.reading_status(settings, PAPER_ID, language)
            assert state["status"] == "running" and state["analysis"]["result"] is None
            assert INITIAL_ZH not in json.dumps(state, ensure_ascii=False)
    calls = offline_model(monkeypatch, on_review=while_reviewing)
    run(api_app, entry)
    path = config(api_app).database_path
    assert [call["phase"] for call in calls] == ["generate", "review"]
    jobs, attempts = rows(path), rows(path, "paper_analysis_attempts")
    assert len(jobs) == 1 and jobs[0]["status"] == "completed"
    assert [attempt["attempt_index"] for attempt in attempts] == [0, 1]
    assert len(rows(path, "analysis_call_reservations")) == 2
    for call in calls:
        assert_full_source(api_app.state.fixture_material, call["request"])
    for language, prefix in (("zh", FINAL_ZH), ("en", FINAL_EN)):
        state = automatic.reading_status(config(api_app), PAPER_ID, language)
        assert state["status"] == "completed" and state["analysis"]["review_status"] == "automated_review_passed"
        assert state["analysis"]["api_progress"] == {"completed": 2, "total": 2}
        assert prefix in state["analysis"]["result"]["sections"]["method"]["text"]
    assert json.loads(attempts[0]["response"])["content"]["sections"]["method"]["claims"][0]["text_zh"].startswith(INITIAL_ZH)


@pytest.mark.parametrize("violation", ["schema", "source_and_number"])
def test_parseable_invalid_initial_analysis_is_diagnosed_and_sent_to_the_review_phase(api_app, monkeypatch, violation):
    def corrupt(content):
        if violation == "schema":
            del content["conditions"]["metrics"]
        else:
            content["sections"]["method"]["claims"][0]["source_ids"] = ["invalid-source-id"]
            claim = content["sections"]["validation"]["claims"][1]
            claim["text_zh"] += "作者另外报告 99 GPU 工作进程。"
            claim["text_en"] += " The authors also report 99 GPU workers."
    calls = offline_model(monkeypatch, initial=corrupt)
    run(api_app)
    assert len(calls) == 2 and rows(config(api_app).database_path)[0]["status"] == "completed"
    details = [item for item in dictionaries(calls[1]["request"]) if "reason" in item and "claim_index" in item]
    assert details
    if violation == "source_and_number":
        locations = {(item.get("group"), item.get("field"), item.get("claim_index")) for item in details}
        assert ("sections", "method", 0) in locations and ("sections", "validation", 1) in locations


@pytest.mark.parametrize("code", ["invalid_model_response", "incomplete_model_output", "provider_connection"])
def test_unparseable_truncated_or_uncertain_first_call_stops_without_a_blind_review(api_app, monkeypatch, code):
    calls = offline_model(monkeypatch, error_phase="generate", error_code=code)
    run(api_app)
    path = config(api_app).database_path
    assert [call["phase"] for call in calls] == ["generate"]
    assert rows(path)[0]["status"] == "failed" and rows(path)[0]["result"] is None
    assert len(rows(path, "paper_analysis_attempts")) == len(rows(path, "analysis_call_reservations")) == 1
    automatic.initialize(path)
    monkeypatch.setattr(service, "stamp", lambda: "2099-06-01T00:00:01+00:00")
    run(api_app)
    run(api_app, "smoke")
    assert len(calls) == 1 and len(rows(path)) == 1


@pytest.mark.parametrize("failure", ["invalid_final", "timeout"])
def test_failed_second_call_never_publishes_the_good_draft_or_receives_another_attempt(api_app, monkeypatch, failure):
    def corrupt(content):
        content["analysis"]["sections"]["method"]["claims"][0]["source_ids"] = ["invalid-final-id"]
    calls = offline_model(monkeypatch, final=corrupt if failure == "invalid_final" else None,
                          error_phase="review" if failure == "timeout" else None)
    run(api_app)
    path = config(api_app).database_path
    job = rows(path)[0]
    assert job["status"] == "failed" and job["result"] is None and len(calls) == 2
    assert automatic.reading_status(config(api_app), PAPER_ID, "en")["analysis"]["result"] is None
    attempts = rows(path, "paper_analysis_attempts")
    automatic.initialize(path)
    monkeypatch.setattr(service, "stamp", lambda: "2099-06-02T00:00:01+00:00")
    run(api_app)
    run(api_app, "smoke")
    with pytest.raises(ValueError, match="api_review_retry_forbidden"):
        automatic.retry_failed(config(api_app), PAPER_ID, apply=True)
    with pytest.raises(smoke.SmokeError, match="api_review_manual_repair_forbidden"):
        smoke.repair(replace(config(api_app), analysis_enabled=False), PAPER_ID, job["id"], apply=True)
    assert len(calls) == 2 and len(rows(path)) == 1 and rows(path, "paper_analysis_attempts") == attempts


@pytest.mark.parametrize("entry", ["background", "smoke"])
def test_daily_budget_wait_persists_the_draft_and_resumes_only_review_on_the_next_day(api_app, monkeypatch, entry):
    api_app.state.settings = replace(config(api_app), analysis_daily_requests=1)
    calls = offline_model(monkeypatch)
    run(api_app, entry)
    path = config(api_app).database_path
    job = rows(path)[0]
    assert job["status"] == "budget_wait" and job["result"] is None
    assert json.loads(job["data"])["api_progress"] == {"completed": 1, "total": 2}
    assert [call["phase"] for call in calls] == ["generate"]
    first_attempt = rows(path, "paper_analysis_attempts")[0]
    automatic.initialize(path)
    monkeypatch.setattr(service, "stamp", lambda: "2099-06-03T00:00:01+00:00")
    run(api_app, entry)
    assert [call["phase"] for call in calls] == ["generate", "review"]
    assert rows(path)[0]["id"] == job["id"] and rows(path)[0]["status"] == "completed"
    assert rows(path, "paper_analysis_attempts")[0] == first_attempt
    assert len(rows(path, "analysis_call_reservations")) == 2


@pytest.mark.parametrize("entry", ["background", "smoke"])
def test_multiple_input_parts_are_rejected_before_any_call_or_reservation(api_app, monkeypatch, entry):
    api_app.state.settings = replace(config(api_app), analysis_max_chars=1000)
    calls = offline_model(monkeypatch)
    exception = provider.ProviderError if entry == "background" else smoke.SmokeError
    with pytest.raises(exception) as caught:
        run(api_app, entry)
    assert caught.value.code == "single_part_required"
    path = config(api_app).database_path
    assert calls == [] and rows(path) == []
    assert rows(path, "analysis_call_reservations") == rows(path, "paper_analysis_attempts") == []


def test_complete_abstract_fallback_uses_both_phases_and_keeps_honest_coverage(api_app, monkeypatch):
    api_app.state.fixture_material = cached(monkeypatch, public_material("abstract"))
    calls = offline_model(monkeypatch)
    run(api_app)
    state = automatic.reading_status(config(api_app), PAPER_ID, "zh")
    assert state["status"] == "completed" and len(calls) == 2
    assert state["analysis"]["material_scope"] == "abstract"
    assert state["analysis"]["material_metadata"]["coverage"] == "abstract"
    assert state["analysis"]["material_metadata"]["fallback_reason"] == "access_denied"
    assert all(call["request"]["scope"] == "abstract" for call in calls)
    assert all("page" not in unit for call in calls for unit in call["request"]["source_units"])


def test_cached_reading_language_switch_and_reopen_do_not_call_models_or_write(api_app, monkeypatch):
    calls = offline_model(monkeypatch)
    run(api_app)
    path = config(api_app).database_path
    job_id = rows(path)[0]["id"]
    automatic.initialize(path)
    before = dump(path)
    request = SimpleNamespace(app=api_app)
    for language in ("zh", "en", "en", "zh"):
        value = routes.reading(PAPER_ID, request, language=language)
        assert value["status"] == "completed" and value["analysis"]["id"] == job_id
    assert dump(path) == before
    run(api_app)
    run(api_app, "smoke")
    assert len(calls) == 2 and len(rows(path)) == 1


def test_bookmarks_private_excerpts_and_original_attempt_audits_stay_separate(api_app, monkeypatch):
    path = config(api_app).database_path
    with connect(path) as db:
        user_id = db.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO library VALUES(?,?,?,?,?)", (user_id, PAPER_ID, 1, PRIVATE, 12345))
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                   ("private-old-analysis", user_id, PAPER_ID, "private-cache", "completed",
                    json.dumps({"scope": "excerpt", "excerpt": PRIVATE}), service.stamp(), service.stamp(),
                    json.dumps({"private_result": PRIVATE}), None))
    protected = {table: rows(path, table) for table in ("papers", "library", "analysis_jobs", "paper_analysis_reviews")}
    calls = offline_model(monkeypatch)
    run(api_app)
    assert {table: rows(path, table) for table in protected} == protected
    assert PRIVATE not in json.dumps(calls)
    assert PRIVATE_THOUGHT not in json.dumps(calls)
    public = json.dumps(automatic.reading_status(config(api_app), PAPER_ID, "zh"))
    assert PRIVATE not in public and PRIVATE_THOUGHT not in public
    attempts = rows(path, "paper_analysis_attempts")
    assert [json.loads(item["request"])["analysis_phase"] for item in attempts] == ["generate", "review"]
    assert all(item["response"] for item in attempts)


def test_restart_during_an_uncertain_second_call_never_resends_it_or_creates_a_new_job(api_app, monkeypatch):
    api_app.state.settings = replace(config(api_app), analysis_daily_requests=1)
    calls = offline_model(monkeypatch)
    run(api_app)
    path = config(api_app).database_path
    job = rows(path)[0]
    api_app.state.settings = replace(config(api_app), analysis_daily_requests=10)
    with connect(path) as db:
        part = json.loads(db.execute("SELECT material FROM paper_analysis_parts WHERE job_id=?", (job["id"],)).fetchone()[0])
        draft = json.loads(db.execute("SELECT response FROM paper_analysis_attempts WHERE job_id=? AND attempt_index=0", (job["id"],)).fetchone()[0])["content"]
        request = runtime.request(part, "review", draft=draft, diagnostics=[])
        assert service.reserve_call(db, config(api_app), "public", job["id"], "1", start=True)
        db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                   (job["id"], 0, 1, json.dumps(request), None, None, "running", service.stamp(), service.stamp()))
        db.execute("UPDATE paper_analysis_jobs SET status='running' WHERE id=?", (job["id"],))
        db.execute("UPDATE paper_analysis_parts SET status='running' WHERE job_id=?", (job["id"],))
    automatic.initialize(path)
    assert rows(path)[0]["status"] == "interrupted"
    monkeypatch.setattr(service, "stamp", lambda: "2099-06-04T00:00:01+00:00")
    run(api_app)
    run(api_app, "smoke")
    with pytest.raises(ValueError, match="api_review_retry_forbidden"):
        automatic.retry_failed(config(api_app), PAPER_ID, apply=True)
    assert [call["phase"] for call in calls] == ["generate"]
    assert len(rows(path)) == 1 and len(rows(path, "analysis_call_reservations")) == 2
    attempts = rows(path, "paper_analysis_attempts")
    assert len(attempts) == 2 and attempts[1]["status"] == "interrupted"


def test_enabling_new_pipeline_preserves_an_audited_source_reviewed_publication(app, monkeypatch):
    from test_analysis_review import make_job, document
    legacy = make_job(app, monkeypatch)
    review.publish(legacy.config, PAPER_ID, legacy.job_id, document(legacy), apply=True)
    path = legacy.config.database_path
    before = {table: rows(path, table) for table in ("paper_analysis_jobs", "paper_analysis_parts", "paper_analysis_attempts",
        "paper_analysis_reviews", "analysis_call_reservations", "papers", "library", "analysis_jobs")}
    upgraded = replace(legacy.config, analysis_enabled=True, analysis_auto_review=True)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("A source-reviewed publication must remain cached"))
    assert automatic.process_batch(upgraded) == []
    for language in ("zh", "en"):
        state = automatic.reading_status(upgraded, PAPER_ID, language)
        assert state["status"] == "completed" and state["analysis"]["id"] == legacy.job_id
        assert state["analysis"]["review_status"] == "source_reviewed"
    assert {table: rows(path, table) for table in before} == before


def test_legacy_budget_waits_are_superseded_before_the_exhausted_budget_guard(api_app, monkeypatch):
    api_app.state.settings = replace(config(api_app), analysis_daily_requests=1)
    path = config(api_app).database_path
    legacy = replace(config(api_app), analysis_auto_review=False, analysis_bilingual=False)
    frozen = api_app.state.fixture_material
    with connect(path) as db:
        now = service.stamp()
        for language in ("zh", "en"):
            job_id = "legacy-wait-" + language
            db.execute("INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (job_id, PAPER_ID, language, "legacy-cache-" + language, "budget_wait",
                        json.dumps({"language": language, "chunk_progress": {"completed": 0, "total": 1}}),
                        json.dumps(frozen), automatic.encoded(automatic.policy_for(legacy, language)), now, now, None, None))
            db.execute("INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)",
                       (job_id, 0, "queued", json.dumps(frozen), None, None, now))
        assert service.reserve_call(db, config(api_app), "private", "already-spent-today", start=True)
        service.finish_call(db, "private", "already-spent-today", "0", "completed")
    ledger = rows(path, "analysis_call_reservations")
    calls = offline_model(monkeypatch)
    assert run(api_app) == []
    assert {row["status"] for row in rows(path)} == {"superseded"}
    assert rows(path, "analysis_call_reservations") == ledger and calls == []
    with connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM paper_analysis_jobs WHERE status IN ('queued','budget_wait')").fetchone()[0] == 0


def test_local_request_construction_failure_releases_only_the_unsent_reservation_and_leaves_the_queue(api_app, monkeypatch):
    calls = offline_model(monkeypatch)
    path = config(api_app).database_path
    queued = automatic.enqueue_due(config(api_app))
    assert len(queued) == 1
    assert [row["status"] for row in rows(path, "analysis_call_reservations")] == ["reserved"]
    def invalid_wire(*args, **kwargs):
        raise evidence.EvidenceError("invalid_source_unit")
    monkeypatch.setattr(runtime, "request", invalid_wire)
    assert automatic.run_queued(config(api_app), queued[0]) is False
    assert calls == [] and rows(path, "analysis_call_reservations") == []
    attempts = rows(path, "paper_analysis_attempts")
    assert len(attempts) == 1 and attempts[0]["attempt_index"] < 0
    assert attempts[0]["status"] == "not_sent" and attempts[0]["response"] is None
    assert rows(path)[0]["status"] == rows(path, "paper_analysis_parts")[0]["status"] == "failed"
    before = dump(path)
    assert run(api_app) == []
    assert dump(path) == before and calls == []


@pytest.mark.parametrize("waiting", [False, True])
def test_preflight_reads_real_api_workflow_phases_without_manual_repair_or_side_effects(api_app, monkeypatch, waiting):
    from app.analysis import preflight
    if waiting:
        api_app.state.settings = replace(config(api_app), analysis_daily_requests=1)
    def bad_initial_source(content):
        content["sections"]["method"]["claims"][0]["source_ids"] = ["invalid-initial-source-id"]
    calls = offline_model(monkeypatch, initial=bad_initial_source)
    run(api_app)
    path = config(api_app).database_path
    job = rows(path)[0]
    assert job["status"] == ("budget_wait" if waiting else "completed")
    attempts = rows(path, "paper_analysis_attempts")
    initial = json.loads(attempts[0]["response"])["content"]
    final = None if waiting else json.loads(attempts[1]["response"])["content"]["analysis"]
    before = dump(path)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Preflight cannot make another API request"))
    monkeypatch.setattr(service, "reserve_call", lambda *args, **kwargs: pytest.fail("Preflight cannot reserve budget"))
    package = preflight.inspect(config(api_app), PAPER_ID, job["id"])
    assert package["initial_draft"] == initial and package["draft"] == final
    assert package["initial_draft"]["sections"]["method"]["claims"][0]["facts"] == []
    assert_full_source(api_app.state.fixture_material, {"source_units": package["source_units"]})
    summary = package["summary"]
    assert summary["analysis_workflow"] == "api-review-v1"
    assert summary["api_progress"] == {"completed": 1 if waiting else 2, "total": 2}
    assert summary["charged_attempts"] == (1 if waiting else 2)
    assert summary["blocked_reason"] == ("api_review_workflow" if waiting else "auto_review_completed_result")
    for key in ("ready_for_repair", "repair_requires_explicit_review_targets", "repair_available_with_review_targets"):
        assert summary[key] is False
    for values in (summary, package["policy"]):
        assert values["review_calls_used"] == (0 if waiting else 1)
        assert values["review_calls_remaining"] == (1 if waiting else 0)
    assert summary["model_calls"] == summary["network_requests"] == summary["database_writes"] == 0
    assert any(item.get("field") == "method" and item.get("claim_index") == 0 for item in package["initial_diagnostics"])
    if waiting:
        assert package["diagnostics"]
        method = next(item for item in package["claims"] if item["group"] == "sections" and item["field"] == "method" and item["claim_index"] == 0)
        assert method["unknown_source_ids"] == ["invalid-initial-source-id"]
    else:
        assert package["diagnostics"] == []
        assert not any(item["unknown_source_ids"] for item in package["claims"])
    encoded = json.dumps(package)
    assert PRIVATE_THOUGHT not in encoded
    assert config(api_app).analysis_api_key not in encoded and config(api_app).analysis_api_base_url not in encoded
    assert dump(path) == before and len(calls) == (1 if waiting else 2)
