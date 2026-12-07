"""Synthetic bibliography fixtures; no tests call an upstream provider."""

import json
import sqlite3
import time

import pytest

from app.db import connect
from app.papers import enrichment as module
from app.papers.presentation import publication_info
from app.papers.repository import get_paper, list_papers


TITLE = "Fixture Efficient Robot Policy Learning"


def paper(identifier="2501.90001", **extra):
    return {"id": identifier, "arxiv_id": identifier, "title": TITLE,
            "authors": ["Alice Example", "Bob Fixture"], "year": 2025,
            "source": "arXiv", "venue": "arXiv", "topic": "architecture",
            "url": "https://arxiv.org/abs/" + identifier, **extra}


def crossref(**extra):
    return {"title": [TITLE], "author": [{"given": "Alice", "family": "Example"}, {"given": "Bob", "family": "Fixture"}],
            "DOI": "10.9999/fixture", "container-title": ["Fixture Robotics Conference"],
            "type": "proceedings-article", "published": {"date-parts": [[2026, 1, 2]]}, **extra}


def transport_with(*records):
    def transport(path, url):
        if "api.crossref.org/works/" in url:
            return {"message": records[0] if records else {}}
        if "api.crossref.org/works?" in url:
            return {"message": {"items": list(records)}}
        return {"result": {"hits": {"hit": []}}}
    return transport


@pytest.fixture
def path(tmp_path):
    value = tmp_path / "enrichment.sqlite3"
    db = sqlite3.connect(value)
    db.executescript("""
        CREATE TABLE papers(id TEXT PRIMARY KEY,data TEXT NOT NULL);
        CREATE TABLE library(user_id INTEGER,paper_id TEXT,saved INTEGER,note TEXT,PRIMARY KEY(user_id,paper_id));
        CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT);
        CREATE TABLE sessions(token_hash TEXT PRIMARY KEY,user_id INTEGER);
    """)
    db.execute("INSERT INTO papers VALUES(?,?)", ("2501.90001", json.dumps(paper())))
    db.execute("INSERT INTO users VALUES(1,'fixture-reader')")
    db.execute("INSERT INTO sessions VALUES('fixture-session',1)")
    db.execute("INSERT INTO library VALUES(1,'2501.90001',1,'Private fixture note')")
    db.commit()
    db.close()
    return value


def test_missing_publication_fields_are_enriched_by_exact_title_authors(path):
    result = module.enrich_catalog(path, transport=transport_with(crossref()))
    assert result["verified"] == result["checked"] == 1
    public = get_paper(path, "2501.90001", 1)
    assert public["source"] == "arXiv" and public["year"] == 2025
    assert public["publication"]["year"] == 2026
    assert public["publication"]["venue"] == "Fixture Robotics Conference"
    assert public["publication"]["evidence"][0]["provider"] == "Crossref"
    assert public["publication"]["method"] == "exact_title_authors"
    assert public["saved"] and public["note"] == "Private fixture note"
    assert "publication_record" not in public


def test_enrichment_preserves_original_json_ids_and_private_tables(path):
    def snapshot():
        with connect(path) as db:
            return {table: [tuple(row) for row in db.execute("SELECT * FROM " + table)]
                    for table in ("papers", "library", "users", "sessions")}
    before = snapshot()
    module.enrich_catalog(path, transport=transport_with(crossref()))
    assert snapshot() == before
    assert list_papers(path)[0]["note"] == ""


def test_reported_doi_pointing_at_other_paper_is_rejected(path):
    result = module.resolve_publication(path, paper(doi="10.9999/wrong"),
                                        transport=transport_with(crossref(title=["A completely unrelated fixture"])))
    assert result["status"] == "unknown"
    assert result["venue"] is None


def test_identical_title_with_different_authors_needs_review(path):
    result = module.resolve_publication(path, paper(), transport=transport_with(crossref(author=[{"given": "Charlie", "family": "Different"}])))
    assert result["status"] == "review_required"
    assert result["venue"] is None
    assert result["candidates"][0]["title"] == TITLE


def test_near_title_not_automatically_attached_even_with_same_authors(path):
    result = module.resolve_publication(path, paper(), transport=transport_with(crossref(title=[TITLE + " Revisited"])))
    assert result["status"] == "review_required"


@pytest.mark.parametrize("record", [crossref(type="posted-content"), crossref(**{"container-title": ["CoRR"]})])
def test_preprint_record_never_becomes_formal_publication(path, record):
    result = module.resolve_publication(path, paper(), transport=transport_with(record))
    assert result["status"] == "unknown"


def test_multiple_formal_matches_need_review(path):
    result = module.resolve_publication(path, paper(), transport=transport_with(
        crossref(), crossref(DOI="10.9999/fixture-journal", **{"container-title": ["Fixture Journal"]})))
    assert result["status"] == "review_required"
    assert len(result["candidates"]) == 2


def test_matching_tolerates_punctuation_case_and_initials(path):
    result = module.resolve_publication(path, paper(title=TITLE.upper() + ".", authors=["A. Example", "B. Fixture"]),
                                        transport=transport_with(crossref()))
    assert result["status"] == "verified"


def test_single_common_surname_is_insufficient(path):
    result = module.resolve_publication(path, paper(authors=["Alice Wang"]),
                                        transport=transport_with(crossref(author=[{"given": "Bob", "family": "Wang"}])))
    assert result["status"] == "review_required"


@pytest.mark.parametrize('left,right', [
    (['Alice Wang', 'Bob Li'], ['Charlie Wang', 'David Li']),
    (['Alice Wang', 'Bob Li'], ['Alice Wang', 'David Li']),
    (['Alice Wang', 'Bob Li'], ['Alan Wang', 'Ben Li']),
])
def test_same_title_common_surnames_do_not_verify_conflicting_names(path, left, right):
    record = crossref(author=[{'given': name.split()[0], 'family': name.split()[1]} for name in right])
    result = module.resolve_publication(path, paper(authors=left), transport=transport_with(record))
    assert result['status'] == 'review_required'
    assert result['venue'] is None
    assert module.authors_match(left, right) is False


@pytest.mark.parametrize('left,right', [
    (['A. Wang', 'B. Li'], ['Alice Wang', 'Bob Li']),
    (['Wang, Alice', 'Li, Bob'], ['Alice Wang', 'Bob Li']),
    (['Wang Alice', 'Li Bob'], ['Alice Wang', 'Bob Li']),
    (['José García', 'B. Li'], ['Jose Garcia', 'Bob Li']),
    (['Jean-Luc Picard', 'Bob Li'], ['J. L. Picard', 'B. Li']),
    (['Alice Wang', 'Bob Li'], ['Bob Li', 'Alice Wang']),
])
def test_author_initials_diacritics_and_order_remain_compatible(left, right):
    assert module.authors_match(left, right)


def test_duplicate_candidate_author_does_not_supply_two_matches():
    assert not module.authors_match(['Other Author', 'Alice Wang'], ['Alice Wang', 'Alice Wang'])


def test_dblp_fallback_links_formal_record_without_doi(path):
    def transport(path, url):
        if "crossref" in url:
            return {"message": {"items": []}}
        return {"result": {"hits": {"hit": [{"info": {
            "title": TITLE + ".", "venue": "Fixture ICML", "year": "2026", "key": "conf/fixture/Example26",
            "type": "Conference and Workshop Papers", "authors": {"author": [{"text": "Alice Example"}, {"text": "Bob Fixture"}]},
        }}]}}}
    result = module.resolve_publication(path, paper(), transport=transport)
    assert result["status"] == "verified" and result["doi"] is None
    assert result["evidence"][0]["provider"] == "DBLP"
    assert result["source_url"] == "https://dblp.org/rec/conf/fixture/Example26"


def test_explicit_dblp_arxiv_link_can_resolve_incomplete_authors(path):
    def transport(path, url):
        if "crossref" in url:
            return {"message": {"items": []}}
        return {"result": {"hits": {"hit": [{"info": {
            "title": TITLE, "venue": "Fixture Journal", "year": "2026", "key": "journals/fixture/Example26",
            "type": "Journal Articles", "ee": "https://arxiv.org/abs/2501.90001v3",
        }}]}}}
    result = module.resolve_publication(path, paper(authors=[]), transport=transport)
    assert result["status"] == "verified" and result["method"] == "explicit_arxiv_link"


def test_official_pmlr_catalog_resolves_doi_free_publication_after_dblp_failure(path):
    def transport(path, url):
        if "crossref" in url:
            return {"message": {"items": []}}
        if "dblp.org" in url:
            raise ValueError("Synthetic HTTP 202 HTML instead of JSON")
        assert url == "https://proceedings.mlr.press/v202/"
        return f'''<div class="paper"><p class="title">{TITLE}</p>
            <span class="authors">Alice Example, Bob Fixture</span>
            <a href="https://proceedings.mlr.press/v202/fixture23a.html">abs</a></div>'''
    result = module.resolve_publication(path, paper(venue="ICML 2023"), transport=transport)
    assert result["status"] == "verified" and result["year"] == 2023
    assert result["doi"] is None and result["evidence"][0]["provider"] == "PMLR"
    assert result["source_url"] == "https://proceedings.mlr.press/v202/fixture23a.html"


def test_venue_hint_is_not_itself_publication_evidence(path):
    def transport(path, url):
        return "<html>Fixture empty proceedings</html>" if "proceedings.mlr.press" in url else {}
    result = module.resolve_publication(path, paper(venue="ICML 2023"), transport=transport)
    assert result["status"] == "unknown" and result["venue"] is None
    assert module.hinted_pmlr_catalog(paper(venue="ICML 2099")) is None


def test_pmlr_title_collision_does_not_attach_and_external_links_are_ignored(path):
    def transport(path, url):
        if "proceedings.mlr.press" not in url:
            return {}
        return f'''<div class="paper"><p class="title">{TITLE}</p>
            <span class="authors">Unrelated Person</span>
            <a href="https://proceedings.mlr.press/v202/fixture23a.html">abs</a></div>
            <div class="paper"><p class="title">{TITLE}</p><span class="authors">Alice Example</span>
            <a href="https://evil.example/fixture23a.html">abs</a></div>'''
    result = module.resolve_publication(path, paper(venue="ICML 2023"), transport=transport)
    assert result["status"] == "review_required"
    assert len(result["candidates"]) == 1


def test_confirmed_pmlr_match_uses_long_cache_even_when_dblp_unavailable(path):
    with connect(path) as db:
        db.execute("UPDATE papers SET data=?", (json.dumps(paper(venue="ICML 2023")),))
    def transport(path, url):
        if "dblp.org" in url:
            raise OSError("Fixture provider outage")
        if "proceedings.mlr.press" in url:
            return f'''<div class="paper"><p class="title">{TITLE}</p><span class="authors">Alice Example</span>
            <a href="https://proceedings.mlr.press/v202/fixture23a.html">abs</a></div>'''
        return {}
    assert module.enrich_catalog(path, transport=transport)["verified"] == 1
    with connect(path) as db:
        delay = db.execute("SELECT next_check_at FROM publication_records").fetchone()[0] - time.time()
    assert 29.9 * 86400 < delay < 30.1 * 86400


def test_fresh_cache_skips_network(path):
    module.enrich_catalog(path, transport=transport_with(crossref()))
    def forbidden(*args):
        pytest.fail("Fresh publication cache must not query upstream")
    result = module.enrich_catalog(path, transport=forbidden)
    assert result["checked"] == 0 and result["skipped"] == 1
    state = module.get_enrichment_status(path)
    assert state["total"] == state["linked"] == state["checked"] == 1
    assert state["pending"] == 0 and state["running"] is False
    assert state["eligible"] == 0


def test_status_eligible_follows_cache_expiry_and_changed_identity(path):
    assert module.get_enrichment_status(path)["eligible"] == 1
    module.enrich_catalog(path, transport=transport_with())
    assert module.get_enrichment_status(path)["eligible"] == 0
    with connect(path) as db:
        db.execute("UPDATE publication_records SET next_check_at=0")
    assert module.get_enrichment_status(path)["eligible"] == 1
    with connect(path) as db:
        db.execute("UPDATE publication_records SET next_check_at=?", (time.time() + 7 * 86400,))
        db.execute("UPDATE papers SET data=?", (json.dumps(paper(doi="10.9999/new-fixture")),))
    assert module.get_enrichment_status(path)["eligible"] == 1


def test_status_counts_only_preprints_even_if_acquisition_changes(path):
    module.enrich_catalog(path, transport=transport_with(crossref()))
    with connect(path) as db:
        db.execute("UPDATE papers SET data=?", (json.dumps(paper(arxiv_id="", source="Fixture Official Proceedings")),))
    status = module.get_enrichment_status(path)
    assert status["total"] == status["linked"] == status["checked"] == status["eligible"] == 0


def test_backfill_advances_past_first_batch(path):
    with connect(path) as db:
        db.execute("INSERT INTO papers VALUES(?,?)", ("2501.90002", json.dumps(paper("2501.90002"))))
    module.enrich_catalog(path, limit=1, transport=transport_with())
    module.enrich_catalog(path, limit=1, transport=transport_with())
    with connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM publication_records").fetchone()[0] == 2


def test_provider_failure_keeps_previous_verified_match_and_uses_configured_retry(path):
    module.enrich_catalog(path, transport=transport_with(crossref()))
    def broken(*args):
        raise OSError("Fixture response might contain a private proxy string")
    result = module.enrich_catalog(path, force=True, transport=broken)
    assert result["errors"] == 1
    assert get_paper(path, "2501.90001")["publication"]["status"] == "verified"
    with connect(path) as db:
        row = db.execute("SELECT next_check_at,error FROM publication_records").fetchone()
        assert 6.9 * 86400 < row["next_check_at"] - time.time() < 7.1 * 86400
        assert "private" not in row["error"]
    assert module.get_enrichment_status(path)["running"] is False


def test_unknown_negative_cache_and_changed_metadata_recheck(path):
    module.enrich_catalog(path, transport=transport_with())
    with connect(path) as db:
        delay = db.execute("SELECT next_check_at FROM publication_records").fetchone()[0] - time.time()
        assert 6.9 * 86400 < delay < 7.1 * 86400
        updated = paper(doi="10.9999/fixture")
        db.execute("UPDATE papers SET data=?", (json.dumps(updated),))
    result = module.enrich_catalog(path, transport=transport_with(crossref()))
    assert result["verified"] == 1


def test_live_lease_blocks_duplicate_and_expired_lease_recovers(path):
    module.initialize(path)
    with connect(path) as db:
        db.execute("UPDATE publication_enrichment_state SET running_until=?,lease_token='fixture-other'", (time.time() + 100,))
    assert module.enrich_catalog(path, transport=transport_with())["busy"] is True
    with connect(path) as db:
        db.execute("UPDATE publication_enrichment_state SET running_until=?", (time.time() - 1,))
    assert module.enrich_catalog(path, transport=transport_with())["checked"] == 1


def test_provider_outage_uses_one_failure_per_host_in_batch(path):
    with connect(path) as db:
        for index in range(2, 7):
            record = paper(f"2501.9000{index}", title=TITLE + str(index))
            db.execute("INSERT INTO papers VALUES(?,?)", (record["id"], json.dumps(record)))
    calls = []
    def outage(path, url):
        calls.append(url)
        raise OSError("Fixture provider outage")
    stats = module.enrich_catalog(path, transport=outage)
    assert stats["checked"] == stats["errors"] == 6
    assert len(calls) == 2  # One Crossref and one DBLP failure, not repeated per paper.


def test_source_record_and_author_reported_compatibility(path):
    assert publication_info(paper(author_reported_publication="Fixture Journal 2026"))["status"] == "author_reported"
    assert publication_info(paper(venue="Fixture Conference", fetch_channel="official_proceedings"))["status"] == "source_record"
    assert publication_info(paper())["status"] == "unknown"
    formal = publication_info(paper(venue="Fixture Conference", fetch_channel="official_proceedings", date_kind="publication", year=2026))
    assert formal["year"] == 2026


def test_publication_year_prefers_print_date_and_not_doi_digits():
    assert module.year_from_crossref(crossref(**{"published-print": {"date-parts": [[2027]]}})) == 2027
    assert module.year_from_crossref({"DOI": "10.9999/2020"}) is None


@pytest.mark.parametrize("url", ["http://api.crossref.org/works", "https://evil.example/works", "https://api.crossref.org.evil.example/works",
                                  "https://api.crossref.org:444/works", "https://user:password@api.crossref.org/works", "https://dblp.org/private"])
def test_transport_rejects_unregistered_endpoints_before_network(url):
    with pytest.raises(ValueError):
        module.fetch_json(None, url)
