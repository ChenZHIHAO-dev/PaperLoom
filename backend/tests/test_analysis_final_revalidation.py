"""已返回的完整审阅只做本地规范化和严格重验，绝不产生模型请求。"""

import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import automatic, final_revalidation, materials, provider, runtime, service, smoke
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_api_pipeline import api_app, config, dump, rich_content, reviewed_content
from test_analysis_review_transfer import make_source, transfer, original_rows


TABLE = "paper_analysis_final_revalidations"
REASON = "PRIVATE-FINAL-REVALIDATION-AUDIT-REASON"
USAGE = {"input_tokens": 77, "output_tokens": 88}


@pytest.fixture(autouse=True)
def no_transports(monkeypatch):
    for key in ("ANALYSIS_THINKING", "ANALYSIS_JSON_MODE", "ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("No final-revalidation network transport"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No final-revalidation source download"))


def has_audit(path):
    with connect(path) as db:
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (TABLE,)).fetchone())


def make_final_failure(app, monkeypatch, *, violation=None):
    """真实离线transfer管线产生一次失败审阅；不手填成功缓存或发布状态。"""
    source = make_source(app, monkeypatch)
    captured = SimpleNamespace(calls=[], content=None, raw=None)

    def legacy_review(settings, request, language):
        assert request["analysis_phase"] == "review" and language == "zh"
        captured.calls.append(deepcopy(request))
        final = reviewed_content(request)
        if violation == "unknown_source":
            final["analysis"]["sections"]["method"]["claims"][0]["source_ids"] = ["unknown-final-source"]
        elif violation == "unchecked":
            final["review"]["checks"].pop()
        elif violation == "uncertain":
            final["review"]["checks"][0]["verdict"] = "uncertain"
        elif violation == "wrong_language":
            final["analysis"]["sections"]["method"]["claims"][0]["text_zh"] = "English prose must not be published as the Chinese reading. " * 3
        elif violation == "unresolved":
            first = final["review"]["checks"][0]
            final["review"]["issues"].append({"group": first["group"], "field": first["field"],
                "claim_index": first["claim_index"], "category": "source_support", "resolution": "unresolved",
                "description_zh": "原文依据不足，仍待复核。", "description_en": "Source support remains unresolved.",
                "source_ids": deepcopy(first["source_ids"])})
        captured.content = deepcopy(final)
        misplaced = deepcopy(final)
        misplaced["analysis"]["review"] = misplaced.pop("review")
        raw = json.dumps(misplaced, ensure_ascii=False)[:-1]
        with pytest.raises(provider.ProviderError, match="invalid_model_response"):
            provider.parse_content(raw)
        captured.raw = {"content": raw, "finish_reason": "stop", "usage": deepcopy(USAGE)}
        error = provider.ProviderError("invalid_model_response")
        error.raw_response = deepcopy(captured.raw)
        raise error

    monkeypatch.setattr(service, "generate", legacy_review)
    report = transfer(source)
    child = report["cache_job"]
    assert child["status"] == "failed" and child["error_code"] == "invalid_model_response"
    assert child["model_calls"] == 1 and len(captured.calls) == 1
    child_id = child["id"]
    attempts = [row for row in rows(source.path, "paper_analysis_attempts") if row["job_id"] == child_id]
    assert [(row["attempt_index"], row["status"]) for row in attempts] == [(0, "completed"), (1, "failed")]
    ledger = rows(source.path, "analysis_call_reservations")
    assert len([row for row in ledger if row["job_id"] == child_id]) == 1
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Final revalidation must never call any model"))
    return SimpleNamespace(source=source, settings=source.settings, path=source.path, job_id=child_id,
        captured=captured, seed=attempts[0], final=attempts[1], ledger=ledger,
        old_job=next(row for row in rows(source.path) if row["id"] == child_id))


def preview(job):
    return final_revalidation.revalidate(job.settings, PAPER_ID, job.job_id, reason=REASON)


def publish(job, *, digest=None):
    expected = digest if digest is not None else preview(job)["revalidation_digest"]
    return final_revalidation.revalidate(job.settings, PAPER_ID, job.job_id, reason=REASON,
                                         apply=True, expected_digest=expected)


def test_preview_normalizes_only_json_containers_without_writes_or_http(api_app, monkeypatch):
    job = make_final_failure(api_app, monkeypatch)
    monkeypatch.setattr(materials, "prepare", lambda *args: pytest.fail("Preview cannot fetch material"))
    monkeypatch.setattr(automatic, "initialize", lambda *args: pytest.fail("Preview cannot initialize tables"))
    monkeypatch.setattr(service, "reserve_call", lambda *args, **kwargs: pytest.fail("Preview cannot reserve any call"))
    before = dump(job.path)
    assert not has_audit(job.path)
    report = preview(job)
    assert report["ready"] and report["blocked_reason"] is None and report["diagnostics"] == []
    assert len(report["revalidation_digest"]) == 64 and report["cache_job"]["id"] == job.job_id
    parsed = provider.parse_public_content(job.captured.raw["content"], "review", "stop")
    assert parsed["content"] == job.captured.content
    operations = parsed["format_normalization"]["operations"]
    assert {item["operation"] for item in operations} == {"append_root_object_close", "move_container"}
    assert {item.get("from") for item in operations if item["operation"] == "move_container"} == {"analysis.review"}
    assert dump(job.path) == before and not has_audit(job.path)
    assert len(job.captured.calls) == 1 and len(job.source.source_calls) == 2
    assert REASON not in json.dumps(report, ensure_ascii=False)
    for language in ("zh", "en"):
        assert automatic.reading_status(job.settings, PAPER_ID, language)["analysis"]["result"] is None


def test_apply_publishes_only_strictly_validated_final_without_recharging_or_altering_source(api_app, monkeypatch):
    job = make_final_failure(api_app, monkeypatch)
    monkeypatch.setattr(service, "reserve_call", lambda *args, **kwargs: pytest.fail("Publishing existing output cannot reserve a model call"))
    report = publish(job)
    assert report["cache_job"]["id"] == job.job_id and report["cache_job"]["status"] == "completed"
    assert report["cache_job"]["model_calls"] == 1 and report["cache_job"]["calls_with_unreported_usage"] == 0
    assert report["cache_job"]["usage"] == USAGE
    assert len(job.captured.calls) == 1 and rows(job.path, "analysis_call_reservations") == job.ledger
    assert original_rows(job.path, job.source.source_id) == job.source.protected
    attempts = [row for row in rows(job.path, "paper_analysis_attempts") if row["job_id"] == job.job_id]
    assert attempts[0] == job.seed and attempts[1]["status"] == "completed"
    normalized = json.loads(attempts[1]["response"])
    assert normalized["content"] == job.captured.content and normalized["raw_response"] == job.captured.raw
    assert normalized["usage"] == USAGE
    audits = rows(job.path, TABLE)
    assert len(audits) == 1 and audits[0]["job_id"] == job.job_id and audits[0]["reason"] == REASON
    assert audits[0]["original_response"] == job.final["response"]
    assert audits[0]["original_data"] == job.old_job["data"]
    assert audits[0]["original_status"] == "failed" and audits[0]["original_diagnostics"] == job.final["diagnostics"]
    ids = []
    for language in ("zh", "en"):
        public = automatic.reading_status(job.settings, PAPER_ID, language)
        ids.append(public["analysis"]["id"])
        assert public["status"] == "completed" and public["analysis"]["review_status"] == "automated_review_passed"
        assert public["analysis"]["api_progress"] == {"completed": 2, "total": 2}
        assert public["analysis"]["result"]["usage"] == USAGE
        assert public["analysis"]["draft_origin"]["job_id"] == job.source.source_id
        assert REASON not in json.dumps(public, ensure_ascii=False)
        assert "support_zh" not in json.dumps(public) and "raw_response" not in public["analysis"]
    assert ids == [job.job_id, job.job_id]


@pytest.mark.parametrize("violation", ["unknown_source", "unchecked", "uncertain", "wrong_language", "unresolved"])
def test_normalized_but_invalid_content_is_blocked_without_publishing_or_writing(api_app, monkeypatch, violation):
    job = make_final_failure(api_app, monkeypatch, violation=violation)
    before = dump(job.path)
    report = preview(job)
    assert not report["ready"] and report["blocked_reason"] and report["diagnostics"]
    with pytest.raises(smoke.SmokeError):
        publish(job)
    assert dump(job.path) == before and not has_audit(job.path)
    assert rows(job.path, "analysis_call_reservations") == job.ledger and len(job.captured.calls) == 1
    for language in ("zh", "en"):
        assert automatic.reading_status(job.settings, PAPER_ID, language)["analysis"]["result"] is None


@pytest.mark.parametrize("change", ["material", "rules", "model", "global_on", "phase_zero", "last_missing", "finish_length", "already_has_result"])
def test_policy_source_state_and_attempt_phase_mismatches_refuse_without_effect(api_app, monkeypatch, change):
    job = make_final_failure(api_app, monkeypatch)
    if change == "material": api_app.state.fixture_material["source_hash"] = "different-current-material"
    elif change == "model": job.settings = replace(job.settings, analysis_model="different-current-model")
    elif change == "global_on": job.settings = replace(job.settings, analysis_enabled=True)
    elif change == "rules":
        policy = deepcopy(runtime.policy())
        policy["rules_sha256"] = "different-current-semantic-policy"
        monkeypatch.setattr(runtime, "policy", lambda: deepcopy(policy))
    else:
        with connect(job.path) as db:
            if change == "phase_zero":
                db.execute("UPDATE paper_analysis_attempts SET status='failed' WHERE job_id=? AND attempt_index=0", (job.job_id,))
            elif change == "last_missing":
                db.execute("DELETE FROM paper_analysis_attempts WHERE job_id=? AND attempt_index=1", (job.job_id,))
            elif change == "already_has_result":
                db.execute("UPDATE paper_analysis_jobs SET result='{}' WHERE id=?", (job.job_id,))
            else:
                envelope = json.loads(job.final["response"])
                envelope["raw_response"]["finish_reason"] = "length"
                db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=? AND attempt_index=1", (json.dumps(envelope), job.job_id))
    before = dump(job.path)
    for apply in (False, True):
        with pytest.raises(smoke.SmokeError):
            final_revalidation.revalidate(job.settings, PAPER_ID, job.job_id, reason=REASON,
                                            apply=apply, expected_digest="cannot-authorize-mismatch")
    assert dump(job.path) == before and len(job.captured.calls) == 1


@pytest.mark.parametrize("digest", [None, "wrong", "stale"])
def test_apply_requires_a_matching_snapshot_digest(api_app, monkeypatch, digest):
    job = make_final_failure(api_app, monkeypatch)
    if digest == "stale":
        digest = preview(job)["revalidation_digest"]
        with connect(job.path) as db:
            db.execute("UPDATE paper_analysis_jobs SET updated_at='2099-01-01T00:00:00Z' WHERE id=?", (job.job_id,))
    before = dump(job.path)
    with pytest.raises(smoke.SmokeError):
        final_revalidation.revalidate(job.settings, PAPER_ID, job.job_id, reason=REASON,
                                        apply=True, expected_digest=digest)
    assert dump(job.path) == before and not has_audit(job.path) and len(job.captured.calls) == 1


def test_a_newer_current_cache_prevents_revalidating_a_stale_failed_job(api_app, monkeypatch):
    job = make_final_failure(api_app, monkeypatch)
    old = job.old_job
    with connect(job.path) as db:
        db.execute("INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   ("newer-current-final-cache", old["paper_id"], old["language"], "newer-current-final-key", "queued",
                    old["data"], old["material"], old["policy"], old["created_at"], old["updated_at"], None, None))
    before = dump(job.path)
    with pytest.raises(smoke.SmokeError):
        preview(job)
    assert dump(job.path) == before and not has_audit(job.path) and len(job.captured.calls) == 1


def test_successful_revalidation_reuses_same_cache_on_repeat_restart_and_language_switch(api_app, monkeypatch):
    job = make_final_failure(api_app, monkeypatch)
    original_digest = preview(job)["revalidation_digest"]
    publish(job, digest=original_digest)
    for restart in (False, True):
        if restart:
            automatic.initialize(job.path)
            monkeypatch.setattr(service, "stamp", lambda: "2099-12-12T00:00:00+00:00")
        before = dump(job.path)
        report = publish(job, digest=original_digest)
        assert report["cache_job"]["id"] == job.job_id and report["cache_job"]["status"] == "completed"
        assert report["cache_job"]["model_calls"] == 1 and dump(job.path) == before
        assert publish(job)["cache_job"]["id"] == job.job_id
        for language in ("zh", "en", "zh"):
            assert automatic.reading_status(job.settings, PAPER_ID, language)["analysis"]["id"] == job.job_id
    assert rows(job.path, "analysis_call_reservations") == job.ledger and len(job.captured.calls) == 1
    assert len(rows(job.path, TABLE)) == 1
    assert original_rows(job.path, job.source.source_id) == job.source.protected


def test_material_is_rechecked_inside_the_apply_transaction(api_app, monkeypatch):
    job = make_final_failure(api_app, monkeypatch)
    digest = preview(job)["revalidation_digest"]
    select = materials.select
    reads = []

    def changed_after_preview(settings, paper):
        value = select(settings, paper)
        reads.append(value["source_hash"])
        if len(reads) == 2: value["source_hash"] = "concurrent-material-change"
        return value

    monkeypatch.setattr(materials, "select", changed_after_preview)
    before = dump(job.path)
    with pytest.raises(smoke.SmokeError):
        publish(job, digest=digest)
    assert len(reads) == 2 and dump(job.path) == before and not has_audit(job.path)


def test_regular_two_phase_job_keeps_both_usages_while_last_attempt_keeps_only_its_own(api_app, monkeypatch):
    calls = []
    first_usage = {"input_tokens": 11, "output_tokens": 22}

    def legacy_model(settings, request, language):
        phase = request["analysis_phase"]
        calls.append(phase)
        if phase == "generate":
            content = rich_content(request)
            return {"content": content, "usage": deepcopy(first_usage),
                    "raw_response": {"content": json.dumps(content), "finish_reason": "stop", "usage": deepcopy(first_usage)}}
        content = reviewed_content(request)
        misplaced = deepcopy(content)
        misplaced["analysis"]["review"] = misplaced.pop("review")
        error = provider.ProviderError("invalid_model_response")
        error.raw_response = {"content": json.dumps(misplaced, ensure_ascii=False)[:-1],
                              "finish_reason": "stop", "usage": deepcopy(USAGE)}
        raise error

    monkeypatch.setattr(service, "generate", legacy_model)
    automatic.process_batch(config(api_app))
    settings = replace(config(api_app), analysis_enabled=False)
    path = settings.database_path
    job = rows(path)[0]
    first_attempt = rows(path, "paper_analysis_attempts")[0]
    ledger = rows(path, "analysis_call_reservations")
    assert job["status"] == "failed" and calls == ["generate", "review"] and len(ledger) == 2
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Revalidation cannot issue a third request"))
    report = final_revalidation.revalidate(settings, PAPER_ID, job["id"], reason=REASON)
    result = final_revalidation.revalidate(settings, PAPER_ID, job["id"], reason=REASON,
                                           apply=True, expected_digest=report["revalidation_digest"])
    total = {"input_tokens": 88, "output_tokens": 110}
    assert result["cache_job"]["status"] == "completed" and result["cache_job"]["model_calls"] == 2
    assert result["cache_job"]["calls_with_unreported_usage"] == 0 and result["cache_job"]["usage"] == total
    attempts = rows(path, "paper_analysis_attempts")
    assert attempts[0] == first_attempt and json.loads(attempts[1]["response"])["usage"] == USAGE
    assert json.loads(rows(path, "paper_analysis_parts")[0]["result"])["usage"] == total
    for language in ("zh", "en"):
        assert automatic.reading_status(settings, PAPER_ID, language)["analysis"]["result"]["usage"] == total
    assert rows(path, "analysis_call_reservations") == ledger and calls == ["generate", "review"]
