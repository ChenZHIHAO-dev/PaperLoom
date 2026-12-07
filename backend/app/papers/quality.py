"""Read-only acceptance of a bounded catalog; unresolved evidence remains explicit."""
import collections
import json
from pathlib import Path

from ..db import connect
from ..topics.catalog import TOPICS,classify_paper
from . import identity,enrichment


def evaluate_catalog(path,target=300,gold_path=None):
    with connect(path) as db:
        papers=[json.loads(row[0]) for row in db.execute('SELECT data FROM papers')]
        aliases=[dict(row) for row in db.execute('SELECT alias_id,canonical_id,data FROM paper_aliases')]
        integrity=db.execute('PRAGMA integrity_check').fetchone()[0]
        foreign_keys=len(db.execute('PRAGMA foreign_key_check').fetchall())
        enabled=bool(db.execute('SELECT enabled FROM source_schedule').fetchone()[0])
        sources=dict(db.execute('SELECT source_id,COUNT(*) FROM source_items GROUP BY source_id').fetchall())
        private_fields_in_native=0
        for row in db.execute('SELECT data FROM paper_identity_bibliographies'):
            private_fields_in_native+=bool({'note','saved'}&set(json.loads(row[0])))
    ids={paper['id'] for paper in papers}
    details={
        'paper_count':len(papers),'target':target,'schedule_enabled':enabled,
        'sqlite_integrity':integrity,'foreign_key_errors':foreign_keys,
        'aliases':len(aliases),'alias_targets_missing':sum(alias['canonical_id'] not in ids for alias in aliases),
        'private_fields_in_public_bibliographies':private_fields_in_native,
        'title_present':sum(bool(paper.get('title')) for paper in papers),
        'authors_present':sum(bool(paper.get('authors')) for paper in papers),
        'abstract_present':sum(bool(paper.get('abstract')) for paper in papers),
        'source_link_present':sum(bool(paper.get('source_url') or paper.get('url')) for paper in papers),
        'source_paper_counts':sources,
        'topic_counts':{topic['id']:sum(topic['id'] in classify_paper(paper) for paper in papers) for topic in TOPICS},
    }
    duplicate=identity.deduplicate(path,dry_run=True)
    details['remaining_safe_duplicate_pairs']=duplicate['merged']
    details['retained_review_pairs']=len(duplicate['rejected_pairs'])+len(duplicate['ambiguous'])
    if gold_path:
        cases=json.loads(Path(gold_path).read_text(encoding='utf-8'))['cases']
        wrong=[case['case_id'] for case in cases if bool(identity.match_reason(case['left'],case['right']))!=case['expected_merge']]
        details['identity_acceptance']={'cases':len(cases),'passed':len(cases)-len(wrong),'failed':wrong,
            'safe_positive_cases':sum(case['expected_merge'] for case in cases)}
    status=enrichment.get_enrichment_status(path)
    details['publication']={key:status[key] for key in ['total','linked','checked','pending','eligible','eligible_ready',
        'eligible_blocked','lookup_outcomes','providers']}
    checks={
        'exact_target':len(papers)==target,'integrity':integrity=='ok' and foreign_keys==0,
        'stable_aliases':details['alias_targets_missing']==0,'private_isolation':private_fields_in_native==0,
        'idempotent_dedup':duplicate['merged']==0,'sources_retained':len(sources)>=10,
        'all_directions_retained':all(details['topic_counts'].values()),
        'required_metadata':details['title_present']==target and details['source_link_present']==target,
        'publication_partition':sum(status['lookup_outcomes'].values())==status['total'] and
            status['eligible_ready']+status['eligible_blocked']==status['eligible'],
        'schedule_off_for_development':not enabled,
        'gold_cases':not gold_path or not details['identity_acceptance']['failed'],
    }
    return {'passed':all(checks.values()),'checks':checks,'details':details}
