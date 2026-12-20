"""同步状态只返回可公开的分类；建议建账号不能替代论文截止。"""
from datetime import datetime, timezone
import json
from urllib.error import HTTPError, URLError

import pytest

from app.deadlines import service

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
PREVIOUS = "2026-12-01T00:00:00+00:00"


def test_icml_primary_deadline_is_abstract_not_account_advice():
    icml = next(row for row in service.records(now=NOW) if row['id'] == 'icml')
    assert any(event['type'] == 'account_creation' for event in icml['events'])
    assert icml['next_deadline']['type'] == 'abstract'
    assert icml['next_deadline']['date'] == '2027-01-14'
    assert icml['submission_eligibility'] == 'new_submission'


@pytest.mark.parametrize('kind', ['account', 'account_creation', 'openreview_account', 'registration'])
def test_advisory_only_record_never_claims_submission_available(monkeypatch, kind):
    directory = [{'id':'icml','name':'ICML','kind':'conference','ccf_field_id':'ai','ccf_rank':'A'}]
    snapshot = [{'id':'icml','name':'ICML','year':2027,'events':[
        {'type':kind,'date':'2026-12-31','timezone':'AoE','precision':'date','track':'main'}]}]
    monkeypatch.setattr(service, '_load', lambda name, fallback: directory if name == 'directory.json' else snapshot)
    row = service.records(now=NOW)[0]
    assert row['next_deadline'] is None and row['submission_eligibility'] == 'unknown'
    assert row['events'][0]['type'] == kind
    assert service.query_records(now=NOW,new_submission_only=True,status='all')['total'] == 0


def test_empty_sync_status_has_all_four_sources():
    status = service.sync_status(None, NOW)
    assert set(status['provider_status']) == set(service.PROVIDERS)
    for row in status['provider_status'].values():
        assert row == {'status':'never','last_attempt':None,'last_success':None,'error_class':None}


@pytest.mark.parametrize('error,category', [
    (TimeoutError('proxy private secret'), 'timeout'),
    (URLError(TimeoutError('private secret')), 'timeout'),
    (HTTPError('https://private.invalid/token', 503, 'secret', None, None), 'http_error'),
    (URLError('private connection refused'), 'http_error'),
    (ValueError('private malformed source'), 'parse_error'),
    (ValueError('unexpected_redirect'), 'redirect_blocked'),
    (ValueError('Official source redirected; review its registered URL'), 'redirect_blocked'),
    (ValueError('Official date source redirected; review the registered URL'), 'redirect_blocked'),
])
def test_refresh_persists_sanitized_error_category_and_preserves_snapshot(tmp_path, monkeypatch, error, category):
    path = tmp_path / 'db'
    old = {'id':'icml','year':2027,'events':[]}
    service._save(path, {'schema_version':1,'community':[{'title':'saved'}],
        'official_items':[old],'last_success':PREVIOUS,
        'provider_status':{'community':{'status':'ok','last_success':PREVIOUS}}})
    def failing(): raise error
    monkeypatch.setattr(service,'fetch_community',failing)
    monkeypatch.setattr(service,'official_fetchers',lambda: {
        'official_'+name: (lambda name=name: {'id':name,'events':[]}) for name in ['icml','mlsys','iclr']})
    status = service.refresh(path,NOW)
    row = status['provider_status']['community']
    assert row['error_class'] == category and row['last_success'] == PREVIOUS
    assert row['last_attempt'] == NOW.isoformat() and row['status'] == 'error'
    assert status['status'] == 'degraded' and status['last_success'] == PREVIOUS
    assert service.read_cache(path)['community'] == [{'title':'saved'}]
    assert 'private' not in json.dumps(status) and 'secret' not in json.dumps(status)
    assert all(status['provider_status'][key]['status']=='ok' for key in service.PROVIDERS[1:])


def test_public_sync_status_whitelists_legacy_cache_fields(tmp_path):
    path = tmp_path / 'db'
    service._save(path, {'schema_version':1,'status':'degraded','message':'private raw exception',
        'last_attempt':'private token','provider_status':{
        'community':{'status':'error','error':'private URL','error_class':'private category',
            'last_attempt':'private','last_success':PREVIOUS,'unexpected':'secret'},
        'private_provider':{'status':'error','error':'secret'}}})
    status = service.sync_status(path,NOW)
    assert status['last_attempt'] is None
    assert status['provider_status']['community']['error_class'] is None
    assert set(status['provider_status']) == set(service.PROVIDERS)
    assert 'private' not in json.dumps(status) and 'secret' not in json.dumps(status)


def test_interrupted_source_running_state_and_success_reset(tmp_path, monkeypatch):
    path = tmp_path / 'db'
    service._save(path, {'schema_version':1,'status':'running','last_attempt':PREVIOUS,
        'provider_status':{'community':{'status':'running','last_success':PREVIOUS,
                                     'error_class':'timeout'}}})
    status = service.sync_status(path,NOW)
    assert status['provider_status']['community']['status'] == 'interrupted'
    monkeypatch.setattr(service,'fetch_community',lambda: [])
    monkeypatch.setattr(service,'official_fetchers',lambda: {})
    refreshed = service.refresh(path,NOW)
    assert refreshed['provider_status']['community']['error_class'] is None
    assert refreshed['provider_status']['community']['last_success'] == NOW.isoformat()


@pytest.mark.parametrize('raw', ['9999-12-31T23:59:59+00:00', '9999-12-31T23:59:59-12:00'])
def test_extreme_legacy_timestamp_never_breaks_sync_status(tmp_path, raw):
    path = tmp_path / 'db'
    service._save(path, {'schema_version':1,'status':'degraded','last_attempt':raw,
        'last_success':raw,'provider_status':{'community':{'status':'error',
            'last_attempt':raw,'last_success':raw,'error_class':'timeout'}}})
    status = service.sync_status(path,NOW)
    assert status['next_check'] == NOW.isoformat()
    assert set(status['provider_status']) == set(service.PROVIDERS)
    assert status['provider_status']['community']['error_class'] == 'timeout'
    if raw.endswith('-12:00'):
        assert status['last_attempt'] is None
        assert status['provider_status']['community']['last_success'] is None
