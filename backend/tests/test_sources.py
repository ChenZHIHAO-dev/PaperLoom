import json
from datetime import datetime, timedelta, timezone
import time

from fastapi.testclient import TestClient

from app.main import create_app
from app.db import connect
from app.papers import repository
from app.settings import Settings
from app.sources import service
from app.sources.adapters import parse_arxiv, parse_usenix

ATOM = b'''<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
 <entry><id>http://arxiv.org/abs/2611.12345v2</id><title>Fixture paper for parser testing</title>
 <published>2026-11-20T00:00:00Z</published><updated>2026-11-21T00:00:00Z</updated>
 <summary>This is synthetic test metadata, not a real research claim.</summary>
 <author><name>Fixture Author</name></author><category term="cs.DC"/></entry>
</feed>'''
HTML = b'''<html><h2><a href="/conference/osdi25/presentation/fixture">Fixture proceedings paper for testing</a></h2>
<a href="/conference/osdi25/presentation/fixture"><img src="pdf.svg"></a>
<a href="/conference/atc25/presentation/unrelated">Not an OSDI paper</a></html>'''


def wait_for_job(client):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        status = client.get("/api/v1/sources/status").json()
        if status["job"] and status["job"]["status"] not in {"queued", "running"}:
            return status
        time.sleep(0.02)
    raise AssertionError("Source fixture job did not finish")


def test_official_adapter_parsing_and_material_scope():
    arxiv = parse_arxiv(ATOM)[0]
    assert arxiv["id"] == "2611.12345" and arxiv["source_version"] == "2611.12345v2"
    assert arxiv["abstract_is_excerpt"] is False and arxiv["bibliography_only"] is False
    assert arxiv["reading_scope"] == "metadata_only" and all(not value for value in arxiv["reading"].values())
    proceedings = parse_usenix(HTML)
    assert len(proceedings) == 1
    assert proceedings[0]["id"] == "usenix-osdi25-fixture" and proceedings[0]["arxiv_id"] == ""
    assert proceedings[0]["bibliography_only"] and proceedings[0]["authors"] == []


def test_official_rss_atom_differences_are_explicit():
    atom = ATOM.replace(b"<id>http://arxiv.org/abs/2611.12345v2</id>", b"<id>oai:arXiv.org:2611.12345v2</id>")
    atom = atom.replace(b"<summary>This", b"<summary>arXiv:2611.12345v2 Announce Type: new\nAbstract: This")
    result = parse_arxiv(atom)[0]
    assert result["id"] == "2611.12345" and result["date_kind"] == "announcement"
    assert result["abstract"].startswith("This is synthetic")


def test_refresh_is_authenticated_cached_persistent_and_failure_keeps_records(tmp_path, monkeypatch):
    settings = Settings(tmp_path / "sources.sqlite3", "fixture-admin", "fixture-test-password")
    calls = []

    def fetch(path, source):
        calls.append(source["id"])
        # Keep this synthetic update within the rolling incremental window.
        recent = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat().encode()
        atom = ATOM.replace(b"2026-11-21T00:00:00Z", recent)
        return (atom if source["id"] == "arxiv" else HTML), "fixture-etag", None

    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        assert not client.get("/api/v1/sources/status").json()["refresh_available"]
        assert client.post("/api/v1/sources/refresh").status_code == 401
        client.post("/api/v1/auth/login", json={"username": "fixture-admin", "password": "fixture-test-password"})
        response = client.post("/api/v1/sources/refresh", json={"sources": ["arxiv", "usenix_osdi25"]})
        assert response.status_code == 202 and response.json()["job_id"]
        status = wait_for_job(client)
        assert status["job"]["status"] == "completed"
        assert status["total_records"] == 16 and status["live_records"] == 2
        assert all(source["last_sync"] and source["records"] == 1 for source in status["sources"] if source["id"] in {"arxiv", "usenix_osdi25"})
        again = client.post("/api/v1/sources/refresh", json={"sources": ["arxiv", "usenix_osdi25"]}).json()
        assert again["cached"] and calls == ["arxiv", "usenix_osdi25"]
        export = client.get("/api/v1/export?format=bibtex&ids=usenix-osdi25-fixture").text
        assert "paperusenixosdi25fixture" in export and "archivePrefix" not in export and "eprint" not in export

        def unavailable(path, source):
            raise ValueError("Fixture source unavailable")

        monkeypatch.setattr(service, "fetch", unavailable)
        client.post("/api/v1/sources/refresh?force=true", json={"sources": ["arxiv", "usenix_osdi25"]})
        failed = wait_for_job(client)
        assert failed["job"]["status"] == "failed" and failed["total_records"] == 16
        assert all(source["last_sync"] and source["error"] for source in failed["sources"] if source["id"] in {"arxiv", "usenix_osdi25"})

    with TestClient(create_app(settings)) as restarted:
        assert restarted.get("/api/v1/papers").json()["total"] == 16
        assert restarted.get("/api/v1/sources/status").json()["live_records"] == 2


def test_reading_overrides_preserve_metadata_and_check_version(tmp_path, monkeypatch):
    card_path = tmp_path / "cards.json"
    card_path.write_text(json.dumps({"test": {"reading_scope": "fulltext_verified", "reading": {"problem_en": "Fixture annotation"}, "title": "Never replace metadata"}}))
    monkeypatch.setattr(repository, "READING_CARDS", card_path)
    paper = {"id": "test", "title": "Original title", "source_version": "v1"}
    annotated = repository.apply_reading_cards([paper.copy()])[0]
    assert annotated["title"] == "Original title" and annotated["reading_scope"] == "fulltext_verified"
    card_path.write_text(json.dumps({"test": {"expected_source_version": "v2", "reading_scope": "fulltext_verified"}}))
    mismatch = repository.apply_reading_cards([paper.copy()])[0]
    assert mismatch["reading_status"] == "version_mismatch" and "reading_scope" not in mismatch


def test_failed_query_uses_documented_feed_and_records_actual_channel(tmp_path, monkeypatch):
    settings = Settings(tmp_path / "fallback.sqlite3", "fixture-admin", "fixture-test-password")
    seen = []

    def fetch(path, source):
        seen.append(source["url"])
        if source["id"] == "arxiv" and "/api/query" in source["url"]:
            raise RuntimeError("Official source returned HTTP 403.")
        return (ATOM if source["id"] == "arxiv" else HTML), None, None

    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(settings)) as client:
        client.post("/api/v1/auth/login", json={"username": "fixture-admin", "password": "fixture-test-password"})
        client.post("/api/v1/sources/refresh", json={"sources": ["arxiv", "usenix_osdi25"]})
        status = wait_for_job(client)
        arxiv = next(source for source in status["sources"] if source["id"] == "arxiv")
        assert arxiv["status"] == "degraded" and arxiv["kind"] == "official_atom_feed"
        assert status["job"]["status"] == "degraded" and status["job"]["resumable"]
        assert arxiv["url"] == "https://rss.arxiv.org/atom/cs.DC" and "403" in arxiv["warning"]
        assert status["total_records"] == 16 and len(seen) == 3


def test_lower_arxiv_version_cannot_replace_newer_card_or_user_state(tmp_path, monkeypatch):
    settings = Settings(tmp_path / "versions.sqlite3", "fixture-admin", "fixture-test-password")
    body = ATOM.replace(b"2611.12345v2", b"2611.12345v3")
    cards = tmp_path / "cards.json"
    cards.write_text(json.dumps({"2611.12345": {"expected_source_version": "2611.12345v3", "reading_scope": "source_grounded_excerpt", "reading": {"problem_en": "Fixture v3 annotation"}}}))
    monkeypatch.setattr(repository, "READING_CARDS", cards)
    monkeypatch.setattr(service, "fetch", lambda path, source: (body, None, None))
    with TestClient(create_app(settings)) as client:
        client.post("/api/v1/auth/login", json={"username": "fixture-admin", "password": "fixture-test-password"})
        assert service.import_source(settings.database_path, service.SOURCES["arxiv"]) == 1
        client.patch("/api/v1/library/2611.12345/note", json={"note": "Keep my private note"})
        body = ATOM.replace(b"2611.12345v2", b"2611.12345v1")
        assert service.import_source(settings.database_path, service.SOURCES["arxiv"]) == 0
        detail = client.get("/api/v1/papers/2611.12345").json()
        assert detail["source_version"] == "2611.12345v3"
        assert detail["reading_scope"] == "source_grounded_excerpt"
        assert detail["saved"] and detail["note"] == "Keep my private note"
        body = ATOM.replace(b"2611.12345v2", b"2611.12345v4")
        assert service.import_source(settings.database_path, service.SOURCES["arxiv"]) == 1
        newer = client.get("/api/v1/papers/2611.12345").json()
        assert newer["source_version"] == "2611.12345v4" and newer["reading_status"] == "version_mismatch"
        assert newer["reading_scope"] == "metadata_only" and newer["note"] == detail["note"]


def test_replacement_announcement_is_not_exported_as_submission_year(tmp_path, monkeypatch):
    atom = ATOM.replace(b"http://arxiv.org/abs/2611.12345v2", b"oai:arXiv.org:2309.99888v3")
    paper = parse_arxiv(atom)[0]
    assert paper["year"] == 2023 and paper["first_submitted_month"] == "2023-09"
    assert paper["date_kind"] == "announcement" and paper["announced_at"] == "2026-11-20"
    settings = Settings(tmp_path / "dates.sqlite3", "fixture-admin", "fixture-test-password")
    monkeypatch.setattr(service, "fetch", lambda path, source: (atom, None, None))
    with TestClient(create_app(settings)) as client:
        client.post("/api/v1/auth/login", json={"username": "fixture-admin", "password": "fixture-test-password"})
        service.import_source(settings.database_path, service.SOURCES["arxiv"])
        bibtex = client.get("/api/v1/export?format=bibtex&ids=2309.99888").text
        ris = client.get("/api/v1/export?format=ris&ids=2309.99888").text
        assert "year = {2023}" in bibtex and "PY  - 2023" in ris
        assert "2026-11-20" not in bibtex + ris


def test_legacy_paged_seed_gets_pinned_version_without_losing_notes(tmp_path):
    settings = Settings(tmp_path / "legacy.sqlite3", "fixture-admin", "fixture-test-password")
    with TestClient(create_app(settings)) as client:
        client.post("/api/v1/auth/login", json={"username": "fixture-admin", "password": "fixture-test-password"})
        client.patch("/api/v1/library/2309.06180/note", json={"note": "Keep legacy note"})
        with connect(settings.database_path) as db:
            db.execute("UPDATE papers SET data=json_remove(json_set(data,'$.last_synced_at','legacy-cache'),'$.source_version') WHERE id='2309.06180'")
    with TestClient(create_app(settings)) as restarted:
        restarted.post("/api/v1/auth/login", json={"username": "fixture-admin", "password": "fixture-test-password"})
        paper = restarted.get("/api/v1/papers/2309.06180").json()
        assert paper["source_version"] == "2309.06180v1" and paper["note"] == "Keep legacy note"
        assert paper["reading_scope"] == "source_grounded_excerpt"
