from concurrent.futures import ThreadPoolExecutor
import io
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.main import create_app
from app.settings import Settings
from app.library import local_papers

API="/api/v1"
LIB=API+"/library"
PAPER="2309.06180"


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path/"catalog.sqlite3","administrator","isolated-admin-password")


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as app:
        yield app


def pdf(title="Vision-based robot learning", password=None):
    writer=PdfWriter()
    writer.add_blank_page(width=320,height=480)
    writer.add_metadata({"/Title":title,"/Author":"Example Author","/CreationDate":"D:19950101"})
    if password:
        writer.encrypt(password)
    result=io.BytesIO()
    writer.write(result)
    return result.getvalue()


def register(client, username):
    response=client.post(API+"/auth/register",json={"username":username,"password":"fixture-owner-password"})
    assert response.status_code==201
    return response.json()["user"]


def upload(client, contents=None, filename="本地实验.pdf", mime="application/pdf"):
    return client.post(LIB+"/local",content=contents if contents is not None else pdf(),
                       headers={"X-Filename":quote(filename,safe=""),"Content-Type":mime})


def test_local_cloud_union_notes_and_pagination(client):
    register(client,"PaperOwner")
    assert client.put(f"{LIB}/{PAPER}",json={"saved":True}).is_success
    first=upload(client)
    assert first.status_code==201
    item=first.json()["item"]
    assert item["year"] is None and item["pages"]==1
    assert item["authors"]==["Example Author"] and item["filename"]=="本地实验.pdf"
    assert client.get(LIB).json()["total"]==1
    combined=client.get(LIB+"/collection").json()
    assert combined["total"]==2 and {"cloud","local"}=={p["kind"] for p in combined["items"]}
    assert combined["counts"]=={"all":2,"cloud":1,"local":1,"notes":0}
    assert client.get(LIB+"/collection",params={"source":"local","q":"vision learning"}).json()["total"]==1
    page=client.get(LIB+"/collection",params={"limit":1}).json()
    assert page["has_more"] and page["next_offset"]==1
    next_page=client.get(LIB+"/collection",params={"offset":1,"limit":1}).json()
    assert not next_page["has_more"] and page["items"][0]["id"]!=next_page["items"][0]["id"]
    assert client.get(API+"/papers/"+item["id"]).status_code==404
    assert all(p["id"]!=item["id"] for p in client.get(API+"/feed").json()["items"])
    updated=client.patch(LIB+"/local/"+item["id"],json={"title":"本地论文","note":"实验要点"})
    assert updated.is_success and updated.json()["title"]=="本地论文"
    assert client.get(LIB+"/collection",params={"filter":"notes","q":"实验"}).json()["total"]==1
    download=client.get(item["pdf_url"])
    assert download.content==pdf()
    assert "attachment" in download.headers["content-disposition"]
    assert quote("本地实验.pdf",safe="") in download.headers["content-disposition"]
    assert "no-store" in download.headers["cache-control"]
    assert client.get(API+"/export?format=bibtex").is_success


def test_cloud_collection_only_shows_bookmarks_even_with_legacy_catalog_flag(client):
    register(client, "LibraryReader")
    url = LIB + "/collection"
    legacy = {"source": "cloud", "catalog": "true"}
    assert client.get(url, params=legacy).json()["total"] == 0
    assert client.put(f"{LIB}/{PAPER}", json={"saved": True}).is_success
    cloud = client.get(url, params={"source": "cloud"}).json()
    assert [item["id"] for item in cloud["items"]] == [PAPER]
    assert client.get(url, params=legacy).json() == cloud
    assert client.put(f"{LIB}/{PAPER}", json={"saved": False}).is_success
    assert client.get(url, params=legacy).json()["total"] == 0
    assert client.get(API + "/papers/" + PAPER).is_success


def test_owner_isolation_and_delete_persistence(client,settings):
    owner=register(client,"OwnerUser")
    item=upload(client).json()["item"]
    identifier=item["id"]
    with TestClient(create_app(settings)) as other:
        assert other.get(LIB+"/collection").status_code==401
        register(other,"OtherUser")
        assert other.get(LIB+"/collection").json()["total"]==0
        assert other.get(item["pdf_url"]).status_code==404
        assert other.patch(LIB+"/local/"+identifier,json={"note":"foreign"}).status_code==404
        assert other.delete(LIB+"/local/"+identifier).status_code==404
        other_item=upload(other).json()["item"]
        assert other_item["id"]!=identifier
    with TestClient(create_app(settings)) as restart:
        assert restart.post(API+"/auth/login",json={"username":owner["username"],"password":"fixture-owner-password"}).is_success
        assert restart.get(LIB+"/collection").json()["items"][0]["id"]==identifier
        assert restart.delete(LIB+"/local/"+identifier).status_code==204
        assert restart.get(item["pdf_url"]).status_code==404
        assert restart.get(LIB+"/collection").json()["total"]==0


def test_pdf_validation_quota_and_corrupt_contents(client,monkeypatch):
    register(client,"UploaderUser")
    results=[
        (upload(client, b"no pdf"),415,"local_pdf_unsupported"),
        (upload(client, pdf(),filename="wrong.zip"),415,"local_pdf_unsupported"),
        (upload(client, b"%PDF-incomplete"),422,"local_pdf_invalid"),
        (upload(client, pdf(password="test-password")),422,"local_pdf_encrypted"),
    ]
    for result,status,code in results:
        assert result.status_code==status
        assert result.json()["detail"]["code"]==code
    monkeypatch.setattr(local_papers,"MAX_PDF_BYTES",64)
    assert upload(client).status_code==413
    monkeypatch.setattr(local_papers,"MAX_PDF_BYTES",20*1024*1024)
    monkeypatch.setattr(local_papers,"MAX_OWNER_BYTES",64)
    assert upload(client).json()["detail"]["code"]=="local_library_quota"
    assert client.get(LIB+"/collection").json()["total"]==0


def test_concurrent_identical_uploads_dedupe_and_keep_notes(client):
    register(client,"DuplicateKeeper")
    raw=pdf()
    with ThreadPoolExecutor(max_workers=2) as executor:
        jobs=list(executor.map(lambda name:upload(client,raw,name),["a.pdf","b.pdf"]))
    assert sorted(resp.status_code for resp in jobs)==[200,201]
    assert len({resp.json()["item"]["id"] for resp in jobs})==1
    item=jobs[0].json()["item"]
    client.patch(LIB+"/local/"+item["id"],json={"note":"keep this note"})
    duplicate=upload(client,raw,"renamed.pdf")
    assert duplicate.status_code==200 and duplicate.json()["duplicate"]
    assert duplicate.json()["item"]["note"]=="keep this note"
