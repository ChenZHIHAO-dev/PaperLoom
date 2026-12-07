"""Unified topic fixtures are synthetic metadata, never research evidence."""

from urllib.parse import parse_qs, urlsplit

import pytest

from app.sources.config import IngestionConfig
from app.sources.ingestion import arxiv_url, filter_reason
from app.sources.platforms import PLATFORM_SOURCES, platform_request
from app.topics.catalog import TOPICS, BASE_TOPICS, classify_paper, arxiv_topic_scopes


@pytest.mark.parametrize("identifier,title", [
    ("inference", "Fixture Speculative Decoding for Efficient Inference"),
    ("moe", "Fixture Expert Parallelism for Mixture-of-Experts"),
    ("systems", "Fixture GPU Scheduling in Distributed Systems"),
    ("reasoning", "Fixture Reinforcement Learning for Language Model Reasoning"),
    ("quantization", "Fixture Post-Training Quantization of Neural Networks"),
    ("architecture", "Fixture Linear Attention and State-Space Models"),
])
def test_existing_six_directions_have_actual_rules_and_presets(identifier, title):
    topic = next(topic for topic in TOPICS if topic["id"] == identifier)
    assert topic["acquisition_preset"]["categories"] and topic["acquisition_preset"]["keywords"]
    assert identifier in classify_paper({"title": title})
    config = IngestionConfig(sources=["crossref"], research_topics=[identifier])
    assert config.sources == ["crossref"]
    job = {"window_start": "2026-11-01T00:00:00+00:00", "window_end": "2026-11-30T23:59:59+00:00"}
    assert filter_reason({"title": title}, config, job) is None
    assert filter_reason({"title": "Fixture unrelated botany review", "topic": identifier}, config, job) == "research_topic_not_matched"
    query = parse_qs(urlsplit(arxiv_url(config, job, 0)).query)["search_query"][0]
    assert "all:" in query and "cat:" in query


def test_all_fourteen_topics_can_be_selected_and_categories_union_preserves_robotics():
    config = IngestionConfig(research_topics=[topic["id"] for topic in TOPICS])
    assert len(config.research_topics) == 14 and "embodied" not in config.research_topics
    assert {"cs.RO", "cs.CV", "cs.AI", "cs.LG", "cs.DC"} <= set(config.categories)
    assert len(config.categories) <= 10


def test_common_rules_are_or_and_manual_keywords_remain_additional_conditions():
    config = IngestionConfig(sources=["icml2025"], research_topics=["quantization", "embodied_vla"], keywords=["fixture"], exclude_keywords=["exclude"])
    assert filter_reason({"title": "Fixture VLA for robot control"}, config, {}) is None
    assert filter_reason({"title": "Fixture post-training quantization"}, config, {}) is None
    assert filter_reason({"title": "Fixture exclude post-training quantization"}, config, {}) == "excluded_keyword"
    assert filter_reason({"title": "Post-training quantization"}, config, {}) == "keyword_not_matched"


def test_ieee_topic_mapping_is_boolean_and_uses_insertion_dates_not_arxiv_categories():
    config = IngestionConfig(sources=["ieee_xplore"], research_topics=["moe", "embodied_vla"], page_size=17)
    cp = {"offset": 34, "window_start": "2026-11-01T12:00:00+00:00", "window_end": "2026-11-30T23:59:59+00:00"}
    source = platform_request(PLATFORM_SOURCES["ieee_xplore"], config, cp)
    query = parse_qs(urlsplit(source["url"]).query)
    assert "OR" in query["querytext"][0] and "mixture of experts" in query["querytext"][0]
    assert '"vla"' in query["querytext"][0]
    assert "cat:" not in query["querytext"][0] and "all:" not in query["querytext"][0]
    assert query["start_record"] == ["35"] and query["max_records"] == ["17"]
    assert query["start_date"] == ["20261101"] and query["end_date"] == ["20261130"]
    assert "apikey" not in source["url"]


def test_arxiv_categories_do_not_filter_other_platform_papers():
    config = IngestionConfig(sources=["crossref"], categories=["cs.DC"], research_topics=["embodied"])
    assert filter_reason({"title": "Fixture vision-language-action robot control", "tags": ["IEEE Robotics Journal"]}, config, {}) is None


def test_default_all_topics_have_bounded_native_queries_without_a_parent_scope():
    config = IngestionConfig(research_topics=[topic["id"] for topic in TOPICS])
    scopes = arxiv_topic_scopes(config.research_topics)
    assert len(scopes) == 14 and ["embodied"] not in scopes
    job = {"window_start": "2026-11-01T00:00:00+00:00", "window_end": "2026-11-30T23:59:59+00:00"}
    urls = [arxiv_url(config, job, 0, topic_scope=scope) for scope in scopes]
    assert max(len(url.encode()) for url in urls) < 6500
    assert arxiv_url(config, job, 0) == urls[0]
    assert arxiv_topic_scopes([]) == [[]] and arxiv_topic_scopes(["embodied_vla"]) == [["embodied_vla"]]
