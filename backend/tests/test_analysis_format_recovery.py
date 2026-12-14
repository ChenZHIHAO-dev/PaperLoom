"""确定性初稿格式恢复只续一次未发审阅，不修改原文或退款真实请求。"""

import json
import sys
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import automatic, format_recovery, materials, provider, runtime, service, smoke
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_api_pipeline import api_app, config, dump, rich_content, reviewed_content


TABLE = "paper_analysis_format_recoveries"
REASON = "PRIVATE-FORMAT-RECOVERY-REASON-NOT-PROVIDER-INSTRUCTIONS"
RAW_USAGE = {"input_tokens": 123, "output_tokens": 456}


@pytest.fixture(autouse=True)
def no_transport(monkeypatch):
    """任何遗漏替身的模型或正文请求都立即失败，测试不能联网。"""
    for key in ("ANALYSIS_THINKING", "ANALYSIS_JSON_MODE", "ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("Offline recovery tests only"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No source download during recovery"))


def controlled(app):
    return replace(config(app), analysis_enabled=False)


def audit_exists(path):
    with connect(path) as db:
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (TABLE,)).fetchone())


def make_failure(app, monkeypatch, *, malformed=None, review_error=None):
    """用原严格解析器建立真实pipeline失败，不预先给恢复端填入成功初稿。"""
    record = SimpleNamespace(calls=[], draft=None, raw=None)

    def generate(settings, request, language):
        phase = request["analysis_phase"]
        assert phase in {"generate", "review"} and language == "zh"
        record.calls.append({"phase": phase, "request": deepcopy(request)})
        if phase == "generate":
            record.draft = rich_content(request)
            misplaced = deepcopy(record.draft)
            if malformed == "missing_field":
                misplaced["sections"].pop("validation")
            elif malformed == "missing_claim_text":
                misplaced["sections"]["method"]["claims"][0].pop("text_en")
            elif malformed == "missing_condition":
                misplaced["conditions"].pop("hardware")
            misplaced["sections"]["conditions"] = misplaced.pop("conditions")
            text = json.dumps(misplaced, ensure_ascii=False)[:-1]
            if malformed == "truncated_text":
                marker = misplaced["sections"]["method"]["claims"][0]["text_zh"]
                text = text[:text.index(marker) + len(marker) // 2]
            record.raw = {"content": text, "finish_reason": "length" if malformed == "finish_length" else "stop",
                          "usage": deepcopy(RAW_USAGE)}
            # 这是升级前已发生的格式失败；当前恢复解析器只在resume路径调用。
            with pytest.raises(provider.ProviderError, match="invalid_model_response"):
                provider.parse_content(text)
            error = provider.ProviderError("invalid_model_response")
            error.raw_response = deepcopy(record.raw)
            raise error
        if review_error == "timeout":
            raise provider.ProviderError("provider_connection")
        content = reviewed_content(request)
        if review_error == "quality":
            content["analysis"]["sections"]["method"]["claims"][0]["source_ids"] = ["unknown-final-source"]
        return {"content": content, "usage": {"input_tokens": 100, "output_tokens": 50},
                "raw_response": {"content": json.dumps(content, ensure_ascii=False), "finish_reason": "stop",
                                 "usage": {"input_tokens": 100, "output_tokens": 50}}}

    monkeypatch.setattr(service, "generate", generate)
    automatic.process_batch(config(app))
    jobs = rows(config(app).database_path)
    assert len(jobs) == 1 and jobs[0]["status"] == "failed"
    assert jobs[0]["error_code"] == "invalid_model_response" and jobs[0]["result"] is None
    record.job_id, record.settings, record.path = jobs[0]["id"], controlled(app), config(app).database_path
    record.first = rows(record.path, "paper_analysis_attempts")[0]
    record.old_job = jobs[0]
    record.ledger = rows(record.path, "analysis_call_reservations")
    assert len(record.calls) == len(record.ledger) == 1 and record.ledger[0]["status"] == "failed"
    return record


def preview(job, **kwargs):
    return format_recovery.resume(job.settings, PAPER_ID, job.job_id, reason=REASON, **kwargs)


def recover(job, **kwargs):
    report = preview(job, max_calls=kwargs.get("max_calls", 6))
    return format_recovery.resume(job.settings, PAPER_ID, job.job_id, reason=REASON,
                                  expected_digest=report["recovery_digest"], apply=True, **kwargs)


def test_preview_recovers_only_containers_without_writes_initialization_or_calls(api_app, monkeypatch):
    job = make_failure(api_app, monkeypatch)
    monkeypatch.setattr(materials, "prepare", lambda *args: pytest.fail("Preview must not fetch"))
    monkeypatch.setattr(automatic, "initialize", lambda *args: pytest.fail("Preview must not initialize"))
    monkeypatch.setattr(service, "initialize_budget", lambda *args: pytest.fail("Preview must not initialize budget"))
    before = dump(job.path)
    assert not audit_exists(job.path)
    report = preview(job)
    assert report["mode"] == "format_recovery_preview" and report["ready"]
    assert report["job_id"] == job.job_id and report["paper_id"] == PAPER_ID
    assert report["calls_this_run"] == 0 and report["review_calls_remaining_max"] == 1
    assert len(report["recovery_digest"]) == 64 and report["diagnostic_count"] == 0
    parsed = provider.parse_public_content(job.raw["content"], "generate", "stop")
    assert parsed["content"] == job.draft
    assert report["format_normalization"] == parsed["format_normalization"]
    assert {operation["operation"] for operation in parsed["format_normalization"]["operations"]} == {"append_root_object_close", "move_container"}
    assert dump(job.path) == before and not audit_exists(job.path) and len(job.calls) == 1
    assert REASON not in json.dumps(report) and job.draft["sections"]["method"]["claims"][0]["text_en"] not in json.dumps(report)
    for language in ("zh", "en"):
        state = automatic.reading_status(job.settings, PAPER_ID, language)
        assert state["status"] == "failed" and state["analysis"]["result"] is None


def test_apply_preserves_original_paid_response_and_private_state_then_sends_only_review(api_app, monkeypatch):
    job = make_failure(api_app, monkeypatch)
    with connect(job.path) as db:
        user_id = db.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO library VALUES(?,?,?,?,?)", (user_id, PAPER_ID, 1, REASON, 12345))
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                   ("format-private", user_id, PAPER_ID, "format-private-cache", "completed", json.dumps({"excerpt": REASON}),
                    service.stamp(), service.stamp(), json.dumps({"text": REASON}), None))
    protected = {table: rows(job.path, table) for table in ("users", "papers", "library", "preferences", "sessions", "analysis_jobs", "paper_fulltexts")}
    report = recover(job)
    assert report["mode"] == "format_recovery_run" and report["created"]
    assert report["calls_this_run"] == 1 and report["cache_job"]["id"] == job.job_id
    assert report["cache_job"]["status"] == "completed" and report["used_budget"] == 2
    assert [call["phase"] for call in job.calls] == ["generate", "review"]
    assert len(rows(job.path)) == 1 and len(rows(job.path, "paper_analysis_parts")) == 1
    assert {table: rows(job.path, table) for table in protected} == protected
    ledger = rows(job.path, "analysis_call_reservations")
    assert len(ledger) == 2 and ledger[0] == job.ledger[0]
    assert ledger[1]["part_id"] == "1" and ledger[1]["status"] == "completed"
    attempts = rows(job.path, "paper_analysis_attempts")
    assert [attempt["attempt_index"] for attempt in attempts] == [0, 1]
    assert attempts[0]["status"] == "completed" and attempts[0]["request"] == job.first["request"]
    normalized = json.loads(attempts[0]["response"])
    assert normalized["raw_response"] == job.raw and normalized["content"] == job.draft
    assert normalized["usage"] == RAW_USAGE
    audit = rows(job.path, TABLE)
    assert len(audit) == 1 and audit[0]["job_id"] == job.job_id
    assert audit[0]["original_response"] == job.first["response"] and audit[0]["original_data"] == job.old_job["data"]
    assert audit[0]["original_diagnostics"] == job.first["diagnostics"] and audit[0]["original_status"] == "failed"
    assert json.loads(audit[0]["normalization"]) == normalized["format_normalization"]
    assert audit[0]["reason"] == REASON
    assert REASON not in json.dumps(job.calls, ensure_ascii=False)
    for language in ("zh", "en"):
        public = automatic.reading_status(job.settings, PAPER_ID, language)
        assert public["status"] == "completed" and public["analysis"]["id"] == job.job_id
        assert public["analysis"]["review_status"] == "automated_review_passed"
        assert public["analysis"]["result"]["usage"] == {"input_tokens": 223, "output_tokens": 506}
        assert REASON not in json.dumps(public, ensure_ascii=False)
        assert "format_normalization" not in public["analysis"] and "original_response" not in public["analysis"]


@pytest.mark.parametrize("malformed", ["missing_field", "missing_condition", "missing_claim_text", "truncated_text", "finish_length"])
def test_partial_or_truncated_material_cannot_be_recovered_or_sent_to_review(api_app, monkeypatch, malformed):
    job = make_failure(api_app, monkeypatch, malformed=malformed)
    before = dump(job.path)
    for apply in (False, True):
        with pytest.raises(smoke.SmokeError, match="format_recovery_complete_draft_required"):
            format_recovery.resume(job.settings, PAPER_ID, job.job_id, reason=REASON, apply=apply, expected_digest="unusable")
    assert dump(job.path) == before and not audit_exists(job.path) and len(job.calls) == 1


@pytest.mark.parametrize("change,code", [
    ("material", "format_recovery_material_changed"),
    ("rules", "format_recovery_policy_changed"),
    ("model", "format_recovery_policy_changed"),
    ("global_on", "disable_global_automatic_analysis_first"),
    ("auto_review_off", "format_recovery_workflow_required"),
])
def test_changed_material_or_policy_and_enabled_global_work_refuse_before_mutation(api_app, monkeypatch, change, code):
    job = make_failure(api_app, monkeypatch)
    if change == "material": api_app.state.fixture_material["source_hash"] = "different-acquired-body"
    elif change == "model": job.settings = replace(job.settings, analysis_model="different-model")
    elif change == "global_on": job.settings = replace(job.settings, analysis_enabled=True)
    elif change == "auto_review_off": job.settings = replace(job.settings, analysis_auto_review=False)
    else:
        policy = deepcopy(runtime.policy())
        policy["rules_sha256"] = "another-prompt-rules-revision"
        monkeypatch.setattr(runtime, "policy", lambda: deepcopy(policy))
    before = dump(job.path)
    for apply in (False, True):
        with pytest.raises(smoke.SmokeError, match=code):
            format_recovery.resume(job.settings, PAPER_ID, job.job_id, reason=REASON, apply=apply, expected_digest="obsolete")
    assert dump(job.path) == before and len(job.calls) == 1


@pytest.mark.parametrize("digest", [None, "not-the-preview-digest", "stale_snapshot"])
def test_apply_requires_the_current_preview_digest_and_cannot_consume_budget_without_it(api_app, monkeypatch, digest):
    job = make_failure(api_app, monkeypatch)
    if digest == "stale_snapshot":
        digest = preview(job)["recovery_digest"]
        with connect(job.path) as db:
            db.execute("UPDATE paper_analysis_jobs SET updated_at='2099-01-01T00:00:00Z' WHERE id=?", (job.job_id,))
    before = dump(job.path)
    with pytest.raises(smoke.SmokeError, match="format_recovery_digest_required"):
        format_recovery.resume(job.settings, PAPER_ID, job.job_id, reason=REASON, apply=True, expected_digest=digest)
    assert dump(job.path) == before and not audit_exists(job.path) and len(job.calls) == 1


@pytest.mark.parametrize("state", ["completed", "quality", "timeout", "running"])
def test_a_sent_review_never_gets_a_third_call_on_repeat_restart_or_next_day(api_app, monkeypatch, state):
    job = make_failure(api_app, monkeypatch, review_error=None if state == "completed" else state if state != "running" else "timeout")
    original_digest = preview(job)["recovery_digest"]
    first = format_recovery.resume(job.settings, PAPER_ID, job.job_id, reason=REASON,
                                   apply=True, expected_digest=original_digest)
    assert first["calls_this_run"] == 1 and len(job.calls) == 2
    if state == "running":
        with connect(job.path) as db:
            db.execute("UPDATE paper_analysis_jobs SET status='running' WHERE id=?", (job.job_id,))
            db.execute("UPDATE paper_analysis_attempts SET status='running',response=NULL WHERE job_id=? AND attempt_index=1", (job.job_id,))
    before = dump(job.path)
    repeated = format_recovery.resume(job.settings, PAPER_ID, job.job_id, reason=REASON,
                                      apply=True, max_calls=1, expected_digest=original_digest)
    assert not repeated["created"] and repeated["calls_this_run"] == 0
    assert dump(job.path) == before and len(job.calls) == 2
    automatic.initialize(job.path)
    monkeypatch.setattr(service, "stamp", lambda: "2099-09-09T00:00:00+00:00")
    restarted = dump(job.path)
    repeated = format_recovery.resume(job.settings, PAPER_ID, job.job_id, reason=REASON,
                                      apply=True, max_calls=1, expected_digest=original_digest)
    assert repeated["calls_this_run"] == 0 and not repeated["created"]
    assert dump(job.path) == restarted and len(job.calls) == 2
    assert recover(job, max_calls=1)["calls_this_run"] == 0  # 新预览摘要同样只能复用。
    assert len(rows(job.path)) == 1 and len(rows(job.path, "paper_analysis_attempts")) == 2
    if state != "completed":
        for language in ("zh", "en"):
            public = automatic.reading_status(job.settings, PAPER_ID, language)
            assert public["analysis"]["result"] is None
            assert public["analysis"].get("review_status") != "automated_review_passed"


def test_a_restarted_saved_recovery_resumes_only_its_never_sent_review(api_app, monkeypatch):
    job = make_failure(api_app, monkeypatch)
    run = automatic.run_queued
    monkeypatch.setattr(automatic, "run_queued", lambda *args: False)
    saved = recover(job, max_calls=2)
    assert saved["cache_job"]["status"] == "queued" and saved["calls_this_run"] == 0
    attempts = rows(job.path, "paper_analysis_attempts")
    assert len(attempts) == 1 and attempts[0]["status"] == "completed"
    for language in ("zh", "en"):
        public = automatic.reading_status(job.settings, PAPER_ID, language)
        assert public["analysis"]["result"] is None and public["analysis"]["status"] == "queued"
        assert public["status"] == "disabled"  # 受控维护保持全库自动开关关闭。
    automatic.initialize(job.path)
    monkeypatch.setattr(automatic, "run_queued", run)
    resumed = recover(job, max_calls=2)
    assert not resumed["created"] and resumed["calls_this_run"] == 1
    assert resumed["cache_job"]["id"] == job.job_id and resumed["cache_job"]["status"] == "completed"
    assert [call["phase"] for call in job.calls] == ["generate", "review"]
    assert rows(job.path, "paper_analysis_attempts")[0] == attempts[0]
    assert rows(job.path, "analysis_call_reservations")[0] == job.ledger[0]


def test_local_review_request_failure_releases_only_the_proven_unsent_reservation(api_app, monkeypatch):
    job = make_failure(api_app, monkeypatch)
    request = runtime.request

    def cannot_build_review(material, phase, **kwargs):
        if phase == "review": raise provider.ProviderError("invalid_configuration")
        return request(material, phase, **kwargs)

    monkeypatch.setattr(runtime, "request", cannot_build_review)
    report = recover(job, max_calls=2)
    assert report["calls_this_run"] == 0 and report["cache_job"]["status"] == "failed"
    assert report["used_budget"] == 1 and [call["phase"] for call in job.calls] == ["generate"]
    assert rows(job.path, "analysis_call_reservations") == job.ledger
    attempts = rows(job.path, "paper_analysis_attempts")
    assert [(row["attempt_index"], row["status"]) for row in attempts] == [(0, "completed"), (-2, "not_sent")]
    assert json.loads(attempts[0]["response"])["raw_response"] == job.raw
    before = dump(job.path)
    assert recover(job)["calls_this_run"] == 0
    assert dump(job.path) == before and len(job.calls) == 1
    assert automatic.reading_status(job.settings, PAPER_ID, "zh")["analysis"]["result"] is None


@pytest.mark.parametrize("target", ["raw", "normalized"])
def test_an_audited_response_cannot_be_silently_changed_before_resuming_review(api_app, monkeypatch, target):
    job = make_failure(api_app, monkeypatch)
    monkeypatch.setattr(automatic, "run_queued", lambda *args: False)
    recover(job, max_calls=2)
    with connect(job.path) as db:
        saved = json.loads(rows(job.path, "paper_analysis_attempts")[0]["response"])
        if target == "raw": saved["raw_response"]["content"] += " altered"
        else: saved["content"]["sections"]["method"]["claims"][0]["text_zh"] += "额外修改。"
        db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=? AND attempt_index=0",
                   (json.dumps(saved), job.job_id))
    before = dump(job.path)
    for apply in (False, True):
        with pytest.raises(smoke.SmokeError, match="format_recovery_audit_mismatch"):
            format_recovery.resume(job.settings, PAPER_ID, job.job_id, reason=REASON,
                                   apply=apply, expected_digest="cannot-approve-tampering")
    assert dump(job.path) == before and len(job.calls) == 1
    assert rows(job.path, "analysis_call_reservations")[0] == job.ledger[0]


@pytest.mark.parametrize("blocked", ["analysis_not_configured", "daily_call_budget_exhausted"])
def test_unavailable_review_capacity_cannot_change_the_original_failure(api_app, monkeypatch, blocked):
    job = make_failure(api_app, monkeypatch)
    if blocked == "analysis_not_configured": job.settings = replace(job.settings, analysis_api_key="")
    limit = 1 if blocked == "daily_call_budget_exhausted" else 2
    before = dump(job.path)
    report = preview(job, max_calls=limit)
    assert not report["ready"] and report["blocked_reason"] == blocked
    with pytest.raises(smoke.SmokeError, match=blocked):
        format_recovery.resume(job.settings, PAPER_ID, job.job_id, reason=REASON, apply=True,
                               max_calls=limit, expected_digest=report["recovery_digest"])
    assert dump(job.path) == before and not audit_exists(job.path) and len(job.calls) == 1


def test_cli_preview_is_read_only_and_recovery_is_mutually_exclusive_with_repair(api_app, monkeypatch, capsys):
    job = make_failure(api_app, monkeypatch)
    monkeypatch.setattr(smoke, "get_settings", lambda: job.settings)
    args = ["smoke", "--paper", PAPER_ID, "--resume-parsed-draft", job.job_id, "--validation-reason", REASON]
    monkeypatch.setattr(sys, "argv", args)
    before = dump(job.path)
    assert smoke.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "format_recovery_preview" and report["calls_this_run"] == 0
    assert dump(job.path) == before and len(job.calls) == 1
    monkeypatch.setattr(sys, "argv", args + ["--repair-job", job.job_id])
    with pytest.raises(SystemExit) as stopped:
        smoke.main()
    assert stopped.value.code == 2 and dump(job.path) == before and len(job.calls) == 1
