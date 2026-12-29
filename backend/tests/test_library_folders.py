import io

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.main import create_app
from app.settings import Settings

LIB = "/api/v1/library"
FOLDERS = LIB + "/folders"
PAPER = "2309.06180"


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path/"test.sqlite3", "admin", "test-admin-local-only")


def register(client, username):
    response = client.post("/api/v1/auth/register", json={"username": username, "password": "fixture-reader-pass"})
    assert response.status_code == 201


def move(client, folder, paper=PAPER, kind="cloud"):
    return client.put(FOLDERS + "/assignment", json={"folder_id": folder, "kind": kind, "paper_id": paper})


def test_tree_persistence_search_and_cleanup(settings):
    with TestClient(create_app(settings)) as client:
        register(client, "owner1")
        parent = client.post(FOLDERS, json={"name": "Infra"}).json()["id"]
        child = client.post(FOLDERS, json={"name": "MoE", "parent_id": parent}).json()["id"]
        assert client.post(FOLDERS, json={"name": " moe ", "parent_id": parent}).status_code == 409
        assert client.patch(FOLDERS + "/" + parent, json={"name": "Systems"}).is_success
        assert client.delete(FOLDERS + "/" + parent).status_code == 409
        assert move(client, child).status_code == 404
        client.patch(f"{LIB}/{PAPER}/note", json={"note": "scheduling"})
        assert move(client, child).status_code == 204
        pdf = PdfWriter()
        pdf.add_blank_page(width=160, height=200)
        data = io.BytesIO()
        pdf.write(data)
        local_id = client.post(LIB + "/local", content=data.getvalue(), headers={
            "Content-Type": "application/pdf", "X-Filename": "notes.pdf",
        }).json()["item"]["id"]
        assert move(client, parent, local_id, "local").status_code == 204
        page = client.get(LIB + "/collection", params={"folder": parent, "limit": 1}).json()
        assert page["total"] == 2 and page["has_more"]
        assert client.get(LIB + "/collection?folder=unfiled").json()["total"] == 0

    with TestClient(create_app(settings)) as client:
        client.post("/api/v1/auth/login", json={"username": "owner1", "password": "fixture-reader-pass"})
        page = client.get(LIB + "/collection", params={"folder": parent, "q": "scheduling"}).json()
        assert page["total"] == 1 and page["items"][0]["folder_id"] == child
        assert client.delete(FOLDERS + "/" + child).status_code == 409
        assert move(client, None).status_code == 204
        assert client.get(LIB + "/collection?folder=unfiled").json()["items"][0]["paper"]["note"] == "scheduling"
        assert move(client, child).status_code == 204
        assert client.put(f"{LIB}/{PAPER}", json={"saved": False}).is_success
        assert client.delete(FOLDERS + "/" + child).status_code == 204
        assert client.delete(f"{LIB}/local/{local_id}").status_code == 204
        assert client.delete(FOLDERS + "/" + parent).status_code == 204


def test_owner_and_guest_boundaries(settings):
    with TestClient(create_app(settings)) as a, TestClient(create_app(settings)) as b:
        register(a, "owner2")
        folder = a.post(FOLDERS, json={"name": "Private"}).json()["id"]
        assert move(b, folder).status_code == 401
        register(b, "reader2")
        assert b.get(LIB + "/collection").json()["folders"] == []
        assert b.get(LIB + "/collection", params={"folder": folder}).status_code == 404
        assert b.post(FOLDERS, json={"name": "Hidden", "parent_id": folder}).status_code == 404
        assert b.delete(FOLDERS + "/" + folder).status_code == 404
        assert b.patch(FOLDERS + "/" + folder, json={"name": "Hijack"}).status_code == 404
        b.put(f"{LIB}/{PAPER}", json={"saved": True})
        assert move(b, folder).status_code == 404
        assert b.post(FOLDERS, json={"name": "Public"}, headers={"X-PaperLoom-Owner": "0"}).status_code == 401
