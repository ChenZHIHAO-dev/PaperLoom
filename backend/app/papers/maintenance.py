"""Deterministic, backed-up development samples; preserve all private library references."""
import collections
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
        records={row['paper_id']:json.loads(row['data']) for row in db.execute('SELECT paper_id,data FROM publication_records')}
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
    kept,report=select_sample(path,target)
    report['applied']=False
    if not apply:return report
    backup=Path(backup_path).resolve() if backup_path else None
    if backup is None or backup==Path(path).resolve() or not backup.is_file():
        raise ValueError('An existing consistent recovery backup is required.')
    # A closed, consistent backup is immutable; do not attempt WAL sidecars on a
    # read-only recovery mount even if the original database used WAL mode.
    with sqlite3.connect(f'file:{backup.as_posix()}?mode=ro&immutable=1',uri=True) as saved:
        backup_ids={row[0] for row in saved.execute('SELECT id FROM papers')}
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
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
        # Explicitly remove public dependent rows before paper rows; never disable FKs.
        tables=[row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            if not re.fullmatch(r'[a-z_]+',table) or table in {'papers','library'}:continue
            for fk in db.execute('PRAGMA foreign_key_list('+table+')').fetchall():
                if fk['table']=='papers' and fk['to']=='id' and re.fullmatch(r'[a-z_]+',fk['from']):
                    db.execute('DELETE FROM '+table+' WHERE '+fk['from']+' NOT IN (SELECT id FROM retained_papers)')
        db.execute('DELETE FROM papers WHERE id NOT IN (SELECT id FROM retained_papers)')
        # Frozen old scopes would re-import deleted records; archive their resumable jobs.
        db.execute("UPDATE source_jobs SET status='archived' WHERE status IN ('paused','degraded','partial','failed','interrupted')")
        db.execute('UPDATE publication_enrichment_state SET last_stats=NULL,last_error=NULL')
        assert db.execute('SELECT COUNT(*) FROM papers').fetchone()[0]==target
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    report['applied']=True
    return report
