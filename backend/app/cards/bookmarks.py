"""手动卡片无采集书目时，以独立引用支持收藏与文献导出。"""

import json
import re

from ..db import connect
from .models import reject


def standalone_id(value):
    return re.fullmatch(r"card-[0-9a-f]{32}", value) is not None


def bookmark(db, user_id, card_id, saved):
    # 收藏的是独立卡片，不把隐私或正文塞进公共书目表。
    if saved:
        if not db.execute("""
            SELECT 1 FROM paper_cards WHERE id=? AND status='published' AND linked_id IS NULL
        """, (card_id,)).fetchone():
            reject("card_not_found", 404)
        db.execute("""
            INSERT INTO card_bookmarks(user_id, card_id)
            VALUES (?,?)
            ON CONFLICT(user_id,card_id) DO NOTHING
        """, (user_id, card_id))
    else:
        db.execute("DELETE FROM card_bookmarks WHERE user_id=? AND card_id=?", (user_id, card_id))


def records(path, user_id, requested=None):
    """只展示仍在发布的独立条目。已下架的收藏引用保留，重新发布后恢复。"""
    with connect(path) as db:
        rows = db.execute("""
            SELECT c.id,c.content,strftime('%Y-%m-%dT%H:%M:%SZ',b.updated_at,'unixepoch') AS saved_at
            FROM paper_cards c
            LEFT JOIN card_bookmarks b ON b.card_id=c.id AND b.user_id=?
            WHERE c.linked_id IS NULL AND c.status='published' AND (? OR b.card_id IS NOT NULL)
            ORDER BY b.updated_at DESC
        """, (user_id, requested is not None)).fetchall()
    result = []
    for row in rows:
        if requested is not None and row["id"] not in requested:
            continue
        data = json.loads(row["content"])
        result.append({
            "id": row["id"], "title": data["title_en"] or data["title_zh"], "title_zh": data["title_zh"],
            "url": data["url"], "year": data["year"], "venue": data["venue"], "tags": data["tags"],
            "authors": [], "author_list_complete": False, "source": "PaperLoom", "arxiv_id": "",
            "summary_zh": "", "summary_en": "", "published_at": "", "saved_at": row["saved_at"],
            "saved": bool(row["saved_at"]), "note": "", "topic": "", "topic_label_zh": "",
            "topic_label_en": "", "abstract": "", "pdf_url": "", "cover_style": "", "reading_scope": "",
        })
    return result
