"""概览与任务分组只读验收；全部记录使用隔离数据库和虚构凭据。"""

import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.analysis import service
from app.db import connect
from test_analysis_management import (
    ALICE_KEY, BASE, BOB_KEY, ENV_KEY, PAPER_ID, PRIVATE_TEXT, PROVIDER_AUDIT,
    config, dump, full_material, harness, listing, new_paper, setup_user, submit,
)


TODAY = "2026-12-15"
NOW = TODAY + "T10:00:00+00:00"
YESTERDAY = "2026-12-14T10:00:00+00:00"
EMPTY_GROUPS = {"active": 0, "success": 0, "failed": 0, "other": 0}


def overview_response(harness, user="alice"):
    response = harness.clients[user].get(BASE + "/overview")
    assert response.status_code == 200, response.text
    return response.json()


def recorded_job(harness, *, user="alice", paper_id=PAPER_ID, scope="personal",
                 status="completed", created=NOW, updated=None, attempt_status="completed",
                 attempt=True, ledger_status="completed", request=None, response=None,
                 visibility="personal", usage_values=None):
    """构造已有审计记录，不启动执行器或把样例当作一次新模型请求。"""
    identifier = uuid.uuid4().hex
    updated = updated or created
    user_id = harness.users[user]["id"]
    usage_values = usage_values or {"input_tokens": 11, "output_tokens": 7}
    data = {"language": "zh", "model": "fixture-" + user, "material_scope": "full_text",
            "analysis_stage": "completed" if status == "completed" else "generating",
            "material_metadata": {"format": "pdf", "coverage": "full_text"}}
    result = {"usage": usage_values, "private_audit": PROVIDER_AUDIT,
              "material_blocks": [{"id": "private-fixture", "text": PRIVATE_TEXT}]}
    with connect(harness.settings.database_path) as db:
        if scope == "personal":
            db.execute("""INSERT INTO paper_analysis_jobs
                (id,paper_id,language,cache_key,status,data,material,policy,created_at,updated_at,result,error_code)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (identifier, paper_id, "zh", "overview-" + identifier, status, json.dumps(data),
                        json.dumps(full_material(paper_id)), "{}", created, updated,
                        json.dumps(result) if status == "completed" else None,
                        "provider_timeout" if status == "failed" else None))
            db.execute("INSERT INTO analysis_job_owners VALUES(?,?,?)", (identifier, user_id, visibility))
            if attempt:
                db.execute("INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)",
                           (identifier, 0, 0, json.dumps(request or {}),
                            json.dumps(response if response is not None else {"usage": usage_values}),
                            json.dumps({"private": PROVIDER_AUDIT}), attempt_status, created, updated))
        else:
            db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (identifier, user_id, paper_id, "overview-" + identifier, status,
                        json.dumps(data), created, updated, json.dumps(result) if status == "completed" else None,
                        "provider_timeout" if status == "failed" else None))
        if ledger_status is not None:
            db.execute("INSERT INTO analysis_call_reservations VALUES(?,?,?,?,?,?,?)",
                       (uuid.uuid4().hex, "public" if scope == "personal" else "private", identifier,
                        "0", created[:10], ledger_status, created))
    return identifier


def test_overview_requires_sign_in_and_keeps_fresh_accounts_unconfigured(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    with TestClient(harness.app) as guest:
        assert guest.get(BASE + "/overview").status_code == 401
    before = dump(harness.settings.database_path)
    for user in ("alice", "bob", "other-admin"):
        value = overview_response(harness, user)
        assert value["budget"] == config(harness, user)["budget"]
        assert value["budget"]["limit"] == value["budget"]["remaining"] == 20
        assert value["budget"]["used"] == 0
        assert value["automation"] == {"enabled": False, "ready": False, "revision": 0}
        assert value["today"] == {"day": TODAY, "analyzed_papers": 0}
        assert value["groups"] == EMPTY_GROUPS
    assert dump(harness.settings.database_path) == before
    assert not harness.calls and not harness.executor.pending


def test_overview_read_does_not_enable_dispatch_reserve_or_expose_secrets(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    setup_user(harness, daily_requests=4)
    submit(harness)
    second = new_paper(harness, "2611.82001", "A failed overview fixture")
    recorded_job(harness, paper_id=second, status="failed", attempt_status="failed", ledger_status="failed")
    before = dump(harness.settings.database_path)
    pending = len(harness.executor.pending)
    for _ in range(3):
        value = overview_response(harness)
        assert value["budget"] == config(harness)["budget"]
        assert value["budget"]["limit"] == 4 and value["budget"]["used"] == 2
        assert value["budget"]["remaining"] == 2 and value["budget"]["reserved"] == 1
        assert value["automation"]["ready"] and not value["automation"]["enabled"]
        assert value["today"]["analyzed_papers"] == 0
        assert value["groups"] == {"active": 1, "success": 0, "failed": 1, "other": 0}
        text = json.dumps(value)
        assert not any(secret in text for secret in (
            ALICE_KEY, BOB_KEY, ENV_KEY, PRIVATE_TEXT, PROVIDER_AUDIT, "model.fixture.invalid",
        ))
    assert dump(harness.settings.database_path) == before
    assert not harness.calls and len(harness.executor.pending) == pending


def test_overview_tracks_only_own_independent_automation_and_saved_revision(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    saved = setup_user(harness, daily_requests=9)
    setup_user(harness, "bob", daily_requests=3)
    assert overview_response(harness)["automation"] == {
        "enabled": False, "ready": True, "revision": saved["revision"],
    }
    enabled = harness.clients["alice"].post(BASE + "/automation", json={
        "enabled": True, "expected_revision": saved["revision"],
    })
    assert enabled.status_code == 200, enabled.text
    current = overview_response(harness)
    assert current["automation"] == {
        "enabled": True, "ready": True, "revision": enabled.json()["revision"],
    }
    assert current["budget"]["limit"] == 9 and current["budget"]["remaining"] == 9
    assert not overview_response(harness, "bob")["automation"]["enabled"]
    assert not harness.app.state.settings.analysis_enabled and not harness.calls


def test_today_counts_distinct_successful_papers_across_regenerations_and_scopes(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    recorded_job(harness)
    recorded_job(harness)  # The same paper was regenerated, not a second analysed paper.
    recorded_job(harness, scope="private")
    second = new_paper(harness, "2611.82002", "A second successfully analysed paper")
    recorded_job(harness, paper_id=second, scope="private")
    third = new_paper(harness, "2611.82003", "A successful paper belonging to Bob")
    recorded_job(harness, user="bob", paper_id=third)
    fourth = new_paper(harness, "2611.82004", "A failed attempt is not a completed paper")
    recorded_job(harness, paper_id=fourth, status="failed", attempt_status="failed", ledger_status="failed")
    recorded_job(harness, paper_id=fourth, status="running", attempt_status="running", ledger_status="started")
    fifth = new_paper(harness, "2611.82005", "An older success does not count today")
    recorded_job(harness, paper_id=fifth, created=YESTERDAY)
    before = dump(harness.settings.database_path)
    assert overview_response(harness)["today"] == {"day": TODAY, "analyzed_papers": 2}
    assert overview_response(harness, "bob")["today"]["analyzed_papers"] == 1
    assert overview_response(harness, "other-admin")["today"]["analyzed_papers"] == 0
    assert dump(harness.settings.database_path) == before and not harness.calls


@pytest.mark.parametrize("attempt_request,response,attempt_status", [
    ({"no_network": True}, {"usage": {"input_tokens": 11, "output_tokens": 7}}, "completed"),
    ({}, {"reused_no_network": True, "usage": {"input_tokens": 11, "output_tokens": 7}}, "completed"),
    ({}, {"usage_origin": "reused_no_network", "usage": {"input_tokens": 11, "output_tokens": 7}}, "completed"),
    ({}, {"usage": {"input_tokens": 11, "output_tokens": 7}}, "not_sent"),
])
def test_cached_or_unsent_success_does_not_count_as_a_new_completed_paper(harness, monkeypatch, attempt_request, response, attempt_status):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    recorded_job(harness, request=attempt_request, response=response, attempt_status=attempt_status)
    # A completed ledger/cache cannot override authoritative no-network attempts.
    assert overview_response(harness)["today"]["analyzed_papers"] == 0
    assert not harness.calls


def test_success_without_actual_call_is_not_counted_but_completed_legacy_ledger_is(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    recorded_job(harness, attempt=False, ledger_status=None)
    assert overview_response(harness)["today"]["analyzed_papers"] == 0
    second = new_paper(harness, "2611.82006", "A legacy success with a recorded actual request")
    recorded_job(harness, paper_id=second, attempt=False)
    assert overview_response(harness)["today"]["analyzed_papers"] == 1


def test_historical_shared_success_is_counted_only_for_its_recorded_owner(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    recorded_job(harness, user="fixture-maintainer", visibility="shared")
    assert overview_response(harness, "fixture-maintainer")["today"]["analyzed_papers"] == 1
    for user in ("alice", "bob", "other-admin"):
        assert overview_response(harness, user)["today"]["analyzed_papers"] == 0


def test_today_uses_utc_completion_day_and_day_rollover_does_not_rewrite_records(harness, monkeypatch):
    clock = {"now": "2026-12-15T23:59:59+00:00"}
    monkeypatch.setattr(service, "stamp", lambda: clock["now"])
    recorded_job(harness, created=YESTERDAY, updated="2026-12-16T07:59:59+08:00")
    second = new_paper(harness, "2611.82007", "A completion exactly after UTC midnight")
    recorded_job(harness, paper_id=second, created=NOW, updated="2026-12-16T08:00:00+08:00")
    before = dump(harness.settings.database_path)
    assert overview_response(harness)["today"] == {"day": TODAY, "analyzed_papers": 1}
    clock["now"] = "2026-12-16T00:00:00+00:00"
    value = overview_response(harness)
    assert value["today"] == {"day": "2026-12-16", "analyzed_papers": 1}
    assert value["budget"]["day"] == value["today"]["day"]
    assert dump(harness.settings.database_path) == before and not harness.calls


def test_group_filter_is_applied_before_paging_and_facets_describe_all_matching_groups(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    statuses = ("queued", "preparing", "budget_wait", "running", "completed", "completed",
                "failed", "interrupted", "cancelled", "superseded")
    by_status = {}
    for index, status in enumerate(statuses):
        by_status.setdefault(status, []).append(recorded_job(
            harness, status=status, created=f"2026-12-15T10:00:{index:02d}+00:00",
            attempt=False, ledger_status=None,
        ))
    recorded_job(harness, user="bob", status="failed")
    counts = {"active": 4, "success": 2, "failed": 2, "other": 2}
    expected = {
        "active": {identifier for status in ("queued", "preparing", "budget_wait", "running") for identifier in by_status[status]},
        "success": set(by_status["completed"]),
        "failed": set(by_status["failed"] + by_status["interrupted"]),
        "other": set(by_status["cancelled"] + by_status["superseded"]),
    }
    before = dump(harness.settings.database_path)
    for group, identifiers in expected.items():
        seen = []
        for offset in range(len(identifiers)):
            page = listing(harness, group=group, limit=1, offset=offset)
            assert page["total"] == len(identifiers) and len(page["items"]) == 1
            assert page["groups"] == counts
            seen.append(page["items"][0]["id"])
            assert page["has_more"] == (offset + 1 < len(identifiers))
        assert len(seen) == len(set(seen)) and set(seen) == identifiers
        empty = listing(harness, group=group, offset=99)
        assert empty["items"] == [] and empty["total"] == len(identifiers)
    assert listing(harness, group="all")["total"] == 10
    assert overview_response(harness)["groups"] == counts
    assert dump(harness.settings.database_path) == before and not harness.calls


def test_group_facets_respect_scope_title_dates_but_ignore_group_and_status_selection(harness, monkeypatch):
    monkeypatch.setattr(service, "stamp", lambda: NOW)
    needle = new_paper(harness, "2611.82008", "Needle matching grouped fixture")
    success = recorded_job(harness, paper_id=needle)
    failed = recorded_job(harness, paper_id=needle, status="failed", attempt_status="failed", ledger_status="failed")
    recorded_job(harness, paper_id=needle, scope="private", status="completed")
    recorded_job(harness, paper_id=needle, created=YESTERDAY, status="failed", attempt_status="failed", ledger_status="failed")
    recorded_job(harness, status="completed")
    recorded_job(harness, user="bob", paper_id=needle, status="failed")
    common = {"scope": "personal", "q": "needle", "date_from": TODAY, "date_to": TODAY}
    success_page = listing(harness, group="success", **common)
    failed_page = listing(harness, group="failed", **common)
    assert [row["id"] for row in success_page["items"]] == [success]
    assert [row["id"] for row in failed_page["items"]] == [failed]
    assert success_page["groups"] == failed_page["groups"] == {"active": 0, "success": 1, "failed": 1, "other": 0}
    incompatible = listing(harness, group="success", status="failed", **common)
    assert incompatible["items"] == [] and incompatible["total"] == 0
    assert incompatible["groups"] == success_page["groups"]


def test_invalid_group_is_rejected_without_mutating_tasks_or_budget(harness):
    before = dump(harness.settings.database_path)
    response = harness.clients["alice"].get(BASE + "/tasks", params={"group": "unrecognised"})
    assert response.status_code in (400, 422)
    assert dump(harness.settings.database_path) == before and not harness.calls
