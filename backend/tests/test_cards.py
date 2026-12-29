"""卡片发布、可见范围、收藏、导出与原书目兼容。"""

import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.db import connect
from app.main import create_app
from app.settings import Settings

CARDS = "/api/v1/cards"
LIB = "/api/v1/library"
PAPER = "2309.06180"
SAMPLE = {
    "title_zh": "分块如何节省显存", "title_en": "An A&B test", "venue": "Example",
    "year": 2026, "tags": ["推理加速", "KV Cache"], "url": "https://example.org/paper",
    "motivation": "问题及证据", "method": "机制", "results": "实验条件与结果", "status": "published",
}


def png(color):
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def register(client, username):
    response = client.post("/api/v1/auth/register", json={"username": username, "password": "test-paper-card-123"})
    assert response.status_code == 201


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "test.sqlite3", "admin", "admin-fixture-password")


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as http:
        register(http, "card-owner")
        yield http


def test_legacy_candidates_and_linked_card(settings):
    with TestClient(create_app(settings)) as client:
        assert client.get(CARDS).json()["total"] == 0
        assert client.get(CARDS + "?scope=mine").status_code == 401
        assert client.get(CARDS + "?scope=candidate").status_code == 401
        assert client.post(CARDS, json=SAMPLE).status_code == 401
        register(client, "researcher")
        before = client.get(CARDS + "?scope=candidate").json()
        assert before["total"] > 0 and all(c["status"] == "candidate" for c in before["items"])
        with connect(settings.database_path) as db:
            rows = dict(db.execute("SELECT id,data FROM papers"))
        client.patch(f"{LIB}/{PAPER}/note", json={"note": "keep"})
        payload = {**SAMPLE, "paper_id": PAPER}
        creation = client.post(CARDS, json=payload)
        assert creation.status_code == 201
        card = creation.json()
        assert card["paper_id"] == PAPER and card["saved"] and card["id"] != PAPER
        assert client.post(CARDS, json=payload).status_code == 409
        assert client.get(CARDS + "?scope=candidate").json()["total"] == before["total"] - 1
        with connect(settings.database_path) as db:
            assert dict(db.execute("SELECT id,data FROM papers")) == rows
            assert db.execute("SELECT note FROM library WHERE paper_id=?", (PAPER,)).fetchone()[0] == "keep"
    with TestClient(create_app(settings)) as client:
        current = client.get(CARDS).json()["items"][0]
        assert current["id"] == card["id"] and not current["saved"] and not current["can_edit"]


def test_drafts_figures_and_visibility(client):
    data = {"title_en": SAMPLE["title_en"], "images": [png("red"), png("blue")]}
    draft = client.post(CARDS, json=data).json()
    path = f"{CARDS}/{draft['id']}"
    assert draft["status"] == "draft" and draft["can_edit"] and draft["id"] == draft["paper_id"]
    assert not client.get(CARDS).json()["items"]
    assert client.get(CARDS + "?scope=mine&status=draft").json()["total"] == 1
    old, kept = draft["images"]
    assert client.get(old).headers["content-type"] == "image/png"
    owner = dict(client.cookies)
    client.cookies.clear()
    register(client, "other-reader")
    other = dict(client.cookies)
    assert client.get(path).status_code == client.get(old).status_code == 404
    assert client.put(path, json=SAMPLE).status_code == 404
    assert client.post(CARDS, json={**SAMPLE, "keep_images": [old]}).status_code == 422
    assert client.get(CARDS + "?scope=mine").json()["total"] == 0
    client.cookies.clear()
    client.cookies.update(owner)
    updated = client.put(path, json={**SAMPLE, "keep_images": [kept], "images": [png("green")]}).json()
    assert updated["images"][0] == kept and len(updated["images"]) == 2
    assert client.get(old).status_code == 404
    client.cookies.clear()
    assert client.get(kept).status_code == 200
    assert not client.get(path).json()["can_edit"]
    client.cookies.update(other)
    assert client.put(path, json={**SAMPLE, "status": "archived"}).status_code == 404
    assert client.put(f"{LIB}/{draft['id']}", json={"saved": True}).is_success
    client.cookies.clear()
    client.cookies.update(owner)
    for status in ("archived", "draft"):
        assert client.put(path, json={**SAMPLE, "status": status, "keep_images": [kept]}).is_success
        assert client.get(CARDS).json()["total"] == 0
        client.cookies.clear()
        client.cookies.update(other)
        assert client.get(path).status_code == client.get(kept).status_code == 404
        assert client.get(LIB).json()["total"] == 0
        assert client.get("/api/v1/export?ids=" + draft["id"]).status_code == 400
        client.cookies.clear()
        client.cookies.update(owner)


def test_standalone_save_and_export(client, settings):
    card = client.post(CARDS, json=SAMPLE).json()
    cid = card["id"]
    assert not card["saved"]
    for _ in range(2):
        assert client.put(f"{LIB}/{cid}", json={"saved": True}).json()["saved"]
    assert client.get(f"{CARDS}/{cid}").json()["saved"]
    folder = client.post(LIB + "/folders", json={"name": "KV"}).json()["id"]
    move = {"kind": "cloud", "paper_id": cid, "folder_id": folder}
    assert client.put(LIB + "/folders/assignment", json=move).status_code == 204
    assert client.get(LIB + "/collection?folder=" + folder).json()["total"] == 1
    assert client.get(LIB).json()["items"][0]["id"] == cid
    assert "A\\&B" in client.get("/api/v1/export?ids=" + cid).text
    assert "TI  - An A&B test" in client.get("/api/v1/export?format=ris").text
    assert not client.put(f"{LIB}/{cid}", json={"saved": False}).json()["saved"]
    assert client.get(LIB).json()["total"] == 0
    with connect(settings.database_path) as db:
        assert not db.execute("SELECT 1 FROM papers WHERE id=?", (cid,)).fetchone()


def test_search_tags_and_preferences(client):
    for idx in range(3):
        assert client.post(CARDS, json={**SAMPLE, "title_zh": f"标题{idx}"}).status_code == 201
    page = client.get(CARDS, params={"tag": "kv cache", "q": "标题", "offset": 1, "limit": 1}).json()
    assert page["total"] == 3 and page["has_more"] and page["items"][0]["title_zh"] == "标题1"
    assert client.get(CARDS + "?tag=other").json()["total"] == 0
    prefs = CARDS + "/preferences"
    assert len(client.get(prefs).json()["tags"]) == 7
    assert client.put(prefs, json={"tags": ["MOE", "moe"]}).status_code == 422
    assert client.put(prefs, json={"tags": ["MoE"]}).is_success
    assert client.get(prefs).json()["tags"] == ["MoE"]
    client.cookies.clear()
    assert len(client.get(prefs).json()["tags"]) == 7
    assert client.put(prefs, json={"tags": ["KV"]}).status_code == 401


def test_reject_invalid_content_and_images(client):
    for invalid in ({"tags": list("abcdef")}, {"year": 0}, {"url": "javascript:void(0)"}, {"owner_id": 2},
                    {"results": " ", "method": "", "motivation": ""}, {"title_en": "a\nb"}, {"images": [png("red")] * 6},
                    {"images": ["data:image/png;base64,SGk="]}, {"images": ["https://example.org/file.jpg"]}):
        result = client.post(CARDS, json={**SAMPLE, **invalid})
        assert result.status_code == 422 and SAMPLE["title_en"] not in result.text
    assert client.post(CARDS, content=b"abc").status_code == 415
    assert client.post(CARDS, json=SAMPLE, headers={"Content-Length": "99999999"}).status_code == 413
    assert client.get(CARDS + "?scope=mine").json()["total"] == 0


def test_image_limit_rolls_back_replacement(client, monkeypatch):
    card = client.post(CARDS, json={**SAMPLE, "images": [png("red")]}).json()
    monkeypatch.setattr("app.cards.store.MAX_USER_BYTES", 1)
    path = CARDS + "/" + card["id"]
    response = client.put(path, json={**SAMPLE, "status": "draft", "images": [png("blue")]})
    assert response.status_code == 413
    assert client.get(path).json() == card
    assert client.get(card["images"][0]).status_code == 200


def test_publish_markdown_without_metadata(client):
    text = "    indented_code()\n\n# 独立正文\n\n表格  \n\n"
    payload = {"title_zh": "示例标题", "markdown": text, "status": "published"}
    for key in ("markdown", "title_zh"):
        assert client.post(CARDS, json={**payload, key: "  \n"}).status_code == 422
    card = client.post(CARDS, json=payload).json()
    assert card["markdown"] == text and card["tags"] == []
    assert client.get(CARDS, params={"q": "indented_code"}).json()["total"] == 1
    bib = client.get("/api/v1/export", params={"ids": card["id"]}).text
    ris = client.get("/api/v1/export", params={"ids": card["id"], "format": "ris"}).text
    assert "示例标题" in bib and "year =" not in bib and "url =" not in bib
    assert "示例标题" in ris and "PY  -" not in ris and "UR  -" not in ris
    assert "indented_code" not in bib + ris
    assert client.post(CARDS, json={"title_en": "Only English", "markdown": "body",
                                     "status": "published", "tags": ["tag"]}).status_code == 201


def test_order_mixed_figures(client):
    payload = {"title_zh": "配图", "markdown": "正文", "status": "published", "tags": list("abcde")}
    card = client.post(CARDS, json={**payload, "images": [png("red"), png("blue")]}).json()
    left, right = card["images"]
    path = CARDS + "/" + card["id"]
    update = {**payload, "keep_images": [left, right], "images": [png(c) for c in ("green", "yellow", "black")]}
    for order in ([], [left, left, "new:0", "new:1", "new:2"], [right, left, "new:0", "new:1", "new:3"]):
        assert client.put(path, json={**update, "image_order": order}).status_code == 422
        assert client.get(path).json() == card
    order = ["new:2", right, "new:1", left, "new:0"]
    updated = client.put(path, json={**update, "image_order": order}).json()
    assert len(updated["images"]) == 5 and updated["images"][1::2] == [right, left]
    with Image.open(io.BytesIO(client.get(updated["images"][0]).content)) as cover:
        assert cover.getpixel((0, 0))[:3] == (0, 0, 0)
    assert client.put(path, json={**payload, "keep_images": updated["images"], "images": [png("red")]}).status_code == 422


def test_cards_stable_sort_and_pagination(client, settings):
    ids = [client.post(CARDS, json={**SAMPLE, "title_zh": str(i)}).json()["id"] for i in range(4)]
    with connect(settings.database_path) as db:
        db.execute("UPDATE paper_cards SET published_at=1,updated_at=2")
    for scope in ("published", "mine", "candidate"):
        def pg(**params):
            payload = client.get(CARDS, params={"scope": scope, **params}).json()
            return [row["id"] for row in payload["items"]]
        newest = pg()
        assert pg(sort="newest") == newest
        if scope != "candidate":
            assert newest == ids[::-1]
        assert pg(sort="oldest", limit=1) + pg(sort="oldest", offset=1) == newest[::-1]
    assert client.get(CARDS, params={"sort": "unknown"}).status_code == 422


def test_my_cards_by_canonical_paper_and_status(client, settings):
    with connect(settings.database_path) as db:
        db.execute("INSERT INTO paper_aliases VALUES('old-id',?,'{}','test','now')", (PAPER,))
    for status in ("published", "draft", "archived"):
        assert client.post(CARDS, json={**SAMPLE, "status": status}).status_code == 201
    linked = client.post(CARDS, json={**SAMPLE, "paper_id": PAPER, "status": "draft"}).json()
    for pid in (PAPER, "old-id"):
        result = client.get(CARDS, params={"scope": "mine", "paper_id": pid}).json()
        assert result["items"] == [linked]
        assert client.get(CARDS, params={"scope": "mine", "paper_id": pid, "status": "archived"}).json()["total"] == 0
    client.cookies.clear()
    assert client.get(CARDS, params={"scope": "mine", "paper_id": PAPER}).status_code == 401
    register(client, "second-owner")
    for status in ("published", "draft", "archived"):
        assert client.get(CARDS, params={"scope": "mine", "status": status}).json()["total"] == 0
    assert client.get(CARDS, params={"scope": "mine", "paper_id": "old-id"}).json()["total"] == 0
    assert client.get(CARDS).json()["total"] == 1
