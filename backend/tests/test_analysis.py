"""ANA-01 acceptance uses synthetic text, isolated databases and offline models.

Provider fixtures prove task/evidence boundaries, not scientific correctness or
live-provider quality. Polling and held callbacks have explicit time bounds.
"""

import json
import sqlite3
import threading
import time
from concurrent.futures import Future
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
                    analysis_bilingual=False, analysis_max_chars=24000, analysis_max_output_tokens=2500)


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


def start(client, *, identifier=PAPER_ID, **body):
    response = client.post("/api/v1/analysis/papers/" + identifier,
                           json={"language": "zh", "material_scope": "abstract", **body})
    assert response.status_code == 202, response.text
    return response.json()


def count_jobs(path):
    with connect(path) as db:
        return db.execute("SELECT COUNT(*) FROM analysis_jobs").fetchone()[0]


def test_reads_never_generate_and_analysis_contract_requires_sign_in(settings):
    with TestClient(create_app(settings)) as value:
        install_paper(settings.database_path)
        assert value.get("/api/v1/papers/" + PAPER_ID).status_code == 200
        assert value.get("/api/v1/feed").status_code == 200
        assert value.get("/api/v1/analysis/papers/" + PAPER_ID).status_code == 401
        assert value.post("/api/v1/analysis/papers/" + PAPER_ID, json={}).status_code == 401
        assert value.get("/api/v1/analysis/jobs/nonexistent").status_code == 401
        login(value)
        state = value.get("/api/v1/analysis/papers/" + PAPER_ID).json()
        assert state["enabled"] and state["configured"] and state["can_generate"]
        assert state["latest"] is None and state["limits"]["daily_requests"] == 20
        assert value.get("/api/v1/analysis/papers/missing").status_code == 404
        assert count_jobs(settings.database_path) == 0


@pytest.mark.parametrize("change", [
    {"analysis_enabled": False}, {"analysis_api_key": ""}, {"analysis_model": ""},
    {"analysis_api_base_url": ""}, {"analysis_api_base_url": "https://user:private@model.fixture.invalid/v1"},
])
def test_unavailable_model_is_visible_and_never_reserves_a_request(settings, change):
    configured = replace(settings, **change)
    with TestClient(create_app(configured)) as value:
        install_paper(settings.database_path)
        login(value)
        state = value.get("/api/v1/analysis/papers/" + PAPER_ID).json()
        assert not state["can_generate"]
        assert value.post("/api/v1/analysis/papers/" + PAPER_ID, json={}).status_code == 503
        assert count_jobs(settings.database_path) == 0


@pytest.mark.parametrize("body", [
    {"language": "fr"}, {"material_scope": "fulltext"}, {"material_scope": "excerpt"},
    {"material_scope": "excerpt", "excerpt": "   "}, {"excerpt": "Not allowed with abstract scope"},
    {"retry": "true"}, {"api_key": "client-must-not-control-provider"},
])
def test_invalid_generation_requests_do_not_consume_the_budget(client, settings, body):
    assert client.post("/api/v1/analysis/papers/" + PAPER_ID, json=body).status_code == 422
    assert count_jobs(settings.database_path) == 0


def test_empty_and_oversized_material_fail_before_provider_or_budget(client, settings):
    install_paper(settings.database_path, abstract="")
    assert client.post("/api/v1/analysis/papers/" + PAPER_ID, json={}).status_code == 422
    client.app.state.settings = replace(settings, analysis_max_chars=1000)
    assert client.post("/api/v1/analysis/papers/" + PAPER_ID,
                       json={"material_scope": "excerpt", "excerpt": "x" * 1001}).status_code == 422
    assert count_jobs(settings.database_path) == 0


def test_completed_result_preserves_unknowns_and_does_not_transmit_or_modify_notes(client, settings, monkeypatch):
    calls = complete_provider(monkeypatch)
    private = "Private fixture experiment plan; never transmit this note."
    assert client.patch("/api/v1/library/" + PAPER_ID + "/note", json={"note": private}).status_code == 200
    with connect(settings.database_path) as db:
        original = db.execute("SELECT data FROM papers WHERE id=?", (PAPER_ID,)).fetchone()[0]
    response = start(client)
    job = wait_job(client, response["job"]["id"])
    assert job["status"] == "completed" and not job["stale"]
    assert len(calls) == 1 and calls[0]["language"] == "zh"
    sent = json.dumps(calls[0]["material"])
    assert private not in sent and settings.analysis_api_key not in sent
    assert "note" not in calls[0]["material"]
    assert calls[0]["material"]["blocks"][0]["text"] == ABSTRACT
    assert calls[0]["material"]["scope"] == "abstract"
    result = job["result"]
    assert result["validation"] == "structure_and_quotes_checked"
    assert result["sections"]["method"]["evidence"][0]["quote"] == ABSTRACT
    assert result["conditions"]["hardware"] == {"status": "not_reported", "text": "", "evidence": []}
    assert result["usage"] == {"input_tokens": 40, "output_tokens": 12}
    public = client.get("/api/v1/papers/" + PAPER_ID).json()
    assert public["note"] == private and public["abstract"] == ABSTRACT
    with connect(settings.database_path) as db:
        assert db.execute("SELECT data FROM papers WHERE id=?", (PAPER_ID,)).fetchone()[0] == original


class HeldExecutor:
    def __init__(self):
        self.queued = []
    def submit(self, function, *args, **kwargs):
        future = Future()
        self.queued.append((function, args, kwargs, future))
        return future
    def run_next(self):
        function, args, kwargs, future = self.queued.pop(0)
        future.set_result(function(*args, **kwargs))


def test_queued_and_completed_duplicate_posts_reuse_one_reserved_job(client, settings, monkeypatch):
    calls = complete_provider(monkeypatch)
    original, held = client.app.state.analysis_executor, HeldExecutor()
    assert original is not client.app.state.source_executor
    client.app.state.analysis_executor = held
    try:
        first = start(client)
        assert first["job"]["status"] == "queued" and not first["cached"]
        duplicate = start(client)
        assert duplicate["cached"] and duplicate["job"]["id"] == first["job"]["id"]
        assert len(held.queued) == 1 and calls == []
        held.run_next()
        assert wait_job(client, first["job"]["id"])["status"] == "completed"
        completed = start(client, retry=True)
        assert completed["cached"] and completed["job"]["id"] == first["job"]["id"]
        assert len(calls) == count_jobs(settings.database_path) == 1
    finally:
        client.app.state.analysis_executor = original


def test_running_alias_request_reuses_canonical_job(client, settings, monkeypatch):
    entered, release, calls = threading.Event(), threading.Event(), []
    def generate(config, material, language):
        calls.append(material)
        entered.set()
        assert release.wait(5), "Fixture provider was not released"
        return valid_response(material)
    monkeypatch.setattr(service, "generate", generate)
    with connect(settings.database_path) as db:
        alias = {**install_paper(settings.database_path), "id": "fixture-analysis-alias"}
        db.execute("INSERT INTO paper_aliases VALUES(?,?,?,?,?)",
                   (alias["id"], PAPER_ID, json.dumps(alias), "fixture_alias", "2026-12-01T00:00:00+00:00"))
    try:
        first = start(client)
        assert entered.wait(2)
        duplicate = start(client, identifier="fixture-analysis-alias")
        assert duplicate["cached"] and duplicate["job"]["id"] == first["job"]["id"]
        assert duplicate["job"]["paper_id"] == PAPER_ID and len(calls) == 1
    finally:
        release.set()
    assert wait_job(client, first["job"]["id"])["status"] == "completed"


def test_private_excerpts_jobs_and_caches_are_scoped_to_the_owner(client, settings, monkeypatch):
    calls = complete_provider(monkeypatch)
    private = "Private supplied excerpt describing the fixture method."
    first = start(client, material_scope="excerpt", excerpt=private)
    owner = wait_job(client, first["job"]["id"])
    assert owner["result"]["material_blocks"][0]["text"] == private
    add_user(settings.database_path, "fixture-second-admin")
    login(client, "fixture-second-admin")
    response = client.get("/api/v1/analysis/jobs/" + owner["id"])
    assert response.status_code == 404 and private not in response.text
    state = client.get("/api/v1/analysis/papers/" + PAPER_ID).json()
    assert state["latest"] is None and private not in json.dumps(state)
    second = start(client, material_scope="excerpt", excerpt=private)
    assert second["job"]["id"] != owner["id"] and not second["cached"]
    assert wait_job(client, second["job"]["id"])["status"] == "completed"
    add_user(settings.database_path, "fixture-reader", "member")
    login(client, "fixture-reader")
    assert not client.get("/api/v1/analysis/papers/" + PAPER_ID).json()["can_generate"]
    assert client.post("/api/v1/analysis/papers/" + PAPER_ID, json={}).status_code == 403
    assert client.get("/api/v1/analysis/jobs/" + owner["id"]).status_code == 404
    assert len(calls) == 2


@pytest.mark.parametrize("violation", ["quote", "block", "number", "number_fragment", "unknown_text", "missing_field", "not_json"])
def test_unverifiable_structured_output_rejects_the_whole_result(client, settings, monkeypatch, violation):
    if violation == "number_fragment":
        install_paper(settings.database_path, abstract="The fixture method uses 20 GPU workers.")
    def generate(config, material, language):
        output = valid_response(material)
        item = output["content"]["sections"]["method"]
        if violation == "quote":
            item["evidence"][0]["quote"] = "This exact quotation is fabricated."
        elif violation == "block":
            item["evidence"][0]["block_id"] = "abstract-nonexistent"
        elif violation in {"number", "number_fragment"}:
            item["text"] = "The method uses 2 workers." if violation == "number_fragment" else "The method uses 99 workers."
        elif violation == "unknown_text":
            item["status"] = "not_reported"
        elif violation == "missing_field":
            del output["content"]["sections"]["problem"]
        else:
            output["content"] = "This is not a parsed JSON object"
        return output
    monkeypatch.setattr(service, "generate", generate)
    job = wait_job(client, start(client)["job"]["id"])
    assert job["status"] == "failed" and job["result"] is None
    assert job["error_code"] == "invalid_model_output"
    assert client.get("/api/v1/papers/" + PAPER_ID).status_code == 200


def test_failed_job_requires_explicit_retry_and_failed_reservations_count_globally(settings, monkeypatch):
    calls = []
    def generate(config, material, language):
        calls.append(language)
        if len(calls) == 1:
            raise RuntimeError("Private provider body " + config.analysis_api_key)
        return valid_response(material)
    monkeypatch.setattr(service, "generate", generate)
    limited = replace(settings, analysis_daily_requests=2)
    with TestClient(create_app(limited)) as value:
        install_paper(settings.database_path)
        login(value)
        failed = wait_job(value, start(value)["job"]["id"])
        assert failed["status"] == "failed" and limited.analysis_api_key not in json.dumps(failed)
        duplicate = start(value)
        assert duplicate["cached"] and duplicate["job"]["id"] == failed["id"] and len(calls) == 1
        retried = start(value, retry=True)
        assert not retried["cached"] and retried["job"]["id"] != failed["id"]
        assert wait_job(value, retried["job"]["id"])["status"] == "completed"
        add_user(settings.database_path, "fixture-budget-admin")
        login(value, "fixture-budget-admin")
        assert value.post("/api/v1/analysis/papers/" + PAPER_ID, json={"language": "en"}).status_code == 429
        assert count_jobs(settings.database_path) == len(calls) == 2


@pytest.mark.parametrize("code", ["provider_auth", "provider_rate_limited", "provider_connection", "provider_redirect"])
def test_provider_failure_is_sanitized_and_never_automatically_retried(client, monkeypatch, code):
    calls = []
    def generate(config, material, language):
        calls.append(language)
        raise provider.ProviderError(code)
    monkeypatch.setattr(service, "generate", generate)
    job = wait_job(client, start(client)["job"]["id"])
    assert job["status"] == "failed" and job["error_code"] == code and job["result"] is None
    assert job["error"] and len(calls) == 1


@pytest.mark.parametrize("change", [{"abstract": ABSTRACT + " Additional fixture evidence."},
                                   {"source_version": PAPER_ID + "v2"}, {"abstract": ""}])
def test_changed_or_removed_material_marks_previous_results_stale(client, settings, monkeypatch, change):
    complete_provider(monkeypatch)
    first = wait_job(client, start(client)["job"]["id"])
    install_paper(settings.database_path, **change)
    state = client.get("/api/v1/analysis/papers/" + PAPER_ID).json()
    assert state["latest"]["id"] == first["id"] and state["latest"]["stale"]
    assert client.get("/api/v1/analysis/jobs/" + first["id"]).json()["stale"]
    if change.get("abstract") != "":
        newer = start(client)
        assert newer["job"]["id"] != first["id"] and not newer["cached"]
        assert wait_job(client, newer["job"]["id"])["status"] == "completed"


def test_language_and_model_policy_changes_have_distinct_cache_keys(client, settings, monkeypatch):
    calls = complete_provider(monkeypatch)
    jobs = [wait_job(client, start(client)["job"]["id"])]
    jobs.append(wait_job(client, start(client, language="en")["job"]["id"]))
    for changes in ({"analysis_model": "fixture-new-model"}, {"analysis_max_output_tokens": 2501},
                    {"analysis_api_base_url": "https://other-model.fixture.invalid/v1"}):
        client.app.state.settings = replace(client.app.state.settings, **changes)
        jobs.append(wait_job(client, start(client)["job"]["id"]))
    monkeypatch.setattr(service, "PROMPT_VERSION", "fixture-new-prompt-version")
    jobs.append(wait_job(client, start(client)["job"]["id"]))
    assert len({job["id"] for job in jobs}) == len(calls) == 6
    assert all(job["status"] == "completed" for job in jobs)


def test_previous_completed_result_survives_a_later_failed_analysis(client, settings, monkeypatch):
    complete_provider(monkeypatch)
    first = wait_job(client, start(client)["job"]["id"])
    install_paper(settings.database_path, abstract=ABSTRACT + " Changed source fixture.")
    monkeypatch.setattr(service, "generate", lambda *args: (_ for _ in ()).throw(provider.ProviderError("provider_connection")))
    failed = wait_job(client, start(client)["job"]["id"])
    assert failed["status"] == "failed"
    old = client.get("/api/v1/analysis/jobs/" + first["id"]).json()
    assert old["status"] == "completed" and old["result"] == first["result"]


def test_restart_interrupts_unfinished_attempts_without_calling_or_refunding_provider(settings, monkeypatch):
    calls = complete_provider(monkeypatch)
    limited = replace(settings, analysis_daily_requests=3)
    with TestClient(create_app(limited)) as value:
        install_paper(settings.database_path)
        login(value)
        completed = wait_job(value, start(value)["job"]["id"])
        original, held = value.app.state.analysis_executor, HeldExecutor()
        value.app.state.analysis_executor = held
        try:
            queued = start(value, language="en")["job"]
            running = start(value, material_scope="excerpt", excerpt="Private restart fixture excerpt.")["job"]
            with connect(settings.database_path) as db:
                db.execute("UPDATE analysis_jobs SET status='running' WHERE id=?", (running["id"],))
        finally:
            value.app.state.analysis_executor = original
    with TestClient(create_app(limited)) as restarted:
        login(restarted)
        for identifier in (queued["id"], running["id"]):
            job = restarted.get("/api/v1/analysis/jobs/" + identifier).json()
            assert job["status"] == "interrupted" and job["error_code"] == "interrupted"
        assert restarted.get("/api/v1/analysis/jobs/" + completed["id"]).json()["result"] == completed["result"]
        assert restarted.post("/api/v1/analysis/papers/" + PAPER_ID,
                              json={"language": "en", "retry": True}).status_code == 429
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
    assert client.get("/api/v1/analysis/papers/" + duplicate_id).json()["latest"]["id"] == completed["id"]
    notes = client.get("/api/v1/papers/" + PAPER_ID).json()["note"]
    assert canonical_note in notes and duplicate_note in notes
    add_user(settings.database_path, "fixture-after-merge-admin")
    login(client, "fixture-after-merge-admin")
    assert client.get("/api/v1/analysis/jobs/" + completed["id"]).status_code == 404
    assert client.get("/api/v1/analysis/papers/" + duplicate_id).json()["latest"] is None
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
