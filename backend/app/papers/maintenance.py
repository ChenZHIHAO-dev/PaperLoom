"""Deterministic, backed-up development samples; preserve all private library references."""
import collections
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time

from ..db import connect
from ..topics.catalog import TOPICS, classify_paper
from .enrichment import normalize
from .seed import PAPERS


def select_sample(path, target=300):
    if not isinstance(target,int) or isinstance(target,bool) or target<1:
        raise ValueError('Target must be a positive integer.')
    with connect(path) as db:
        papers={row['id']:json.loads(row['data']) for row in db.execute('SELECT id,data FROM papers')}
        protected={row[0] for row in db.execute('SELECT DISTINCT paper_id FROM library')}
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='analysis_jobs'").fetchone():
            protected.update(row[0] for row in db.execute('SELECT DISTINCT paper_id FROM analysis_jobs'))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='paper_analysis_jobs'").fetchone():
            protected.update(row[0] for row in db.execute('SELECT DISTINCT paper_id FROM paper_analysis_jobs'))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='paper_fulltexts'").fetchone():
            protected.update(row[0] for row in db.execute('SELECT DISTINCT paper_id FROM paper_fulltexts WHERE material IS NOT NULL'))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='analysis_managed_tasks'").fetchone():
            protected.update(row[0] for row in db.execute('SELECT DISTINCT paper_id FROM analysis_managed_tasks'))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='chat_conversations'").fetchone():
            protected.update(row[0] for row in db.execute('SELECT DISTINCT paper_id FROM chat_conversations WHERE paper_id IS NOT NULL AND deleted_at IS NULL'))
        records={row['paper_id']:json.loads(row['data']) for row in db.execute('SELECT paper_id,data FROM publication_records')}
    protected.intersection_update(papers)
    if len(papers)<target:
        raise ValueError('The catalog contains fewer records than the requested target.')
    if len(protected)>target:
        raise ValueError('The target cannot retain all saved/note references; use a larger target.')
    kept=set(protected)
    def rank(identifier):return hashlib.sha256(identifier.encode()).hexdigest()
    def add(values):
        for identifier in sorted(set(values),key=rank):
            if len(kept)>=target:break
            kept.add(identifier)
    add(paper['id'] for paper in PAPERS if paper['id'] in papers)
    add(identifier for identifier,record in records.items() if record.get('status')=='review_required')
    groups=collections.defaultdict(list)
    for identifier,paper in papers.items():groups[normalize(paper.get('title'))].append(identifier)
    # Keep hard positive/negative identity candidates for subsequent acceptance.
    add(identifier for title,ids in sorted(groups.items()) if title and 1<len(ids)<=5 for identifier in ids)
    buckets=collections.defaultdict(list)
    topic_ids={identifier:set(classify_paper(paper)) for identifier,paper in papers.items()}
    for identifier,paper in papers.items():buckets[paper.get('import_source','seed')].append(identifier)
    for source,ids in sorted(buckets.items()):
        present=sum(identifier in kept for identifier in ids)
        add(sorted(set(ids)-kept,key=rank)[:max(0,min(10,len(ids))-present)])
    for topic in TOPICS:
        ids=[identifier for identifier in papers if topic['id'] in topic_ids[identifier]]
        present=sum(identifier in kept for identifier in ids)
        add(sorted(set(ids)-kept,key=rank)[:max(0,min(5,len(ids))-present)])
    verified=[identifier for identifier,record in records.items() if record.get('status')=='verified' and identifier not in kept]
    add(sorted(verified,key=rank)[:20])
    queues={source:collections.deque(sorted(set(ids)-kept,key=rank)) for source,ids in sorted(buckets.items())}
    while len(kept)<target:
        advanced=False
        for queue in queues.values():
            if queue and len(kept)<target:kept.add(queue.popleft());advanced=True
        if not advanced:break
    assert len(kept)==target and protected<=kept
    return kept,{'before':len(papers),'target':target,'protected_library_papers':len(protected),
        'retained_sources':dict(collections.Counter(papers[key].get('import_source','seed') for key in kept)),
        'retained_topics':{topic['id']:sum(topic['id'] in topic_ids[key] for key in kept) for topic in TOPICS},
        'retained_publication_states':dict(collections.Counter(records.get(key,{}).get('status','not_checked') for key in kept))}


def reduce_catalog(path, target=300, *, apply=False, backup_path=None):
    if not apply:
        _, report = select_sample(path, target)
        return dict(report, applied=False)
    backup=Path(backup_path).resolve() if backup_path else None
    if backup is None or backup==Path(path).resolve() or not backup.is_file():
        raise ValueError('An existing consistent recovery backup is required.')
    # A closed, consistent backup is immutable; do not attempt WAL sidecars on a
    # read-only recovery mount even if the original database used WAL mode.
    with closing(sqlite3.connect(backup.as_uri()+'?mode=ro&immutable=1',uri=True)) as saved, connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        # 先阻止新写入，再选样本和验证将删除的数据，避免校验与删除之间变化。
        kept,report=select_sample(path,target)
        report['applied']=False
        backup_ids={row[0] for row in saved.execute('SELECT id FROM papers')}
        current={row[0] for row in db.execute('SELECT id FROM papers')}
        if not current<=backup_ids:raise ValueError('Recovery backup does not contain all current records.')
        if db.execute("SELECT 1 FROM source_jobs WHERE status IN ('queued','running') LIMIT 1").fetchone():
            raise ValueError('Finish active collection before reducing the catalog.')
        schedule=db.execute('SELECT enabled,lease_until FROM source_schedule').fetchone()
        if schedule['enabled']:raise ValueError('Disable scheduled collection before reducing the catalog.')
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='publication_check_schedule'").fetchone():
            if db.execute('SELECT enabled FROM publication_check_schedule').fetchone()[0]:
                raise ValueError('Disable automatic publication verification before reducing the catalog.')
        if db.execute('SELECT running_until FROM publication_enrichment_state').fetchone()[0]>time.time():
            raise ValueError('Finish publication enrichment before reducing the catalog.')
        db.execute('CREATE TEMP TABLE retained_papers(id TEXT PRIMARY KEY)')
        db.executemany('INSERT INTO retained_papers VALUES(?)',[(identifier,) for identifier in kept])
        assert not db.execute('SELECT 1 FROM library WHERE paper_id NOT IN (SELECT id FROM retained_papers)').fetchone()
        # ID相同的旧快照仍可能缺少最新书目或来源依据；逐行验证实际删除集合。
        removals = [('papers', 'id')]
        tables=[row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            if not re.fullmatch(r'[a-z_]+',table) or table in {'papers','library'}:continue
            for fk in db.execute('PRAGMA foreign_key_list('+table+')').fetchall():
                if fk['table']=='papers' and fk['to']=='id' and re.fullmatch(r'[a-z_]+',fk['from']):
                    removals.append((table, fk['from']))
        for table, column in removals:
            rows = db.execute('SELECT * FROM '+table+' WHERE '+column+' NOT IN (SELECT id FROM retained_papers)').fetchall()
            if not rows:
                continue
            columns = [row[1] for row in db.execute('PRAGMA table_info('+table+')')]
            saved_columns = [row[1] for row in saved.execute('PRAGMA table_info('+table+')')]
            if columns != saved_columns:
                raise ValueError('Recovery backup is stale for '+table+'; create a fresh consistent backup.')
            missing = collections.Counter(tuple(row) for row in rows) - collections.Counter(saved.execute('SELECT * FROM '+table))
            if missing:
                raise ValueError('Recovery backup is stale for '+table+'; create a fresh consistent backup.')
        # 所有恢复数据通过后再删依赖行，避免部分表已删、其他表才发现备份过期。
        for table, column in removals[1:]:
            db.execute('DELETE FROM '+table+' WHERE '+column+' NOT IN (SELECT id FROM retained_papers)')
        db.execute('DELETE FROM papers WHERE id NOT IN (SELECT id FROM retained_papers)')
        # Frozen old scopes would re-import deleted records; archive their resumable jobs.
        db.execute("UPDATE source_jobs SET status='archived' WHERE status IN ('paused','degraded','partial','failed','interrupted')")
        db.execute('UPDATE publication_enrichment_state SET last_stats=NULL,last_error=NULL')
        assert db.execute('SELECT COUNT(*) FROM papers').fetchone()[0]==target
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    report['applied']=True
    return report
