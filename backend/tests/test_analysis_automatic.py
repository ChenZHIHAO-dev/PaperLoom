"""Automatic public-abstract analysis: offline, bounded and privacy-isolated.

Synthetic material exercises storage, queue and evidence contracts. It does not
stand in for live-model scientific quality acceptance.
"""

import json
import sqlite3
from concurrent.futures import Future
from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

import pytest

from app import db as database
from app.analysis import automatic, provider, service, materials
from app.db import connect
from app.main import create_app
from app.papers import enrichment, identity, maintenance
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
                                        analysis_max_chars=None, analysis_max_output_tokens=2500)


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
        if material.get("analysis_workflow") == "narrative-v1":
            ref = material["source_units"][0]["id"]
            result = {"sections": {key: {"text_zh": "作者报告了该合成任务的方法和结果。",
                        "text_en": "The authors describe this synthetic task and its reported result.",
                        "source_ids": [ref]} for key in service.FIELDS}}
            return {"content": result, "usage": {"input_tokens": 30, "output_tokens": 10}}
        raise AssertionError("This whole-text fixture accepts only narrative-v1 requests")
    monkeypatch.setattr(service, "generate", generate)
    return calls


def drive(app):
    pending = automatic.enqueue_due(app.state.settings)
    return [job_id for job_id in pending if automatic.run_queued(app.state.settings, job_id)]


def owner(path):
    with connect(path) as db:
        return dict(db.execute("SELECT id,username,role FROM users WHERE username='fixture-auto-admin'").fetchone())


def private_job(app, **changes):
    path = app.state.settings.database_path
    identifier, now = "private-fixture-job", service.stamp()
    data = {"material_scope": "excerpt", "language": "zh"}
    with connect(path) as db:
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)", (
            identifier, owner(path)["id"], PAPER_ID, "private-fixture-cache", "completed",
            json.dumps(data), now, now, json.dumps({"private": "Private manual fixture excerpt."}), None))
    return {"id": identifier}


def test_deduplication_preserves_public_results_and_alias_reuses_material_cache(app, monkeypatch):
    path = app.state.settings.database_path
    calls = fake_model(monkeypatch)
    with connect(path) as db:
        canonical = json.loads(db.execute("SELECT data FROM papers WHERE id=?", (PAPER_ID,)).fetchone()[0])
        duplicate = {**canonical, "id": "fixture-public-analysis-duplicate"}
        db.execute("INSERT INTO papers VALUES(?,?)", (duplicate["id"], json.dumps(duplicate)))
    drive(app)
    before = rows(path)
    assert {row["paper_id"] for row in before} == {PAPER_ID, duplicate["id"]}
    identity.deduplicate(path)
    assert identity.resolve_id(path, duplicate["id"]) == PAPER_ID
    assert rows(path) == [{**row, "paper_id": PAPER_ID, "catalog_paper_id": PAPER_ID} for row in before]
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


def test_scheduler_submits_only_personal_management_work(app, monkeypatch):
    from app.analysis import management
    monkeypatch.setattr(management, "needs_work", lambda settings: False)
    assert app.state.settings.analysis_enabled is True
    assert automatic.tick(app) is None and app.state.analysis_executor.queued == []
    monkeypatch.setattr(management, "needs_work", lambda settings: True)
    invoked = []
    monkeypatch.setattr(management, "process_tick", lambda settings: invoked.append(settings) or ["personal-task"])
    future = automatic.tick(app)
    assert automatic.tick(app) is None
    app.state.analysis_executor.run_all()
    assert future.result(timeout=1) == ["personal-task"] and invoked == [app.state.settings]
