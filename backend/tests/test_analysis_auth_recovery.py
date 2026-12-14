"""Explicit provider-auth recovery is bounded, audited and entirely offline."""

import json
import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import automatic, materials, provider, runtime, service, smoke, validation_runs
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_api_pipeline import api_app, config, dump, offline_model
from test_analysis_validation_runs import parent_records, has_table, TABLE


REASON = "PRIVATE-PROVIDER-ACCESS-RECOVERY-AUDIT-REASON"


@pytest.fixture(autouse=True)
def no_transports(monkeypatch):
    for key in ("ANALYSIS_THINKING", "ANALYSIS_JSON_MODE", "ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("No real provider transport"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No source download"))


@pytest.fixture
def rejected_parent(api_app, monkeypatch):
    calls = offline_model(monkeypatch, error_phase="generate", error_code="provider_auth")
    automatic.process_batch(config(api_app))
    path = config(api_app).database_path
    parent = rows(path)[0]
    assert parent["status"] == "failed" and parent["error_code"] == "provider_auth"
    attempts = rows(path, "paper_analysis_attempts")
    assert len(attempts) == len(calls) == 1 and attempts[0]["attempt_index"] == 0
    assert attempts[0]["response"] is None
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Only explicit apply may use an offline model"))
    return SimpleNamespace(app=api_app, settings=replace(config(api_app), analysis_enabled=False), id=parent["id"], calls=calls)


def recover(parent, *, apply=False, settings=None, **kwargs):
    return validation_runs.validate(settings or parent.settings, PAPER_ID, parent.id,
        reason=REASON, auth_recovery=True, apply=apply, **kwargs)


@pytest.mark.parametrize("status", [None, 401, 403])
def test_auth_recovery_preview_needs_no_rules_change_and_is_strictly_read_only(rejected_parent, monkeypatch, status):
    parent = rejected_parent
    path = parent.settings.database_path
    if status is not None:
        with connect(path) as db:
            db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=?",
                       (json.dumps({"raw_response": {"http_status": status, "provider_code": "fixture-access-rejected"}}), parent.id))
    monkeypatch.setattr(materials, "prepare", lambda *args: pytest.fail("Preview must not acquire material"))
    monkeypatch.setattr(automatic, "initialize", lambda *args: pytest.fail("Preview must not initialize storage"))
    before = dump(path)
    report = recover(parent, max_calls=3)
    assert report["mode"] == "provider_auth_recovery_preview" and report["ready"]
    assert report["parent_rules_sha256"] == report["rules_sha256"] == runtime.policy()["rules_sha256"]
    assert report["calls_this_run"] == 0 and report["cache_job"] is None
    assert report["used_budget"] == 1 and report["remaining_budget"] == 2
    assert dump(path) == before and not has_table(path)
    assert REASON not in json.dumps(report) and len(parent.calls) == 1


def test_ordinary_run_get_and_background_never_create_an_auth_recovery_child(rejected_parent):
    parent = rejected_parent
    path = parent.settings.database_path
    before = dump(path)
    assert automatic.process_batch(config(parent.app)) == []
    for language in ("zh", "en"):
        value = automatic.reading_status(parent.settings, PAPER_ID, language)
        assert value["status"] == "failed" and value["analysis"]["id"] == parent.id
    report = smoke.run(parent.settings, PAPER_ID, max_calls=3)
    assert report["calls_this_run"] == 0 and report["cache_job"]["id"] == parent.id
    assert dump(path) == before and not has_table(path) and len(parent.calls) == 1


@pytest.mark.parametrize("invalid", ["non_auth", "interrupted", "content", "empty_content", "raw_content", "usage", "zero_usage",
    "raw_usage", "finish_reason", "invalid_response", "second_attempt", "attempt_not_failed", "job_result", "part_result"])
def test_non_auth_uncertain_or_model_output_bearing_parents_cannot_be_recovered(rejected_parent, invalid):
    parent = rejected_parent
    path = parent.settings.database_path
    with connect(path) as db:
        response = None
        if invalid == "non_auth": db.execute("UPDATE paper_analysis_jobs SET error_code='provider_connection' WHERE id=?", (parent.id,))
        elif invalid == "interrupted": db.execute("UPDATE paper_analysis_jobs SET status='interrupted' WHERE id=?", (parent.id,))
        elif invalid == "content": response = json.dumps({"content": {"model_output": "actual model output"}})
        elif invalid == "empty_content": response = json.dumps({"content": {}})
        elif invalid == "raw_content": response = json.dumps({"raw_response": {"http_status": 401, "content": "{}"}})
        elif invalid == "usage": response = json.dumps({"usage": {"input_tokens": 100, "output_tokens": 1}})
        elif invalid == "zero_usage": response = json.dumps({"usage": {"input_tokens": 0, "output_tokens": 0}})
        elif invalid == "raw_usage": response = json.dumps({"raw_response": {"http_status": 403, "usage": {"input_tokens": 1}}})
        elif invalid == "finish_reason": response = json.dumps({"raw_response": {"http_status": 401, "finish_reason": "stop"}})
        elif invalid == "invalid_response": response = "{unparsed-provider-response"
        elif invalid == "second_attempt":
            original = dict(db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=?", (parent.id,)).fetchone())
            db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                       (parent.id, 0, 1, original["request"], None, "[]", "failed", service.stamp(), service.stamp()))
        elif invalid == "attempt_not_failed": db.execute("UPDATE paper_analysis_attempts SET status='interrupted' WHERE job_id=?", (parent.id,))
        elif invalid == "job_result": db.execute("UPDATE paper_analysis_jobs SET result='{}' WHERE id=?", (parent.id,))
        else: db.execute("UPDATE paper_analysis_parts SET result='{}' WHERE job_id=?", (parent.id,))
        if response is not None:
            db.execute("UPDATE paper_analysis_attempts SET response=? WHERE job_id=? AND attempt_index=0", (response, parent.id))
    before = dump(path)
    for execute in (False, True):
        with pytest.raises(smoke.SmokeError):
            recover(parent, apply=execute, max_calls=3)
    assert dump(path) == before and not has_table(path) and len(parent.calls) == 1


def test_auth_child_reserves_both_calls_and_retains_the_one_old_plus_two_new_ledger(rejected_parent, monkeypatch):
    parent = rejected_parent
    path = parent.settings.database_path
    original = parent_records(path, parent.id)
    old_key = rows(path)[0]["cache_key"]
    with connect(path) as db:
        user_id = db.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO library VALUES(?,?,?,?,?)", (user_id, PAPER_ID, 1, REASON, 12345))
    bookmarks = rows(path, "library")
    calls = offline_model(monkeypatch)
    generate = service.generate
    def check_reservations(settings, request, language):
        new = [row for row in rows(path, "analysis_call_reservations") if row["job_id"] != parent.id]
        assert len(new) == 2 and {row["part_id"] for row in new} == {"0", "1"}
        if request["analysis_phase"] == "generate":
            assert {row["status"] for row in new} == {"started", "reserved"}
        return generate(settings, request, language)
    monkeypatch.setattr(service, "generate", check_reservations)
    report = recover(parent, apply=True, max_calls=3)
    assert report["mode"] == "provider_auth_recovery_run" and report["created"]
    assert report["calls_this_run"] == 2 and report["cache_job"]["status"] == "completed"
    assert report["used_budget_before"] == 1 and report["used_budget_after"] == 3
    assert [call["phase"] for call in calls] == ["generate", "review"]
    assert parent_records(path, parent.id) == original and rows(path, "library") == bookmarks
    assert len(rows(path, "analysis_call_reservations")) == 3
    child_id = report["cache_job"]["id"]
    child = next(row for row in rows(path) if row["id"] == child_id)
    assert child_id != parent.id and child["cache_key"] != old_key
    assert json.loads(child["policy"]) == json.loads(original["paper_analysis_jobs"][0]["policy"])
    assert json.loads(child["data"])["validation_run"]["validation_type"] == "provider_auth_recovery"
    audits = rows(path, TABLE)
    assert len(audits) == 1 and audits[0]["parent_job_id"] == parent.id and audits[0]["reason"] == REASON
    assert REASON not in json.dumps(calls)
    for language in ("zh", "en"):
        public = automatic.reading_status(parent.settings, PAPER_ID, language)
        assert public["status"] == "completed" and public["analysis"]["id"] == child_id
        assert REASON not in json.dumps(public)


def test_only_one_available_slot_blocks_apply_without_any_partial_child_or_reservation(rejected_parent):
    parent = rejected_parent
    path = parent.settings.database_path
    before = dump(path)
    report = recover(parent, max_calls=2)
    assert not report["ready"] and report["blocked_reason"] == "daily_call_budget_exhausted"
    with pytest.raises(smoke.SmokeError): recover(parent, max_calls=2, apply=True)
    assert dump(path) == before and not has_table(path)


def test_failure_of_the_second_atomic_reservation_rolls_back_all_child_storage(rejected_parent, monkeypatch):
    parent = rejected_parent
    path = parent.settings.database_path
    before = dump(path)
    reserve = service.reserve_call
    def refuse_second(db, settings, owner, job_id, part_id="0", *, start=False):
        if job_id != parent.id and str(part_id) == "1": return False
        return reserve(db, settings, owner, job_id, part_id, start=start)
    monkeypatch.setattr(service, "reserve_call", refuse_second)
    with pytest.raises(smoke.SmokeError): recover(parent, max_calls=3, apply=True)
    assert dump(path) == before and not has_table(path)


def test_repeating_auth_recovery_on_another_day_reuses_the_same_child_without_calls_or_writes(rejected_parent, monkeypatch):
    parent = rejected_parent
    calls = offline_model(monkeypatch)
    first = recover(parent, max_calls=3, apply=True)
    path = parent.settings.database_path
    before = dump(path)
    monkeypatch.setattr(service, "stamp", lambda: "2099-08-01T00:00:01+00:00")
    again = recover(parent, max_calls=3, apply=True)
    assert not again["created"] and again["cache_job"]["id"] == first["cache_job"]["id"]
    assert again["calls_this_run"] == 0 and len(calls) == 2
    assert dump(path) == before and len(rows(path, TABLE)) == 1


def test_an_auth_failed_child_cannot_become_a_parent_for_another_recovery_round(rejected_parent, monkeypatch):
    parent = rejected_parent
    calls = offline_model(monkeypatch, error_phase="generate", error_code="provider_auth")
    first = recover(parent, max_calls=3, apply=True)
    child_id = first["cache_job"]["id"]
    assert first["cache_job"]["status"] == "failed" and first["calls_this_run"] == 1
    path = parent.settings.database_path
    before = dump(path)
    with pytest.raises(smoke.SmokeError, match="validation_chain_forbidden"):
        validation_runs.validate(parent.settings, PAPER_ID, child_id, reason=REASON, auth_recovery=True, apply=True)
    assert recover(parent, max_calls=3, apply=True)["calls_this_run"] == 0
    assert dump(path) == before and len(calls) == 1


@pytest.mark.parametrize("change", ["model", "material", "provider_profile"])
def test_auth_recovery_cannot_change_model_material_or_provider_options(rejected_parent, monkeypatch, change):
    parent = rejected_parent
    settings = parent.settings
    if change == "model": settings = replace(settings, analysis_model="different-model")
    elif change == "material": parent.app.state.fixture_material["source_hash"] = "changed-acquired-text"
    else: monkeypatch.setenv("ANALYSIS_THINKING", "true")
    before = dump(settings.database_path)
    for execute in (False, True):
        with pytest.raises(smoke.SmokeError): recover(parent, settings=settings, apply=execute)
    assert dump(settings.database_path) == before


def test_an_explicit_auth_recovery_can_use_a_corrected_endpoint_without_changed_rules(rejected_parent, monkeypatch):
    parent = rejected_parent
    settings = replace(parent.settings, analysis_api_base_url="https://corrected-region.fixture.invalid/v1")
    original = parent_records(settings.database_path, parent.id)
    calls = offline_model(monkeypatch)
    report = recover(parent, settings=settings, apply=True, max_calls=3)
    assert report["cache_job"]["status"] == "completed" and report["calls_this_run"] == 2
    assert report["rules_sha256"] == report["parent_rules_sha256"]
    assert parent_records(settings.database_path, parent.id) == original
    child = next(row for row in rows(settings.database_path) if row["id"] == report["cache_job"]["id"])
    assert json.loads(child["policy"])["endpoint"] == settings.analysis_api_base_url and len(calls) == 2


def test_auth_recovery_cli_is_a_read_only_preview_by_default(rejected_parent, monkeypatch, capsys):
    parent = rejected_parent
    before = dump(parent.settings.database_path)
    monkeypatch.setattr(smoke, "get_settings", lambda: parent.settings)
    monkeypatch.setattr(sys, "argv", ["smoke", "--paper", PAPER_ID, "--recover-provider-auth", parent.id, "--validation-reason", REASON])
    assert smoke.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "provider_auth_recovery_preview" and report["calls_this_run"] == 0
    assert dump(parent.settings.database_path) == before and REASON not in json.dumps(report)


@pytest.mark.parametrize("other_flag", ["--new-validation-of", "--repair-job"])
def test_auth_recovery_cli_cannot_be_combined_with_another_paid_maintenance_entry(rejected_parent, monkeypatch, other_flag):
    parent = rejected_parent
    before = dump(parent.settings.database_path)
    monkeypatch.setattr(smoke, "get_settings", lambda: parent.settings)
    monkeypatch.setattr(sys, "argv", ["smoke", "--paper", PAPER_ID, "--recover-provider-auth", parent.id,
        "--validation-reason", REASON, other_flag, parent.id])
    with pytest.raises(SystemExit) as caught: smoke.main()
    assert caught.value.code == 2 and dump(parent.settings.database_path) == before
