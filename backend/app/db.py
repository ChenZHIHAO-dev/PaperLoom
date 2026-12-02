"""SQLite connection lifecycle; feature queries stay in their own modules."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .security import hash_password
from .settings import Settings


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize(settings: Settings) -> None:
    from .papers.seed import PAPERS

    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(settings.database_path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'admin'
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS papers (
                id TEXT PRIMARY KEY,
                data TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS library (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                saved INTEGER NOT NULL DEFAULT 1,
                note TEXT NOT NULL DEFAULT '',
                updated_at INTEGER NOT NULL DEFAULT (unixepoch()),
                PRIMARY KEY(user_id, paper_id)
            );
            CREATE TABLE IF NOT EXISTS preferences (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                topics TEXT NOT NULL DEFAULT '[]'
            );
        """)
        # Existing credentials are never reset on an application restart.
        if not db.execute("SELECT id FROM users WHERE username=?", (settings.admin_username,)).fetchone():
            db.execute("INSERT INTO users(username,password_hash) VALUES(?,?)", (
                settings.admin_username, hash_password(settings.admin_password),
            ))
        for paper in PAPERS:
            db.execute("""INSERT INTO papers(id,data) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=
                CASE WHEN json_extract(papers.data,'$.last_synced_at') IS NULL THEN excluded.data ELSE papers.data END""", (
                paper["id"], json.dumps(paper, ensure_ascii=False),
            ))
            if paper.get("source_version"):
                # Upgrade legacy demo metadata without touching imported versions
                # or the separately stored user bookmarks and notes.
                db.execute("UPDATE papers SET data=json_set(data,'$.source_version',?) WHERE id=? AND json_extract(data,'$.source_version') IS NULL", (paper["source_version"], paper["id"]))
