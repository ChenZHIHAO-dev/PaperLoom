"""候选池使用原论文表。编辑内容、配图、个人偏好及独立卡片收藏单独保存。"""

import json
from uuid import uuid4

from ..db import connect
from ..papers.identity import resolve_id
from ..vision.storage import MAX_USER_BYTES
from .models import normalize_figure, reject

DEFAULT_TAGS = ["智能计算系统", "推理加速", "MoE 系统", "KV 与显存优化", "低比特量化", "软硬协同", "量智融合"]


def initialize(db):
    """原书目无需批量迁移。没有发布记录的论文保持候选状态。"""
    db.executescript("""
        CREATE TABLE IF NOT EXISTS paper_cards (
            id TEXT PRIMARY KEY,
            owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            linked_id TEXT,
            status TEXT NOT NULL CHECK(status IN ('draft','published','archived')),
            content TEXT NOT NULL,
            updated_at INTEGER NOT NULL,
            published_at INTEGER,
            UNIQUE(owner_id,linked_id)
        );
        CREATE INDEX IF NOT EXISTS cards_feed ON paper_cards(status,published_at DESC);
        CREATE TABLE IF NOT EXISTS card_images (
            id TEXT PRIMARY KEY, card_id TEXT NOT NULL REFERENCES paper_cards(id) ON DELETE CASCADE,
            mime TEXT NOT NULL, data BLOB NOT NULL
        );
        CREATE INDEX IF NOT EXISTS card_image_parent ON card_images(card_id);
        CREATE TABLE IF NOT EXISTS card_preferences (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            tags TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS card_bookmarks (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            card_id TEXT NOT NULL REFERENCES paper_cards(id) ON DELETE CASCADE,
            updated_at INTEGER NOT NULL DEFAULT (unixepoch()),
            PRIMARY KEY(user_id,card_id)
        );
    """)


def preferences(path, user_id, tags=None):
    with connect(path) as db:
        if tags is not None:
            db.execute("INSERT INTO card_preferences VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET tags=excluded.tags",
                       (user_id, json.dumps(tags, ensure_ascii=False)))
        row = db.execute("SELECT tags FROM card_preferences WHERE user_id=?", (user_id,)).fetchone()
    return {"tags": json.loads(row[0]) if row else DEFAULT_TAGS}


# 不把用户自编卡片塞入 papers，避免进入自动分析、采集归并和全局书目检索。
# 已关联书目使用原收藏，同一论文跨页面共享收藏状态。
_ROWS = """
    SELECT c.*, COALESCE(a.canonical_id,c.linked_id,c.id) AS paper_id,
           COALESCE(l.saved,b.card_id IS NOT NULL) AS saved
    FROM paper_cards c
    LEFT JOIN paper_aliases a ON a.alias_id=c.linked_id
    LEFT JOIN library l ON l.user_id=:uid AND l.paper_id=COALESCE(a.canonical_id,c.linked_id)
    LEFT JOIN card_bookmarks b ON b.user_id=:uid AND b.card_id=c.id
"""


def _card(row, user_id):
    return {"markdown": "", **json.loads(row["content"]), "id": row["id"], "status": row["status"],
            "paper_id": row["paper_id"], "can_edit": user_id == row["owner_id"], "saved": bool(row["saved"])}


def get_card(path, card_id, user_id):
    with connect(path) as db:
        row = db.execute(_ROWS + " WHERE c.id=:id AND (c.status='published' OR c.owner_id=:uid)",
                         {"id": card_id, "uid": user_id}).fetchone()
    return _card(row, user_id) if row else None


def _candidates(db, user_id, order):
    """未关联卡片的公开书目进入候选池，不根据其他人的草稿推断其活动。"""
    for row in db.execute("""
        SELECT p.data, l.saved FROM papers p
        LEFT JOIN library l ON l.user_id=? AND l.paper_id=p.id
        WHERE p.id NOT IN (
            SELECT COALESCE(a.canonical_id,c.linked_id) FROM paper_cards c
            LEFT JOIN paper_aliases a ON a.alias_id=c.linked_id
            WHERE c.linked_id IS NOT NULL AND (c.owner_id=? OR c.status='published')
        ) ORDER BY p.rowid
    """ + order, (user_id, user_id)):
        paper = json.loads(row["data"])
        yield {"id": paper["id"], "paper_id": paper["id"], "title_zh": paper.get("title_zh", ""),
               "title_en": paper["title"], "venue": paper.get("venue", ""), "year": paper.get("year"),
               "tags": paper.get("tags") or [], "url": paper.get("url", ""), "images": [],
               "markdown": "", "motivation": "", "method": "", "results": "", "status": "candidate",
               "saved": bool(row["saved"]), "can_edit": False}


def browse(path, user_id, scope, status, tag, q, offset, limit, *, sort="newest", paper_id=None):
    """先在当前可见范围排序及筛选，再分页。同秒记录按 rowid 打破平局。"""
    # 只拼接固定排序关键字，所有用户输入值仍用参数绑定。
    order = "ASC" if sort == "oldest" else "DESC"
    with connect(path) as db:
        if scope == "candidate":
            items = _candidates(db, user_id, order)
        else:
            params = {"uid": user_id, "status": status}
            if scope == "published":
                query = " WHERE c.status='published' ORDER BY c.published_at"
            else:
                query = " WHERE c.owner_id=:uid AND (:status IS NULL OR c.status=:status)"
                if paper_id is not None:
                    params["paper_id"] = resolve_id(db, paper_id)
                    query += " AND COALESCE(a.canonical_id,c.linked_id,c.id)=:paper_id"
                query += " ORDER BY c.updated_at"
            query += f" {order}, c.rowid {order}"
            items = (_card(row, user_id) for row in db.execute(_ROWS + query, params))
        keywords = q.casefold().split()
        selected = []
        total = 0
        for item in items:
            if tag and tag.casefold() not in (t.casefold() for t in item["tags"]):
                continue
            if keywords:
                text = " ".join([item["title_zh"], item["title_en"], item["venue"], str(item["year"] or ""),
                                 *item["tags"], item["markdown"], item["motivation"], item["method"], item["results"]]).casefold()
                if not all(word in text for word in keywords):
                    continue
            if offset <= total < offset + limit:
                selected.append(item)
            total += 1
    return {"items": selected, "total": total, "offset": offset, "limit": limit, "has_more": total > offset + limit}


def write(path, user_id, value, card_id=None):
    """图片替换与状态切换同事务。图像解码在取得 SQLite 写锁之前完成。"""
    images = [normalize_figure(src) for src in value.images]
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        old = None
        if card_id:
            old = db.execute("SELECT * FROM paper_cards WHERE id=? AND owner_id=?", (card_id, user_id)).fetchone()
            if not old:
                reject("card_not_found", 404)
        else:
            card_id = "card-" + uuid4().hex
        linked_id = resolve_id(db, old["linked_id"]) if old and old["linked_id"] else None
        if value.paper_id:
            requested = resolve_id(db, value.paper_id)
            if old and requested != (linked_id or card_id):
                reject("card_conflict", 409)
            if not old:
                if not db.execute("SELECT 1 FROM papers WHERE id=?", (requested,)).fetchone():
                    reject("card_not_found", 404)
                linked_id = requested
        if linked_id and db.execute("""
            SELECT 1 FROM paper_cards c LEFT JOIN paper_aliases a ON a.alias_id=c.linked_id
            WHERE c.owner_id=? AND COALESCE(a.canonical_id,c.linked_id)=? AND c.id!=?
        """, (user_id, linked_id, card_id)).fetchone():
            reject("card_conflict", 409)

        previous = json.loads(old["content"])["images"] if old else []
        if any(url not in previous for url in value.keep_images):
            reject("invalid_card_image")
        content = value.model_dump(exclude={"images", "keep_images", "image_order", "status", "paper_id"})
        additions = {uuid4().hex: image for image in images}
        # 先生成服务端图片地址，再按前端顺序合并新旧配图，第一张即封面。
        uploaded = {f"new:{i}": f"/api/v1/cards/{card_id}/images/{uid}" for i, uid in enumerate(additions)}
        order = value.image_order if value.image_order is not None else [*value.keep_images, *uploaded]
        content["images"] = [uploaded.get(key, key) for key in order]
        db.execute("""
            INSERT INTO paper_cards(id,owner_id,linked_id,status,content,updated_at,published_at)
            VALUES(?,?,?,?,?,unixepoch(),CASE WHEN ?='published' THEN unixepoch() END)
            ON CONFLICT(id) DO UPDATE SET status=excluded.status,content=excluded.content,
                updated_at=excluded.updated_at,published_at=CASE
                    WHEN paper_cards.status='published' AND excluded.status='published' THEN paper_cards.published_at
                    ELSE excluded.published_at END
        """, (card_id, user_id, linked_id, value.status, json.dumps(content, ensure_ascii=False), value.status))
        for src in set(previous) - set(value.keep_images):
            db.execute("DELETE FROM card_images WHERE id=? AND card_id=?", (src.rsplit("/", 1)[1], card_id))
        if additions:
            # 在同一写事务中计算替换后的用量，超限时卡片与原图一并回滚。
            used = db.execute("""
                SELECT COALESCE(sum(length(i.data)),0)
                FROM card_images i JOIN paper_cards c ON c.id=i.card_id WHERE c.owner_id=?
            """, (user_id,)).fetchone()[0]
            if used + sum(len(image["data"]) for image in images) > MAX_USER_BYTES:
                reject("card_too_large", 413)
        for uid, image in additions.items():
            db.execute("INSERT INTO card_images VALUES(?,?,?,?)", (uid, card_id, image["mime"], image["data"]))
        row = db.execute(_ROWS + " WHERE c.id=:id", {"uid": user_id, "id": card_id}).fetchone()
        return _card(row, user_id)


def image(path, user_id, card_id, image_id):
    with connect(path) as db:
        row = db.execute("""
            SELECT i.mime,i.data FROM card_images i JOIN paper_cards c ON i.card_id=c.id
            WHERE i.card_id=? AND i.id=? AND (c.status='published' OR c.owner_id=?)
        """, (card_id, image_id, user_id)).fetchone()
    if not row:
        reject("card_not_found", 404)
    return row["mime"], row["data"]
