"""高级发现筛选使用临时目录中的合成公开书目，不访问真实目录或外网。"""

import json

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.feed.filters import citation_count, publication_year, recognitions
from app.main import create_app
from app.settings import Settings


def paper(identifier, *, venue="", kind=None, year=None, **extra):
    value = {
        "id": identifier, "arxiv_id": identifier, "title": "Fixture public paper",
        "title_zh": "", "abstract": "Synthetic public fixture text.", "authors": ["Fixture Author"],
        "tags": [], "year": 2026, "venue": venue, "topic": "unclassified",
        "topic_label_zh": "待分类", "topic_label_en": "Unclassified",
        "reading_scope": "metadata_only", "reading": {}, "summary_zh": "", "summary_en": "",
        "cover_style": "attention", "source": "Fixture bibliography", "published_at": "2026-12-01",
        "url": "https://example.org/fixture", "pdf_url": "", "last_synced_at": "2026-12-01",
        "fetch_channel": "official_metadata_api", **extra,
    }
    if kind:
        value["publication_type"] = "proceedings-article" if kind == "conference" else "journal-article"
    if year is not None:
        value.update(year=year, date_kind="publication_year")
    return value


@pytest.fixture
def catalog(tmp_path):
    settings = Settings(tmp_path / "filter-fixtures.sqlite3", "filter-admin", "fixture-password")
    with TestClient(create_app(settings)) as client:
        entries = [
            paper("both", venue="ICML Fixture", kind="conference", year=2024,
                  title="Fixture efficient inference and model quantization", citation_count=150,
                  awards=["Best Paper Award"], presentation_type="Oral"),
            paper("inference", venue="ICML Fixture", kind="conference", year=2025,
                  title="Fixture efficient inference", citation_count=0, awards=[], presentation_type="poster"),
            paper("quantization", venue="Journal of Fixture", kind="journal", year=2024,
                  title="Fixture model quantization", cited_by_count=200, best_paper=True),
            paper("preprint", venue="arXiv", title="Fixture vision-language-action policy", citation_count=20),
            paper("not-a-winner", venue="ICLR Fixture", kind="conference", year=2023,
                  title="Best Paper Oral Fixture phrase", abstract="Claims a thousand citations in a fixture.",
                  citation_count=True, tags=["Best Paper", "Oral"], awards=["Best Paper Finalist"]),
            paper("unknown", venue="", year=None),
        ]
        # Several matching records beyond the first page expose pagination mistakes.
        entries += [paper(f"later-{number:03d}", venue="Journal of Fixture", kind="journal", year=2024,
                          title="Fixture model quantization", citation_count=110)
                    for number in range(65)]
        with connect(settings.database_path) as db:
            db.execute("DELETE FROM papers")
            db.executemany("INSERT INTO papers VALUES(?,?)", [(entry["id"], json.dumps(entry)) for entry in entries])
        yield client, settings


def feed(client, **params):
    response = client.get("/api/v1/feed", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def ids(result):
    return {item["id"] for item in result["items"]}


def test_any_all_topics_intersect_with_explicit_topic_before_pagination(catalog):
    client, _ = catalog
    any_result = feed(client, topics="inference,quantization", limit=100)
    assert any_result["total"] == 68
    both = feed(client, topics="inference,quantization", topics_mode="all", limit=1)
    assert both["total"] == 1 and ids(both) == {"both"}
    assert feed(client, topic="quantization", topics="inference", topics_mode="all")["total"] == 1
    assert feed(client, topic="embodied_vla", topics="inference", topics_mode="all")["total"] == 0
    # No selected directions keeps the old entire-catalog behavior in both modes.
    assert feed(client, topics_mode="all")["total"] == feed(client)["total"]


def test_venue_kind_exact_names_and_unknown_are_real_filters(catalog):
    client, _ = catalog
    conference = feed(client, venue_kind="conference")
    assert ids(conference) == {"both", "inference", "not-a-winner"}
    assert feed(client, venue_kind="journal")["total"] == 66
    assert ids(feed(client, venue_kind="unknown")) == {"preprint", "unknown"}
    assert ids(feed(client, venue="  icml   fixture  ")) == {"both", "inference"}
    response = client.get("/api/v1/feed", params=[("venue", "ICML Fixture"), ("venue", "ICLR Fixture")])
    assert response.status_code == 200 and response.json()["total"] == 3
    assert feed(client, venue="ICML")["total"] == 0  # Exact recorded venue, not a substring guess.
    assert feed(client, venue_kind="journal", venue="ICML Fixture")["total"] == 0


def test_formal_publication_year_does_not_use_preprint_or_editorial_year(catalog):
    client, settings = catalog
    # A preprint can have an associated publication year different from its record year.
    with connect(settings.database_path) as db:
        value = json.loads(db.execute("SELECT data FROM papers WHERE id='preprint'").fetchone()[0])
        value.update(venue="ICML Fixture", date_kind="submission", year=2026)
        db.execute("UPDATE papers SET data=? WHERE id='preprint'", (json.dumps(value),))
    selected = feed(client, year_from=2024, year_to=2024, limit=100)
    assert selected["total"] == 67 and "preprint" not in ids(selected)
    assert feed(client, year_from=2025)["total"] == 1
    assert feed(client, year_to=2023)["total"] == 1
    assert feed(client, year_from=2026)["total"] == 0
    assert publication_year({"year": 2024, "publication": {"status": "editorial_label", "year": 2024}}) is None
    assert publication_year({"year": 2026, "publication": {"status": "verified", "year": 2024}}) == 2024


def test_citations_unknown_zero_and_quality_groups_have_explicit_semantics(catalog):
    client, _ = catalog
    assert feed(client, min_citations=0)["total"] == 69
    zero = next(item for item in feed(client, min_citations=0)["items"] if item["id"] == "inference")
    assert zero["filter_metadata"] == {"citation_count": 0, "recognitions": []}
    unknown = next(item for item in feed(client)["items"] if item["id"] == "not-a-winner")
    assert unknown["filter_metadata"] == {"citation_count": None, "recognitions": []}
    assert feed(client, min_citations=100)["total"] == 67
    assert ids(feed(client, recognitions="best_paper", limit=100)) == {"both", "quantization"}
    assert ids(feed(client, recognitions="oral")) == {"both"}
    assert ids(feed(client, recognitions="best_paper,oral")) == {"both", "quantization"}
    assert ids(feed(client, min_citations=180, recognitions="best_paper,oral")) == {"quantization"}
    assert feed(client, min_citations=500, recognitions="oral")["total"] == 0
    assert citation_count({"citation_count": True}) is None
    assert citation_count({"citation_count": -1, "citations": ["reference"]}) is None
    assert citation_count({"citation_count": 0}) == 0
    assert recognitions({"title": "Best Paper Oral", "tags": ["Best Paper"], "note": "oral"}) == (set(), False)
    assert recognitions({"awards": ["Best Paper Finalist"], "presentation_type": "poster"}) == (set(), True)


def test_combined_filters_precede_total_sort_and_all_pages(catalog):
    client, _ = catalog
    params = {"topics": "quantization", "venue_kind": "journal", "year_from": 2024,
              "year_to": 2024, "min_citations": 100, "sort": "latest", "limit": 17}
    pages = [feed(client, offset=offset, **params) for offset in (0, 17, 34, 51)]
    assert all(page["total"] == 66 for page in pages)
    combined = [entry for page in pages for entry in page["items"]]
    assert len(combined) == len({entry["id"] for entry in combined}) == 66
    assert pages[-1]["has_more"] is False and pages[-1]["next_offset"] is None
    beyond = feed(client, offset=100, **params)
    assert beyond["total"] == 66 and beyond["items"] == []


def test_options_report_catalog_counts_and_unknown_coverage_without_private_data(catalog):
    client, settings = catalog
    before = client.get("/api/v1/feed/filters")
    assert before.status_code == 200
    value = before.json()
    assert value["total"] == 71
    assert {entry["value"]: entry["count"] for entry in value["venue_kinds"]} == {"conference": 3, "journal": 66, "unknown": 2}
    assert value["years"] == [{"value": 2025, "count": 1}, {"value": 2024, "count": 67}, {"value": 2023, "count": 1}]
    assert value["coverage"] == {"publication_year_known": 69, "publication_year_unknown": 2,
                                "citation_count_known": 69, "citation_count_unknown": 2,
                                "recognition_known": 4, "recognition_unknown": 67}
    assert value["recognitions"] == [{"value": "best_paper", "count": 2}, {"value": "oral", "count": 1}]
    client.post("/api/v1/auth/login", json={"username": "filter-admin", "password": "fixture-password"})
    user_id = client.get("/api/v1/auth/me").json()["user"]["id"]
    with connect(settings.database_path) as db:
        db.execute("INSERT INTO library(user_id,paper_id,saved,note,updated_at) VALUES(?,?,1,?,0)",
                   (user_id, "unknown", "private citation_count=999 oral"))
    after = client.get("/api/v1/feed/filters")
    assert after.json() == value and "private" not in after.text
    # Every default response still preserves personalized rows only for the session owner.
    assert next(item for item in feed(client, limit=100)["items"] if item["id"] == "unknown")["note"].startswith("private")
    client.post("/api/v1/auth/logout")
    assert all(not item["note"] for item in feed(client, limit=100)["items"])


@pytest.mark.parametrize("params", [
    {"topics_mode": "sometimes"}, {"venue_kind": "arxiv"}, {"year_from": 1700},
    {"year_to": 2300}, {"year_from": 2025, "year_to": 2024}, {"min_citations": -1},
    {"recognitions": "guessed_quality"}, {"venue": ""}, {"venue": "x" * 201},
])
def test_invalid_filter_inputs_are_rejected(catalog, params):
    client, _ = catalog
    assert client.get("/api/v1/feed", params=params).status_code == 422
