"""投稿快捷筛选、视角覆盖度与详情深链的离线契约检查。"""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.deadlines import service
from app.main import create_app
from app.settings import Settings

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)


def row(venue_id, *, source='official', eligibility='new_submission', kind='conference',
        rank='A', field='ai', date='2027-01-05'):
    return {'id': venue_id, 'name': venue_id.upper(), 'full_name': 'Full '+venue_id,
            'kind': kind, 'source_kind': source, 'submission_eligibility': eligibility,
            'ccf_rank': rank, 'ccf_field_id': field, 'ccf_field_zh': field, 'ccf_field_en': field,
            'research_tags': ['ai'], 'status': 'upcoming',
            'next_deadline': {'date': date, 'days_remaining': 16}, 'events': []}


@pytest.fixture
def records(monkeypatch):
    rows = [row('icml'), row('osdi', eligibility='existing_abstract', field='se'),
            row('sosp', eligibility='closed'), row('hpca', source='community', rank='B'),
            row('micro', source='unknown', eligibility='unknown'),
            row('other', source='community'), row('journal', kind='journal', source='unknown')]
    monkeypatch.setattr(service, 'records', lambda *args, **kwargs: rows)
    return rows


def query(**kwargs):
    return service.query_records(now=NOW, rank='all', field='all', status='all', **kwargs)


def test_quick_filters_combine_before_totals_and_paging(records):
    result = query(new_submission_only=True, official_only=True, limit=1)
    assert result['total'] == 1
    assert [item['id'] for item in result['items']] == ['icml']
    assert result['has_more'] is False
    # 社区、已注册摘要、已关闭和未知资格均不能混入。
    assert query(new_submission_only=True)['total'] == 3
    assert query(official_only=True)['total'] == 3
    assert query(new_submission_only=True, kind='journal')['total'] == 0


def test_scope_coverage_ignores_user_filters_and_pagination(records):
    expected = {'official': 3, 'community': 2, 'unknown': 1, 'total': 6}
    assert query()['coverage'] == expected
    result = service.query_records(now=NOW, profile='all', rank='B', field='se', status='expired',
                                   query='not found', tags='arch', days=30, new_submission_only=True,
                                   official_only=True, offset=20, limit=1)
    assert result['total'] == 0 and result['coverage'] == expected
    assert query(kind='journal')['coverage'] == {'official': 0, 'community': 0, 'unknown': 1, 'total': 1}


def test_scope_coverage_obeys_profile_kind_and_explicit_ids(records):
    assert query(profile='ai_systems')['coverage'] == {'official': 3, 'community': 1, 'unknown': 1, 'total': 5}
    assert query(ids='icml,hpca,journal')['coverage'] == {'official': 1, 'community': 1, 'unknown': 0, 'total': 2}
    empty = query(ids='', priority_ids='icml', official_only=True)
    assert empty['items'] == [] and empty['total'] == 0
    assert empty['coverage'] == {'official': 0, 'community': 0, 'unknown': 0, 'total': 0}


def test_priority_groups_retain_requested_order_after_quick_filter(records):
    records[0]['next_deadline']['date'] = '2027-02-10'
    first = query(new_submission_only=True, priority_ids='icml,hpca', sort='deadline', limit=1)
    second = query(new_submission_only=True, priority_ids='icml,hpca', sort='deadline', limit=1, offset=1)
    assert first['total'] == second['total'] == 3
    assert first['items'][0]['id'] == 'hpca'
    assert second['items'][0]['id'] == 'icml'


def test_public_detail_ignores_list_filters_and_uses_exact_id(tmp_path, records):
    settings = Settings(database_path=tmp_path/'test.sqlite3', admin_username='test',
                        admin_password='isolated-filter-test-password')
    with TestClient(create_app(settings)) as client:
        result = client.get('/api/v1/deadlines/osdi?rank=C&official_only=true&ids=icml')
        assert result.status_code == 200
        assert result.json()['id'] == 'osdi'
        assert client.get('/api/v1/deadlines/OSDI').status_code == 404
        assert client.get('/api/v1/deadlines/missing').status_code == 404
        # 静态日历路由不被动态详情路由抢占。
        assert client.get('/api/v1/deadlines/calendar.ics?ids=').status_code == 409


def test_http_quick_filter_boolean_validation_and_coverage(tmp_path, records):
    settings = Settings(database_path=tmp_path/'test.sqlite3', admin_username='test',
                        admin_password='isolated-filter-test-password')
    with TestClient(create_app(settings)) as client:
        response = client.get('/api/v1/deadlines?rank=all&field=all&status=all'
                              '&new_submission_only=true&official_only=true&limit=1')
        assert response.status_code == 200
        assert response.json()['total'] == 1
        assert response.json()['items'][0]['id'] == 'icml'
        assert response.json()['coverage']['total'] == 6
        assert client.get('/api/v1/deadlines?official_only=invalid').status_code == 422
        assert client.get('/api/v1/deadlines?new_submission_only=invalid').status_code == 422
