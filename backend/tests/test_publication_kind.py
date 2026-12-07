"""会议／期刊类型来自文献类型或明确出处；旧缓存投影不需要联网。"""

import json
import time

import pytest

from app.db import connect
from app.papers import enrichment as module
from app.papers.presentation import publication_info, publication_kind, present_papers
from app.papers.repository import get_paper
from test_publication_enrichment import path, paper, crossref, transport_with, TITLE


@pytest.mark.parametrize("source_type,expected", [
    ("proceedings-article", "conference"), ("journal-article", "journal"),
])
def test_crossref_kind_is_preserved_in_result_and_evidence(path, source_type, expected):
    stats = module.enrich_catalog(path, transport=transport_with(crossref(type=source_type)))
    assert stats["verified"] == 1
    publication = get_paper(path, "2501.90001")["publication"]
    assert publication["kind"] == expected
    assert publication["publication_type"] == source_type
    assert publication["evidence"][0]["kind"] == expected
    assert publication["evidence"][0]["type"] == source_type


@pytest.mark.parametrize("source_type,key,expected", [
    ("Journal Articles", "journals/fixture/Example26", "journal"),
    ("Conference and Workshop Papers", "conf/fixture/Example26", "conference"),
])
def test_dblp_kind_follows_record_type(path, source_type, key, expected):
    def transport(path, url):
        if "crossref" in url:
            return {}
        return {"result": {"hits": {"hit": [{"info": {
            "title": TITLE, "authors": {"author": ["Alice Example", "Bob Fixture"]},
            "venue": "Fixture Bibliography", "year": "2026", "type": source_type, "key": key,
        }}]}}}
    result = module.resolve_publication(path, paper(), transport=transport)
    assert result["status"] == "verified" and result["kind"] == expected


def test_pmlr_candidate_is_conference():
    record = module.pmlr_candidates(f'''<div class="paper"><p class="title">{TITLE}</p>
        <span class="authors">Alice Example, Bob Fixture</span>
        <a href="https://proceedings.mlr.press/v202/fixture23a.html">abs</a></div>''',
        "https://proceedings.mlr.press/v202/")[0]
    assert record["kind"] == "conference" and record["year"] == 2023


def test_ambiguous_formal_candidates_keep_distinct_kinds(path):
    result = module.resolve_publication(path, paper(), transport=transport_with(
        crossref(), crossref(type="journal-article", DOI="10.9999/journal", **{"container-title": ["Fixture Journal"]})))
    assert result["status"] == "review_required" and result["kind"] is None
    assert {candidate["kind"] for candidate in result["candidates"]} == {"conference", "journal"}
    assert all(candidate["year"] == 2026 for candidate in result["candidates"])


@pytest.mark.parametrize("venue,expected", [
    ("Proceedings of the 29th Symposium on Operating Systems Principles", "conference"),
    ("ICML 2023", "conference"), ("SOSP 2023", "conference"),
    ("Nature 2025", "journal"), ("JMLR", "journal"),
    ("IEEE Transactions on Pattern Analysis and Machine Intelligence", "journal"),
    ("Proceedings of the VLDB Endowment", "journal"),
    ("Unspecified Publication", None), ("arXiv", None), ("IEEE Micro", None),
])
def test_legacy_cache_kind_uses_only_unambiguous_venue(venue, expected):
    old = {"status": "verified", "venue": venue, "year": 2023, "doi": None,
           "source_url": "https://example.org/fixture", "evidence": []}
    public = publication_info(paper(publication_record=old))
    assert public["kind"] == expected
    assert "kind" not in old  # 对旧数据的读取投影不能偷偷改写原关联。


def test_explicit_provider_type_overrides_name_and_conflicting_evidence_stays_unknown():
    assert publication_kind(paper(), {"type": "journal-article", "venue": "Conference Reports"}) == "journal"
    assert publication_kind(paper(), {"evidence": [{"type": "journal-article"}, {"type": "proceedings-article"}]}) is None
    assert publication_kind(paper(), {"evidence": [{"provider": "PMLR"}], "venue": "ICML 2023"}) == "conference"


def test_unknown_and_author_reported_publication_do_not_infer_acceptance():
    assert publication_info(paper(doi="10.9999/2025"))["kind"] is None
    author = publication_info(paper(author_reported_publication="Submitted to ICML 2026"))
    assert author["kind"] == "conference" and author["status"] == "author_reported"
    assert publication_info(paper(author_reported_publication="Publication details pending"))["kind"] is None


def test_untyped_old_cache_is_eligible_once_then_respects_error_retry(path):
    module.initialize(path)
    old = {"status": "verified", "venue": "Fixture Bibliography", "year": 2026, "doi": None,
           "source_url": "https://example.org/fixture", "evidence": []}
    with connect(path) as db:
        db.execute("INSERT INTO publication_records VALUES(?,?,?,?,?,?)", ("2501.90001", json.dumps(old),
                   module.timestamp(), time.time()+30*86400, module.fingerprint(paper()), None))
    assert module.get_enrichment_status(path)["eligible"] == 1
    def unavailable(*args):
        raise OSError("Fixture provider unavailable")
    module.enrich_catalog(path, transport=unavailable)
    public = get_paper(path, "2501.90001")["publication"]
    assert public["status"] == "verified" and public["venue"] == old["venue"]
    assert public["kind"] is None
    assert module.get_enrichment_status(path)["eligible"] == 0
    with connect(path) as db:
        assert 6.9 * 86400 < db.execute("SELECT next_check_at FROM publication_records").fetchone()[0] - time.time() < 7.1 * 86400


def test_old_kind_repair_reuses_matching_metadata_and_leaves_original_json(path):
    module.initialize(path)
    with connect(path) as db:
        original = db.execute("SELECT data FROM papers").fetchone()[0]
        db.execute("INSERT INTO publication_records VALUES(?,?,?,?,?,?)", ("2501.90001", json.dumps({
            "status": "verified", "venue": "Fixture Bibliography", "evidence": []}), module.timestamp(),
            time.time()+30*86400, module.fingerprint(paper()), None))
    result = module.enrich_catalog(path, transport=transport_with(crossref(type="journal-article")))
    assert result["verified"] == 1
    assert get_paper(path, "2501.90001")["publication"]["kind"] == "journal"
    with connect(path) as db:
        assert db.execute("SELECT data FROM papers").fetchone()[0] == original


def test_old_embodied_parent_never_leaks_through_presentation():
    public = present_papers([paper(title="Fixture unclassified paper", abstract="", tags=[], topic="embodied",
                                  topic_label_zh="具身智能（全部）", topic_label_en="Embodied AI (all)")])[0]
    assert public["topic"] == "unclassified" and public["topic_ids"] == []
    assert public["topic_label_zh"] == "待分类"
