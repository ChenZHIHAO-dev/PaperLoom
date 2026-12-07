"""跨来源身份只使用合成克隆，验证事务、旧链接和私人内容的无损保留。"""

import json
import sqlite3

import pytest

from app.db import connect, initialize as initialize_database
from app.papers import identity
from app.settings import Settings


TITLE = "Fixture cross source identity for efficient robot planning"
AUTHORS = ["Alice Example", "Bob Researcher"]


def paper(paper_id, **extra):
    return {"id": paper_id, "title": TITLE, "authors": AUTHORS, "arxiv_id": "", "doi": "",
            "source": "Fixture source", "published_at": "2025-06-01", "year": 2025,
            "tags": [], "abstract": "", "bibliography_only": True, **extra}


@pytest.fixture
def catalog(tmp_path):
    path = tmp_path / "identity.sqlite3"
    initialize_database(Settings(path, "fixture-identity-admin", "fixture-identity-password"))
    with connect(path) as db:
        db.execute("DELETE FROM papers")
        db.execute("INSERT INTO users(username,password_hash) VALUES('fixture-second-user','not-a-real-password-hash')")
        for sql in (
            "CREATE TABLE source_items(source_id TEXT,paper_id TEXT REFERENCES papers(id),PRIMARY KEY(source_id,paper_id))",
            "CREATE TABLE source_versions(paper_id TEXT REFERENCES papers(id),source_version TEXT,data TEXT,seen_at TEXT,PRIMARY KEY(paper_id,source_version))",
            """CREATE TABLE publication_records(paper_id TEXT PRIMARY KEY REFERENCES papers(id) ON DELETE CASCADE,
                data TEXT,checked_at TEXT,next_check_at REAL,fingerprint TEXT,error TEXT)""",
        ):
            db.execute(sql)
    return path


def insert(path, *papers):
    with connect(path) as db:
        db.executemany("INSERT INTO papers VALUES(?,?)", [(value["id"], json.dumps(value)) for value in papers])


def rows(path, table):
    with connect(path) as db:
        return [dict(row) for row in db.execute("SELECT * FROM " + table)]


@pytest.mark.parametrize("left,right,reason", [
    ({"doi": "https://doi.org/10.1234/FIXTURE"}, {"doi": "doi:10.1234/fixture"}, "compatible_doi"),
    ({"arxiv_id": "https://arxiv.org/abs/2309.06180v2"}, {"arxiv_id": "2309.06180v5"}, "compatible_arxiv"),
    ({"arxiv_id": "cs.LG/9901001v1"}, {"arxiv_id": "cs.lg/9901001v2"}, "compatible_arxiv"),
    ({"title": TITLE + ":"}, {}, "exact_title_and_authors"),
    ({"doi": "10.1234/a"}, {"doi": "10.1234/b"}, None),
    ({"arxiv_id": "2309.06180"}, {"arxiv_id": "2309.06181"}, None),
    ({"doi": "10.1234/a", "arxiv_id": "2309.06180"}, {"doi": "10.1234/a", "arxiv_id": "2309.06181"}, None),
    ({"authors": []}, {"authors": []}, None),
    ({"authors": ["A. Smith"]}, {"authors": ["A. Smith"]}, None),
    ({"authors": ["Alice Example"]}, {"authors": ["Alice Example", "Unrelated Person"]}, None),
    ({"title": "A Survey of Large Language Models"}, {"title": "A Survey of Large Language Models"}, None),
    ({"title": "Editorial"}, {"title": "Editorial"}, None),
    ({"doi": "10.1234/a"}, {"doi": "10.1234/a", "authors": ["Unrelated Person"]}, None),
])
def test_identity_rules_are_conservative_and_normalize_only_supported_ids(left, right, reason):
    assert identity.match_reason(paper("left", **left), paper("right", **right)) == reason


def test_title_match_needs_complete_compatible_author_evidence():
    assert identity.match_reason(paper("left", authors=["Alice Example"]), paper("right", authors=["Alice Example"])) == "exact_title_and_authors"
    assert identity.match_reason(paper("left"), paper("right", authors=["Alice Example", "Different Person"])) is None
    assert identity.match_reason(paper("left", doi="10.1234/shared", authors=[]), paper("right", doi="10.1234/shared")) == "compatible_doi"
    assert identity.match_reason(paper("left", doi="10.1234/shared"), paper("right", title="Unrelated title", doi="10.1234/shared", authors=[])) is None


def test_shared_doi_and_authors_cannot_join_unrelated_titles_but_minor_edits_are_compatible():
    left = paper("left", doi="10.1234/shared")
    assert identity.match_reason(left, paper("right", doi="10.1234/shared", title="Unrelated molecular biology mechanisms in plant cells")) is None
    assert identity.match_reason(left, paper("right", doi="10.1234/shared", title=TITLE + ":")) == "compatible_doi"
    assert identity.match_reason(left, paper("right", doi="10.1234/shared", title=TITLE + " at scale")) == "compatible_doi"
    assert identity.match_reason(paper("left", arxiv_id="2309.06180"),
        paper("right", arxiv_id="2309.06180v3", title="A revised title for the same explicit arXiv version family")) == "compatible_arxiv"


def test_merge_preserves_private_notes_source_bibliographies_versions_and_publications(catalog):
    primary = paper("2309.06180", arxiv_id="2309.06180", source="arXiv", doi="10.1234/shared",
                    import_source="arxiv", source_version="2309.06180v2", tags=["cs.RO"],
                    field_provenance={"title": {"source_id": "arxiv", "version": "v2"}})
    formal = paper("crossref-fixture", doi="10.1234/shared", source="Fixture journal", venue="Fixture Robotics Journal",
                   publication_type="journal-article", source_version="crossref-metadata", import_source="crossref",
                   abstract="A synthetic public abstract.", tags=["Robotics"], published_at="2026-01-01",
                   field_provenance={"abstract": {"source_id": "crossref"}})
    insert(catalog, primary, formal)
    with connect(catalog) as db:
        db.executemany("INSERT INTO library(user_id,paper_id,saved,note,updated_at) VALUES(?,?,?,?,?)", [
            (1, primary["id"], 0, "Original private note A\nKeep exact spacing  ", 100),
            (1, formal["id"], 1, "Original private note B\n第二条完整笔记", 200),
            (2, formal["id"], 0, "Second user's private-only note", 150),
        ])
        db.executemany("INSERT INTO source_items VALUES(?,?)", [
            ("arxiv", primary["id"]), ("crossref", primary["id"]), ("crossref", formal["id"]), ("ieee", formal["id"])])
        for paper_id in (primary["id"], formal["id"]):
            db.execute("INSERT INTO source_versions VALUES(?,?,?,?)", (paper_id, "same-version-label", json.dumps({"native": paper_id}), "fixture-time"))
            record = {"status": "verified", "doi": "10.1234/shared", "venue": "Fixture Robotics Journal",
                      "evidence": [{"provider": paper_id, "url": "https://example.org/fixture"}]}
            db.execute("INSERT INTO publication_records VALUES(?,?,?,?,?,?)", (paper_id, json.dumps(record), "fixture-time", 99, "fixture-fingerprint", None))
        db.execute("INSERT INTO source_versions VALUES(?,?,?,?)", (formal["id"], "formal-v2", json.dumps({"native": "second-version"}), "fixture-time"))
    report = identity.deduplicate(catalog)
    assert report["before"] == 2 and report["after"] == 1 and report["merged"] == 1
    assert report["groups"][0]["canonical_id"] == primary["id"]
    assert identity.resolve_id(catalog, formal["id"]) == primary["id"]
    assert identity.resolve_id(catalog, "unknown") == "unknown"
    remaining = json.loads(rows(catalog, "papers")[0]["data"])
    assert remaining["id"] == primary["id"] and remaining["source"] == "arXiv"
    assert remaining["published_at"] == "2025-06-01" and remaining["venue"] == "Fixture Robotics Journal"
    assert remaining["abstract"] == formal["abstract"] and not remaining["bibliography_only"]
    assert remaining["field_provenance"]["title"] == primary["field_provenance"]["title"]
    assert remaining["field_provenance"]["abstract"] == formal["field_provenance"]["abstract"]
    private = {row["user_id"]: row for row in rows(catalog, "library")}
    assert private[1]["saved"] == 1 and private[1]["updated_at"] == 200
    assert "Original private note A\nKeep exact spacing  " in private[1]["note"]
    assert "Original private note B\n第二条完整笔记" in private[1]["note"]
    assert primary["id"] in private[1]["note"] and formal["id"] in private[1]["note"]
    assert private[2]["saved"] == 0 and private[2]["note"] == "Second user's private-only note"
    assert all(row["paper_id"] == primary["id"] for row in private.values())
    assert {(row["source_id"], row["paper_id"]) for row in rows(catalog, "source_items")} == {
        ("arxiv", primary["id"]), ("crossref", primary["id"]), ("ieee", primary["id"])}
    assert len(rows(catalog, "source_versions")) == 2
    publication = json.loads(rows(catalog, "publication_records")[0]["data"])
    assert {entry["provider"] for entry in publication["evidence"]} == {primary["id"], formal["id"]}
    archive = rows(catalog, "paper_identity_archive")
    assert {row["kind"] for row in archive} == {"library", "source_version", "publication"}
    assert len([row for row in archive if row["kind"] == "source_version"]) == 3
    native = identity.native_records(catalog, formal["id"])
    assert primary in native and formal in native
    assert "private note" not in json.dumps(native)
    grouped = identity.native_bibliographies(catalog, [formal["id"]])
    assert set(grouped) == {primary["id"]}
    assert any(entry["source_id"] == "crossref" and entry["native_id"] == formal["id"] and entry["data"] == formal
               for entry in grouped[primary["id"]])
    assert "private note" not in json.dumps(grouped)
    assert json.loads(rows(catalog, "paper_aliases")[0]["data"]) == formal
    with connect(catalog) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("SELECT COUNT(DISTINCT paper_id) FROM source_items").fetchone()[0] == 1
    assert identity.deduplicate(catalog)["merged"] == 0


def test_dry_run_rolls_back_every_schema_and_data_change(catalog):
    insert(catalog, paper("first"), paper("second"))
    before = rows(catalog, "papers")
    report = identity.deduplicate(catalog, dry_run=True)
    assert report["merged"] == 1 and report["after"] == 1 and report["dry_run"]
    assert rows(catalog, "papers") == before
    with connect(catalog) as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='paper_aliases'").fetchone()
    assert "private" not in json.dumps(report)


def test_conflicting_identity_bridge_stays_ambiguous_without_partial_merge(catalog):
    insert(catalog, paper("doi-a", doi="10.1234/a"), paper("weak-bridge"), paper("doi-b", doi="10.1234/b"))
    report = identity.deduplicate(catalog)
    assert report["merged"] == 0 and report["after"] == 3
    assert report["ambiguous"] == [{"ids": ["doi-a", "doi-b", "weak-bridge"], "reason": "incompatible_identity_bridge"}]
    assert not rows(catalog, "paper_aliases")


def test_generic_titles_missing_authors_and_contradictory_publication_ids_stay_separate(catalog):
    insert(catalog, paper("generic-a", title="A Survey of Large Language Models"), paper("generic-b", title="A Survey of Large Language Models"),
           paper("authorless-a", authors=[]), paper("authorless-b", authors=[]),
           paper("strong-a", title=TITLE + " unique", doi="10.1234/same"), paper("strong-b", title=TITLE + " unique", doi="10.1234/same"))
    with connect(catalog) as db:
        db.execute("INSERT INTO publication_records VALUES(?,?,?,?,?,?)", (
            "strong-a", json.dumps({"status": "verified", "doi": "10.1234/contradiction"}), "fixture-time", 0, "fixture", None))
    assert identity.deduplicate(catalog)["merged"] == 0
    assert len(rows(catalog, "papers")) == 6


def test_new_ingest_routes_to_existing_identity_and_registers_native_alias(catalog):
    primary = paper("2309.06180", arxiv_id="2309.06180", doi="10.1234/shared", source="arXiv", import_source="arxiv")
    incoming = paper("ieee-fixture-id", doi="https://doi.org/10.1234/SHARED", venue="Fixture Conference",
                     publication_type="proceedings-article", import_source="ieee_xplore", abstract="Fixture abstract.")
    insert(catalog, primary)
    identity.initialize(catalog)
    native_copy = json.loads(json.dumps(incoming))
    with connect(catalog) as db:
        routed = identity.route_ingest(db, incoming, {"id": "ieee_xplore"})
        assert routed["id"] == primary["id"] and routed["source"] == "arXiv"
        assert routed["published_at"] == primary["published_at"] and routed["venue"] == incoming["venue"]
        db.execute("UPDATE papers SET data=? WHERE id=?", (json.dumps(routed), routed["id"]))
        identity.record_ingest(db, incoming, {"id": "ieee_xplore"}, canonical_id=routed["id"])
        assert identity.resolve_id(db, incoming["id"]) == primary["id"]
    assert incoming == native_copy
    assert len(rows(catalog, "papers")) == 1
    assert incoming in identity.native_records(catalog, primary["id"])
    with connect(catalog) as db:
        assert identity.route_ingest(db, incoming)["id"] == primary["id"]
        with pytest.raises(ValueError, match="conflicts"):
            identity.route_ingest(db, {**incoming, "doi": "10.1234/unrelated"})


def test_multiple_candidate_ingest_does_not_choose_an_arbitrary_identity(catalog):
    insert(catalog, paper("first", doi="10.1234/a"), paper("second", doi="10.1234/b"))
    identity.initialize(catalog)
    incoming = paper("ambiguous-third")
    with connect(catalog) as db:
        assert identity.route_ingest(db, incoming) == incoming
    assert not rows(catalog, "paper_aliases")


def test_preferred_canonical_is_stable_after_new_private_record_arrives(catalog):
    insert(catalog, paper("old-first"), paper("old-second"))
    assert identity.deduplicate(catalog)["groups"][0]["canonical_id"] == "old-first"
    insert(catalog, paper("new-with-note"))
    with connect(catalog) as db:
        db.execute("INSERT INTO library(user_id,paper_id,saved,note,updated_at) VALUES(1,'new-with-note',1,'New private note',100)")
    assert identity.deduplicate(catalog)["groups"][0]["canonical_id"] == "old-first"
    assert identity.resolve_id(catalog, "old-second") == identity.resolve_id(catalog, "new-with-note") == "old-first"
    assert rows(catalog, "library")[0]["note"] == "New private note"


def test_notes_outrank_arxiv_when_no_existing_alias_target(catalog):
    insert(catalog, paper("formal-with-note"), paper("2309.06180", arxiv_id="2309.06180"))
    with connect(catalog) as db:
        db.execute("INSERT INTO library(user_id,paper_id,saved,note,updated_at) VALUES(1,'formal-with-note',1,'Keep my stable URL',100)")
    assert identity.deduplicate(catalog)["groups"][0]["canonical_id"] == "formal-with-note"


def test_failure_rolls_back_all_partial_merges_and_private_edits(catalog):
    insert(catalog, paper("first"), paper("second"))
    identity.initialize(catalog)
    with connect(catalog) as db:
        db.execute("INSERT INTO library(user_id,paper_id,saved,note,updated_at) VALUES(1,'second',1,'Must remain on original ID',100)")
        db.execute("CREATE TABLE fixture_unregistered_child(paper_id TEXT REFERENCES papers(id))")
        db.executemany("INSERT INTO fixture_unregistered_child VALUES(?)", [("first",), ("second",)])
    original_papers, original_library = rows(catalog, "papers"), rows(catalog, "library")
    with pytest.raises(sqlite3.IntegrityError):
        identity.deduplicate(catalog)
    assert rows(catalog, "papers") == original_papers and rows(catalog, "library") == original_library
    assert not rows(catalog, "paper_aliases") and not rows(catalog, "paper_identity_bibliographies")
    with connect(catalog) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_native_lookup_before_migration_and_no_private_projection(catalog):
    original = paper("unmigrated", saved=True, note="Private legacy spill")
    insert(catalog, original)
    assert identity.resolve_id(catalog, "unmigrated") == "unmigrated"
    native = identity.native_records(catalog)
    assert len(native) == 1 and "note" not in native[0] and "saved" not in native[0]
    assert identity.native_records(catalog, "missing-id") == []
