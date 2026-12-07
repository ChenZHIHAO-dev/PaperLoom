"""分页和命中解释使用合成目录；不联网、不访问部署数据库或真实私人记录。"""

import json

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.settings import Settings


def fixture_paper(number):
    if number < 80:
        title = f"Fixture catalog entry {number}"
    elif number < 110:
        title = f"Fixture vision-language-action policy entry {number}"
    else:
        title = f"Fixture vision-language-navigation entry {number}"
    return {
        "id": f"fixture-{number:03d}", "arxiv_id": f"9901.{number:05d}",
        "title": title, "title_zh": "", "authors": ["Fixture Public Author"],
        "abstract": "Synthetic public fixture metadata.", "summary_zh": "", "summary_en": "",
        "tags": [], "year": 2026, "published_at": f"2026-11-{20 + number % 3}",
        "source": "Fixture Source", "venue": "", "topic": "unclassified",
        "topic_label_zh": "待分类", "topic_label_en": "Unclassified",
        "reading_scope": "metadata_only", "reading": {}, "cover_style": "attention",
        "url": "https://example.org/fixture", "pdf_url": "",
    }


@pytest.fixture
def catalog(tmp_path):
    settings = Settings(tmp_path / "catalog.sqlite3", "fixture-catalog-admin", "fixture-catalog-password")
    with TestClient(create_app(settings)) as client:
        with connect(settings.database_path) as db:
            db.execute("DELETE FROM papers")  # This fresh, isolated fixture replaces only bundled examples.
            db.executemany("INSERT INTO papers VALUES(?,?)", [
                (paper["id"], json.dumps(paper, ensure_ascii=False))
                for number in range(130) for paper in [fixture_paper(number)]
            ])
        yield client, settings


def replace_fields(settings, number, **fields):
    paper = {**fixture_paper(number), **fields}
    with connect(settings.database_path) as db:
        db.execute("UPDATE papers SET data=? WHERE id=?", (json.dumps(paper, ensure_ascii=False), paper["id"]))
    return paper


def result(client, endpoint="feed", **params):
    response = client.get(f"/api/v1/{endpoint}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_feed_pages_reach_the_entire_catalog_without_overlap(catalog):
    client, _ = catalog
    first = result(client)
    assert first["total"] == 130 and first["offset"] == 0 and first["limit"] == 50
    assert len(first["items"]) == 50 and first["has_more"] and first["next_offset"] == 50
    second, last = result(client, offset=50), result(client, offset=100)
    ids = [paper["id"] for page in (first, second, last) for paper in page["items"]]
    assert ids == [f"fixture-{number:03d}" for number in range(130)]
    assert len(ids) == len(set(ids)) == 130
    assert len(last["items"]) == 30 and not last["has_more"] and last["next_offset"] is None
    beyond = result(client, offset=130)
    assert beyond["items"] == [] and beyond["total"] == 130 and not beyond["has_more"]
    assert beyond["next_offset"] is None


def test_latest_paging_has_deterministic_same_day_order(catalog):
    client, settings = catalog
    replace_fields(settings, 0, published_at=None)
    replace_fields(settings, 1, published_at="")
    pages = [result(client, sort="latest", limit=23, offset=offset) for offset in range(0, 130, 23)]
    papers = [paper for page in pages for paper in page["items"]]
    assert len({paper["id"] for paper in papers}) == 130
    dates = [paper.get("published_at") or "" for paper in papers]
    assert dates == sorted(dates, reverse=True)
    for date in set(dates):
        ids = [paper["id"] for paper in papers if (paper.get("published_at") or "") == date]
        assert ids == sorted(ids, reverse=True)
    repeated = result(client, sort="latest", limit=23, offset=46)
    assert [paper["id"] for paper in repeated["items"]] == [paper["id"] for paper in pages[2]["items"]]


def test_direction_and_interest_filters_precede_paging(catalog):
    client, _ = catalog
    legacy = result(client, topic="embodied", limit=13)
    assert legacy["total"] == 50 and legacy["items"][0]["id"] == "fixture-080"
    assert all("embodied" not in paper["topic_ids"] for paper in legacy["items"])
    filtered = result(client, topics="embodied_vla", limit=13, offset=25)
    assert filtered["total"] == 30 and len(filtered["items"]) == 5
    assert filtered["items"][0]["id"] == "fixture-105" and not filtered["has_more"]
    combined = result(client, topic="embodied_navigation", topics="embodied_vla,embodied_navigation", offset=10, limit=13)
    assert combined["total"] == 20 and len(combined["items"]) == 10
    assert combined["items"][0]["id"] == "fixture-120"
    incompatible = result(client, topic="embodied_navigation", topics="embodied_vla")
    assert incompatible["total"] == 0 and incompatible["items"] == []


@pytest.mark.parametrize("endpoint,params", [
    ("feed", {"offset": -1}), ("feed", {"limit": 0}), ("feed", {"limit": 101}),
    ("search", {"offset": -1}), ("search", {"limit": 0}), ("search", {"limit": 101}),
    ("search", {"scope": "semantic"}), ("search", {"q": "x" * 301}),
])
def test_invalid_page_or_query_parameters_are_rejected(catalog, endpoint, params):
    client, _ = catalog
    assert client.get(f"/api/v1/{endpoint}", params=params).status_code == 422


def test_search_pages_report_complete_matching_totals(catalog):
    client, _ = catalog
    pages = [result(client, "search", q="fixture", scope="title", offset=offset) for offset in (0, 50, 100)]
    assert [len(page["items"]) for page in pages] == [50, 50, 30]
    assert all(page["total"] == 130 and page["scope"] == "title" for page in pages)
    ids = [paper["id"] for page in pages for paper in page["items"]]
    assert len(ids) == len(set(ids)) == 130
    assert pages[0]["next_offset"] == 50 and pages[1]["next_offset"] == 100
    assert pages[2]["next_offset"] is None and not pages[2]["has_more"]
    empty = result(client, "search", q="fixture", offset=150)
    assert empty["total"] == 130 and empty["items"] == [] and not empty["has_more"]


def test_method_name_search_explains_real_fields_without_generic_attention_expansion(catalog):
    client, settings = catalog
    replace_fields(settings, 0, title="FlashAttention fixture method")
    baseline = replace_fields(settings, 1, title="Ordinary attention fixture",
        abstract="This fixture compares against FlashAttention-4 as a baseline.")
    replace_fields(settings, 2, title="Generic attention fixture", abstract="Only attention is mentioned here.")
    replace_fields(settings, 3, title="Flash Attention separate tokens fixture")
    replace_fields(settings, 4, title="Kernel verification fixture", abstract="A fixture verifies FlashAttention-2 kernels.")
    replace_fields(settings, 5, tags=["FlashAttention"])
    replace_fields(settings, 6, authors=["Fixture FlashAttention Author"])
    replace_fields(settings, 7, summary_zh="此合成速览提到FlashAttention作为比较项。")
    replace_fields(settings, 8, title_zh="FlashAttention合成题名")
    found = result(client, "search", q="Flashattention")
    assert {paper["id"] for paper in found["items"]} == {f"fixture-{n:03d}" for n in (0, 1, 4, 5, 6, 7, 8)}
    evidence = next(paper["search_match"] for paper in found["items"] if paper["id"] == "fixture-001")
    assert evidence["fields"] == ["abstract"] and evidence["field"] == "abstract"
    assert evidence["snippet"] == baseline["abstract"] and evidence["terms"] == ["flashattention"]
    title_only = result(client, "search", q="Flashattention", scope="title")
    assert {paper["id"] for paper in title_only["items"]} == {"fixture-000", "fixture-008"}
    assert all(set(paper["search_match"]["fields"]) <= {"title", "title_zh"} for paper in title_only["items"])


def test_multi_term_search_requires_all_terms_but_allows_different_fields(catalog):
    client, settings = catalog
    replace_fields(settings, 9, title="Fixture unusual_kernel_term", abstract="Synthetic unusual_baseline_term.")
    replace_fields(settings, 10, title="Fixture unusual_kernel_term")
    found = result(client, "search", q="UNUSUAL_KERNEL_TERM unusual_baseline_term")
    assert found["total"] == 1 and found["items"][0]["id"] == "fixture-009"
    assert found["items"][0]["search_match"]["fields"] == ["title", "abstract"]
    assert result(client, "search", q="unusual_kernel_term unusual_baseline_term", scope="title")["total"] == 0
    assert result(client, "search", q="unusual_kernel_term unusual_baseline_term absent_third_term")["total"] == 0


@pytest.mark.parametrize("term,mention", [("FlashAttention", "FlashAttention"), ("strasse", "Straße"), ("x" * 300, "x" * 300)])
def test_match_excerpt_retains_source_context_and_is_bounded(catalog, term, mention):
    client, settings = catalog
    source = "Synthetic prefix. " * 60 + mention + " baseline marker. " + "Synthetic suffix. " * 60
    replace_fields(settings, 0, title="Context fixture", abstract=source)
    found = result(client, "search", q=term)
    assert found["total"] == 1
    evidence = found["items"][0]["search_match"]
    assert evidence["field"] == "abstract" and mention in evidence["snippet"]
    assert len(evidence["snippet"]) <= 362
    assert evidence["snippet"].strip("…") in source


def test_search_ignores_unindexed_english_summary_and_private_notes(catalog):
    client, settings = catalog
    replace_fields(settings, 0, summary_en="unindexed-summary-marker")
    assert result(client, "search", q="unindexed-summary-marker")["total"] == 0
    assert client.post("/api/v1/auth/login", json={
        "username": "fixture-catalog-admin", "password": "fixture-catalog-password"}).status_code == 200
    assert client.patch("/api/v1/library/fixture-000/note", json={"note": "private-unsearchable-marker"}).status_code == 200
    assert result(client, "search", q="private-unsearchable-marker")["total"] == 0
    own = result(client, "search", q="fixture", limit=1)["items"][0]
    assert own["saved"] and own["note"] == "private-unsearchable-marker"
    client.post("/api/v1/auth/logout")
    guest = result(client, "search", q="fixture", limit=1)["items"][0]
    assert not guest["saved"] and guest["note"] == ""
    assert all(not paper["saved"] and not paper["note"] for paper in result(client, limit=100)["items"])
    assert result(client, "search", q="private-unsearchable-marker")["total"] == 0


def test_empty_search_is_paged_without_fabricated_match_evidence(catalog):
    client, _ = catalog
    found = result(client, "search", q="   ")
    assert found["total"] == 130 and len(found["items"]) == 50
    assert all(paper["search_match"] == {"fields": [], "field": "", "snippet": "", "terms": []} for paper in found["items"])
    filtered = result(client, "search", q="Fixture", topic="embodied_vla", offset=25, limit=10)
    assert filtered["total"] == 30 and len(filtered["items"]) == 5
