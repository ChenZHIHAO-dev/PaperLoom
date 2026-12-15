"""ANA-01 acceptance uses synthetic text, isolated databases and offline models.

Provider fixtures prove task/evidence boundaries, not scientific correctness or
live-provider quality. Polling and held callbacks have explicit time bounds.
"""

import json
import sqlite3
import time
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from app.analysis import provider, service
from app.db import connect
from app.main import create_app
from app.papers import enrichment, identity, maintenance
from app.security import hash_password
from app.settings import Settings
from app.sources import scheduler, service as source_service
from app.sources.adapters import base_paper


PAPER_ID = "2611.80001"
ABSTRACT = "A fixture studies queue contention. The proposed method uses 2 GPU workers. Evaluation reports latency of 4 ms."
PASSWORD = "fixture-analysis-password"
SECTIONS = ("problem", "evidence", "method", "validation")
CONDITIONS = ("models", "hardware", "workloads", "metrics")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(scheduler.Scheduler, "start", lambda self: None)
    monkeypatch.setattr(scheduler.Scheduler, "stop", lambda self: None)
    monkeypatch.setattr(service, "generate", lambda *args: pytest.fail("A test must supply an offline analysis provider"))
    monkeypatch.setattr(source_service, "fetch", lambda *args: pytest.fail("Analysis must not fetch source metadata"))
    monkeypatch.setattr(enrichment, "fetch_json", lambda *args: pytest.fail("Analysis must not query publication providers"))


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "analysis.sqlite3", "fixture-analysis-admin", PASSWORD,
                    analysis_enabled=True, analysis_api_base_url="https://model.fixture.invalid/v1",
                    analysis_api_key="fixture-secret-api-key-never-send-to-client", analysis_model="fixture-model",
                    analysis_max_chars=24000, analysis_max_output_tokens=2500)


def install_paper(path, **changes):
    value = base_paper(PAPER_ID, "Synthetic bounded analysis fixture", "2026-11-20", "arXiv",
                       "https://arxiv.org/abs/" + PAPER_ID)
    value.update(arxiv_id=PAPER_ID, authors=["Fixture Author"], author_list_complete=True,
                 abstract=ABSTRACT, bibliography_only=False, source_version=PAPER_ID + "v1")
    value.update(changes)
    with connect(path) as db:
        db.execute("INSERT INTO papers VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data", (PAPER_ID, json.dumps(value)))
    return value


def login(client, username="fixture-analysis-admin"):
    assert client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200


def add_user(path, username, role="admin"):
    with connect(path) as db:
        db.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)", (username, hash_password(PASSWORD), role))


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as value:
        install_paper(settings.database_path)
        login(value)
        yield value


def valid_response(material):
    absent = {"status": "not_reported", "text": "", "evidence": []}
    block = material["blocks"][0]
    content = {"sections": {field: deepcopy(absent) for field in SECTIONS},
               "conditions": {field: deepcopy(absent) for field in CONDITIONS}}
    content["sections"]["method"] = {"status": "supported", "text": block["text"],
        "evidence": [{"block_id": block["id"], "quote": block["text"]}]}
    return {"content": content, "usage": {"input_tokens": 40, "output_tokens": 12}}


def complete_provider(monkeypatch, calls=None):
    calls = [] if calls is None else calls
    def generate(settings, material, language):
        calls.append({"settings": settings, "material": deepcopy(material), "language": language})
        return valid_response(material)
    monkeypatch.setattr(service, "generate", generate)
    return calls


def wait_job(client, identifier):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        response = client.get("/api/v1/analysis/jobs/" + identifier)
        assert response.status_code == 200, response.text
        value = response.json()
        if value["status"] not in {"queued", "running"}:
            return value
        time.sleep(.01)
    raise AssertionError("Offline analysis job did not finish")


def start(client, *, identifier=PAPER_ID, run=True, **body):
    """Seed a native private job; public task creation now belongs to management."""
    import uuid
    settings = client.app.state.settings
    now, job_id = service.stamp(), uuid.uuid4().hex
    with connect(settings.database_path) as db:
        user_id = db.execute("SELECT id FROM users WHERE username=?", (settings.admin_username,)).fetchone()[0]
        paper = json.loads(db.execute("SELECT data FROM papers WHERE id=?", (identifier,)).fetchone()[0])
    material = service.material_for(paper, body.get("material_scope", "abstract"), body.get("excerpt"))
    language = body.get("language", "zh")
    data = {"language": language, "material_scope": material["scope"],
            "material_is_excerpt": material["abstract_is_excerpt"], "paper_version": material["paper_version"],
            "source_hash": material["source_hash"]}
    effective = replace(settings, analysis_owner_id=user_id)
    with connect(settings.database_path) as db:
        db.execute("INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)", (job_id, user_id, identifier,
                   "private-fixture:" + job_id, "queued", json.dumps(data), now, now, None, None))
        assert service.reserve_call(db, effective, "private", job_id)
    if run:
        service.run(effective, job_id, material, language)
    return {"job": service.read_job(settings.database_path, user_id, job_id)}


def count_jobs(path):
    with connect(path) as db:
        return db.execute("SELECT COUNT(*) FROM analysis_jobs").fetchone()[0]


def test_restart_interrupts_unfinished_attempts_without_calling_or_refunding_provider(settings, monkeypatch):
    calls = complete_provider(monkeypatch)
    limited = replace(settings, analysis_daily_requests=3)
    with TestClient(create_app(limited)) as value:
        install_paper(settings.database_path)
        login(value)
        completed = start(value)["job"]
        queued = start(value, language="en", run=False)["job"]
        running = start(value, material_scope="excerpt", excerpt="Private restart fixture excerpt.", run=False)["job"]
        with connect(settings.database_path) as db:
            db.execute("UPDATE analysis_jobs SET status='running' WHERE id=?", (running["id"],))
            before_ledger = [dict(row) for row in db.execute("SELECT * FROM analysis_call_reservations")]
    with TestClient(create_app(limited)) as restarted:
        login(restarted)
        for identifier in (queued["id"], running["id"]):
            job = restarted.get("/api/v1/analysis/jobs/" + identifier).json()
            assert job["status"] == "interrupted" and job["error_code"] == "interrupted"
        assert restarted.get("/api/v1/analysis/jobs/" + completed["id"]).json()["result"] == completed["result"]
        with connect(settings.database_path) as db:
            assert len(db.execute("SELECT * FROM analysis_call_reservations").fetchall()) == len(before_ledger) == 3
        assert len(calls) == 1 and count_jobs(settings.database_path) == 3


def test_identity_merge_preserves_analysis_owner_result_and_private_notes(client, settings, monkeypatch):
    calls = complete_provider(monkeypatch)
    duplicate_id = "fixture-analysis-duplicate"
    canonical_note = "Canonical fixture private note."
    duplicate_note = "Duplicate fixture private note."
    private_excerpt = "Private analysis excerpt attached to the duplicate fixture."
    assert client.patch("/api/v1/library/" + PAPER_ID + "/note", json={"note": canonical_note}).status_code == 200
    with connect(settings.database_path) as db:
        original = json.loads(db.execute("SELECT data FROM papers WHERE id=?", (PAPER_ID,)).fetchone()[0])
        duplicate = {**original, "id": duplicate_id}
        db.execute("INSERT INTO papers VALUES(?,?)", (duplicate_id, json.dumps(duplicate)))
    assert client.patch("/api/v1/library/" + duplicate_id + "/note", json={"note": duplicate_note}).status_code == 200
    generated = start(client, identifier=duplicate_id, material_scope="excerpt", excerpt=private_excerpt)
    completed = wait_job(client, generated["job"]["id"])
    with connect(settings.database_path) as db:
        before = dict(db.execute("SELECT * FROM analysis_jobs WHERE id=?", (completed["id"],)).fetchone())
    assert before["paper_id"] == duplicate_id

    report = identity.deduplicate(settings.database_path)
    group = next(value for value in report["groups"] if duplicate_id in value["merged_ids"])
    assert group["canonical_id"] == PAPER_ID
    assert identity.resolve_id(settings.database_path, duplicate_id) == PAPER_ID
    assert all(secret not in json.dumps(report) for secret in (canonical_note, duplicate_note, private_excerpt))
    with connect(settings.database_path) as db:
        after = dict(db.execute("SELECT * FROM analysis_jobs WHERE id=?", (completed["id"],)).fetchone())
        assert after == {**before, "paper_id": PAPER_ID}
        assert not db.execute("SELECT 1 FROM papers WHERE id=?", (duplicate_id,)).fetchone()
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    retained = client.get("/api/v1/analysis/jobs/" + completed["id"]).json()
    assert retained["paper_id"] == PAPER_ID and retained["status"] == "completed"
    assert retained["result"] == completed["result"]
    notes = client.get("/api/v1/papers/" + PAPER_ID).json()["note"]
    assert canonical_note in notes and duplicate_note in notes
    add_user(settings.database_path, "fixture-after-merge-admin")
    login(client, "fixture-after-merge-admin")
    assert client.get("/api/v1/analysis/jobs/" + completed["id"]).status_code == 404
    assert len(calls) == 1


def test_catalog_reduction_protects_analysis_only_paper_and_completed_result(client, settings, monkeypatch, tmp_path):
    complete_provider(monkeypatch)
    completed = wait_job(client, start(client)["job"]["id"])
    with connect(settings.database_path) as db:
        assert db.execute("SELECT COUNT(*) FROM library").fetchone()[0] == 0
        before_count = db.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        before_job = dict(db.execute("SELECT * FROM analysis_jobs WHERE id=?", (completed["id"],)).fetchone())
    # A target of one would normally prefer a bundled seed. This paper has no
    # library reference: retaining it must follow from the saved analysis alone.
    kept, _ = maintenance.select_sample(settings.database_path, target=1)
    assert kept == {PAPER_ID}
    backup = tmp_path / "before-analysis-protected-reduction.sqlite3"
    with closing(sqlite3.connect(settings.database_path)) as source, closing(sqlite3.connect(backup)) as saved:
        source.backup(saved)
    report = maintenance.reduce_catalog(settings.database_path, target=1, apply=True, backup_path=backup)
    assert report["applied"] and report["before"] == before_count
    with connect(settings.database_path) as db:
        assert [value[0] for value in db.execute("SELECT id FROM papers")] == [PAPER_ID]
        assert dict(db.execute("SELECT * FROM analysis_jobs WHERE id=?", (completed["id"],)).fetchone()) == before_job
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    retained = client.get("/api/v1/analysis/jobs/" + completed["id"]).json()
    assert retained["status"] == "completed" and retained["result"] == completed["result"]
    with closing(sqlite3.connect(backup)) as saved:
        assert saved.execute("SELECT COUNT(*) FROM papers").fetchone()[0] == before_count
        assert dict(zip([column[1] for column in saved.execute("PRAGMA table_info(analysis_jobs)")],
                        saved.execute("SELECT * FROM analysis_jobs WHERE id=?", (completed["id"],)).fetchone())) == before_job


class Response:
    def __init__(self, body, content_type="application/json"):
        self.body, self.headers = body, {"Content-Type": content_type}
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, maximum):
        return self.body[:maximum]


@pytest.mark.parametrize("body,code", [(b"not JSON; private provider response", "invalid_model_response"),
    (b'{"choices":[{"finish_reason":"length","message":{"content":"{}"}}]}', "incomplete_model_output"),
    (b"x" * (1024 * 1024 + 1), "invalid_model_response")],
    ids=["invalid_json", "truncated_output", "oversized_output"])
def test_provider_transport_rejects_invalid_truncated_and_oversized_output(settings, monkeypatch, body, code):
    calls = []
    class Opener:
        def open(self, request, timeout):
            calls.append(request)
            return Response(body)
    monkeypatch.setattr(provider, "build_opener", lambda *args: Opener())
    with pytest.raises(provider.ProviderError) as caught:
        provider.generate(settings, {"blocks": []}, "zh")
    assert caught.value.code == code and len(calls) == 1


@pytest.mark.parametrize("status,code", [(401, "provider_auth"), (403, "provider_auth"),
                                         (429, "provider_rate_limited"), (503, "provider_unavailable")])
def test_provider_http_errors_never_retry_a_chargeable_request(settings, monkeypatch, status, code):
    calls = []
    class Opener:
        def open(self, request, timeout):
            calls.append(request)
            raise HTTPError(request.full_url, status, "Private error " + settings.analysis_api_key, None, None)
    monkeypatch.setattr(provider, "build_opener", lambda *args: Opener())
    with pytest.raises(provider.ProviderError) as caught:
        provider.generate(settings, {"blocks": []}, "en")
    assert caught.value.code == code and len(calls) == 1
    assert settings.analysis_api_key not in str(caught.value)


def test_provider_does_not_forward_credentials_to_redirects():
    with pytest.raises(provider.ProviderError) as caught:
        provider.NoRedirects().redirect_request(None, None, 302, "redirect", {}, "https://elsewhere.fixture.invalid")
    assert caught.value.code == "provider_redirect"


@pytest.mark.parametrize("base", ["https://[invalid", "https://fixture.invalid:wrong/v1"])
def test_malformed_endpoint_is_unconfigured_instead_of_breaking_status(settings, base):
    from dataclasses import replace
    assert not service.configured(replace(settings, analysis_api_base_url=base))
    with pytest.raises(provider.ProviderError) as caught:
        provider.endpoint(base)
    assert caught.value.code == "invalid_configuration"


def test_retired_private_creation_endpoints_cannot_bypass_the_management_workflow(settings):
    with TestClient(create_app(settings)) as value:
        install_paper(settings.database_path)
        assert value.get("/api/v1/analysis/jobs/nonexistent").status_code == 401
        assert value.get("/api/v1/analysis/papers/" + PAPER_ID).status_code == 404
        assert value.post("/api/v1/analysis/papers/" + PAPER_ID, json={}).status_code in {404, 405}
        assert count_jobs(settings.database_path) == 0
