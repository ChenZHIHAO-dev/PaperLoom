"""平台适配器的可回放解析样例；不访问网络或调用付费接口。"""

import json
import time

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.settings import Settings
from app.sources import service
from app.sources.platforms import PLATFORM_SOURCES, SourceNotConfigured, parse_platform, request_source, source_availability


def test_icml_pairs_titles_authors_and_official_urls_without_inventing_abstracts():
    # 官方PMLR目录结构的小型合成样例，含干扰链接及重复记录。
    entry = '''<div class="paper"><p class="title">Fixture &amp; Method</p>
      <p class="details"><span class="authors">Author One,&nbsp;Author Two</span></p>
      <p class="links"><a href="https://proceedings.mlr.press/v267/fixture25a.html">abs</a>
      <a href="https://raw.githubusercontent.com/mlresearch/v267/main/assets/fixture25a/fixture25a.pdf">Download PDF</a>
      <a href="https://unregistered.example/injected.html">Ignore me</a></p></div>'''
    papers = parse_platform("icml2025", (entry * 2).encode())
    assert len(papers) == 1
    paper = papers[0]
    assert paper["id"] == "pmlr-v267-fixture25a" and paper["arxiv_id"] == ""
    assert paper["title"] == "Fixture & Method" and paper["authors"] == ["Author One", "Author Two"]
    assert paper["venue"] == "ICML 2025" and paper["published_at"] == "2025"
    assert paper["abstract"] == "" and paper["material_status"]["abstract"] == "missing"
    assert paper["material_status"]["pdf"] == "link_only"
    with pytest.raises(ValueError):
        parse_platform("icml2025", b"<h1>Access denied</h1>")


def test_aaai_crossref_validates_venue_year_doi_and_keeps_actual_material():
    item = {"DOI": "10.1609/aaai.v39i18.34145", "title": ["Fixture metadata"],
            "ISSN": ["2374-3468"], "container-title": ["Proceedings of the AAAI Conference on Artificial Intelligence"],
            "published-online": {"date-parts": [[2025, 4, 11]]},
            "author": [{"given": "Fixture", "family": "Author"}], "abstract": "<jats:p>Source <b>abstract</b>.</jats:p>",
            "resource": {"primary": {"URL": "https://ojs.aaai.org/index.php/AAAI/article/view/34145"}},
            "link": [{"content-type": "application/pdf", "URL": "https://ojs.aaai.org/index.php/AAAI/article/download/34145/36300"}]}
    unrelated = {**item, "DOI": "10.9999/not-aaai.1"}
    response = json.dumps({"status": "ok", "message": {"items": [item, unrelated]}}).encode()
    papers = parse_platform("aaai2025", response)
    assert len(papers) == 1
    assert papers[0]["doi"] == item["DOI"] and papers[0]["authors"] == ["Fixture Author"]
    assert papers[0]["abstract"] == "Source abstract."
    assert papers[0]["metadata_provider"] == "Crossref" and papers[0]["published_at"] == "2025-04-11"
    assert papers[0]["reading_scope"] == "metadata_only" and papers[0]["arxiv_id"] == ""
    assert "crossref" in PLATFORM_SOURCES["aaai2025"]["kind"]
    assert parse_platform("aaai2025", b'{"status":"ok","message":{"items":[]}}') == []


def test_ieee_credentials_remain_private_and_missing_configuration_is_explicit(monkeypatch):
    monkeypatch.delenv("IEEE_XPLORE_API_KEY", raising=False)
    assert source_availability("ieee_xplore")["configuration_required"]
    with pytest.raises(SourceNotConfigured, match="IEEE_XPLORE_API_KEY"):
        request_source(PLATFORM_SOURCES["ieee_xplore"])
    monkeypatch.setenv("IEEE_XPLORE_API_KEY", "fixture-secret&special")
    source = PLATFORM_SOURCES["ieee_xplore"].copy()
    request = request_source(source)
    assert request["url"] == source["url"] and "apikey" not in source["url"]
    assert "apikey=fixture-secret%26special" in request["private_request_url"]
    assert "private_request_url" not in PLATFORM_SOURCES["ieee_xplore"]
    assert not source_availability("ieee_xplore")["configuration_required"]
    with pytest.raises(ValueError):
        request_source({**source, "url": "https://unregistered.example/steal"})


def test_ieee_parser_retains_journal_identity_without_claiming_full_text():
    article = {"article_number": "12345678", "title": "Fixture title", "publication_year": 2025,
               "publication_title": "IEEE Fixture Journal", "authors": {"authors": [{"full_name": "Fixture Author"}]},
               "doi": "10.1109/FIXTURE.2025.1", "abstract": "Available source abstract.",
               "pdf_url": "https://ieeexplore.ieee.org/stamp/stamp.jsp?arnumber=12345678", "content_type": "Journals"}
    papers = parse_platform("ieee_xplore", json.dumps({"articles": [article]}).encode())
    assert len(papers) == 1 and papers[0]["id"] == "ieee-12345678"
    assert papers[0]["venue"] == "IEEE Fixture Journal" and papers[0]["publication_type"] == "Journals"
    assert papers[0]["authors"] == ["Fixture Author"] and papers[0]["reading_scope"] == "metadata_only"
    assert papers[0]["material_status"]["pdf"] == "link_only"
    assert parse_platform("ieee_xplore", b'{"total_records":0}') == []
    with pytest.raises(ValueError):
        parse_platform("ieee_xplore", b'{"error":"Invalid API key"}')


def test_platform_imports_are_bounded_to_twelve_records():
    entries = "".join(f'<div class="paper"><p class="title">Fixture {i}</p><a href="https://proceedings.mlr.press/v267/fixture{i}.html">abs</a></div>' for i in range(20))
    assert len(parse_platform("icml2025", entries.encode())) == 12


def platform_fixture(source_id):
    if source_id == "icml2025":
        return b'<div class="paper"><p class="title">Fixture ICML methods</p><span class="authors">Fixture Author</span><a href="https://proceedings.mlr.press/v267/fixture25a.html">abs</a></div>'
    if source_id == "aaai2025":
        return json.dumps({"status": "ok", "message": {"items": [{
            "DOI": "10.1609/aaai.v39i1.99999", "title": ["Fixture AAAI methods"],
            "ISSN": ["2374-3468"], "container-title": ["Proceedings of the AAAI Conference on Artificial Intelligence"],
            "published": {"date-parts": [[2025, 4, 11]]}, "author": [{"given": "Fixture", "family": "Author"}],
            "abstract": "Fixture source abstract.",
        }]}}).encode()
    return json.dumps({"total_records": 1, "articles": [{"article_number": "12345678", "title": "Fixture IEEE journal methods",
        "publication_year": 2025, "publication_title": "IEEE Fixture Journal", "content_type": "Journals",
        "authors": {"authors": [{"full_name": "Fixture Author"}]}, "abstract": "Fixture available abstract."}]}).encode()


def signed_in_client(tmp_path):
    return Settings(tmp_path / "platforms.sqlite3", "fixture-admin", "fixture-platform-password")


def login(client):
    assert client.post("/api/v1/auth/login", json={"username": "fixture-admin", "password": "fixture-platform-password"}).status_code == 200


def finished_job(client):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        status = client.get("/api/v1/sources/status").json()
        if status.get("job") and status["job"]["status"] not in {"queued", "running"}:
            return status
        time.sleep(0.01)
    raise AssertionError("Platform fixture job did not finish.")


@pytest.mark.parametrize("source_id,paper_id,channel", [
    ("icml2025", "pmlr-v267-fixture25a", "official_proceedings"),
    ("aaai2025", "aaai2025-99999", "crossref_publisher_metadata"),
])
def test_selected_platform_job_imports_metadata_with_accurate_channel(tmp_path, monkeypatch, source_id, paper_id, channel):
    seen = []
    def fetch(path, source):
        seen.append(source["id"])
        return platform_fixture(source["id"]), None, None
    monkeypatch.setattr(service, "fetch", fetch)
    with TestClient(create_app(signed_in_client(tmp_path))) as client:
        login(client)
        response = client.post("/api/v1/sources/refresh", json={"sources": [source_id]})
        assert response.status_code == 202
        status = finished_job(client)
        assert status["job"]["status"] == "completed"
        assert status["job"]["stats"]["inserted"] == 1 and status["job"]["stats"]["fetched"] == 1
        assert status["job"]["checkpoints"][source_id]["complete"]
        assert seen == [source_id] and status["live_records"] == 1
        source = next(source for source in status["sources"] if source["id"] == source_id)
        assert source["channel"] == channel and source["records"] == 1
        detail = client.get("/api/v1/papers/" + paper_id).json()
        assert detail["id"] == paper_id and detail["arxiv_id"] == ""
        assert detail["fetch_channel"] == channel and detail["reading_scope"] == "metadata_only"
        assert detail["material_status"]["pdf"] in {"missing", "link_only"}


def test_ieee_missing_key_is_disabled_and_cannot_start_a_job(tmp_path, monkeypatch):
    monkeypatch.delenv("IEEE_XPLORE_API_KEY", raising=False)
    calls = []
    monkeypatch.setattr(service, "fetch", lambda *args: calls.append(args))
    with TestClient(create_app(signed_in_client(tmp_path))) as client:
        login(client)
        status = client.get("/api/v1/sources/status").json()
        ieee = next(source for source in status["sources"] if source["id"] == "ieee_xplore")
        assert not ieee["enabled"]
        assert "IEEE_XPLORE_API_KEY" in (ieee.get("warning") or "")
        response = client.post("/api/v1/sources/refresh", json={"sources": ["ieee_xplore"]})
        assert response.status_code == 422 and calls == []
        assert client.get("/api/v1/sources/status").json()["job"] is None


def test_ieee_http_request_uses_private_key_but_public_state_and_storage_do_not(tmp_path, monkeypatch):
    secret = "fixture-ieee-private-key-never-store"
    monkeypatch.setenv("IEEE_XPLORE_API_KEY", secret)
    requests = []
    class Response:
        headers = {"Content-Type": "application/json"}
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self, size):
            return platform_fixture("ieee_xplore")[:size]
    class Opener:
        def open(self, request, timeout):
            requests.append(request.full_url)
            return Response()
    monkeypatch.setattr(service, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(service, "reserve_request", lambda path: None)
    settings = signed_in_client(tmp_path)
    with TestClient(create_app(settings)) as client:
        login(client)
        response = client.post("/api/v1/sources/refresh", json={"sources": ["ieee_xplore"]})
        assert response.status_code == 202
        status = finished_job(client)
        assert status["job"]["status"] == "completed" and status["job"]["stats"]["inserted"] == 1
        assert len(requests) == 1 and "apikey=" + secret in requests[0]
        assert secret not in json.dumps(status)
        detail = client.get("/api/v1/papers/ieee-12345678").json()
        assert secret not in json.dumps(detail) and "apikey=" not in detail["fetch_url"]
        with connect(settings.database_path) as db:
            cache = db.execute("SELECT request_url FROM source_response_cache WHERE source_id='ieee_xplore'").fetchall()
            assert not cache  # Credentialed raw responses are never persisted or shared across keys.
            assert secret not in "\n".join(db.iterdump())
