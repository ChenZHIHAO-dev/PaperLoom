"""Leaf-direction compatibility tests use isolated synthetic metadata only."""

import hashlib
import json

from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.settings import Settings
from app.sources.config import IngestionConfig
from app.topics.catalog import (PROFILES, TOPICS, TOPIC_RULES_VERSION, categories_for_topics,
                                classify_paper, matches_research_topics, public_topic_ids)


def test_new_configs_expand_legacy_parent_and_derive_native_categories_for_every_source():
    for source in ("arxiv", "usenix_osdi25", "icml2025", "aaai2025", "crossref", "ieee_xplore"):
        config = IngestionConfig(sources=[source], research_topics=["embodied", "moe"], categories=["cs.DC"])
        assert config.sources == [source]  # A direction never adds a compulsory acquisition platform.
        assert set(config.research_topics) == {*PROFILES, "moe"}
        assert config.categories == categories_for_topics(config.research_topics)
        assert "embodied" not in config.research_topics
    assert len(IngestionConfig(research_topics=["embodied", *[item["id"] for item in TOPICS]]).research_topics) == 14


def test_frozen_config_keeps_original_parent_categories_and_old_scope_key():
    raw = {"sources": ["arxiv"], "research_topics": ["embodied"], "categories": ["cs.RO"],
           "page_size": 3, "max_pages": 1}
    frozen = IngestionConfig.model_validate(raw, context={"frozen_scope": True})
    assert frozen.research_topics == ["embodied"] and frozen.categories == ["cs.RO"]
    previous = frozen.model_dump(mode="json")
    previous.pop("max_new_papers", None)  # Keep the original frozen task key.
    previous["topic_rules_version"] = "unified-partitioned-2026-12-06-v2"
    assert TOPIC_RULES_VERSION != previous["topic_rules_version"]
    assert frozen.key() == hashlib.sha256(json.dumps(previous, sort_keys=True).encode()).hexdigest()
    for key in ("sources", "page_size", "max_pages"):
        previous.pop(key)
    assert frozen.key(scope=True) == hashlib.sha256(json.dumps(previous, sort_keys=True).encode()).hexdigest()
    assert raw["research_topics"] == ["embodied"] and raw["categories"] == ["cs.RO"]
    # Broad robotics from an old frozen scope remains compatible, but a new concrete
    # direction selection does not falsely assign it to every embodied category.
    generic = {"title": "Fixture robot learning study", "tags": ["cs.RO"]}
    assert matches_research_topics(generic, frozen.research_topics)
    assert not matches_research_topics(generic, IngestionConfig.model_validate(raw).research_topics)
    assert not set(classify_paper(generic)) & set(PROFILES)


def test_legacy_custom_category_api_remains_available_when_no_directions_are_selected():
    config = IngestionConfig(categories=["cs.CV"], research_topics=[])
    assert config.categories == ["cs.CV"] and config.research_topics == []
    assert public_topic_ids(["embodied", "moe", "unknown-fixture"]) == sorted([*PROFILES, "moe"])


def test_new_frozen_job_retains_its_persisted_rule_revision():
    original=IngestionConfig(sources=['arxiv'],research_topics=['inference'])
    restored=IngestionConfig.model_validate(original.model_dump(),context={
        'frozen_scope':True,'topic_rules_version':TOPIC_RULES_VERSION})
    assert restored.key()==original.key() and restored.key(scope=True)==original.key(scope=True)
    legacy=IngestionConfig.model_validate(original.model_dump(),context={'frozen_scope':True})
    assert legacy.key()!=original.key()


def test_legacy_stored_preferences_are_projected_without_rewriting_private_settings(tmp_path):
    settings = Settings(tmp_path / "preferences.sqlite3", "fixture-scope-admin", "fixture-scope-password")
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/v1/auth/login", json={"username": "fixture-scope-admin",
            "password": "fixture-scope-password"}).status_code == 200
        with connect(settings.database_path) as db:
            user = db.execute("SELECT id FROM users WHERE username=?", ("fixture-scope-admin",)).fetchone()[0]
            original = json.dumps(["embodied", "moe"])
            db.execute("INSERT INTO preferences VALUES(?,?)", (user, original))
        actual = client.get("/api/v1/topics/preferences").json()["topics"]
        assert actual == sorted([*PROFILES, "moe"])
        with connect(settings.database_path) as db:
            assert db.execute("SELECT topics FROM preferences WHERE user_id=?", (user,)).fetchone()[0] == original
        assert "embodied" not in {item["id"] for item in client.get("/api/v1/topics").json()}
