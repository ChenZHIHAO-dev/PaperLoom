"""OpenReview 公开主题搜索的离线回放；不联网，不使用账户或实际作者邮箱。"""

import copy
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from app.sources.openreview import (
    OPENREVIEW_SOURCES, openreview_filter_reason, openreview_request, parse_openreview_page,
)


def millis(value):
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)


def config(**values):
    return SimpleNamespace(mode="incremental", page_size=2, research_topics=[], **values)


def checkpoint(**values):
    return {"offset": 0, "query_plan": ["machine learning"], "query_index": 0, "query_offset": 0,
            "window_start": "2026-11-01T00:00:00+00:00", "window_end": "2026-11-30T23:59:59+00:00", **values}


def note(identifier="FixtureNote1", source_id="iclr2025", **values):
    source = OPENREVIEW_SOURCES[source_id]
    return {"id": identifier, "forum": identifier, "readers": ["everyone"],
            "tmdate": millis("2026-11-15T12:00:00Z"), "pdate": millis("2025-01-22T16:00:00Z"),
            "version": 2, "content": {
                "venueid": {"value": source["venue_id"]}, "venue": {"value": "Accepted by TMLR" if source_id == "tmlr" else source["venue"] + " Oral"},
                "title": {"value": "Fixture machine learning methods"}, "authors": {"value": ["First Fixture", "Second Fixture"]},
                "abstract": {"value": "This is synthetic parser-test metadata, not a real research claim."},
                "keywords": {"value": ["robot learning", "control"]},
                "pdf": {"value": "/pdf/" + "a" * 40 + ".pdf"},
                "authorids": {"value": ["fixture-private-account@example.invalid"]},
            }, "tauthor": "fixture-account@example.invalid", "signatures": ["private-signature"], **values}


def response(notes, count=None, **values):
    return json.dumps({"notes": notes, "count": len(notes) if count is None else count, **values}).encode()


@pytest.mark.parametrize("source_id,venue", [
    ("iclr2025", "ICLR.cc/2025/Conference"), ("neurips2025", "NeurIPS.cc/2025/Conference"), ("tmlr", "TMLR"),
])
def test_registered_search_queries_use_exact_accepted_venues_and_frozen_native_offsets(source_id, venue):
    cp = checkpoint(query_plan=["frozen exact topic", "second topic"], query_index=1, query_offset=4)
    saved = copy.deepcopy(cp)
    source = openreview_request(OPENREVIEW_SOURCES[source_id], config(), cp)
    parsed = urlsplit(source["url"])
    query = parse_qs(parsed.query)
    assert parsed.scheme == "https" and parsed.netloc == "api2.openreview.net" and parsed.path == "/notes/search"
    assert query["venueid"] == [venue] and query["term"] == ["second topic"]
    assert query["offset"] == ["4"] and query["limit"] == ["2"] and query["source"] == ["forum"]
    assert query["sort"] == ["tmdate:desc"] and source["cursor_request"]
    assert source["response_type"] == "json" and source["coverage"] == "accepted_topic_search"
    assert cp == saved


@pytest.mark.parametrize("source_id,kind,year", [
    ("iclr2025", "proceedings-article", 2025), ("neurips2025", "proceedings-article", 2025), ("tmlr", "journal-article", 2025),
])
def test_actual_book_fields_keep_acceptance_identity_dates_and_scrub_account_information(source_id, kind, year):
    item = note(source_id=source_id)
    page = parse_openreview_page(source_id, response([item]), config(), checkpoint())
    assert page.raw_count == 1 and page.invalid == 0 and page.checkpoint["complete"]
    paper = page.papers[0]
    assert paper["id"] == "openreview-FixtureNote1" and paper["source_record_id"] == "FixtureNote1"
    assert paper["source_version"] == "openreview-tmdate-" + str(item["tmdate"])  # schema version=2 is not a paper version
    assert paper["year"] == year and paper["publication_type"] == kind and paper["arxiv_id"] == ""
    assert paper["date_kind"] == ("acceptance" if source_id == "tmlr" else "publication_year")
    assert paper["authors"] == ["First Fixture", "Second Fixture"] and paper["author_list_complete"]
    assert paper["abstract"] == item["content"]["abstract"]["value"] and paper["reading_scope"] == "metadata_only"
    assert paper["material_status"]["pdf"] == "link_only" and paper["material_status"]["html"] == "not_fetched"
    assert paper["openreview_venueid"] == OPENREVIEW_SOURCES[source_id]["venue_id"] and paper["acceptance_verified"]
    assert paper["updated_at"].startswith("2026-11-15T12:00:00")
    if source_id == "tmlr":
        assert paper["published_at"] == "2025-01-22" and paper["published_precision"] == "day"
    else:
        assert paper["published_at"] == "2025" and paper["published_precision"] == "year"
    encoded = json.dumps(paper)
    assert "@example.invalid" not in encoded and "authorids" not in encoded and "private-signature" not in encoded


def test_nonaccepted_private_deleted_replies_and_malformed_notes_are_never_papers():
    valid = note()
    variants = []
    for target in ("ICLR.cc/2025/Conference/Rejected_Submission", "ICLR.cc/2025/Conference/Withdrawn_Submission", "ICLR.cc/2025/Conference/Submission", "Other.cc/2025/Conference"):
        value = note(identifier="Wrong" + str(len(variants)))
        value["content"]["venueid"]["value"] = target
        variants.append(value)
    variants += [note(identifier="PrivateNote", readers=["private-group"]), note(identifier="ReplyNote", forum="OtherForum", replyto="OtherForum"),
                 note(identifier="DeletedNote", ddate=millis("2026-11-01T00:00:00Z")), note(identifier="https://invalid/uri"),
                 note(identifier="MissingTime", tmdate=None)]
    config_large = SimpleNamespace(mode="incremental", page_size=100, research_topics=[])
    page = parse_openreview_page("iclr2025", response([valid, *variants]), config_large, checkpoint())
    assert [paper["source_record_id"] for paper in page.papers] == [valid["id"]]
    assert page.invalid == len(variants) and page.raw_count == len(variants) + 1
    with pytest.raises(ValueError, match="public accepted"):
        parse_openreview_page("iclr2025", response(variants), config_large, checkpoint())


def test_all_topic_pages_are_scanned_even_when_time_values_are_old_or_unsorted():
    cp = checkpoint(query_plan=["first topic", "second topic"])
    first = note(identifier="OldNote", tmdate=millis("2023-01-01T00:00:00Z"))
    newer = note(identifier="NewNote", tmdate=millis("2026-11-20T00:00:00Z"))
    page = parse_openreview_page("iclr2025", response([first, newer], count=3), config(), cp)
    assert not page.checkpoint["complete"] and page.checkpoint["query_offset"] == 2
    assert page.checkpoint["time_early_stop"] is False
    cp.update(page.checkpoint)
    last = parse_openreview_page("iclr2025", response([note(identifier="LastNote")], count=3), config(), cp)
    assert last.checkpoint["query_index"] == 1 and last.checkpoint["query_offset"] == 0 and not last.checkpoint["complete"]
    cp.update(last.checkpoint)
    empty = parse_openreview_page("iclr2025", response([], count=0), config(), cp)
    assert empty.checkpoint["complete"] and empty.checkpoint["query_index"] == 2


@pytest.mark.parametrize("body,cp", [
    (b"[]", checkpoint()), (b'{"notes":[],"count":true}', checkpoint()),
    (b'{"notes":[],"count":-1}', checkpoint()), (b'{"notes":[],"count":1}', checkpoint()),
    (response([note(), note(identifier="SecondNote")], count=1), checkpoint()),
    (response([note()], count=1, offset=1), checkpoint()),
    (response([note(), note(identifier="SecondNote"), note(identifier="ThirdNote")], count=3), checkpoint()),
])
def test_invalid_counts_offsets_and_premature_empty_pages_do_not_complete(body, cp):
    with pytest.raises(ValueError):
        parse_openreview_page("iclr2025", body, config(), cp)


def test_repeated_page_is_rejected_and_changed_total_restarts_without_claiming_completion():
    cp = checkpoint(query_offset=2, query_total=4, last_page_ids=["FixtureNote1", "SecondNote"])
    items = [note(), note(identifier="SecondNote")]
    with pytest.raises(ValueError, match="repeated"):
        parse_openreview_page("iclr2025", response(items, count=4), config(), cp)
    changed = parse_openreview_page("iclr2025", response(items, count=5), config(), cp)
    assert changed.checkpoint["query_offset"] == 0 and changed.checkpoint["query_restarts"] == 1
    assert not changed.checkpoint["complete"]
    shrank = parse_openreview_page("iclr2025", response([], count=1), config(), checkpoint(query_offset=4, query_total=5))
    assert shrank.checkpoint["query_offset"] == 0 and not shrank.checkpoint["complete"]
    with pytest.raises(ValueError, match="changed repeatedly"):
        parse_openreview_page("iclr2025", response(items, count=5), config(), {**cp, "query_restarts": 3})


def test_result_window_cap_never_becomes_a_full_search_success():
    small = SimpleNamespace(mode="incremental", page_size=1, research_topics=[])
    cp = checkpoint(query_offset=9999, query_total=10_000)
    page = parse_openreview_page("iclr2025", response([note()], count=10_000), small, cp)
    assert not page.checkpoint["complete"] and page.checkpoint["search_result_cap_reached"]
    with pytest.raises(ValueError):
        openreview_request(OPENREVIEW_SOURCES["iclr2025"], small, {**cp, **page.checkpoint})


def test_incremental_filter_uses_true_modification_time_and_fixed_conference_bootstrap_only():
    old = parse_openreview_page("iclr2025", response([note(tmdate=millis("2025-01-01T00:00:00Z"))]), config(), checkpoint()).papers[0]
    assert openreview_filter_reason(old, config(), checkpoint()) == "outside_window"
    assert openreview_filter_reason(old, config(), checkpoint(bootstrap_catalog=True)) is None
    journal = parse_openreview_page("tmlr", response([note(source_id="tmlr", tmdate=millis("2025-01-01T00:00:00Z"))]), config(), checkpoint()).papers[0]
    assert openreview_filter_reason(journal, config(), checkpoint(bootstrap_catalog=True)) == "outside_window"
    historical = SimpleNamespace(mode="backfill", page_size=2, research_topics=[])
    assert openreview_filter_reason(old, historical, checkpoint()) == "outside_window"
    assert openreview_filter_reason(old, historical, checkpoint(window_start="2025-01-01T00:00:00Z", window_end="2025-01-31T23:59:59Z")) is None
    old.pop("accepted_at")
    assert openreview_filter_reason(old, historical, checkpoint()) == "missing_publication_date"


@pytest.mark.parametrize("readers", [123, "everyone", {"everyone": True}, ["private-group"]])
def test_field_level_permission_shapes_are_not_treated_as_public(readers):
    item = note()
    item["content"]["title"]["readers"] = readers
    with pytest.raises(ValueError, match="public accepted"):
        parse_openreview_page("iclr2025", response([item]), config(), checkpoint())


@pytest.mark.parametrize("pdf", ["https://[invalid", "//unregistered.example/file.pdf", "https://openreview.net@unregistered.example/file.pdf",
                                 "https://openreview.net/pdf?id=OtherNote", "https://openreview.net:bad/pdf?id=FixtureNote1"])
def test_malformed_external_or_wrong_identity_pdf_urls_are_not_persisted(pdf):
    item = note()
    item["content"]["pdf"]["value"] = pdf
    page = parse_openreview_page("iclr2025", response([item]), config(), checkpoint())
    assert page.papers[0]["pdf_url"] == "" and page.papers[0]["material_status"]["pdf"] == "missing"


def test_missing_tmlr_acceptance_date_does_not_invent_a_publication_year():
    with pytest.raises(ValueError, match="public accepted"):
        parse_openreview_page("tmlr", response([note(source_id="tmlr", pdate=None)]), config(), checkpoint())
