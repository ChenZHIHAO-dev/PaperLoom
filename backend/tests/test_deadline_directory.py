"""Protect the supplied CCF edition and identities independently of live date feeds."""

from collections import Counter
import json
from pathlib import Path
from urllib.parse import urlsplit


DATA = Path(__file__).resolve().parents[1] / "app" / "deadlines"


def directory():
    return json.loads((DATA / "directory.json").read_text(encoding="utf-8"))


def test_all_ccf_recommendations_survive_with_unique_ids_and_unranked_watchlist():
    rows = directory()
    ranked = [row for row in rows if row.get("ccf_rank") in {"A", "B", "C"}]
    assert len(ranked) == 681
    assert len(rows) == len({row["id"] for row in rows}) == 682
    assert Counter((row["kind"], row["ccf_rank"]) for row in ranked) == {
        ("conference", "A"): 58,
        ("conference", "B"): 132,
        ("conference", "C"): 196,
        ("journal", "A"): 37,
        ("journal", "B"): 113,
        ("journal", "C"): 145,
    }
    extra = [row for row in rows if row not in ranked]
    assert len(extra) == 1
    assert extra[0]["id"] == "mlsys"
    assert extra[0]["ccf_rank"] is None
    assert extra[0]["classification_source"] is None


def test_ai_a_and_b_sets_follow_the_2026_edition_not_old_ranks():
    ai = [row for row in directory() if row["ccf_field_id"] == "ai" and row["kind"] == "conference"]
    assert {row["name"] for row in ai if row["ccf_rank"] == "A"} == {
        "AAAI", "NeurIPS", "ACL", "CVPR", "ICCV", "ICML", "ICLR",
    }
    assert {row["name"] for row in ai if row["ccf_rank"] == "B"} == {
        "COLT", "EMNLP", "ECAI", "ECCV", "ICRA", "ICAPS", "ICCBR", "COLING",
        "KR", "UAI", "AAMAS", "PPSN", "NAACL", "IJCAI",
    }
    # Explicitly guard the two changed, frequently misremembered classifications.
    assert next(row for row in ai if row["name"] == "ICLR")["ccf_rank"] == "A"
    assert next(row for row in ai if row["name"] == "IJCAI")["ccf_rank"] == "B"


def test_shared_abbreviations_do_not_merge_different_conferences_or_journals():
    rows = directory()
    fse = [row for row in rows if row["name"] == "FSE" and row["kind"] == "conference"]
    assert {(row["full_name"], row["ccf_field_id"], row["ccf_rank"]) for row in fse} == {
        ("Fast Software Encryption", "sc", "B"),
        ("ACM International Conference on the Foundations of Software Engineering", "se", "A"),
    }
    sec = [row for row in rows if row["name"] == "SEC" and row["kind"] == "conference"]
    assert {row["full_name"] for row in sec} == {
        "ACM/IEEE Symposium on Edge Computing",
        "IFIP International Information Security Conference",
    }
    assert len({row["id"] for row in sec + fse}) == 4
    www = [row for row in rows if row["name"] == "WWW"]
    assert {(row["kind"], row["full_name"]) for row in www} == {
        ("conference", "The Web Conference"), ("journal", "World Wide Web"),
    }
    assert len({row["id"] for row in www}) == 2


def test_cross_field_recommendations_and_all_ten_field_identities_are_retained():
    rows = directory()
    assert {row["ccf_field_id"] for row in rows} == {
        "ds", "nw", "sc", "se", "db", "ct", "cg", "ai", "hi", "mx",
    }
    for field_id in {row["ccf_field_id"] for row in rows}:
        labels = {(row["ccf_field_zh"], row["ccf_field_en"]) for row in rows if row["ccf_field_id"] == field_id}
        assert len(labels) == 1
        assert all(labels.pop())
    dke = [row for row in rows if row["kind"] == "journal" and row["name"] == "DKE"]
    assert {row["ccf_field_id"] for row in dke} == {"db", "ai"}
    assert len({row["id"] for row in dke}) == 2


def test_public_bibliography_links_are_safe_and_not_confused_with_date_evidence():
    for row in directory():
        assert "events" not in row  # Classification alone must not manufacture a dated edition.
        for field in ("bibliography_url", "website", "classification_source", "name_correction_source"):
            if not row.get(field):
                continue
            parsed = urlsplit(row[field])
            assert parsed.scheme in {"http", "https"}, (row["id"], field)
            assert parsed.hostname and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            assert parsed.username is None and parsed.password is None


def test_provenance_counts_match_the_import_and_preserve_recorded_correction():
    rows = directory()
    provenance = json.loads((DATA / "data_provenance.json").read_text(encoding="utf-8"))
    ranked = [row for row in rows if row.get("ccf_rank")]
    assert provenance["source_rows"] == len(ranked) == 681
    assert provenance["directory_records"] == len(rows)
    assert provenance["counts"] == Counter(f'{row["kind"]}_{row["ccf_rank"]}' for row in ranked)
    assert provenance["verification"]["pasted_rows_match_live_table"] is True
    correction = next(row for row in rows if row["kind"] == "journal" and row["name"] == "WWW")
    assert correction["source_full_name"] == "The Web Conference"
    assert correction["name_correction_source"] == "https://dblp.org/db/journals/www/"
    assert correction["classification_source"] == "https://ccf.atom.im/"
