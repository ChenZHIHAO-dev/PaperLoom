"""读取论文并合并当前用户状态，再按来源版本叠加人工阅读卡。

书目数据、用户笔记和阅读卡各有保存位置，此层组装返回给页面的数据。
"""

import json
from pathlib import Path

from ..db import connect
from .presentation import present_papers
from .enrichment import with_publication_records
from .identity import resolve_id, native_bibliographies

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
    papers = [{**json.loads(row["data"]), "saved": bool(row["saved"]), "note": row["note"]} for row in rows]
    return with_acquisition_sources(path,present_papers(apply_reading_cards(with_publication_records(path, papers))))


def list_saved_papers(path: Path, user_id: int) -> list[dict]:
    """读取当前账户实际收藏的云端条目，跳过完整公共目录。"""
    with connect(path) as db:
        rows = db.execute("""
            SELECT p.data, l.note FROM library l JOIN papers p ON p.id=l.paper_id
            WHERE l.user_id=? AND l.saved=1 ORDER BY p.rowid
        """, (user_id,)).fetchall()
    papers = [{**json.loads(row["data"]), "saved": True, "note": row["note"]} for row in rows]
    return with_acquisition_sources(path, present_papers(apply_reading_cards(with_publication_records(path, papers))))


def get_paper(path: Path, paper_id: str, user_id: int | None = None) -> dict | None:
    """按稳定 ID 查询单篇论文；不存在返回 None，私人状态只取指定用户。"""
    with connect(path) as db:
        paper_id=resolve_id(db,paper_id)
        row = db.execute("""
            SELECT p.data, COALESCE(l.saved,0) AS saved, COALESCE(l.note,'') AS note
            FROM papers p LEFT JOIN library l ON l.paper_id=p.id AND l.user_id=? WHERE p.id=?
        """, (user_id, paper_id)).fetchone()
    papers = [{**json.loads(row["data"]), "saved": bool(row["saved"]), "note": row["note"]}] if row else []
    return with_acquisition_sources(path,present_papers(apply_reading_cards(with_publication_records(path, papers))))[0] if papers else None


def with_acquisition_sources(path,papers):
    """批量投影原始采集渠道，不公开私人归档或网络请求参数。"""
    from ..sources.adapters import SOURCES
    indexed=native_bibliographies(path,[paper['id'] for paper in papers])
    for paper in papers:
        unique={}
        for entry in indexed.get(paper['id'],[]):
            native=entry['data']
            identifier=entry['source_id']
            source=SOURCES.get(identifier,{})
            value={'source_id':identifier,'native_id':entry['native_id'],
                   'url':native.get('source_url') or native.get('url') or '',
                   'channel':native.get('fetch_channel') or source.get('kind',''),
                   'name':source.get('name') or native.get('source') or identifier}
            unique[(value['source_id'],value['native_id'])]=value
        paper['canonical_id']=paper['id']
        paper['acquisition_sources']=list(unique.values())
    return papers
