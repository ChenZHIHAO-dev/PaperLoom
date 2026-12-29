"""管理 SQLite 连接、基础表和启动样例数据。

各功能模块自行定义查询；收藏和笔记通过稳定论文 ID 与用户 ID 关联。
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .security import hash_password
from .settings import Settings


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    """为一次操作创建连接，统一提交／回滚并最终关闭。

    每次调用都启用外键约束；来源线程和请求线程各用自己的连接。
    """
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize(settings: Settings) -> None:
    """创建基础表并补齐启动数据，保留已有账户凭据和用户记录。"""
    from .cards.store import initialize as initialize_cards
    from .papers.seed import PAPERS

    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(settings.database_path) as db:
        # WAL 允许读取与一次写事务并行；业务写入仍由 SQLite 串行协调。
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
            CREATE TABLE IF NOT EXISTS catalog_exclusions (
                id TEXT PRIMARY KEY, reason TEXT NOT NULL, removed_at TEXT NOT NULL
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
        initialize_cards(db)
        # 环境中的初始密码仅用于创建账户；轮换密码使用显式 reset_password 命令。
        if not db.execute("SELECT id FROM users WHERE username=?", (settings.admin_username,)).fetchone():
            db.execute("INSERT INTO users(username,password_hash) VALUES(?,?)", (
                settings.admin_username, hash_password(settings.admin_password),
            ))
        # 只刷新未由来源同步过的样例；真实导入记录和独立用户记录保留。
        for paper in PAPERS:
            if db.execute('SELECT 1 FROM catalog_exclusions WHERE id=?', (paper['id'],)).fetchone():
                continue  # 显式移出的开发样例不得在启动时重新插入。
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_aliases'").fetchone():
                if db.execute('SELECT 1 FROM paper_aliases WHERE alias_id=?',(paper['id'],)).fetchone():
                    continue  # 已归并的旧样例ID不得在重启时重新插入。
            db.execute("""INSERT INTO papers(id,data) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=
                CASE WHEN json_extract(papers.data,'$.last_synced_at') IS NULL THEN excluded.data ELSE papers.data END""", (
                paper["id"], json.dumps(paper, ensure_ascii=False),
            ))
            if paper.get("source_version"):
                # 旧样例缺少版本字段时只补该字段，保留已存在的版本及用户关联。
                db.execute("UPDATE papers SET data=json_set(data,'$.source_version',?) WHERE id=? AND json_extract(data,'$.source_version') IS NULL", (paper["source_version"], paper["id"]))
