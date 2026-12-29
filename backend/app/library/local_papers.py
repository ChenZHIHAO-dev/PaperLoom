"""个人论文库接收并保存原始 PDF，公开目录不读取此表。"""

import hashlib
import io
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from fastapi import HTTPException

from ..db import connect
from ..pdf_support import private_pdf_diagnostics
from . import folders

MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_OWNER_BYTES = 256 * 1024 * 1024
MAX_OWNER_PAPERS = 500
MAX_PDF_PAGES = 1000
FIELDS = "id, title, author, year, filename, pages, byte_size, created_at, note"
LOCAL_ID_PATTERN = r"local-[0-9a-f]{32}"


def is_local_id(paper_id):
    """识别上传库专用的标识。是否拥有该文件仍需查询账户。"""
    return isinstance(paper_id, str) and re.fullmatch(LOCAL_ID_PATTERN, paper_id) is not None


def initialize(path: Path):
    with connect(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS local_library_papers (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                sha256 TEXT NOT NULL,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                year INTEGER,
                filename TEXT NOT NULL,
                pages INTEGER NOT NULL,
                byte_size INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                data BLOB NOT NULL,
                UNIQUE(user_id, sha256)
            );
            CREATE INDEX IF NOT EXISTS local_library_owner
                ON local_library_papers(user_id, created_at DESC, id);
        """)
        folders.initialize(db)


def error(code: str, status: int = 422):
    raise HTTPException(status, detail={"code": code, "message": "The personal PDF request could not be completed."})


def checked_name(value: str) -> str:
    if not value or len(value) > 512 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        error("invalid_local_upload")
    name = re.split(r"[/\\]", value)[-1].strip()
    if not name or len(name) > 255:
        error("invalid_local_upload")
    if not name.lower().endswith(".pdf"):
        error("local_pdf_unsupported", 415)
    return name


def clean_metadata(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    safe = " ".join(value.split())
    return "".join(char for char in safe if 32 <= ord(char) != 127 and not 0xD800 <= ord(char) <= 0xDFFF)[:limit]


def inspect_pdf(body: bytes, filename: str):
    from pypdf import PdfReader
    if not body.startswith(b"%PDF-"):
        error("local_pdf_unsupported", 415)
    with private_pdf_diagnostics():
        try:
            reader = PdfReader(io.BytesIO(body), strict=True)
            if reader.is_encrypted:
                error("local_pdf_encrypted")
            pages = len(reader.pages)
            if not 0 < pages <= MAX_PDF_PAGES:
                error("local_pdf_invalid")
            info = reader.metadata or {}
            title = clean_metadata(info.get("/Title"), 300)
            author = clean_metadata(info.get("/Author"), 500)
        except HTTPException:
            raise
        except Exception:
            error("local_pdf_invalid")
    # PDF 创建时间和软件写入时间不能用作论文发表年份。
    return title or filename[:-4].strip() or filename, author, pages


def _item(row: sqlite3.Row) -> dict:
    paper = dict(row)
    author = paper.pop("author")
    return {
        **paper, "kind": "local", "authors": [author] if author else [],
        "pdf_url": "/api/v1/library/local/" + quote(paper["id"], safe="") + "/pdf",
    }


def records(path: Path, user_id: int) -> list[dict]:
    with connect(path) as db:
        rows = db.execute(f"SELECT {FIELDS} FROM local_library_papers WHERE user_id=?", (user_id,)).fetchall()
    return [_item(row) for row in rows]


def _find(db, user_id: int, paper_id: str):
    row = db.execute(f"SELECT {FIELDS} FROM local_library_papers WHERE user_id=? AND id=?",
                     (user_id, paper_id)).fetchone()
    if row is None:
        error("local_paper_not_found", 404)
    return row


def _duplicate(db, user_id, digest):
    return db.execute(f"SELECT {FIELDS} FROM local_library_papers WHERE user_id=? AND sha256=?",
                      (user_id, digest)).fetchone()


def save_pdf(path: Path, user_id: int, body: bytes, filename: str, content_type: str):
    filename = checked_name(filename)
    if content_type.split(";", 1)[0].strip().lower() not in {"", "application/pdf", "application/octet-stream"}:
        error("local_pdf_unsupported", 415)
    if len(body) > MAX_PDF_BYTES:
        error("local_pdf_too_large", 413)
    digest = hashlib.sha256(body).hexdigest()
    with connect(path) as db:
        existing = _duplicate(db, user_id, digest)
        if existing:
            return {"item": _item(existing), "duplicate": True}
    title, author, pages = inspect_pdf(body, filename)
    paper_id = "local-" + uuid4().hex
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        existing = _duplicate(db, user_id, digest)
        if existing:
            return {"item": _item(existing), "duplicate": True}
        count, size = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(byte_size),0) FROM local_library_papers WHERE user_id=?",
            (user_id,),
        ).fetchone()
        if count >= MAX_OWNER_PAPERS or size + len(body) > MAX_OWNER_BYTES:
            error("local_library_quota", 409)
        db.execute("""INSERT INTO local_library_papers
                       (id, user_id, sha256, title, author, filename, pages, byte_size, created_at, data)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                   (paper_id, user_id, digest, title, author, filename, pages, len(body), created, body))
        return {"item": _item(_find(db, user_id, paper_id)), "duplicate": False}


def update(path: Path, user_id: int, paper_id: str, title: str | None, note: str | None):
    if title is not None:
        title = clean_metadata(title, 300)
        if not title:
            error("invalid_local_title")
    with connect(path) as db:
        row = db.execute(f"""UPDATE local_library_papers SET title=COALESCE(?,title), note=COALESCE(?,note)
                             WHERE user_id=? AND id=? RETURNING {FIELDS}""",
                         (title, note, user_id, paper_id)).fetchone()
        if row is None:
            error("local_paper_not_found", 404)
        return _item(row)


def remove(path: Path, user_id: int, paper_id: str):
    with connect(path) as db:
        deleted = db.execute("DELETE FROM local_library_papers WHERE user_id=? AND id=?", (user_id, paper_id))
        if deleted.rowcount == 0:
            error("local_paper_not_found", 404)
        folders.unfile(db, user_id, "local", paper_id)


def pdf(path: Path, user_id: int, paper_id: str):
    with connect(path) as db:
        result = db.execute("SELECT filename,data FROM local_library_papers WHERE user_id=? AND id=?",
                            (user_id, paper_id)).fetchone()
    if result is None:
        error("local_paper_not_found", 404)
    return result["filename"], result["data"]


def source_record(db, user_id: int, paper_id: str):
    """给已授权的材料处理提供身份与版本，避免读取私人笔记或文件字节。"""
    row = db.execute(
        "SELECT id,title,author,sha256 FROM local_library_papers WHERE user_id=? AND id=?",
        (user_id, paper_id),
    ).fetchone()
    if row is None:
        error("local_paper_not_found", 404)
    return {
        "id": row["id"],
        "title": row["title"],
        "authors": [row["author"]] if row["author"] else [],
        "source_version": row["sha256"],
        "pdf_url": "/api/v1/library/local/" + quote(row["id"], safe="") + "/pdf",
    }
