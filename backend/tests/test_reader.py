import io
import json
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.analysis import materials
from app.db import connect
from app.main import create_app
from app.reader import documents
from app.settings import Settings


READER = "/api/v1/reader"
CLOUD = READER + "/cloud/2309.06180"
AUTH = "/api/v1/auth"
PASSWORD = "fixture-reading-password"
FULL_TITLE = "Efficient Memory Management for Large Language Model Serving with PagedAttention"
RECT = {"x": .2, "y": .4, "width": .3, "height": .05}


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("DEADLINES_AUTO_REFRESH", "false")
    return Settings(tmp_path / "reader.sqlite3", "administrator", "isolated-admin-password")


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as app:
        yield app


def make_pdf(title="An uploaded paper"):
    writer = PdfWriter()
    writer.add_blank_page(480, 620)
    writer.add_blank_page(620, 480)
    writer.add_metadata({"/Title": title})
    data = io.BytesIO()
    writer.write(data)
    return data.getvalue()


def upload(client, data):
    response = client.post("/api/v1/library/local", content=data, headers={
        "X-Filename": quote("阅读原件案.pdf"),
        "Content-Type": "application/pdf",
    })
    assert response.status_code == 201, response.text
    return response.json()["item"]


def register(client, name):
    response = client.post(AUTH + "/register", json={"username": name, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return response.json()["user"]["id"]


def example_article():
    introduction = " This paragraph contains extended material about large language model serving." * 32
    return (
        '<meta name="citation_arxiv_id" content="2309.06180v1"><article>'
        f'<h1>{FULL_TITLE}</h1><h2 id="intro">Introduction</h2><p>{introduction}</p>'
        '<script>discarded-script-body</script>'
        '<h2 id="method">Method</h2><p>🧪 公式引用 depends on page groups.</p></article>'
    ).encode()


def test_cloud_pdf_first_and_read_only_cached_html_fallback(client, monkeypatch):
    requested = []
    pdf = make_pdf()

    def fetch(settings, url, format_name):
        requested.append((url, format_name))
        return {"url": url, "content_type": "application/pdf" if format_name == "pdf" else "text/html",
                "body": pdf if format_name == "pdf" else example_article()}

    monkeypatch.setattr(materials, "fetch_transport", fetch)
    opened = client.get(CLOUD).json()
    assert opened["document"]["format"] == "excerpt"
    assert opened["can_prepare"]
    assert not requested

    prepared = client.post(CLOUD + "/prepare").json()
    document = prepared["document"]
    assert document["format"] == "pdf"
    assert document["page_count"] == 2
    assert not prepared["can_prepare"]
    assert requested == [("https://arxiv.org/pdf/2309.06180v1", "pdf")]
    assert client.get(document["pdf_url"]).content == pdf
    assert client.get(document["pdf_url"].split("?")[0], params={"version": "pdf-" + "a" * 64}).status_code == 404

    fallback = client.post(CLOUD + "/prepare", params={"skip_pdf": True}).json()["document"]
    assert fallback["format"] == "html"
    assert fallback["source_url"] == "https://arxiv.org/html/2309.06180v1"
    assert "discarded-script-body" not in json.dumps(fallback)
    assert fallback["blocks"][-1]["url"].endswith("#method")
    assert requested[-1] == ("https://arxiv.org/html/2309.06180v1", "html")
    assert client.get(CLOUD).json()["document"] == document
    assert client.get(CLOUD, params={"skip_pdf": True}).json()["document"] == fallback
    assert client.post(CLOUD + "/prepare", params={"skip_pdf": True}).json()["document"] == fallback
    assert len(requested) == 2

    register(client, "TextReader")
    text = fallback["blocks"][-1]["text"]
    start = text.index("公式")
    annotation = {
        "page": len(fallback["blocks"]), "version": fallback["version"],
        "start": start, "end": start + 2, "quote": "公式", "note": "定位原文",
    }
    response = client.post(CLOUD + "/annotations", json=annotation)
    assert response.status_code == 201, response.text
    assert client.get(CLOUD).json()["annotations"] == []
    assert client.get(CLOUD, params={"skip_pdf": True}).json()["annotations"] == [response.json()]
    assert client.post(CLOUD + "/annotations", json={**annotation, "start": start + 1}).status_code == 422


def test_local_progress_highlight_notes_and_guest_owner_boundaries(client, settings):
    register(client, "OwnerReader")
    data = make_pdf()
    item = upload(client, data)
    url = READER + "/local/" + item["id"]
    assert client.patch("/api/v1/library/local/" + item["id"], json={"note": "Private owner notes"}).is_success
    snapshot = client.get(url).json()
    assert snapshot["note"] == "Private owner notes"
    assert snapshot["document"]["download_name"].endswith(".pdf")
    assert snapshot["document"]["page_count"] == 2
    assert snapshot["progress"] is None and not snapshot["is_read"]
    document = snapshot["document"]
    assert client.get(document["pdf_url"]).content == data
    position = {"version": document["version"], "page": 2, "offset": .42}
    assert client.put(url + "/progress", json=position).json() == {"page": 2, "offset": .42}
    assert client.put(url + "/progress", json={**position, "page": 3}).status_code == 422
    assert client.put(url + "/progress", json={**position, "version": "pdf-" + "a" * 64}).status_code == 409
    assert client.put(url + "/read", json={"read": True}).json() == {"is_read": True}
    annotation = {
        "version": document["version"], "page": 2, "quote": "Private selected text",
        "rects": [RECT], "note": "Owner comment",
    }
    response = client.post(url + "/annotations", json=annotation)
    assert response.status_code == 201, response.text
    saved = response.json()
    assert client.post(url + "/annotations", json={**annotation, "rects": [{**RECT, "width": .9}]}).status_code == 422

    with TestClient(create_app(settings)) as other:
        assert other.get(url).status_code == 401
        assert other.get(CLOUD).json()["note"] == ""
        register(other, "OtherReader")
        assert other.get(url).status_code == 404
        assert other.put(CLOUD + "/link", json={"local_id": item["id"]}).status_code == 404
        assert other.get(document["pdf_url"]).status_code == 404
        assert other.delete(url + "/annotations/" + saved["id"]).status_code == 404

    with TestClient(create_app(settings)) as reopened:
        assert reopened.post(AUTH + "/login", json={"username": "OwnerReader", "password": PASSWORD}).is_success
        snapshot = reopened.get(url).json()
        assert snapshot["progress"] == {"page": 2, "offset": .42}
        assert snapshot["is_read"] and snapshot["annotations"] == [saved]
        assert reopened.delete(url + "/annotations/" + saved["id"]).status_code == 204
        assert reopened.get(url).json()["annotations"] == []


def test_cloud_link_uses_private_original_and_tracks_versions(client, settings):
    register(client, "LinkReader")
    first = upload(client, make_pdf("First version"))
    second = upload(client, make_pdf("Second version"))
    url = CLOUD + "/link"
    response = client.put(url, json={"local_id": first["id"]})
    assert response.is_success, response.text
    linked = response.json()
    assert linked["linked_pdf"] == {"id": first["id"], "title": "First version"}
    assert linked["document"]["pdf_url"] == first["pdf_url"]
    assert not linked["can_prepare"]
    original = linked["document"]["version"]
    position = {"version": original, "page": 2, "offset": .6}
    assert client.put(CLOUD + "/progress", json=position).is_success

    linked = client.put(url, json={"local_id": second["id"]}).json()
    assert linked["progress"] is None and linked["document"]["version"] != original
    assert client.put(CLOUD + "/progress", json=position).status_code == 409
    assert client.put(url, json={"local_id": first["id"]}).json()["progress"] == {"page": 2, "offset": .6}
    assert client.get(CLOUD, params={"skip_pdf": True}).json()["document"]["format"] == "excerpt"

    with TestClient(create_app(settings)) as other:
        assert other.get(CLOUD).json()["linked_pdf"] is None
        register(other, "IndependentReader")
        assert other.get(CLOUD).json()["linked_pdf"] is None
        assert other.get(first["pdf_url"]).status_code == 404

    assert client.put(url, json={"local_id": None}).json()["linked_pdf"] is None
    assert client.put(url, json={"local_id": first["id"]}).is_success
    assert client.delete("/api/v1/library/local/" + first["id"]).status_code == 204
    assert client.get(CLOUD).json()["linked_pdf"] is None
    assert client.get(CLOUD).json()["document"]["format"] == "excerpt"


def test_failed_fetch_preserves_scope_and_uses_cooldown(client, monkeypatch):
    calls = []

    def blocked(settings, url, format_name):
        calls.append(format_name)
        raise materials.MaterialError("access_denied")

    monkeypatch.setattr(materials, "fetch_transport", blocked)
    first = client.post(CLOUD + "/prepare").json()
    assert first["document"]["format"] == "excerpt"
    assert first["document"]["reason"] == "access_denied"
    assert first["can_prepare"] is False
    assert client.post(CLOUD + "/prepare").json() == first
    assert calls == ["pdf", "html"]


def test_reader_alias_keeps_saved_position_on_identical_original(client, settings):
    register(client, "AliasReader")
    local = upload(client, make_pdf())
    old_id = "cs/0701001"
    old_url = READER + "/cloud/" + quote(old_id, safe="")
    with connect(settings.database_path) as db:
        data = {"id": old_id, "title": "Legacy reader paper", "abstract": "Saved original abstract."}
        db.execute("INSERT INTO papers VALUES(?,?)", (old_id, json.dumps(data)))
    equivalent = client.put(old_url + "/link", json={"local_id": local["id"]}).json()
    position = {"version": equivalent["document"]["version"], "page": 2, "offset": .75}
    assert client.put(old_url + "/progress", json=position).is_success
    with connect(settings.database_path) as db:
        db.execute("INSERT INTO paper_aliases VALUES(?, '2309.06180',?, 'equivalent_edition', 'now')",
                   (old_id, json.dumps(data)))
        db.execute("DELETE FROM papers WHERE id=?", (old_id,))
    assert client.get(old_url).json()["id"] == "2309.06180"
    assert client.get(CLOUD).json()["progress"] == {"page": 2, "offset": .75}
    library_note = "/api/v1/library/" + quote(old_id, safe="") + "/note"
    assert client.patch(library_note, json={"note": "同一版本的阅读笔记"}).is_success
    assert client.get(old_url).json()["note"] == "同一版本的阅读笔记"
    assert client.put(CLOUD + "/link", json={"local_id": None}).json()["linked_pdf"] is None


def test_public_cache_eviction_keeps_owner_position(client, monkeypatch):
    calls = []
    monkeypatch.setattr(documents, "MAX_CACHE_ROWS", 1)

    def fetch(settings, url, format_name):
        assert format_name == "pdf"
        calls.append(url)
        return {"url": url, "content_type": "application/pdf", "body": make_pdf()}

    monkeypatch.setattr(materials, "fetch_transport", fetch)
    register(client, "CacheReader")
    doc = client.post(CLOUD + "/prepare").json()["document"]
    assert client.put(CLOUD + "/progress", json={"version": doc["version"], "page": 2, "offset": .8}).is_success
    assert client.post(READER + "/cloud/2307.08691/prepare").json()["document"]["format"] == "pdf"
    assert client.get(doc["pdf_url"]).status_code == 404
    recovered = client.post(CLOUD + "/prepare").json()
    assert recovered["document"]["version"] == doc["version"]
    assert recovered["progress"] == {"page": 2, "offset": .8}
    assert len(calls) == 3
