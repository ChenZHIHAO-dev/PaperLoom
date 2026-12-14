"""新模型只审阅已付费初稿一次；离线验证来源不变、隐私及费用边界。"""

import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import automatic, materials, provider, review_transfer, runtime, service, smoke
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_api_pipeline import api_app, config, dump, offline_model, assert_full_source, public_material, PRIVATE_THOUGHT


TABLE = "paper_analysis_review_transfers"
REASON = "PRIVATE-NEW-MODEL-REVIEW-TRANSFER-REASON-NOT-INSTRUCTIONS"


@pytest.fixture(autouse=True)
def no_transports(monkeypatch):
    for key in ("ANALYSIS_THINKING", "ANALYSIS_JSON_MODE", "ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("Only offline review-transfer models are allowed"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("Review transfer must not download source text"))


def table_exists(path):
    with connect(path) as db:
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (TABLE,)).fetchone())


def original_rows(path, source_id):
    return {table: [row for row in rows(path, table) if row.get("id") == source_id or row.get("job_id") == source_id]
            for table in ("paper_analysis_jobs", "paper_analysis_parts", "paper_analysis_attempts", "analysis_call_reservations")}


def make_source(app, monkeypatch):
    """初稿完整但保留真实程序诊断；原模型审阅已收费超时且没有模型输出。"""
    def imperfect_draft(content):
        content["sections"]["method"]["claims"][0]["source_ids"] = ["unknown-original-draft-source"]

    calls = offline_model(monkeypatch, initial=imperfect_draft, error_phase="review", error_code="provider_timeout")
    automatic.process_batch(config(app))
    path = config(app).database_path
    job = rows(path)[0]
    assert job["status"] == "failed" and job["error_code"] == "provider_timeout" and job["result"] is None
    attempts = rows(path, "paper_analysis_attempts")
    assert [(row["attempt_index"], row["status"]) for row in attempts] == [(0, "completed"), (1, "failed")]
    assert attempts[1]["response"] is None and len(calls) == 2
    diagnostics = json.loads(attempts[0]["diagnostics"])
    assert any(item["reason"] == "unknown_source_id" for item in diagnostics)
    return SimpleNamespace(path=path, source_id=job["id"], source_model=config(app).analysis_model,
        settings=replace(config(app), analysis_enabled=False, analysis_stream=True, analysis_timeout_seconds=900,
                         analysis_model="fixture-target-review-model"),
        original=json.loads(attempts[0]["response"])["content"], diagnostics=diagnostics,
        part=json.loads(rows(path, "paper_analysis_parts")[0]["material"]),
        material=deepcopy(app.state.fixture_material), source_calls=calls, protected=original_rows(path, job["id"]))


def preview(source, **kwargs):
    return review_transfer.transfer(source.settings, PAPER_ID, source.source_id, reason=REASON, **kwargs)


def transfer(source, **kwargs):
    report = preview(source, max_calls=kwargs.get("max_calls", 10))
    return review_transfer.transfer(source.settings, PAPER_ID, source.source_id, reason=REASON,
                                    apply=True, expected_digest=report["transfer_digest"], **kwargs)


def target_model(monkeypatch, *, error=None, on_review=None):
    def invalid_final(content):
        content["analysis"]["sections"]["method"]["claims"][0]["source_ids"] = ["unknown-target-final-source"]

    calls = offline_model(monkeypatch, final=invalid_final if error == "quality" else None,
                          error_phase="review" if error == "timeout" else None,
                          error_code="provider_timeout", on_review=on_review)
    generate = service.generate

    def only_review(settings, request, language):
        assert request["analysis_phase"] == "review", "Transferred review must never generate a new draft"
        return generate(settings, request, language)

    monkeypatch.setattr(service, "generate", only_review)
    return calls


def test_preview_is_read_only_without_new_tables_queues_or_model_calls(api_app, monkeypatch):
    source = make_source(api_app, monkeypatch)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Preview cannot call a model"))
    monkeypatch.setattr(materials, "prepare", lambda *args: pytest.fail("Preview cannot acquire text"))
    monkeypatch.setattr(automatic, "initialize", lambda *args: pytest.fail("Preview cannot initialize storage"))
    before = dump(source.path)
    assert not table_exists(source.path)
    report = preview(source)
    assert report["mode"] == "review_transfer_preview" and report["ready"] and report["blocked_reason"] is None
    assert report["new_calls_max"] == 1 and report["generation_calls"] == 0 and report["reuses_existing_draft"] is True
    assert report["draft_origin"] == {"model": source.source_model, "job_id": source.source_id, "attempt_index": 0}
    assert report["cache_job"] is None and len(report["transfer_digest"]) == 64
    assert report["used_budget"] == 2 and report["daily_limit"] == 10
    assert dump(source.path) == before and not table_exists(source.path)
    assert REASON not in json.dumps(report) and PRIVATE_THOUGHT not in json.dumps(report)


def test_target_reuses_exact_draft_and_body_with_one_review_charge_and_private_audit(api_app, monkeypatch):
    source = make_source(api_app, monkeypatch)
    source.settings = replace(source.settings, analysis_api_base_url="https://target-review.fixture.invalid/v1")
    with connect(source.path) as db:
        old = smoke._job_report(db, db.execute("SELECT * FROM paper_analysis_jobs WHERE id=?", (source.source_id,)).fetchone())
        assert old["model_calls"] == 2 and old["calls_with_unreported_usage"] == 1
        user_id = db.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO library VALUES(?,?,?,?,?)", (user_id, PAPER_ID, 1, REASON, 12345))
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                   ("transfer-private", user_id, PAPER_ID, "transfer-private-cache", "completed",
                    json.dumps({"excerpt": REASON}), service.stamp(), service.stamp(), json.dumps({"text": REASON}), None))
    protected = {table: rows(source.path, table) for table in ("papers", "users", "library", "preferences", "sessions", "analysis_jobs", "paper_fulltexts")}

    def inspect_review(settings, request):
        assert settings.analysis_model == source.settings.analysis_model
        assert request["draft"] == source.original and request["program_diagnostics"] == source.diagnostics
        assert_full_source(source.material, request)
        assert REASON not in json.dumps(request, ensure_ascii=False) and PRIVATE_THOUGHT not in json.dumps(request)
        assert original_rows(source.path, source.source_id) == source.protected

    calls = target_model(monkeypatch, on_review=inspect_review)
    report = transfer(source)
    child = report["cache_job"]
    assert report["calls_this_run"] == 1 and child["status"] == "completed" and child["id"] != source.source_id
    assert child["model_calls"] == 1 and child["calls_with_unreported_usage"] == 0
    assert len(calls) == 1 and calls[0]["phase"] == "review"
    assert original_rows(source.path, source.source_id) == source.protected
    assert {table: rows(source.path, table) for table in protected} == protected
    attempts = [row for row in rows(source.path, "paper_analysis_attempts") if row["job_id"] == child["id"]]
    assert [(row["attempt_index"], row["status"]) for row in attempts] == [(0, "completed"), (1, "completed")]
    seeded_request, seeded_response = json.loads(attempts[0]["request"]), json.loads(attempts[0]["response"])
    assert seeded_request["no_network"] is True
    assert seeded_request["reused_from"] == {"job_id": source.source_id, "attempt_index": 0, "model": source.source_model}
    assert seeded_response == {"content": source.original, "usage": {"input_tokens": 0, "output_tokens": 0}, "usage_origin": "reused_no_network"}
    assert json.loads(attempts[0]["diagnostics"]) == source.diagnostics
    ledger = [row for row in rows(source.path, "analysis_call_reservations") if row["job_id"] == child["id"]]
    assert len(ledger) == 1 and ledger[0]["part_id"] == "1" and ledger[0]["status"] == "completed"
    child_part = next(row for row in rows(source.path, "paper_analysis_parts") if row["job_id"] == child["id"])
    assert json.loads(child_part["material"]) == source.part
    audits = rows(source.path, TABLE)
    assert len(audits) == 1 and audits[0]["reason"] == REASON
    ids = []
    for language in ("zh", "en"):
        public = automatic.reading_status(source.settings, PAPER_ID, language)
        ids.append(public["analysis"]["id"])
        assert public["status"] == "completed" and public["analysis"]["review_status"] == "automated_review_passed"
        assert public["analysis"]["draft_origin"] == report["draft_origin"]
        assert public["analysis"]["result"]["usage"] == {"input_tokens": 100, "output_tokens": 50}
        assert REASON not in json.dumps(public, ensure_ascii=False) and PRIVATE_THOUGHT not in json.dumps(public)
    assert ids == [child["id"], child["id"]]


@pytest.mark.parametrize("state", ["completed", "timeout", "quality", "running", "interrupted"])
def test_repeating_or_restarting_transfer_never_sends_another_target_request(api_app, monkeypatch, state):
    source = make_source(api_app, monkeypatch)
    calls = target_model(monkeypatch, error=state if state in {"timeout", "quality"} else "timeout" if state in {"running", "interrupted"} else None)
    original_digest = preview(source)["transfer_digest"]
    first = transfer(source)
    assert first["cache_job"]["model_calls"] == 1
    assert first["cache_job"]["calls_with_unreported_usage"] == (0 if state in {"completed", "quality"} else 1)
    if state not in {"completed", "quality"}:
        assert first["cache_job"]["usage"] == {"input_tokens": None, "output_tokens": None}
    child_id = first["cache_job"]["id"]
    if state in {"running", "interrupted"}:
        with connect(source.path) as db:
            db.execute("UPDATE paper_analysis_jobs SET status=? WHERE id=?", (state, child_id))
            db.execute("UPDATE paper_analysis_attempts SET status=? WHERE job_id=? AND attempt_index=1", (state, child_id))
    before = dump(source.path)
    for next_day in (False, True):
        if next_day:
            automatic.initialize(source.path)
            monkeypatch.setattr(service, "stamp", lambda: "2099-11-11T00:00:00+00:00")
            before = dump(source.path)
        again = review_transfer.transfer(source.settings, PAPER_ID, source.source_id, reason=REASON,
                                         apply=True, expected_digest=original_digest, max_calls=1)
        assert again["cache_job"]["id"] == child_id and again["calls_this_run"] == 0
        assert dump(source.path) == before and len(calls) == 1
    switched = replace(source.settings, analysis_stream=False, analysis_timeout_seconds=45)
    report = review_transfer.transfer(switched, PAPER_ID, source.source_id, reason=REASON,
                                      apply=True, expected_digest=original_digest, max_calls=1)
    assert report["cache_job"]["id"] == child_id and report["calls_this_run"] == 0
    assert len(calls) == 1 and dump(source.path) == before
    assert original_rows(source.path, source.source_id) == source.protected
    if state != "completed":
        for language in ("zh", "en"):
            public = automatic.reading_status(source.settings, PAPER_ID, language)
            assert public["analysis"]["result"] is None
            assert public["analysis"].get("review_status") != "automated_review_passed"


def test_saved_child_after_restart_can_only_consume_its_unsent_review(api_app, monkeypatch):
    source = make_source(api_app, monkeypatch)
    calls = target_model(monkeypatch)
    run = automatic.run_queued
    monkeypatch.setattr(automatic, "run_queued", lambda *args: False)
    saved = transfer(source)
    child_id = saved["cache_job"]["id"]
    assert saved["calls_this_run"] == 0 and saved["cache_job"]["status"] == "queued" and not calls
    for language in ("zh", "en"):
        assert automatic.reading_status(source.settings, PAPER_ID, language)["analysis"]["result"] is None
    automatic.initialize(source.path)
    monkeypatch.setattr(automatic, "run_queued", run)
    done = transfer(source)
    assert done["cache_job"]["id"] == child_id and done["calls_this_run"] == 1 and len(calls) == 1
    assert done["cache_job"]["status"] == "completed"
    assert original_rows(source.path, source.source_id) == source.protected


@pytest.mark.parametrize("change,code", [
    ("same_model", "review_transfer_model_unchanged"),
    ("material", "review_transfer_material_changed"),
    ("rules", "review_transfer_policy_mismatch"),
    ("thinking", "review_transfer_policy_mismatch"),
    ("global_on", "disable_global_automatic_analysis_first"),
    ("source_state", "review_transfer_source_unavailable"),
    ("source_english", "review_transfer_source_unavailable"),
    ("source_first_failed", "review_transfer_source_incomplete"),
    ("source_draft_missing", "review_transfer_source_incomplete"),
    ("review_partial", "review_transfer_review_has_output"),
])
def test_ineligible_source_model_material_or_rules_cannot_transfer(api_app, monkeypatch, change, code):
    source = make_source(api_app, monkeypatch)
    if change == "same_model": source.settings = replace(source.settings, analysis_model=source.source_model)
    elif change == "material": api_app.state.fixture_material["source_hash"] = "different-current-source"
    elif change == "global_on": source.settings = replace(source.settings, analysis_enabled=True)
    elif change == "thinking": monkeypatch.setenv("ANALYSIS_THINKING", "true")
    elif change == "rules":
        policy = deepcopy(runtime.policy())
        policy["rules_sha256"] = "different-semantic-rules"
        monkeypatch.setattr(runtime, "policy", lambda: deepcopy(policy))
    else:
        with connect(source.path) as db:
            if change == "source_state": db.execute("UPDATE paper_analysis_jobs SET status='completed' WHERE id=?", (source.source_id,))
            elif change == "source_english": db.execute("UPDATE paper_analysis_jobs SET language='en' WHERE id=?", (source.source_id,))
            elif change == "source_first_failed":
                db.execute("UPDATE paper_analysis_attempts SET status='failed' WHERE job_id=? AND attempt_index=0", (source.source_id,))
            elif change == "source_draft_missing":
                response = json.loads(rows(source.path, "paper_analysis_attempts")[0]["response"])
                response.pop("content")
                db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=? AND attempt_index=0", (json.dumps(response), source.source_id))
            else:
                db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=? AND attempt_index=1",
                           (json.dumps({"raw_response": {"content": "a partial review", "finish_reason": None}}), source.source_id))
    before = dump(source.path)
    for apply in (False, True):
        with pytest.raises(smoke.SmokeError, match=code):
            review_transfer.transfer(source.settings, PAPER_ID, source.source_id, reason=REASON,
                                     apply=apply, expected_digest="not-authorized")
    assert dump(source.path) == before and not table_exists(source.path)
    assert len(source.source_calls) == 2


def test_transfer_child_cannot_become_the_source_of_another_transfer(api_app, monkeypatch):
    source = make_source(api_app, monkeypatch)
    calls = target_model(monkeypatch, error="timeout")
    child = transfer(source)["cache_job"]
    assert child["status"] == "failed"
    before = dump(source.path)
    third_model = replace(source.settings, analysis_model="fixture-another-target-model")
    with pytest.raises(smoke.SmokeError, match="review_transfer_chain_forbidden"):
        review_transfer.transfer(third_model, PAPER_ID, child["id"], reason=REASON)
    assert dump(source.path) == before and len(calls) == 1


def test_complete_abstract_still_cannot_be_used_for_a_full_text_review_transfer(api_app, monkeypatch):
    api_app.state.fixture_material.update(public_material("abstract"))
    source = make_source(api_app, monkeypatch)
    assert source.material["scope"] == "abstract"
    before = dump(source.path)
    for apply in (False, True):
        with pytest.raises(smoke.SmokeError, match="review_transfer_full_text_required"):
            review_transfer.transfer(source.settings, PAPER_ID, source.source_id, reason=REASON,
                                     apply=apply, expected_digest="cannot-accept-abstract")
    assert dump(source.path) == before and not table_exists(source.path)
    assert len(source.source_calls) == 2


def test_an_existing_target_cache_cannot_be_overwritten_as_a_transfer(api_app, monkeypatch):
    source = make_source(api_app, monkeypatch)
    existing = automatic.enqueue_due(replace(source.settings, analysis_enabled=True))
    assert len(existing) == 1
    before = dump(source.path)
    for apply in (False, True):
        with pytest.raises(smoke.SmokeError, match="review_transfer_cache_conflict"):
            review_transfer.transfer(source.settings, PAPER_ID, source.source_id, reason=REASON, apply=apply, expected_digest="invalid")
    assert dump(source.path) == before and len(source.source_calls) == 2


@pytest.mark.parametrize("digest", [None, "wrong", "stale"])
def test_apply_is_bound_to_an_explicit_current_source_digest(api_app, monkeypatch, digest):
    source = make_source(api_app, monkeypatch)
    if digest == "stale":
        digest = preview(source)["transfer_digest"]
        with connect(source.path) as db:
            db.execute("UPDATE paper_analysis_jobs SET updated_at='2099-01-01T00:00:00Z' WHERE id=?", (source.source_id,))
    before = dump(source.path)
    code = "review_transfer_digest_required" if digest is None else "review_transfer_digest_changed"
    with pytest.raises(smoke.SmokeError, match=code):
        review_transfer.transfer(source.settings, PAPER_ID, source.source_id, reason=REASON,
                                 apply=True, expected_digest=digest)
    assert dump(source.path) == before and not table_exists(source.path) and len(source.source_calls) == 2


@pytest.mark.parametrize("blocked", ["daily_call_budget_exhausted", "analysis_not_configured", "review_transfer_stream_required", "review_transfer_timeout_required"])
def test_capacity_provider_and_transport_requirements_refuse_without_partial_writes(api_app, monkeypatch, blocked):
    source = make_source(api_app, monkeypatch)
    if blocked == "analysis_not_configured": source.settings = replace(source.settings, analysis_api_key="")
    elif blocked == "review_transfer_stream_required": source.settings = replace(source.settings, analysis_stream=False)
    elif blocked == "review_transfer_timeout_required": source.settings = replace(source.settings, analysis_timeout_seconds=45)
    cap = 2 if blocked == "daily_call_budget_exhausted" else 10
    before = dump(source.path)
    report = preview(source, max_calls=cap)
    assert not report["ready"] and report["blocked_reason"] == blocked
    with pytest.raises(smoke.SmokeError, match=blocked):
        review_transfer.transfer(source.settings, PAPER_ID, source.source_id, reason=REASON,
                                 max_calls=cap, apply=True, expected_digest=report["transfer_digest"])
    assert dump(source.path) == before and not table_exists(source.path)


def test_failed_review_reservation_rolls_back_child_seed_and_audit_together(api_app, monkeypatch):
    source = make_source(api_app, monkeypatch)
    report = preview(source)
    reserve = service.reserve_call

    def refuse(db, settings, owner, job_id, part_id="0", *, start=False):
        if job_id != source.source_id: return False
        return reserve(db, settings, owner, job_id, part_id, start=start)

    monkeypatch.setattr(service, "reserve_call", refuse)
    before = dump(source.path)
    with pytest.raises(smoke.SmokeError, match="daily_call_budget_exhausted"):
        review_transfer.transfer(source.settings, PAPER_ID, source.source_id, reason=REASON,
                                 apply=True, expected_digest=report["transfer_digest"])
    assert dump(source.path) == before and not table_exists(source.path)


def test_apply_rechecks_source_material_inside_the_write_transaction(api_app, monkeypatch):
    source = make_source(api_app, monkeypatch)
    report = preview(source)
    select = materials.select
    reads = []

    def changed_after_read_only_plan(settings, paper):
        material = select(settings, paper)
        reads.append(material["source_hash"])
        if len(reads) == 2:
            material["source_hash"] = "source-changed-before-write-transaction"
        return material

    monkeypatch.setattr(materials, "select", changed_after_read_only_plan)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("A raced material must not reach a model"))
    before = dump(source.path)
    with pytest.raises(smoke.SmokeError, match="review_transfer_material_changed|review_transfer_digest_changed"):
        review_transfer.transfer(source.settings, PAPER_ID, source.source_id, reason=REASON,
                                 apply=True, expected_digest=report["transfer_digest"])
    assert len(reads) == 2 and dump(source.path) == before and not table_exists(source.path)


def test_seed_only_local_review_failure_never_gains_a_legacy_charge_after_restart(api_app, monkeypatch):
    source = make_source(api_app, monkeypatch)
    request = runtime.request

    def fail_before_http(material, phase, **kwargs):
        if phase == "review": raise provider.ProviderError("invalid_configuration")
        return request(material, phase, **kwargs)

    monkeypatch.setattr(runtime, "request", fail_before_http)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Local request failure must not reach HTTP/model generation"))
    report = transfer(source)
    child_id = report["cache_job"]["id"]
    assert report["cache_job"]["status"] == "failed" and report["calls_this_run"] == 0
    assert report["cache_job"]["model_calls"] == 0 and report["cache_job"]["calls_with_unreported_usage"] == 0
    attempts = [row for row in rows(source.path, "paper_analysis_attempts") if row["job_id"] == child_id]
    assert [(row["attempt_index"], row["status"]) for row in attempts] == [(0, "completed"), (-2, "not_sent")]
    assert json.loads(attempts[0]["request"])["no_network"] is True
    assert not [row for row in rows(source.path, "analysis_call_reservations") if row["job_id"] == child_id]
    automatic.initialize(source.path)
    with connect(source.path) as db:
        service.initialize_budget(db)
        child = db.execute("SELECT * FROM paper_analysis_jobs WHERE id=?", (child_id,)).fetchone()
        assert smoke._job_report(db, child)["model_calls"] == 0
    assert not [row for row in rows(source.path, "analysis_call_reservations") if row["job_id"] == child_id]
    assert original_rows(source.path, source.source_id) == source.protected
    assert len(source.source_calls) == 2
