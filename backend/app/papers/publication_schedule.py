"""独立保存发表核验开关与未完成记录的重试间隔，不改变论文采集计划。"""
import json
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..db import connect


class RetryInterval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    retry_interval_days: int = Field(7, ge=1, le=365, strict=True)


class VerificationToggle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(strict=True)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def _reschedule(db, days):
    """配置变更按最近检查时间重新计算待核验日期，保留结果、依据与来源冷却。"""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='publication_records'").fetchone():
        return
    for row in db.execute("SELECT paper_id,data,checked_at FROM publication_records").fetchall():
        data = json.loads(row['data'])
        if data.get('status') == 'verified' and data.get('lookup_outcome') not in {'incomplete', 'no_match'}:
            continue
        try:
            checked = datetime.fromisoformat(row['checked_at'])
            if checked.tzinfo is None:
                checked = checked.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            continue
        db.execute("UPDATE publication_records SET next_check_at=? WHERE paper_id=?",
                   (checked.timestamp() + days * 86400, row['paper_id']))


def initialize(path):
    with connect(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS publication_check_schedule (
            id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0,
            retry_interval_days INTEGER NOT NULL DEFAULT 7, updated_at TEXT NOT NULL
        )""")
        inserted = db.execute("INSERT OR IGNORE INTO publication_check_schedule(id,updated_at) VALUES(1,?)", (stamp(),)).rowcount
        if inserted:
            _reschedule(db, 7)


def get_schedule(path):
    initialize(path)
    with connect(path) as db:
        row = db.execute("SELECT * FROM publication_check_schedule WHERE id=1").fetchone()
    return {'enabled': bool(row['enabled']), 'retry_interval_days': row['retry_interval_days'],
            'updated_at': row['updated_at'], 'next_check_at': None}


def save_interval(path, days):
    if type(days) is not int or not 1 <= days <= 365:
        raise HTTPException(422, detail={'code': 'invalid_retry_interval', 'message': 'Use a whole-day interval from 1 to 365.'})
    initialize(path)
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('UPDATE publication_check_schedule SET retry_interval_days=?,updated_at=? WHERE id=1', (days, stamp()))
        _reschedule(db, days)
    return get_schedule(path)


def toggle(path, enabled):
    initialize(path)
    with connect(path) as db:
        db.execute('UPDATE publication_check_schedule SET enabled=?,updated_at=? WHERE id=1', (int(enabled), stamp()))
    return get_schedule(path)
