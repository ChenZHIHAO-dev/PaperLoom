"""Embodied topic and publication-state regression checks.

Every paper below is synthetic parser/API input. These fixtures are not actual
papers, publication evidence, or search results, and never call an upstream API.
"""

import hashlib
import json
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.papers.presentation import present_papers
from app.settings import Settings
from app.sources import service
from app.sources.adapters import base_paper
from app.sources.config import IngestionConfig
from app.sources.ingestion import arxiv_url, filter_reason
from app.topics.catalog import classify_paper


LEAVES = {
    "embodied_vla", "embodied_manipulation", "embodied_navigation",
    "embodied_world_models", "embodied_policy_learning", "embodied_locomotion",
    "embodied_sim2real", "embodied_perception",
}
WINDOW = {
    "window_start": "2026-11-01T00:00:00+00:00",
    "window_end": "2026-11-30T23:59:59+00:00",
}


def paper(identifier="2611.90001", title="Fixture ordinary language model", abstract="Synthetic fixture metadata.", tags=None):
    result = base_paper(identifier, title, "2026-11-20", "arXiv", f"https://arxiv.org/abs/{identifier}")
    result.update({
        "arxiv_id": identifier, "abstract": abstract, "authors": ["Fixture Author"],
        "tags": ["cs.RO"] if tags is None else tags,
        "topic": "architecture", "topic_label_zh": "模型架构", "topic_label_en": "Architecture",
        "source_version": identifier + "v1", "updated_at": "2026-11-21T00:00:00Z",
    })
    return result


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "embodied.sqlite3", "fixture-embodied-admin", "fixture-embodied-password")


def sign_in(client):
    response = client.post("/api/v1/auth/login", json={
        "username": "fixture-embodied-admin", "password": "fixture-embodied-password",
    })
    assert response.status_code == 200


def test_topic_catalog_exposes_fourteen_directions_without_a_parent_entry(settings):
    with TestClient(create_app(settings)) as client:
        records = client.get("/api/v1/topics").json()
        by_id = {item["id"]: item for item in records}
        assert {"inference", "moe", "systems", "reasoning", "quantization", "architecture"} <= by_id.keys()
        assert LEAVES <= by_id.keys() and "embodied" not in by_id
        assert len(records) == len(by_id) == 14
        for identifier in LEAVES:
            topic = by_id[identifier]
            assert topic["label_zh"] and topic["label_en"]
            assert topic["group"] == "embodied"
            preset = topic["acquisition_preset"]
            assert preset["categories"] and preset["keywords"]
            assert all(isinstance(term, str) and term.strip() for term in preset["keywords"])
            assert topic["parent_id"] is None
        sign_in(client)
        response = client.put("/api/v1/topics/preferences", json={"topics": ["embodied_vla", "embodied", "embodied_vla", "unknown-fixture"]})
        assert response.status_code == 200
        assert set(response.json()["topics"]) == LEAVES


@pytest.mark.parametrize("identifier,title", [
    ("embodied_vla", "Fixture Vision-Language-Action Models for Robot Control"),
    ("embodied_manipulation", "Fixture Dexterous Manipulation and Bimanual Robot Grasping"),
    ("embodied_navigation", "Fixture Vision-Language Navigation in Indoor Environments"),
    ("embodied_world_models", "Fixture Robot World Models for Long-Horizon Planning"),
    ("embodied_policy_learning", "Fixture Imitation Learning and Diffusion Policy for Robot Manipulation"),
    ("embodied_locomotion", "Fixture Humanoid Locomotion with Whole-Body Control"),
    ("embodied_sim2real", "Fixture Sim-to-Real Transfer for Robot Learning"),
    ("embodied_perception", "Fixture 3D Scene Understanding for Embodied Perception"),
])
def test_embodied_rules_cover_all_eight_directions(identifier, title):
    result = classify_paper(paper(title=title))
    assert "embodied" not in result and identifier in result
    assert len(result) == len(set(result))


@pytest.mark.parametrize("title", [
    "Fixture World Models for Language Modeling and Text Generation",
    "Fixture Reinforcement Learning for Mathematical Reasoning in Language Models",
    "Fixture Imitation Learning for Text Generation",
    "Fixture Evaluation of VLAD Visual Descriptors for Image Retrieval",
])
def test_generic_ai_words_and_acronym_substrings_do_not_imply_embodied_topics(title):
    result = classify_paper(paper(title=title, tags=["cs.LG"]))
    assert "embodied" not in result
    assert not set(result) & LEAVES


def test_whole_acronyms_are_recognized_without_matching_inside_unrelated_words():
    assert "embodied_vla" in classify_paper(paper(title="Fixture VLA for Robot Control", tags=["cs.LG"]))
    assert "embodied_navigation" in classify_paper(paper(title="Fixture VLN Benchmark", tags=["cs.CV"]))
    assert "embodied_vla" not in classify_paper(paper(title="Fixture hiddenVLAword for language modeling", tags=["cs.LG"]))


def test_existing_paper_projection_excludes_parent_but_preserves_legacy_filter_links(settings):
    embodied = paper(title="Fixture Vision-Language-Action for Dexterous Manipulation", abstract="A synthetic robot policy benchmark.")
    ordinary = paper("2611.90002", "Fixture sparse language-model benchmark", tags=["cs.LG"])
    with TestClient(create_app(settings)) as client:
        with connect(settings.database_path) as db:
            for record in (embodied, ordinary):
                db.execute("INSERT INTO papers VALUES(?,?)", (record["id"], json.dumps(record)))
            original = db.execute("SELECT data FROM papers WHERE id=?", (embodied["id"],)).fetchone()[0]
        sign_in(client)
        assert client.patch(f"/api/v1/library/{embodied['id']}/note", json={"note": "Keep this private fixture note"}).status_code == 200
        detail = client.get(f"/api/v1/papers/{embodied['id']}").json()
        assert {"embodied_vla", "embodied_manipulation"} <= set(detail["topic_ids"])
        assert "embodied" not in detail["topic_ids"]
        assert detail["topic"] in LEAVES
        assert detail["saved"] and detail["note"] == "Keep this private fixture note"

        for topic in ("embodied", "embodied_vla", "embodied_manipulation"):
            response = client.get("/api/v1/feed", params={"topic": topic}).json()
            ids = [record["id"] for record in response["items"]]
            assert ids.count(embodied["id"]) == 1
            assert ordinary["id"] not in ids
            assert len(ids) == len(set(ids))
        searched = client.get("/api/v1/search", params={"q": "Fixture", "topic": "embodied"}).json()
        assert searched["total"] == 1 and searched["items"][0]["id"] == embodied["id"]
        assert client.get("/api/v1/feed", params={"topic": "embodied_navigation"}).json()["total"] == 0

        client.post("/api/v1/auth/logout")
        guest = client.get(f"/api/v1/papers/{embodied['id']}").json()
        assert guest["note"] == "" and not guest["saved"]
        assert set(guest["topic_ids"]) == set(detail["topic_ids"])
        with connect(settings.database_path) as db:
            assert db.execute("SELECT data FROM papers WHERE id=?", (embodied["id"],)).fetchone()[0] == original


def test_research_preset_is_sent_upstream_in_addition_to_category_and_date_bounds():
    config = IngestionConfig(sources=["arxiv"], categories=["cs.RO"], mode="backfill", research_topics=["embodied_vla"], date_from="2026-11-01", date_to="2026-11-30")
    query = parse_qs(urlparse(arxiv_url(config, WINDOW, 25)).query)
    text = query["search_query"][0].casefold()
    assert "cat:cs.ro" in text and "submitteddate:" in text and "and" in text
    assert "vla" in text or "vision language action" in text.replace("-", " ")
    assert query["start"] == ["25"]
    assert query["sortBy"] == ["submittedDate"]


def test_research_preset_always_derives_native_categories_from_application_directions():
    implicit = IngestionConfig(research_topics=["embodied_vla"])
    assert "cs.RO" in implicit.categories
    explicit = IngestionConfig(research_topics=["embodied_vla"], categories=["cs.CV"])
    assert set(explicit.categories) == {"cs.RO", "cs.CV", "cs.AI", "cs.LG"}


def test_interest_topic_filters_apply_before_limit_and_combine_with_single_topic(settings):
    records = [paper(f"2611.{91000 + index}", f"Fixture ordinary statistical language model {index}", tags=["cs.LG"]) for index in range(60)]
    embodied = paper("2611.92000", "Fixture Vision-Language-Action for Robot Control")
    with TestClient(create_app(settings)) as client:
        with connect(settings.database_path) as db:
            for record in [*records, embodied]:
                db.execute("INSERT INTO papers VALUES(?,?)", (record["id"], json.dumps(record)))
        filtered = client.get("/api/v1/feed", params={"topics": "embodied", "limit": 1}).json()
        assert filtered["total"] == 1
        assert [record["id"] for record in filtered["items"]] == [embodied["id"]]
        either_child = client.get("/api/v1/feed", params={"topics": "embodied_vla,embodied_navigation", "limit": 1}).json()
        assert either_child["total"] == 1 and either_child["items"][0]["id"] == embodied["id"]
        incompatible = client.get("/api/v1/feed", params={"topic": "embodied_navigation", "topics": "embodied_vla", "limit": 1}).json()
        assert incompatible["total"] == 0 and incompatible["items"] == []


def test_research_and_manual_keyword_rules_are_combined_without_broad_false_positives():
    config = IngestionConfig(sources=["arxiv"], categories=["cs.RO"], mode="backfill", research_topics=["embodied_vla"], keywords=["benchmark"], exclude_keywords=["survey"])
    accepted = paper(title="Fixture Vision-Language-Action Benchmark for Robot Control")
    assert filter_reason(accepted, config, WINDOW) is None
    assert filter_reason(paper(title="Fixture Vision-Language-Action for Robot Control"), config, WINDOW) == "keyword_not_matched"
    assert filter_reason(paper(title="Fixture Vision-Language-Action Benchmark Survey for Robot Control"), config, WINDOW) == "excluded_keyword"
    assert filter_reason(paper(title="Fixture Ordinary Robot Benchmark"), config, WINDOW) == "research_topic_not_matched"


def test_invalid_research_topics_are_rejected_and_empty_selection_preserves_legacy_keys(settings, monkeypatch):
    calls = []
    monkeypatch.setattr(service, "fetch", lambda *args: calls.append(args))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        response = client.post("/api/v1/sources/refresh", json={"sources": ["arxiv"], "research_topics": ["unknown-fixture"]})
        assert response.status_code == 422 and calls == []
        assert client.get("/api/v1/sources/status").json()["job"] is None
    config = IngestionConfig(research_topics=[], page_size=50, max_pages=3)
    previous = config.model_dump(mode="json")
    previous.pop("research_topics", None)
    previous.pop("max_new_papers", None)  # Legacy configurations did not include this optional budget.
    assert config.key() == hashlib.sha256(json.dumps(previous, sort_keys=True).encode()).hexdigest()
    for field in ("sources", "page_size", "max_pages"):
        previous.pop(field)
    assert config.key(scope=True) == hashlib.sha256(json.dumps(previous, sort_keys=True).encode()).hexdigest()


@pytest.mark.parametrize("change,expected,venue", [
    ({}, "unknown", None),
    ({"doi": "10.9999/FIXTURE.1"}, "unknown", None),
    ({"author_reported_publication": "Fixture Conference 2026 (author supplied)"}, "author_reported", "Fixture Conference 2026 (author supplied)"),
    ({"source": "PMLR", "venue": "ICML 2025", "arxiv_id": "", "fetch_channel": "official_proceedings", "import_source": "icml2025"}, "source_record", "ICML 2025"),
    ({"source": "AAAI", "venue": "AAAI 2025", "arxiv_id": "", "fetch_channel": "crossref_publisher_metadata", "import_source": "aaai2025"}, "source_record", "AAAI 2025"),
    ({"venue": "Fixture Conference 2025", "reading_scope": "editorial_demo"}, "editorial_label", "Fixture Conference 2025"),
])
def test_publication_evidence_is_separate_from_acquisition_platform(change, expected, venue):
    record = paper(tags=["cs.LG"])
    record.update(change)
    result = present_papers([record])[0]
    publication = result["publication"]
    assert publication["status"] == expected
    assert publication["venue"] == venue
    assert publication["source_url"].startswith("https://")
    assert publication["doi"] == change.get("doi")
    if expected == "unknown":
        assert result["source"] == "arXiv"  # Platform presence cannot establish rejection/non-acceptance.
