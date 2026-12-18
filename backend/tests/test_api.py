from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.auth.reset_password import reset_administrator
from app.main import create_app
from app.security import hash_password, verify_password
from app.settings import Settings, get_settings


@pytest.fixture
def settings(tmp_path):
    return Settings(database_path=tmp_path / "test.sqlite3", admin_username="test-admin", admin_password="test-only-password", allowed_origins=("http://localhost:5173",))


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        yield client


def sign_in(client, username="test-admin", password="test-only-password"):
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return response


def test_public_catalogue_and_curated_feed(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"
    papers = client.get("/api/v1/papers").json()
    assert papers["total"] == 14
    assert all(paper["url"] == f"https://arxiv.org/abs/{paper['arxiv_id']}" for paper in papers["items"])
    assert all(paper["abstract_is_excerpt"] for paper in papers["items"])
    paged = next(paper for paper in papers["items"] if paper["id"] == "2309.06180")
    assert paged["reading_scope"] == "source_grounded_excerpt"
    assert paged["conditions"]["hardware"] and paged["reading_sources"]
    assert all(source["url"].startswith("https://arxiv.org/pdf/") and source["pdf_page"] > 0 for source in paged["reading_sources"])
    assert all(paper["reading_scope"] == "editorial_demo" for paper in papers["items"] if paper["id"] != "2309.06180")
    assert all(not paper["saved"] and not paper["note"] for paper in papers["items"])
    moe = client.get("/api/v1/feed?topic=moe").json()
    # 统一分类允许同一论文同时命中多个方向；主展示标签不必等于当前筛选项。
    assert moe["items"] and all("moe" in paper["topic_ids"] for paper in moe["items"])
    recent = client.get("/api/v1/feed?sort=latest").json()["items"]
    assert [paper["published_at"] for paper in recent] == sorted((paper["published_at"] for paper in recent), reverse=True)


def test_search_supports_id_chinese_and_empty_results(client):
    assert client.get("/api/v1/search", params={"q": "2309.06180"}).json()["total"] == 1
    assert client.get("/api/v1/search", params={"q": "激活", "topic": "quantization"}).json()["total"] >= 1
    assert client.get("/api/v1/search", params={"q": "no-such-paper-unique"}).json()["total"] == 0
    assert client.get("/api/v1/search", params={"q": "'; DROP TABLE papers;--"}).json()["total"] == 0
    assert client.get("/api/v1/papers/not-a-paper").status_code == 404


def test_login_cookie_logout_and_secret_storage(client, settings):
    assert client.get("/api/v1/auth/me").json()["user"] is None
    assert client.post("/api/v1/auth/login", json={"username": "test-admin", "password": "wrong"}).status_code == 401
    response = sign_in(client)
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=lax" in response.headers["set-cookie"]
    assert client.get("/api/v1/auth/me").json()["user"]["username"] == "test-admin"
    with connect(settings.database_path) as db:
        password = db.execute("SELECT password_hash FROM users").fetchone()[0]
        token_hash = db.execute("SELECT token_hash FROM sessions").fetchone()[0]
    assert settings.admin_password not in password
    assert client.cookies.get("paperloom_session") != token_hash
    client.post("/api/v1/auth/logout")
    assert client.get("/api/v1/auth/me").json()["user"] is None
    assert client.put("/api/v1/library/2309.06180", json={"saved": True}).status_code == 401


def register(client, username="NewReader", password="test-reader-2026", **fields):
    return client.post("/api/v1/auth/register", json={"username": username, "password": password, **fields})


def test_registration_open_creates_only_reader_and_signs_in(client, settings):
    assert client.get("/api/v1/auth/me").json() == {"user": None, "registration_open": True}
    assert client.get("/api/v1/health").json()["registration_open"] is True
    response = register(client)
    assert response.status_code == 201
    user = response.json()["user"]
    assert user == {"id": 2, "username": "NewReader", "role": "reader"}
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=lax" in response.headers["set-cookie"]
    assert client.get("/api/v1/auth/me").json()["user"] == user
    assert client.get("/api/v1/sources/schedule").status_code == 403
    assert client.post("/api/v1/sources/refresh").status_code == 403
    config = client.get("/api/v1/analysis/manage/config").json()["config"]
    assert not config["api_base_url"]
    with connect(settings.database_path) as db:
        reader = db.execute("SELECT password_hash,role FROM users WHERE id=?", (user["id"],)).fetchone()
        assert reader["role"] == "reader"
        assert "test-reader-2026" not in reader["password_hash"]
        assert verify_password("test-reader-2026", reader["password_hash"])
    client.post("/api/v1/auth/logout")
    assert sign_in(client, "newreader", "test-reader-2026").json()["user"] == user


def test_registration_closed_status_and_existing_login(settings):
    with TestClient(create_app(replace(settings, registration_open=False))) as client:
        assert client.get("/api/v1/auth/me").json()["registration_open"] is False
        assert client.get("/api/v1/health").json()["registration_open"] is False
        assert register(client).json()["detail"]["code"] == "registration_closed"
        assert sign_in(client).json()["registration_open"] is False
    with connect(settings.database_path) as db:
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_registration_duplicate_validation_and_origin(client, settings):
    cases = [
        ({"username": "a"}, 422, "invalid_username"),
        ({"username": "-bad"}, 422, "invalid_username"),
        ({"password": "short"}, 422, "weak_password"),
        ({"password": "        "}, 422, "weak_password"),
        ({"password": "x" * 129}, 422, "weak_password"),
        ({"role": "admin"}, 422, "invalid_registration_request"),
        ({"username": "TEST-ADMIN"}, 409, "username_taken"),
    ]
    for fields, status, code in cases:
        response = register(client, **fields)
        assert response.status_code == status
        assert response.json()["detail"]["code"] == code
        assert "test-reader-2026" not in response.text
        assert "set-cookie" not in response.headers
    response = client.post("/api/v1/auth/register", json={"username": "OriginBlocked", "password": "test-reader-2026"},
                           headers={"Origin": "https://unrelated.invalid"})
    assert response.status_code == 403
    with connect(settings.database_path) as db:
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_registration_case_variants_cannot_be_created_concurrently(client, settings):
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda name: register(client, username=name), ("ConcurrentReader", "concurrentreader")))
    assert sorted(response.status_code for response in results) == [201, 409]
    with connect(settings.database_path) as db:
        assert db.execute("SELECT COUNT(*) FROM users WHERE username='ConcurrentReader' COLLATE NOCASE").fetchone()[0] == 1


def test_registration_rate_limit_is_separate_and_bounded(client):
    for index in range(5):
        assert register(client, username=f"limited-{index}").status_code == 201
    limited = register(client, username="limited-extra")
    assert limited.status_code == 429
    assert limited.json()["detail"]["code"] == "registration_rate_limited"
    assert limited.headers["retry-after"] == "60"
    assert sign_in(client).json()["user"]["role"] == "admin"


def test_registration_secure_cookie(settings):
    with TestClient(create_app(replace(settings, cookie_secure=True)), base_url="https://testserver") as client:
        response = register(client)
        assert response.status_code == 201
        assert "Secure" in response.headers["set-cookie"]
        assert client.get("/api/v1/auth/me").json()["user"]["role"] == "reader"


def test_bookmarks_notes_persist_after_restart(client, settings):
    sign_in(client)
    paper_id = "2309.06180"
    client.put(f"/api/v1/library/{paper_id}", json={"saved": True})
    client.put(f"/api/v1/library/{paper_id}", json={"saved": True})
    client.patch(f"/api/v1/library/{paper_id}/note", json={"note": "Check cache fragmentation in the original paper."})
    assert client.get("/api/v1/library").json()["total"] == 1
    with TestClient(create_app(settings)) as restarted:
        sign_in(restarted)
        saved = restarted.get("/api/v1/library").json()["items"][0]
        assert saved["id"] == paper_id and saved["note"].startswith("Check cache")
        restarted.put(f"/api/v1/library/{paper_id}", json={"saved": False})
        assert restarted.get("/api/v1/library").json()["total"] == 0
        updated = restarted.patch(f"/api/v1/library/{paper_id}/note", json={"note": "A note also saves this paper."})
        assert updated.json()["saved"] is True
        assert restarted.get("/api/v1/library").json()["total"] == 1


def test_private_notes_are_isolated_between_users_and_guests(client, settings):
    sign_in(client)
    client.patch("/api/v1/library/2309.06180/note", json={"note": "private-note-marker"})
    with connect(settings.database_path) as db:
        db.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)", ("second-user", hash_password("second-test-password"), "reader"))
    with TestClient(create_app(settings)) as second:
        sign_in(second, "second-user", "second-test-password")
        assert second.get("/api/v1/library").json()["total"] == 0
        detail = second.get("/api/v1/papers/2309.06180").json()
        assert detail["note"] == "" and not detail["saved"]
    client.post("/api/v1/auth/logout")
    assert client.get("/api/v1/papers/2309.06180").json()["note"] == ""


def test_exports_are_authenticated_and_source_backed(client):
    assert client.get("/api/v1/export?ids=2309.06180").status_code == 401
    sign_in(client)
    assert client.get("/api/v1/export").status_code == 400
    bib = client.get("/api/v1/export?format=bibtex&ids=2309.06180")
    assert bib.status_code == 200 and 'filename="paperloom-library.bib"' in bib.headers["content-disposition"]
    assert "PagedAttention" in bib.text and "2309.06180" in bib.text and "Woosuk Kwon" in bib.text
    partial = client.get("/api/v1/export?format=bibtex&ids=2505.09388").text
    assert "and others" in partial
    ris = client.get("/api/v1/export?format=ris&ids=2309.06180").text
    assert "TY  - GEN" in ris and "TI  - Efficient Memory" in ris and "ER  - " in ris
    assert client.get("/api/v1/export?format=unknown&ids=2309.06180").status_code == 422


def test_origins_validation_and_missing_config(client, monkeypatch):
    body = {"username": "test-admin", "password": "test-only-password"}
    assert client.post("/api/v1/auth/login", json=body, headers={"Origin": "https://unrelated.invalid"}).status_code == 403
    assert client.post("/api/v1/auth/login", json=body, headers={"Origin": "http://localhost:5173"}).status_code == 200
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    with pytest.raises(RuntimeError, match="ADMIN_PASSWORD"):
        get_settings()


def test_preferences_expiry_and_deadlines_state(client, settings):
    sign_in(client)
    assert client.put("/api/v1/topics/preferences", json={"topics": ["moe", "unknown", "moe"]}).json() == {"topics": ["moe"]}
    assert client.get("/api/v1/topics/preferences").json() == {"topics": ["moe"]}
    venues = client.get("/api/v1/deadlines").json()["items"]
    assert venues and all(venue["ccf_field_id"] == "ai" and venue["ccf_rank"] in {"A", "B"} and venue["status"] == "upcoming" for venue in venues)
    assert all(venue["website"].startswith("https://") for venue in venues)
    assert all(event["source_url"].startswith("https://") and event["confirmed"] for venue in venues for event in venue.get("events", []))
    with connect(settings.database_path) as db:
        db.execute("UPDATE sessions SET expires_at=0")
    assert client.get("/api/v1/library").status_code == 401
    assert client.get("/api/v1/no-such-route").status_code == 404


def test_password_changes_are_explicit_and_revoke_sessions(client, settings):
    sign_in(client)
    changed = replace(settings, admin_password="rotated-test-password")
    with TestClient(create_app(changed)) as restarted:
        # Bootstrap keeps the previously stored password.
        assert restarted.post("/api/v1/auth/login", json={"username": "test-admin", "password": changed.admin_password}).status_code == 401
    reset_administrator(changed)
    assert client.get("/api/v1/auth/me").json()["user"] is None
    sign_in(client, password=changed.admin_password)


def test_admin_reset_cannot_change_a_registered_reader(client, settings):
    assert register(client).status_code == 201
    with pytest.raises(RuntimeError, match="not an administrator"):
        reset_administrator(replace(settings, admin_username="NewReader", admin_password="replacement-password"))
    assert sign_in(client, "NewReader", "test-reader-2026").json()["user"]["role"] == "reader"
