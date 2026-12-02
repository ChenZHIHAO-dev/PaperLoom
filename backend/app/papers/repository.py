import json
from pathlib import Path

from ..db import connect

READING_CARDS = Path(__file__).with_name("reading_cards.json")


def apply_reading_cards(papers: list[dict]) -> list[dict]:
    """Apply curated cards without changing imported bibliographic metadata."""
    try:
        cards = json.loads(READING_CARDS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return papers
    if not isinstance(cards, dict):
        return papers
    allowed = {"reading", "reading_scope", "reading_sources", "evaluation", "conditions", "analysis_material_scope", "reading_status", "review_scope_zh", "review_scope_en", "reviewed_at"}
    for paper in papers:
        card = cards.get(paper["id"])
        if not isinstance(card, dict):
            continue
        expected = card.get("expected_source_version")
        if expected and expected != paper.get("source_version"):
            paper["reading_status"] = "version_mismatch"
            continue
        for key in allowed & card.keys():
            paper[key] = card[key]
    return papers


def list_papers(path: Path, user_id: int | None = None) -> list[dict]:
    with connect(path) as db:
        rows = db.execute("""
            SELECT p.data, COALESCE(l.saved,0) AS saved, COALESCE(l.note,'') AS note
            FROM papers p LEFT JOIN library l ON l.paper_id=p.id AND l.user_id=?
            ORDER BY p.rowid
        """, (user_id,)).fetchall()
    return apply_reading_cards([{**json.loads(row["data"]), "saved": bool(row["saved"]), "note": row["note"]} for row in rows])


def get_paper(path: Path, paper_id: str, user_id: int | None = None) -> dict | None:
    with connect(path) as db:
        row = db.execute("""
            SELECT p.data, COALESCE(l.saved,0) AS saved, COALESCE(l.note,'') AS note
            FROM papers p LEFT JOIN library l ON l.paper_id=p.id AND l.user_id=? WHERE p.id=?
        """, (user_id, paper_id)).fetchone()
    return apply_reading_cards([{**json.loads(row["data"]), "saved": bool(row["saved"]), "note": row["note"]}])[0] if row else None
