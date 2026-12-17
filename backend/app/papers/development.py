"""经用户授权的开发库筛选：一致备份、事务校验及启动防回填。"""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import time

from ..db import connect


def removal_reason(paper):
    if not str(paper.get('abstract') or '').strip():
        return 'abstract_missing'
    if paper.get('abstract_is_excerpt'):
        return 'abstract_excerpt'
    return None


def prune_abstract_scope(path, *, backup_path=None, apply=False):
    """只保留非空且未标为节选的摘要；引用及私人行在恢复备份中保留。"""
    backup = Path(backup_path).resolve() if backup_path else None
    if apply and (backup is None or not backup.is_file() or backup == Path(path).resolve()):
        raise ValueError('An existing consistent recovery backup is required.')
    with connect(path) as db:
        if apply:
            db.execute('BEGIN IMMEDIATE')
        papers = {row['id']: json.loads(row['data']) for row in db.execute('SELECT id,data FROM papers')}
        removed = {identifier: reason for identifier, paper in papers.items() if (reason := removal_reason(paper))}
        report = {'before': len(papers), 'retained': len(papers)-len(removed), 'removed': len(removed),
                  'reasons': dict(Counter(removed.values())), 'applied': False}
        if not apply or not removed:
            return report
        for table in ('source_schedule', 'publication_check_schedule'):
            if db.execute('SELECT enabled FROM ' + table).fetchone()[0]:
                raise ValueError('Disable collection and publication verification before pruning.')
        if db.execute("SELECT 1 FROM source_jobs WHERE status IN ('queued','running') LIMIT 1").fetchone():
            raise ValueError('Finish active collection first.')
        if db.execute('SELECT running_until FROM publication_enrichment_state').fetchone()[0] > time.time():
            raise ValueError('Finish active publication verification first.')
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        if 'analysis_user_config' in tables and db.execute("SELECT 1 FROM analysis_user_config WHERE json_extract(data,'$.enabled')=1 LIMIT 1").fetchone():
            raise ValueError('Disable personal automatic analysis before pruning.')
        for table in ('analysis_jobs', 'paper_analysis_jobs', 'analysis_managed_tasks', 'chat_turns'):
            if table in tables and db.execute("SELECT 1 FROM " + table + " WHERE status IN ('queued','running','preparing','budget_wait') LIMIT 1").fetchone():
                raise ValueError('Finish or disable pending analysis before pruning.')
        db.execute('CREATE TEMP TABLE removed_papers(id TEXT PRIMARY KEY)')
        db.executemany('INSERT INTO removed_papers VALUES(?)', [(value,) for value in removed])
        # 包括收藏/笔记，逐行验证备份可恢复；不输出私人值到报告。
        dependents = []
        for table in tables:
            if not re.fullmatch(r'[a-z_]+', table):
                continue
            for fk in db.execute('PRAGMA foreign_key_list(' + table + ')'):
                if fk['table'] == 'papers' and fk['to'] == 'id' and re.fullmatch(r'[a-z_]+', fk['from']):
                    dependents.append((table, fk['from']))
        checks = [('papers', 'id')] + dependents
        with closing(sqlite3.connect(backup.as_uri() + '?mode=ro&immutable=1', uri=True)) as saved:
            for table, column in checks:
                rows = db.execute('SELECT * FROM ' + table + ' WHERE ' + column + ' IN (SELECT id FROM removed_papers)').fetchall()
                if not rows:
                    continue
                columns = [row[1] for row in db.execute('PRAGMA table_info(' + table + ')')]
                if columns != [row[1] for row in saved.execute('PRAGMA table_info(' + table + ')')]:
                    raise ValueError('Recovery backup has stale schema: ' + table)
                if Counter(map(tuple, rows)) - Counter(saved.execute('SELECT * FROM ' + table)):
                    raise ValueError('Recovery backup is stale: ' + table)
        db.execute('CREATE TABLE IF NOT EXISTS catalog_exclusions(id TEXT PRIMARY KEY,reason TEXT NOT NULL,removed_at TEXT NOT NULL)')
        now = datetime.now(timezone.utc).isoformat()
        db.executemany('INSERT OR REPLACE INTO catalog_exclusions VALUES(?,?,?)', [(key, value, now) for key,value in removed.items()])
        for table, column in dependents:
            if table in {'chat_conversations', 'vision_assets', 'paper_visual_cache'}:
                # A catalog-only development prune does not delete a user's
                # transcript or the ledger that accounts for its API calls.
                db.execute('UPDATE ' + table + ' SET ' + column + '=NULL WHERE ' + column + ' IN (SELECT id FROM removed_papers)')
            else:
                db.execute('DELETE FROM ' + table + ' WHERE ' + column + ' IN (SELECT id FROM removed_papers)')
        db.execute('DELETE FROM papers WHERE id IN (SELECT id FROM removed_papers)')
        db.execute("UPDATE source_jobs SET status='archived' WHERE status IN ('paused','degraded','partial','failed','interrupted')")
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        assert db.execute('SELECT COUNT(*) FROM papers').fetchone()[0] == report['retained']
        report['applied'] = True
        return report
