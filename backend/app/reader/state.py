"""服务端阅读位置、标注和原件关联均以当前会话账户为所有者。"""

import json
import time
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException

from ..db import connect
from ..papers.identity import resolve_id

MAX_ANNOTATIONS_PER_DOCUMENT = 250
MAX_ANNOTATIONS_PER_ACCOUNT = 5000


def initialize(path):
    with connect(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS reader_progress (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                kind TEXT NOT NULL,
                paper_id TEXT NOT NULL,
                version TEXT NOT NULL,
                page INTEGER NOT NULL,
                offset REAL NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY(user_id, kind, paper_id, version)
            );
            CREATE TABLE IF NOT EXISTS reader_read_status (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                kind TEXT NOT NULL,
                paper_id TEXT NOT NULL,
                is_read INTEGER NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY(user_id, kind, paper_id)
            );
            CREATE TABLE IF NOT EXISTS reader_annotations (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                kind TEXT NOT NULL,
                paper_id TEXT NOT NULL,
                version TEXT NOT NULL,
                page INTEGER NOT NULL,
                rects TEXT NOT NULL,
                quote TEXT NOT NULL,
                note TEXT NOT NULL,
                text_start INTEGER,
                text_end INTEGER,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS reader_annotation_document
                ON reader_annotations(user_id, kind, paper_id, version);
            CREATE TABLE IF NOT EXISTS reader_pdf_links (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                paper_id TEXT NOT NULL,
                local_id TEXT REFERENCES local_library_papers(id) ON DELETE SET NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY(user_id, paper_id)
            );
            CREATE TRIGGER IF NOT EXISTS remove_deleted_local_reading_state
            AFTER DELETE ON local_library_papers
            BEGIN
                DELETE FROM reader_progress
                    WHERE user_id=OLD.user_id AND kind='local' AND paper_id=OLD.id;
                DELETE FROM reader_read_status
                    WHERE user_id=OLD.user_id AND kind='local' AND paper_id=OLD.id;
                DELETE FROM reader_annotations
                    WHERE user_id=OLD.user_id AND kind='local' AND paper_id=OLD.id;
            END;
        """)


def error(code, status):
    raise HTTPException(status, detail={
        "code": code, "message": "The reading request could not be completed.",
    })


def local_pdf(db, user_id, paper_id):
    """读取同一账户原件元数据，不取 PDF 数据或其他账户的笔记。"""
    row = db.execute("""
        SELECT id, title, filename, pages, sha256, note FROM local_library_papers
        WHERE id=? AND user_id=?
    """, (paper_id, user_id)).fetchone()
    return dict(row) if row else None


def paper(db, user_id, kind, paper_id):
    if kind == "local":
        if user_id is None:
            error("login_required", 401)
        result = local_pdf(db, user_id, paper_id)
        if result is None:
            error("paper_not_found", 404)
        return result
    canonical_id = resolve_id(db, paper_id)
    row = db.execute("""
        SELECT p.data, COALESCE(l.note, '') AS note, COALESCE(l.saved, 0) AS saved
        FROM papers p LEFT JOIN library l ON l.paper_id=p.id AND l.user_id=? WHERE p.id=?
    """, (user_id, canonical_id)).fetchone()
    if row is None:
        error("paper_not_found", 404)
    return {**json.loads(row["data"]), "id": canonical_id, "note": row["note"], "saved": bool(row["saved"])}


def linked_pdf(db, user_id, canonical_id):
    """公开论文只可选用当前账户明确关联的私人原件。"""
    if user_id is None:
        return None
    # 查最新关联。取消关联和原件被移除也保留最新状态，避免旧别名的关联重新出现。
    row = db.execute("""
        SELECT p.id, p.title, p.filename, p.pages, p.sha256, p.note
        FROM reader_pdf_links l
        LEFT JOIN local_library_papers p ON p.id=l.local_id AND p.user_id=l.user_id
        WHERE l.user_id=? AND (
            l.paper_id=? OR l.paper_id IN (SELECT alias_id FROM paper_aliases WHERE canonical_id=?)
        )
        ORDER BY l.updated_at DESC, (l.paper_id=?) DESC LIMIT 1
    """, (user_id, canonical_id, canonical_id, canonical_id)).fetchone()
    return dict(row) if row and row["id"] else None


def set_link(db, user_id, paper_id, local_id):
    if local_id is not None and local_pdf(db, user_id, local_id) is None:
        error("paper_not_found", 404)
    db.execute("""
        INSERT INTO reader_pdf_links(user_id,paper_id,local_id,updated_at) VALUES(?,?,?,?)
        ON CONFLICT(user_id,paper_id) DO UPDATE SET
            local_id=excluded.local_id, updated_at=excluded.updated_at
    """, (user_id, paper_id, local_id, time.time()))


def _annotation(row):
    return {
        "id": row["id"], "page": row["page"], "rects": json.loads(row["rects"]),
        "quote": row["quote"], "note": row["note"], "created_at": row["created_at"],
        "start": row["text_start"], "end": row["text_end"],
    }


def _history(user_id, kind, paper_id):
    scope = "user_id=? AND kind=? AND "
    params = (user_id, kind, paper_id)
    if kind == "cloud":
        # 归并后的旧 ID 仍可读取各账户原有标注。材料版本不随书目归并改写。
        return scope + "(paper_id=? OR paper_id IN (SELECT alias_id FROM paper_aliases WHERE canonical_id=?))", (*params, paper_id)
    return scope + "paper_id=?", params


def reading_state(db, user_id, kind, paper_id, version):
    if user_id is None:
        return {"progress": None, "is_read": False, "annotations": []}
    # 查询实际显示的内容版本。PDF、HTML 和摘要独立恢复各自位置。
    scope, params = _history(user_id, kind, paper_id)
    read = db.execute(
        f"SELECT is_read FROM reader_read_status WHERE {scope} ORDER BY updated_at DESC LIMIT 1", params,
    ).fetchone()
    progress = db.execute(f"""
        SELECT page,offset FROM reader_progress WHERE {scope} AND version=?
        ORDER BY updated_at DESC LIMIT 1
    """, (*params, version)).fetchone() if version else None
    annotations = db.execute(f"""
        SELECT * FROM reader_annotations WHERE {scope} AND version=?
        ORDER BY page,created_at,id
    """, (*params, version)).fetchall() if version else []
    return {
        "progress": dict(progress) if progress else None, "is_read": bool(read and read["is_read"]),
        "annotations": [_annotation(row) for row in annotations],
    }


def save_progress(db, user_id, kind, paper_id, version, page, offset):
    db.execute("""
        INSERT INTO reader_progress VALUES(?,?,?,?,?,?,?)
        ON CONFLICT(user_id,kind,paper_id,version) DO UPDATE SET
            page=excluded.page, offset=excluded.offset, updated_at=excluded.updated_at
    """, (user_id, kind, paper_id, version, page, offset, time.time()))
    return {"page": page, "offset": offset}


def set_read(db, user_id, kind, paper_id, read):
    db.execute("""
        INSERT INTO reader_read_status VALUES(?,?,?,?,?)
        ON CONFLICT(user_id,kind,paper_id) DO UPDATE SET
            is_read=excluded.is_read, updated_at=excluded.updated_at
    """, (user_id, kind, paper_id, int(read), time.time()))
    return {"is_read": read}


def add_annotation(db, user_id, kind, paper_id, value):
    used = db.execute("SELECT count(*) FROM reader_annotations WHERE user_id=?", (user_id,)).fetchone()[0]
    scope, params = _history(user_id, kind, paper_id)
    document_count = db.execute(f"""
        SELECT count(*) FROM reader_annotations WHERE {scope} AND version=?
    """, (*params, value.version)).fetchone()[0]
    if used >= MAX_ANNOTATIONS_PER_ACCOUNT or document_count >= MAX_ANNOTATIONS_PER_DOCUMENT:
        error("reader_annotation_limit", 409)
    row = db.execute("""
        INSERT INTO reader_annotations
        (id,user_id,kind,paper_id,version,page,rects,quote,note,text_start,text_end,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?) RETURNING *
    """, (
        uuid4().hex, user_id, kind, paper_id, value.version, value.page,
        json.dumps([rect.model_dump() for rect in value.rects], separators=(",", ":")),
        value.quote, value.note, value.start, value.end, datetime.now(timezone.utc).isoformat(),
    )).fetchone()
    return _annotation(row)


def remove_annotation(db, user_id, kind, paper_id, annotation_id):
    scope, params = _history(user_id, kind, paper_id)
    result = db.execute(f"""
        DELETE FROM reader_annotations WHERE id=? AND {scope}
    """, (annotation_id, *params))
    if result.rowcount == 0:
        error("reader_annotation_not_found", 404)
