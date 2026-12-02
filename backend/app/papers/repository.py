"""读取论文并合并当前用户状态，再按来源版本叠加人工阅读卡。

书目数据、用户笔记和阅读卡各有保存位置，此层组装返回给页面的数据。
"""

import json
from pathlib import Path

from ..db import connect

READING_CARDS = Path(__file__).with_name("reading_cards.json")


def apply_reading_cards(papers: list[dict]) -> list[dict]:
    """按论文 ID 叠加允许的阅读字段，书目和数据库记录保持原样。

    卡片指定来源版本时须匹配；不匹配则标记 version_mismatch，供后续核对。
    """
    try:
        cards = json.loads(READING_CARDS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return papers
    if not isinstance(cards, dict):
        return papers
    # 只允许阅读字段覆盖，避免卡片改写导入来源的题名、作者和版本。
    allowed = {"reading", "reading_scope", "reading_sources", "evaluation", "conditions", "analysis_material_scope", "reading_status", "review_scope_zh", "review_scope_en", "reviewed_at"}
    for paper in papers:
        card = cards.get(paper["id"])
        if not isinstance(card, dict):
            continue
        # PDF 页码和实验解释对应特定版本；更换版本后应重新核对材料。
        expected = card.get("expected_source_version")
        if expected and expected != paper.get("source_version"):
            paper["reading_status"] = "version_mismatch"
            continue
        for key in allowed & card.keys():
            paper[key] = card[key]
    return papers


def list_papers(path: Path, user_id: int | None = None) -> list[dict]:
    """读取公共论文，并仅合并 user_id 对应的收藏和笔记。

    user_id 为 None 时关联不到私人记录，返回默认未收藏与空笔记。
    """
    with connect(path) as db:
        rows = db.execute("""
            SELECT p.data, COALESCE(l.saved,0) AS saved, COALESCE(l.note,'') AS note
            FROM papers p LEFT JOIN library l ON l.paper_id=p.id AND l.user_id=?
            ORDER BY p.rowid
        """, (user_id,)).fetchall()
    return apply_reading_cards([{**json.loads(row["data"]), "saved": bool(row["saved"]), "note": row["note"]} for row in rows])


def get_paper(path: Path, paper_id: str, user_id: int | None = None) -> dict | None:
    """按稳定 ID 查询单篇论文；不存在返回 None，私人状态只取指定用户。"""
    with connect(path) as db:
        row = db.execute("""
            SELECT p.data, COALESCE(l.saved,0) AS saved, COALESCE(l.note,'') AS note
            FROM papers p LEFT JOIN library l ON l.paper_id=p.id AND l.user_id=? WHERE p.id=?
        """, (user_id, paper_id)).fetchone()
    return apply_reading_cards([{**json.loads(row["data"]), "saved": bool(row["saved"]), "note": row["note"]}])[0] if row else None
