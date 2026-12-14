"""Automatic public-abstract analysis: offline, bounded and privacy-isolated.

Synthetic material exercises storage, queue and evidence contracts. It does not
stand in for live-model scientific quality acceptance.
"""

import json
import sqlite3
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import db as database
from app.analysis import automatic, provider, service, materials
from app.analysis.routes import AnalysisRequest
from app.db import connect
from app.main import create_app
from app.papers import enrichment, identity, maintenance
from app.security import hash_password
from app.settings import Settings
from app.sources import scheduler, service as source_service
from app.sources.adapters import base_paper


PAPER_ID = "2611.81000"
PASSWORD = "fixture-automatic-password"
ABSTRACT = "A synthetic method uses 2 fixture workers. Its reported latency is 4 ms."


class HeldExecutor:
    """Do not execute background work until the test deliberately drives it."""
    def __init__(self):
        self.queued = []
    def submit(self, function, *args, **kwargs):
        future = Future()
        self.queued.append((function, args, kwargs, future))
        return future
    def run_all(self):
        while self.queued:
            function, args, kwargs, future = self.queued.pop(0)
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result(function(*args, **kwargs))
                except BaseException as exc:
                    future.set_exception(exc)
                    raise


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for module in (scheduler, automatic):
        monkeypatch.setattr(module.Scheduler, "start", lambda self: None)
        monkeypatch.setattr(module.Scheduler, "stop", lambda self: None)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("Use an explicit offline model fixture"))
    monkeypatch.setattr(source_service, "fetch", lambda *args: pytest.fail("Automatic analysis must not fetch source metadata"))
    monkeypatch.setattr(enrichment, "fetch_json", lambda *args: pytest.fail("Automatic analysis must not query publication providers"))
    monkeypatch.setattr(materials, "prepare", lambda settings, paper: materials.select(settings, paper))
    monkeypatch.setattr(materials, "preparation_due", lambda settings, paper: False)


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "automatic.sqlite3", "fixture-auto-admin", PASSWORD,
                    analysis_enabled=True, analysis_api_base_url="https://model.fixture.invalid/v1",
                    analysis_api_key="fixture-private-model-key", analysis_model="fixture-auto-model",
                    analysis_bilingual=False, analysis_workflow='legacy_review',
                    analysis_max_chars=24000, analysis_max_output_tokens=2500)


def clear_seed_abstracts(path):
    # Keep startup metadata/foreign keys; suppress unrelated bundled examples in
    # this isolated catalog so each batch has a fully specified expected scope.
    with connect(path) as db:
        db.execute("UPDATE papers SET data=json_set(data,'$.abstract','')")


def put_paper(path, identifier=PAPER_ID, **changes):
    paper = base_paper(identifier, "Synthetic automatic reading fixture " + identifier,
                       "2026-11-20", "arXiv", "https://arxiv.org/abs/" + identifier)
    paper.update(arxiv_id=identifier, source_version=identifier + "v1", authors=["Fixture Author"],
                 author_list_complete=True, abstract=ABSTRACT, bibliography_only=False)
    paper.update(changes)
    with connect(path) as db:
        db.execute("INSERT INTO papers VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                   (identifier, json.dumps(paper)))
    return paper


@pytest.fixture
def app(settings):
    database.initialize(settings)
    source_service.initialize(settings.database_path)
    scheduler.initialize(settings.database_path)
    enrichment.initialize(settings.database_path)
    identity.initialize(settings.database_path)
    service.initialize(settings.database_path)
    materials.initialize(settings.database_path)
    automatic.initialize(settings.database_path)
    clear_seed_abstracts(settings.database_path)
    put_paper(settings.database_path)
    return SimpleNamespace(state=SimpleNamespace(settings=settings, analysis_executor=HeldExecutor()))


def rows(path, table="paper_analysis_jobs"):
    with connect(path) as db:
        return [dict(row) for row in db.execute("SELECT * FROM " + table + " ORDER BY rowid")]


def fake_model(monkeypatch, calls=None):
    calls = [] if calls is None else calls
    def generate(settings, material, language):
        calls.append({"material": deepcopy(material), "language": language})
        absent = {"status": "not_reported", "text": "", "evidence": []}
        result = {"sections": {key: deepcopy(absent) for key in service.FIELDS},
                  "conditions": {key: deepcopy(absent) for key in service.CONDITIONS}}
        block = material["blocks"][0]
        result["sections"]["method"] = {"status": "supported", "text": block["text"],
            "evidence": [{"block_id": block["id"], "quote": block["text"]}]}
        return {"content": result, "usage": {"input_tokens": 30, "output_tokens": 10}}
    monkeypatch.setattr(service, "generate", generate)
    return calls


def drive(app):
    future = automatic.tick(app)
    app.state.analysis_executor.run_all()
    return future.result(timeout=1) if future else []


def owner(path):
    with connect(path) as db:
        return dict(db.execute("SELECT id,username,role FROM users WHERE username='fixture-auto-admin'").fetchone())


def private_job(app, **changes):
    request = AnalysisRequest(material_scope="excerpt", excerpt="Private manual fixture excerpt.", **changes)
    return service.start(app, owner(app.state.settings.database_path), PAPER_ID, request)["job"]


def test_new_ingested_paper_is_analyzed_by_background_tick_and_reads_are_pure(app, monkeypatch):
    path = app.state.settings.database_path
    calls = fake_model(monkeypatch)
    before = automatic.reading_status(app.state.settings, PAPER_ID, "zh")
    assert before['status'] == 'pending' and before['analysis'] is None
    assert before['material_metadata']['coverage'] == 'abstract'
    assert rows(path) == [] and calls == []
    with connect(path) as db:
        original = db.execute("SELECT data FROM papers WHERE id=?", (PAPER_ID,)).fetchone()[0]
    future = automatic.tick(app)
    assert future is not None and not future.done() and rows(path) == []
    assert automatic.tick(app) is None and len(app.state.analysis_executor.queued) == 1
    app.state.analysis_executor.run_all()
    assert len(future.result(timeout=1)) == 2
    saved = rows(path)
    assert len(saved) == 2 and {row["language"] for row in saved} == {"zh", "en"}
    assert all(row["status"] == "completed" for row in saved)
    assert {call["language"] for call in calls} == {"zh", "en"}
    assert all(call["material"]["scope"] == "abstract" for call in calls)
    assert all(call["material"]["blocks"][0]["text"] == ABSTRACT for call in calls)
    for language in ("zh", "en"):
        state = automatic.reading_status(app.state.settings, PAPER_ID, language)
        assert state["status"] == "completed" and state["analysis"]["language"] == language
        assert state["analysis"]["result"]["sections"]["method"]["text"] == ABSTRACT
    assert rows(path) == saved and len(calls) == 2
    with connect(path) as db:
        assert db.execute("SELECT data FROM papers WHERE id=?", (PAPER_ID,)).fetchone()[0] == original


def test_existing_catalog_is_filled_two_languages_per_batch_without_duplicates(app, monkeypatch):
    calls = fake_model(monkeypatch)
    for identifier in ("2611.81001", "2611.81002"):
        put_paper(app.state.settings.database_path, identifier)
    processed = []
    for expected in ("2611.81002", "2611.81001", PAPER_ID):
        ids = drive(app)
        assert len(ids) == 2
        batch = [row for row in rows(app.state.settings.database_path) if row["id"] in ids]
        assert {row["paper_id"] for row in batch} == {expected}
        assert {row["language"] for row in batch} == {"zh", "en"}
        processed.extend(ids)
    assert drive(app) == []
    assert len(set(processed)) == len(calls) == 6
    assert len({(row["paper_id"], row["language"]) for row in rows(app.state.settings.database_path)}) == 6


@pytest.mark.parametrize("change,status", [
    ({"analysis_enabled": False}, "disabled"), ({"analysis_api_key": ""}, "not_configured"),
    ({"analysis_enabled": False, "analysis_api_key": ""}, "not_configured"),
    ({"analysis_model": ""}, "not_configured"), ({"analysis_api_base_url": ""}, "not_configured"),
])
def test_disabled_or_unconfigured_automatic_analysis_never_reserves_or_calls(app, change, status):
    app.state.settings = replace(app.state.settings, **change)
    assert automatic.tick(app) is None
    assert automatic.enqueue_due(app.state.settings) == automatic.process_batch(app.state.settings) == []
    assert app.state.analysis_executor.queued == [] and rows(app.state.settings.database_path) == []
    state = automatic.reading_status(app.state.settings, PAPER_ID, "zh")
    assert state['status'] == status and state['analysis'] is None


def test_missing_abstract_is_explicit_and_complete_large_abstract_uses_bounded_chunks(app, monkeypatch):
    path = app.state.settings.database_path
    put_paper(path, abstract="")
    put_paper(path, "2611.81001", abstract="x" * 1001)
    app.state.settings = replace(app.state.settings, analysis_max_chars=1000)
    assert automatic.reading_status(app.state.settings, PAPER_ID, "zh")["status"] == "material_unavailable"
    assert automatic.reading_status(app.state.settings, "2611.81001", "en")["status"] == "pending"
    calls = fake_model(monkeypatch)
    assert len(drive(app)) == 2 and len(calls) == 4
    assert all(sum(len(block['text']) for block in call['material']['blocks']) <= 1000 for call in calls)
    assert all(row['paper_id'] == '2611.81001' for row in rows(path))


def test_private_reservations_reduce_automatic_global_budget_and_are_never_published(app, monkeypatch):
    path = app.state.settings.database_path
    app.state.settings = replace(app.state.settings, analysis_daily_requests=3)
    calls = fake_model(monkeypatch)
    private = private_job(app)
    assert automatic.reading_status(app.state.settings, PAPER_ID, "zh")["analysis"] is None
    drive(app)
    assert len(rows(path, "analysis_jobs")) == 1 and len(rows(path)) == 2 and len(calls) == 3
    assert private["id"] not in {row["id"] for row in rows(path)}
    public = automatic.reading_status(app.state.settings, PAPER_ID, "zh")
    assert "Private manual fixture excerpt" not in json.dumps(public)
    put_paper(path, "2611.81001")
    assert automatic.reading_status(app.state.settings, "2611.81001", "zh")["status"] == "budget_wait"
    assert drive(app) == []
    with pytest.raises(HTTPException) as caught:
        private_job(app, language="en")
    assert caught.value.status_code == 429


def test_automatic_reservations_also_prevent_private_requests_exceeding_budget(app, monkeypatch):
    app.state.settings = replace(app.state.settings, analysis_daily_requests=2)
    fake_model(monkeypatch)
    assert len(drive(app)) == 2
    with pytest.raises(HTTPException) as caught:
        private_job(app)
    assert caught.value.status_code == 429
    assert len(rows(app.state.settings.database_path)) == 2
    assert rows(app.state.settings.database_path, "analysis_jobs") == []


def test_shared_budget_reservation_is_atomic_between_private_and_automatic_workers(app):
    app.state.settings = replace(app.state.settings, analysis_daily_requests=1)
    barrier = threading.Barrier(2)
    def automatic_reservation():
        barrier.wait(timeout=2)
        return automatic.enqueue_due(app.state.settings)
    def private_reservation():
        barrier.wait(timeout=2)
        try:
            return private_job(app)
        except HTTPException as error:
            assert error.status_code == 429
            return None
    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(automatic_reservation), workers.submit(private_reservation)]
        for future in futures:
            future.result(timeout=5)
    assert len(rows(app.state.settings.database_path)) + len(rows(app.state.settings.database_path, "analysis_jobs")) == 1


def test_persisted_queued_jobs_resume_without_new_budget_reservations(app, monkeypatch):
    path = app.state.settings.database_path
    ids = automatic.enqueue_due(app.state.settings)
    before = rows(path)
    assert len(ids) == 2 and {row["status"] for row in before} == {"queued"}
    automatic.initialize(path)
    calls = fake_model(monkeypatch)
    assert set(drive(app)) == set(ids)
    after = rows(path)
    assert [row["id"] for row in after] == [row["id"] for row in before]
    assert [row["created_at"] for row in after] == [row["created_at"] for row in before]
    assert {row["status"] for row in after} == {"completed"} and len(calls) == 2


def test_started_job_becomes_interrupted_and_is_not_automatically_recharged(app, monkeypatch):
    path = app.state.settings.database_path
    ids = automatic.enqueue_due(app.state.settings)
    with connect(path) as db:
        db.execute("UPDATE paper_analysis_jobs SET status='running' WHERE id=?", (ids[0],))
    automatic.initialize(path)
    calls = fake_model(monkeypatch)
    assert drive(app) == [ids[1]]
    assert drive(app) == [] and len(calls) == 1 and len(rows(path)) == 2
    interrupted = next(row for row in rows(path) if row["id"] == ids[0])
    assert interrupted["status"] == "interrupted" and interrupted["error_code"] == "interrupted"


def test_failed_public_analysis_is_sanitized_and_not_implicitly_retried(app, monkeypatch):
    calls = []
    def failed(settings, material, language):
        calls.append(language)
        raise RuntimeError("Private provider body " + settings.analysis_api_key)
    monkeypatch.setattr(service, "generate", failed)
    drive(app)
    before = rows(app.state.settings.database_path)
    assert {row["status"] for row in before} == {"failed"} and len(calls) == 2
    assert drive(app) == [] and rows(app.state.settings.database_path) == before
    state = automatic.reading_status(app.state.settings, PAPER_ID, "zh")
    assert state["status"] == "failed" and state["analysis"]["result"] is None
    assert app.state.settings.analysis_api_key not in json.dumps(state) and len(calls) == 2


def fail_public_batch(app, monkeypatch):
    def failed(*args):
        raise provider.ProviderError("provider_connection")
    monkeypatch.setattr(service, "generate", failed)
    drive(app)
    assert {row["status"] for row in rows(app.state.settings.database_path)} == {"failed"}


def test_retry_preview_is_read_only_and_explicit_retry_preserves_failures_and_is_idempotent(app, monkeypatch):
    fail_public_batch(app, monkeypatch)
    path = app.state.settings.database_path
    before = rows(path)
    assert automatic.retry_failed(app.state.settings, PAPER_ID) == {"candidates": 2, "queued": []}
    assert rows(path) == before
    applied = automatic.retry_failed(app.state.settings, PAPER_ID, apply=True)
    assert applied["candidates"] == 2 and len(applied["queued"]) == 2
    assert set(applied["queued"]).isdisjoint(row["id"] for row in before)
    queued = rows(path)
    assert queued[:2] == before and len(queued) == 4
    assert automatic.retry_failed(app.state.settings, PAPER_ID, apply=True) == {"candidates": 0, "queued": []}
    assert rows(path) == queued
    calls = fake_model(monkeypatch)
    assert set(drive(app)) == set(applied["queued"])
    assert rows(path)[:2] == before and len(calls) == 2
    for language in ("zh", "en"):
        state = automatic.reading_status(app.state.settings, PAPER_ID, language)
        assert state["status"] == "completed" and state["analysis"]["id"] in applied["queued"]


def test_explicit_retry_checks_private_global_reservations_before_any_clone(app, monkeypatch):
    app.state.settings = replace(app.state.settings, analysis_daily_requests=4)
    fail_public_batch(app, monkeypatch)
    private_job(app)  # Reserved but not sent; the same global daily allowance applies.
    path = app.state.settings.database_path
    before, private_before = rows(path), rows(path, "analysis_jobs")
    with pytest.raises(ValueError, match="budget"):
        automatic.retry_failed(app.state.settings, PAPER_ID, apply=True)
    assert rows(path) == before and rows(path, "analysis_jobs") == private_before
    app.state.settings = replace(app.state.settings, analysis_daily_requests=5)
    assert len(automatic.retry_failed(app.state.settings, PAPER_ID, apply=True)["queued"]) == 2
    assert len(rows(path)) + len(rows(path, "analysis_jobs")) == 5


@pytest.mark.parametrize("change", [{"analysis_enabled": False}, {"analysis_api_key": ""}])
def test_explicit_retry_requires_enabled_configuration_but_preview_is_still_pure(app, monkeypatch, change):
    fail_public_batch(app, monkeypatch)
    before = rows(app.state.settings.database_path)
    disabled = replace(app.state.settings, **change)
    assert automatic.retry_failed(disabled, PAPER_ID) == {"candidates": 2, "queued": []}
    with pytest.raises(ValueError, match="Configure and enable"):
        automatic.retry_failed(disabled, PAPER_ID, apply=True)
    assert rows(app.state.settings.database_path) == before


def test_interrupted_attempt_needs_explicit_retry_and_old_attempt_is_retained(app, monkeypatch):
    path = app.state.settings.database_path
    ids = automatic.enqueue_due(app.state.settings)
    with connect(path) as db:
        db.execute("UPDATE paper_analysis_jobs SET status='running' WHERE id=?", (ids[0],))
    automatic.initialize(path)
    fake_model(monkeypatch)
    drive(app)
    before = next(row for row in rows(path) if row["id"] == ids[0])
    assert before["status"] == "interrupted"
    retry = automatic.retry_failed(app.state.settings, PAPER_ID, apply=True)
    assert retry["candidates"] == 1 and len(retry["queued"]) == 1
    assert drive(app) == retry["queued"]
    assert next(row for row in rows(path) if row["id"] == ids[0]) == before
    assert len(rows(path)) == 3


def test_never_sent_superseded_scope_can_resume_without_another_budget_reservation(app, monkeypatch):
    app.state.settings = replace(app.state.settings, analysis_daily_requests=2)
    path = app.state.settings.database_path
    ids = automatic.enqueue_due(app.state.settings)
    created = [row["created_at"] for row in rows(path)]
    put_paper(path, source_version=PAPER_ID + "v2")
    for identifier in ids:
        assert automatic.run_queued(app.state.settings, identifier) is False
    assert {row["status"] for row in rows(path)} == {"superseded"}
    put_paper(path)  # Restore exactly the originally reserved material/version.
    assert automatic.reading_status(app.state.settings, PAPER_ID, "zh")["status"] == "pending"
    assert set(automatic.enqueue_due(app.state.settings)) == set(ids)
    calls = fake_model(monkeypatch)
    assert set(drive(app)) == set(ids)
    assert len(rows(path)) == len(calls) == 2
    assert [row["created_at"] for row in rows(path)] == created


def test_worker_rechecks_enabled_configuration_and_skips_superseded_material(app):
    path = app.state.settings.database_path
    ids = automatic.enqueue_due(app.state.settings)
    disabled = replace(app.state.settings, analysis_enabled=False)
    assert automatic.run_queued(disabled, ids[0]) is False
    assert {row["status"] for row in rows(path)} == {"queued"}
    put_paper(path, source_version=PAPER_ID + "v2")
    assert automatic.run_queued(app.state.settings, ids[0]) is False
    assert next(row for row in rows(path) if row["id"] == ids[0])["status"] == "superseded"
    state = automatic.reading_status(app.state.settings, PAPER_ID, "zh")
    assert state["status"] == "stale" and state["analysis"]["stale"]


@pytest.mark.parametrize("change", ["abstract", "version", "model", "endpoint", "output_limit", "prompt", "json_mode", "thinking"])
def test_material_or_model_policy_changes_mark_old_reading_stale_then_generate_new_scope(app, monkeypatch, change):
    calls = fake_model(monkeypatch)
    path = app.state.settings.database_path
    old_ids = set(drive(app))
    if change == "abstract":
        put_paper(path, abstract=ABSTRACT + " New source fixture material.")
    elif change == "version":
        put_paper(path, source_version=PAPER_ID + "v2")
    elif change == "model":
        app.state.settings = replace(app.state.settings, analysis_model="fixture-model-new")
    elif change == "endpoint":
        app.state.settings = replace(app.state.settings, analysis_api_base_url="https://other.fixture.invalid/v1")
    elif change == "output_limit":
        app.state.settings = replace(app.state.settings, analysis_max_output_tokens=2501)
    elif change == 'json_mode':
        monkeypatch.setenv('ANALYSIS_JSON_MODE', 'prompt' if provider.profile()['json_mode'] == 'json_object' else 'json_object')
    elif change == 'thinking':
        monkeypatch.setenv('ANALYSIS_THINKING', 'true' if provider.profile()['thinking'] is not True else 'false')
    else:
        monkeypatch.setattr(automatic, "PROMPT_VERSION", "fixture-auto-next-prompt")
    state = automatic.reading_status(app.state.settings, PAPER_ID, "zh")
    assert state["status"] == "stale" and state["analysis"]["stale"]
    new_ids = set(drive(app))
    assert len(new_ids) == 2 and new_ids.isdisjoint(old_ids)
    assert automatic.reading_status(app.state.settings, PAPER_ID, "zh")["status"] == "completed"
    assert len(calls) == len(rows(path)) == 4


def test_supported_fields_still_require_exact_evidence_in_public_analysis(app, monkeypatch):
    def fabricated(settings, material, language):
        absent = {"status": "not_reported", "text": "", "evidence": []}
        content = {"sections": {key: deepcopy(absent) for key in service.FIELDS},
                   "conditions": {key: deepcopy(absent) for key in service.CONDITIONS}}
        content["sections"]["method"] = {"status": "supported", "text": "Invented source claim",
            "evidence": [{"block_id": "abstract-1", "quote": "A quotation never present in the material"}]}
        return {"content": content}
    monkeypatch.setattr(service, "generate", fabricated)
    drive(app)
    assert {row["error_code"] for row in rows(app.state.settings.database_path)} == {"invalid_model_output"}
    assert all(row["result"] is None for row in rows(app.state.settings.database_path))


def test_completed_reading_remains_available_when_generation_is_disabled(app, monkeypatch):
    calls = fake_model(monkeypatch)
    drive(app)
    before = automatic.reading_status(app.state.settings, PAPER_ID, "zh")
    app.state.settings = replace(app.state.settings, analysis_enabled=False, analysis_api_key="")
    assert automatic.reading_status(app.state.settings, PAPER_ID, "zh") == before
    assert automatic.tick(app) is None and len(calls) == 2


def test_anonymous_reading_api_shares_only_public_abstract_results_and_never_writes(settings, monkeypatch):
    calls = fake_model(monkeypatch)
    with TestClient(create_app(settings)) as client:
        clear_seed_abstracts(settings.database_path)
        put_paper(settings.database_path)
        original, held = client.app.state.analysis_executor, HeldExecutor()
        client.app.state.analysis_executor = held
        try:
            private = private_job(client.app)
            held.run_all()
            before_private, before_public = rows(settings.database_path, "analysis_jobs"), rows(settings.database_path)
            response = client.get("/api/v1/analysis/reading/" + PAPER_ID)
            assert response.status_code == 200 and response.json()['status'] == 'pending' and response.json()['analysis'] is None
            assert rows(settings.database_path, "analysis_jobs") == before_private and rows(settings.database_path) == before_public
            assert client.get("/api/v1/analysis/jobs/" + private["id"]).status_code == 401
            drive(client.app)
            guest = client.get("/api/v1/analysis/reading/" + PAPER_ID).json()
            before = rows(settings.database_path)
            assert guest["status"] == "completed" and guest["analysis"]["material_scope"] == "abstract"
            with connect(settings.database_path) as db:
                db.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                           ("fixture-reading-member", hash_password(PASSWORD), "member"))
            assert client.post("/api/v1/auth/login", json={"username": "fixture-reading-member", "password": PASSWORD}).status_code == 200
            member = client.get("/api/v1/analysis/reading/" + PAPER_ID).json()
            assert member == guest
            assert client.get("/api/v1/analysis/jobs/" + private["id"]).status_code == 404
            assert "Private manual fixture excerpt" not in json.dumps(member)
            assert settings.analysis_api_key not in json.dumps(member)
            assert client.get("/api/v1/analysis/reading/" + PAPER_ID, params={"language": "fr"}).status_code == 422
            assert rows(settings.database_path) == before and len(calls) == 3
        finally:
            client.app.state.analysis_executor = original


def test_deduplication_preserves_public_results_and_alias_reuses_material_cache(app, monkeypatch):
    path = app.state.settings.database_path
    calls = fake_model(monkeypatch)
    with connect(path) as db:
        canonical = json.loads(db.execute("SELECT data FROM papers WHERE id=?", (PAPER_ID,)).fetchone()[0])
        duplicate = {**canonical, "id": "fixture-public-analysis-duplicate"}
        db.execute("INSERT INTO papers VALUES(?,?)", (duplicate["id"], json.dumps(duplicate)))
    drive(app)
    before = rows(path)
    assert {row["paper_id"] for row in before} == {duplicate["id"]}
    identity.deduplicate(path)
    assert identity.resolve_id(path, duplicate["id"]) == PAPER_ID
    assert rows(path) == [{**row, "paper_id": PAPER_ID} for row in before]
    canonical_state = automatic.reading_status(app.state.settings, PAPER_ID, "zh")
    assert canonical_state["status"] == "completed"
    assert automatic.reading_status(app.state.settings, duplicate["id"], "zh") == canonical_state
    assert drive(app) == [] and len(calls) == 2
    with connect(path) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_catalog_reduction_keeps_papers_referenced_only_by_public_analysis(app, monkeypatch, tmp_path):
    path = app.state.settings.database_path
    fake_model(monkeypatch)
    drive(app)
    before = rows(path)
    assert rows(path, "analysis_jobs") == []
    with connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM library").fetchone()[0] == 0
    assert maintenance.select_sample(path, target=1)[0] == {PAPER_ID}
    backup = tmp_path / "public-analysis-protected.sqlite3"
    with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(backup)) as saved:
        source.backup(saved)
    assert maintenance.reduce_catalog(path, target=1, apply=True, backup_path=backup)["applied"]
    assert rows(path) == before
    assert automatic.reading_status(app.state.settings, PAPER_ID, "zh")["status"] == "completed"
    with connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM papers").fetchone()[0] == 1
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
