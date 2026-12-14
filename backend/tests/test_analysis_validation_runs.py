"""显式新规则验收的费用、幂等和隐私边界；不连接任何真实模型。

使用真实离线两阶段管线验证状态及账本，不能代替真实论文科学质量验收。
"""

import json
import sys
from copy import deepcopy
from dataclasses import replace

import pytest

from app.analysis import automatic, materials, provider, runtime, service, smoke, validation_runs
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_api_pipeline import api_app, config, dump, offline_model
from test_analysis_reference_aliases import seed_terminal


REASON = "PRIVATE-EXPLICIT-VALIDATION-REASON-NOT-A-MODEL-INSTRUCTION"
TABLE = "paper_analysis_validation_runs"


@pytest.fixture(autouse=True)
def no_transports(monkeypatch):
    """模型和正文的实际传输均为硬失败，遗漏替身也不能偷偷联网。"""
    for key in ("ANALYSIS_THINKING", "ANALYSIS_JSON_MODE", "ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("No live model transport"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No live source transport"))


def controlled(app):
    return replace(config(app), analysis_enabled=False)


def has_table(path):
    with connect(path) as db:
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (TABLE,)).fetchone())


def parent_records(path, parent_id):
    """只比较原任务拥有的行，避免把新child的合法追加算作修改。"""
    return {
        table: [row for row in rows(path, table) if row.get("id") == parent_id or row.get("job_id") == parent_id]
        for table in ("paper_analysis_jobs", "paper_analysis_parts", "paper_analysis_attempts", "analysis_call_reservations")
    }


def apply(app, parent_id, **kwargs):
    return validation_runs.validate(controlled(app), PAPER_ID, parent_id, reason=REASON, apply=True, **kwargs)


@pytest.mark.parametrize("status", ["failed", "interrupted"])
def test_preview_is_read_only_without_creating_audit_storage_or_initializing(api_app, monkeypatch, status):
    parent_id, _, _ = seed_terminal(api_app, status)
    current = controlled(api_app)
    path = current.database_path
    assert not has_table(path)
    monkeypatch.setattr(materials, "prepare", lambda *args: pytest.fail("Preview must not acquire text"))
    monkeypatch.setattr(automatic, "initialize", lambda *args: pytest.fail("Preview must not initialize storage"))
    monkeypatch.setattr(service, "initialize_budget", lambda *args: pytest.fail("Preview must not initialize budget"))
    before = dump(path)
    report = validation_runs.validate(current, PAPER_ID, parent_id, reason=REASON, max_calls=4)
    assert report["mode"] == "new_validation_preview" and report["ready"]
    assert report["blocked_reason"] is None and report["configured"]
    assert report["parent_job_id"] == parent_id and report["paper_id"] == PAPER_ID
    assert report["parent_rules_sha256"] == "fixture-old-rules-hash"
    assert report["rules_sha256"] == runtime.policy()["rules_sha256"]
    assert report["daily_limit"] == 4 and report["used_budget"] == 2 and report["remaining_budget"] == 2
    assert report["cache_job"] is None and report["calls_this_run"] == 0
    assert not has_table(path) and dump(path) == before
    assert REASON not in json.dumps(report) and current.analysis_api_key not in json.dumps(report)


def test_two_remaining_slots_reserve_both_calls_and_preserve_parent_private_state(api_app, monkeypatch):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    current, path = controlled(api_app), config(api_app).database_path
    with connect(path) as db:
        user_id = db.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO library VALUES(?,?,?,?,?)", (user_id, PAPER_ID, 1, REASON, 12345))
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                   ("private-validation-protected", user_id, PAPER_ID, "private-protected-cache", "completed",
                    json.dumps({"excerpt": REASON}), service.stamp(), service.stamp(), json.dumps({"text": REASON}), None))
        assert service.reserve_call(db, current, "private", "private-validation-protected", start=True)
        service.finish_call(db, "private", "private-validation-protected", "0", "completed")
    protected_tables = ("papers", "users", "library", "preferences", "sessions", "analysis_jobs", "paper_fulltexts")
    protected = {table: rows(path, table) for table in protected_tables}
    original = parent_records(path, parent_id)
    old_ledger = rows(path, "analysis_call_reservations")
    calls = offline_model(monkeypatch)
    generate = service.generate

    def inspect_reservations(settings, request, language):
        new = [row for row in rows(path, "analysis_call_reservations") if row not in old_ledger]
        assert len(new) == 2 and {row["part_id"] for row in new} == {"0", "1"}
        assert len({row["job_id"] for row in new}) == 1
        if request["analysis_phase"] == "generate":
            assert {row["status"] for row in new} == {"started", "reserved"}
        return generate(settings, request, language)

    monkeypatch.setattr(service, "generate", inspect_reservations)
    report = apply(api_app, parent_id, max_calls=5)
    assert report["created"] and report["mode"] == "new_validation_run"
    assert report["job_calls_before"] == 0 and report["job_calls_after"] == report["calls_this_run"] == 2
    assert report["cache_job"]["status"] == "completed"
    assert report["used_budget_before"] == 3 and report["used_budget_after"] == 5
    assert [call["phase"] for call in calls] == ["generate", "review"]
    assert parent_records(path, parent_id) == original
    assert {table: rows(path, table) for table in protected_tables} == protected
    assert all(row in rows(path, "analysis_call_reservations") for row in old_ledger)
    audits = rows(path, TABLE)
    assert len(audits) == 1 and audits[0]["parent_job_id"] == parent_id
    assert audits[0]["reason"] == REASON and audits[0]["parent_rules_sha256"] == "fixture-old-rules-hash"
    child_id = audits[0]["child_job_id"]
    assert child_id != parent_id and report["cache_job"]["id"] == child_id
    assert REASON not in json.dumps(calls, ensure_ascii=False)
    for language in ("zh", "en"):
        public = automatic.reading_status(current, PAPER_ID, language)
        assert public["analysis"]["id"] == child_id and public["analysis"]["review_status"] == "automated_review_passed"
        assert REASON not in json.dumps(public, ensure_ascii=False)
        marker = public["analysis"]["validation_run"]
        assert marker["parent_job_id"] == parent_id and marker["max_calls"] == 2
        assert marker["validation_type"] == "explicit_new_rules" and "reason" not in marker
    assert not current.analysis_enabled


@pytest.mark.parametrize("state", ["completed", "failed", "failed_initial", "interrupted", "running"])
def test_repeated_terminal_or_inflight_validation_never_sends_again_even_next_day(api_app, monkeypatch, state):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    phase = None if state == "completed" else "generate" if state == "failed_initial" else "review"
    calls = offline_model(monkeypatch, error_phase=phase)
    first = apply(api_app, parent_id, max_calls=4)
    child_id, path = first["cache_job"]["id"], config(api_app).database_path
    expected_calls = 1 if state == "failed_initial" else 2
    expected_state = "failed" if state == "failed_initial" else state
    if state == "failed_initial":
        # 首调实际失败不能退款；只释放没有任何attempt的第二阶段预留。
        charged = [row for row in rows(path, "analysis_call_reservations") if row["job_id"] == child_id]
        attempts = [row for row in rows(path, "paper_analysis_attempts") if row["job_id"] == child_id]
        assert len(charged) == len(attempts) == 1
        assert charged[0]["part_id"] == "0" and charged[0]["status"] == "failed"
        assert attempts[0]["attempt_index"] == 0 and attempts[0]["status"] == "failed"
        assert first["calls_this_run"] == 1 and first["used_budget_after"] == 3
    if state in {"interrupted", "running"}:
        with connect(path) as db:
            db.execute("UPDATE paper_analysis_jobs SET status=? WHERE id=?", (state, child_id))
    before = dump(path)
    for next_day in (False, True):
        if next_day:
            monkeypatch.setattr(service, "stamp", lambda: "2099-08-02T00:00:00+00:00")
        # 完成/失败的child即使没有新两份额度，仍只复用，不再收费。
        report = apply(api_app, parent_id, max_calls=1)
        assert not report["created"] and report["calls_this_run"] == 0
        assert report["cache_job"]["id"] == child_id and report["cache_job"]["status"] == expected_state
        assert dump(path) == before
    assert len(calls) == expected_calls and len(rows(path, TABLE)) == 1


def test_a_second_rules_version_cannot_create_another_child(api_app, monkeypatch):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    calls = offline_model(monkeypatch)
    apply(api_app, parent_id, max_calls=4)
    policy = deepcopy(runtime.policy())
    policy["rules_sha256"] = "a-second-different-rules-revision"
    monkeypatch.setattr(runtime, "policy", lambda: deepcopy(policy))
    path, before = config(api_app).database_path, dump(config(api_app).database_path)
    for execute in (False, True):
        with pytest.raises(smoke.SmokeError, match="validation_round_already_used"):
            validation_runs.validate(controlled(api_app), PAPER_ID, parent_id, reason=REASON, apply=execute)
    assert dump(path) == before and len(calls) == 2


def test_a_failed_validation_child_cannot_be_used_as_another_parent(api_app, monkeypatch):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    calls = offline_model(monkeypatch, error_phase="review")
    child = apply(api_app, parent_id, max_calls=4)["cache_job"]
    assert child["status"] == "failed"
    path, before = config(api_app).database_path, dump(config(api_app).database_path)
    with pytest.raises(smoke.SmokeError, match="validation_chain_forbidden"):
        apply(api_app, child["id"])
    assert dump(path) == before and len(calls) == 2


def test_unchanged_rules_are_not_new_validation_even_if_prompt_label_changed(api_app, monkeypatch):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    current = deepcopy(runtime.policy())
    current["rules_sha256"] = "fixture-old-rules-hash"
    monkeypatch.setattr(runtime, "policy", lambda: deepcopy(current))
    path, before = config(api_app).database_path, dump(config(api_app).database_path)
    for execute in (False, True):
        with pytest.raises(smoke.SmokeError, match="validation_rules_unchanged"):
            validation_runs.validate(controlled(api_app), PAPER_ID, parent_id, reason=REASON, apply=execute)
    assert dump(path) == before and not has_table(path)


@pytest.mark.parametrize("change,code", [
    ("global_on", "disable_global_automatic_analysis_first"),
    ("auto_review_off", "validation_workflow_required"),
    ("bilingual_off", "validation_workflow_required"),
    ("parent_completed", "validation_parent_not_failed"),
    ("parent_running", "validation_parent_not_failed"),
    ("parent_english", "validation_parent_not_failed"),
    ("parent_legacy", "validation_parent_workflow_required"),
    ("model", "validation_policy_mismatch"),
    ("output_limit", "validation_policy_mismatch"),
    ("material", "validation_material_changed"),
])
def test_ineligible_parent_material_or_base_configuration_refuses_without_effect(api_app, change, code):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    current, path = controlled(api_app), config(api_app).database_path
    if change == "global_on": current = replace(current, analysis_enabled=True)
    elif change == "auto_review_off": current = replace(current, analysis_auto_review=False)
    elif change == "bilingual_off": current = replace(current, analysis_bilingual=False)
    elif change == "model": current = replace(current, analysis_model="different-model")
    elif change == "output_limit": current = replace(current, analysis_max_output_tokens=1000)
    elif change == "material": api_app.state.fixture_material["source_hash"] = "different-frozen-body"
    else:
        with connect(path) as db:
            if change == "parent_english":
                db.execute("UPDATE paper_analysis_jobs SET language='en' WHERE id=?", (parent_id,))
            elif change == "parent_legacy":
                policy = json.loads(rows(path)[0]["policy"])
                policy["auto_review"] = None
                db.execute("UPDATE paper_analysis_jobs SET policy=? WHERE id=?", (json.dumps(policy), parent_id))
            else:
                db.execute("UPDATE paper_analysis_jobs SET status=? WHERE id=?", (change.removeprefix("parent_"), parent_id))
    before = dump(path)
    for execute in (False, True):
        with pytest.raises(smoke.SmokeError, match=code):
            validation_runs.validate(current, PAPER_ID, parent_id, reason=REASON, apply=execute)
    assert dump(path) == before and not has_table(path)


@pytest.mark.parametrize("blocked", ["analysis_not_configured", "daily_call_budget_exhausted"])
def test_missing_configuration_or_only_one_slot_is_previewed_but_apply_cannot_write(api_app, blocked):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    current = controlled(api_app)
    if blocked == "analysis_not_configured": current = replace(current, analysis_api_key="")
    limit = 3 if blocked == "daily_call_budget_exhausted" else 4
    before = dump(current.database_path)
    report = validation_runs.validate(current, PAPER_ID, parent_id, reason=REASON, max_calls=limit)
    assert not report["ready"] and report["blocked_reason"] == blocked
    assert report["calls_this_run"] == 0 and report["cache_job"] is None
    with pytest.raises(smoke.SmokeError, match=blocked):
        validation_runs.validate(current, PAPER_ID, parent_id, reason=REASON, max_calls=limit, apply=True)
    assert dump(current.database_path) == before and not has_table(current.database_path)


def test_a_saved_draft_resumes_only_the_never_sent_review_phase(api_app, monkeypatch):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    calls = offline_model(monkeypatch)
    reserve = service.reserve_call

    def hold_review(db, settings, owner, job_id, part_id="0", *, start=False):
        if job_id != parent_id and str(part_id) == "1" and start:
            return False
        return reserve(db, settings, owner, job_id, part_id, start=start)

    monkeypatch.setattr(service, "reserve_call", hold_review)
    waiting = apply(api_app, parent_id, max_calls=4)
    assert waiting["cache_job"]["status"] == "budget_wait" and waiting["calls_this_run"] == 1
    child_id, path = waiting["cache_job"]["id"], config(api_app).database_path
    first = [row for row in rows(path, "paper_analysis_attempts") if row["job_id"] == child_id]
    assert len(first) == 1 and first[0]["attempt_index"] == 0 and first[0]["status"] == "completed"
    monkeypatch.setattr(service, "reserve_call", reserve)
    resumed = apply(api_app, parent_id, max_calls=4)
    assert not resumed["created"] and resumed["cache_job"]["id"] == child_id
    assert resumed["cache_job"]["status"] == "completed" and resumed["calls_this_run"] == 1
    assert [call["phase"] for call in calls] == ["generate", "review"]
    saved = [row for row in rows(path, "paper_analysis_attempts") if row["job_id"] == child_id]
    assert saved[0] == first[0] and [row["attempt_index"] for row in saved] == [0, 1]
    assert len(rows(path, TABLE)) == 1


@pytest.mark.parametrize("reason", [None, "", "  ", "private\x00control", "x" * 2001])
def test_a_validation_requires_an_explicit_bounded_audit_reason(api_app, reason):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    before = dump(config(api_app).database_path)
    for execute in (False, True):
        with pytest.raises(smoke.SmokeError, match="validation_reason_required"):
            validation_runs.validate(controlled(api_app), PAPER_ID, parent_id, reason=reason, apply=execute)
    assert dump(config(api_app).database_path) == before


def test_failure_to_reserve_the_second_call_rolls_back_every_new_record(api_app, monkeypatch):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    before = dump(config(api_app).database_path)
    reserve = service.reserve_call

    def refuse_second(db, settings, owner, job_id, part_id="0", *, start=False):
        if job_id != parent_id and str(part_id) == "1": return False
        return reserve(db, settings, owner, job_id, part_id, start=start)

    monkeypatch.setattr(service, "reserve_call", refuse_second)
    with pytest.raises(smoke.SmokeError, match="daily_call_budget_exhausted"):
        apply(api_app, parent_id, max_calls=4)
    assert dump(config(api_app).database_path) == before and not has_table(config(api_app).database_path)


def test_cli_validation_is_preview_by_default_and_cannot_be_combined_with_repair(api_app, monkeypatch, capsys):
    parent_id, _, _ = seed_terminal(api_app, "failed")
    monkeypatch.setattr(smoke, "get_settings", lambda: controlled(api_app))
    monkeypatch.setattr(sys, "argv", ["smoke", "--paper", PAPER_ID, "--new-validation-of", parent_id, "--validation-reason", REASON])
    before = dump(config(api_app).database_path)
    assert smoke.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "new_validation_preview" and report["calls_this_run"] == 0
    assert dump(config(api_app).database_path) == before
    monkeypatch.setattr(sys, "argv", ["smoke", "--paper", PAPER_ID, "--new-validation-of", parent_id, "--validation-reason", REASON, "--repair-job", parent_id])
    with pytest.raises(SystemExit) as stopped:
        smoke.main()
    assert stopped.value.code == 2 and dump(config(api_app).database_path) == before
