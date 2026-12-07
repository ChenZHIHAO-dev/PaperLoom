"""统一表单迁移不会恢复未选来源，也不会改变已保存任务的冻结查询。"""

import json

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings
from app.db import connect
from app.sources import service, ingestion, scheduler
from app.sources.config import IngestionConfig
from app.topics.catalog import arxiv_query
from test_ingestion import feed, entry, wait_for_job


def login(client):
    assert client.post('/api/v1/auth/login', json={
        'username': 'fixture-scope', 'password': 'fixture-scope-password'}).status_code == 200


def test_header_refresh_honors_saved_sources_and_common_directions(tmp_path, monkeypatch):
    calls = []
    payload = {'status': 'ok', 'message': {'items': [{
        'DOI': '10.9999/fixture-unified', 'title': ['Efficient inference fixture'],
        'container-title': ['Fixture Journal'], 'type': 'journal-article',
        'published': {'date-parts': [[2026, 11, 20]]},
        'author': [{'given': 'Fixture', 'family': 'Author'}],
    }], 'total-results': 1, 'next-cursor': '*'}}
    def fetch(path, source):
        calls.append(source['id'])
        return json.dumps(payload).encode(), None, None
    monkeypatch.setattr(service, 'fetch', fetch)
    settings = Settings(tmp_path/'scope.sqlite3', 'fixture-scope', 'fixture-scope-password')
    with TestClient(create_app(settings)) as client:
        login(client)
        saved = client.put('/api/v1/sources/schedule', json={'enabled': False, 'interval_minutes': 360,
            'config': {'sources': ['crossref'], 'research_topics': ['inference'], 'page_size': 1, 'max_pages': 1}})
        assert saved.status_code == 200
        task = client.post('/api/v1/sources/refresh')
        assert task.status_code == 202
        result = wait_for_job(client, task.json()['job_id'])
        assert calls == ['crossref'] and result['status'] == 'completed'
        assert result['config']['sources'] == ['crossref'] and result['config']['research_topics'] == ['inference']
        assert result['stats']['inserted'] == 1


def test_legacy_frozen_scope_keeps_categories_plan_and_parent_semantics(tmp_path, monkeypatch):
    settings = Settings(tmp_path/'legacy.sqlite3', 'fixture-scope', 'fixture-scope-password')
    original = {'sources': ['arxiv'], 'research_topics': ['embodied'], 'categories': ['cs.RO'],
                'mode': 'backfill', 'date_from': '2026-11-01', 'date_to': '2026-11-30',
                'page_size': 1, 'max_pages': 1, 'keywords': [], 'exclude_keywords': []}
    plan = [arxiv_query(['embodied'])]
    def fetch(path, source):
        from urllib.parse import parse_qs, urlparse
        query = parse_qs(urlparse(source['url']).query)
        assert query['start'] == ['1'] and 'cat:cs.RO' in query['search_query'][0]
        assert 'cat:cs.CV' not in query['search_query'][0]
        assert plan[0] in query['search_query'][0]
        return feed([entry(81234, title='Fixture generic industrial robot learning', category='cs.RO')], total=2, start=1), None, None
    monkeypatch.setattr(service, 'fetch', fetch)
    with TestClient(create_app(settings)) as client:
        login(client)
        stats = dict.fromkeys(ingestion.COUNTERS, 0)
        stats.update(fetched=1, pages=1)
        cp = {'arxiv': {'offset': 1, 'pages': 1, 'complete': False, 'reason': 'page_budget',
                        'query_plan': plan, 'query_count': 1}}
        with connect(settings.database_path) as db:
            db.execute('''INSERT INTO source_jobs(id,status,started_at,config,config_key,stats,checkpoints,window_start,window_end)
                VALUES(?,?,?,?,?,?,?,?,?)''', ('fixture-legacy', 'paused', ingestion.stamp(), json.dumps(original),
                    'fixture-original-key', json.dumps(stats), json.dumps(cp), '2026-11-01T00:00:00+00:00', '2026-11-30T23:59:59+00:00'))
        assert client.post('/api/v1/sources/jobs/fixture-legacy/resume').status_code == 202
        result = wait_for_job(client, 'fixture-legacy')
        assert result['status'] == 'completed' and result['stats']['inserted'] == 1
        assert result['config'] == original and result['checkpoints']['arxiv']['query_plan'] == plan
        assert result['checkpoints']['arxiv']['offset'] == 2


def test_schedule_migrates_legacy_selection_without_rewriting_jobs(tmp_path):
    settings = Settings(tmp_path/'migrate.sqlite3', 'fixture-scope', 'fixture-scope-password')
    with TestClient(create_app(settings)) as client:
        raw = {'sources': ['arxiv'], 'research_topics': ['embodied'], 'categories': ['cs.DC']}
        with connect(settings.database_path) as db:
            db.execute('UPDATE source_schedule SET config=? WHERE id=1', (json.dumps(raw),))
        scheduler.initialize(settings.database_path)
        result = scheduler.get_schedule(settings.database_path)['config']
        assert 'embodied' not in result['research_topics'] and len(result['research_topics']) == 8
        assert set(result['categories']) == {'cs.RO', 'cs.CV', 'cs.AI', 'cs.LG'}
        assert result['sources'] == ['arxiv']


def test_proceedings_word_alone_does_not_turn_a_journal_into_a_conference():
    from app.papers.presentation import publication_kind
    record = {'venue': 'Proceedings of Fixture Society'}
    assert publication_kind({}, record) is None
    assert publication_kind({'publication_type': 'journal-article', **record}) == 'journal'
