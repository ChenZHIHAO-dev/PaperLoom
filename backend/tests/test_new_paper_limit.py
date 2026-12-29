"""Global new-paper quotas use synthetic inputs and never call deployed sources."""
import hashlib
import json
import time
from datetime import timedelta
from urllib.parse import parse_qs,urlparse

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.db import connect
from app.sources import service,scheduler,ingestion
from app.sources.config import IngestionConfig
from test_ingestion import settings,sign_in,run,entry,feed,paged_fetch,wait_for_job,BASE_CONFIG


@pytest.fixture(autouse=True)
def offline_scheduler(monkeypatch):
    monkeypatch.setattr(scheduler.Scheduler,'start',lambda self:None)
    monkeypatch.setattr(scheduler.Scheduler,'stop',lambda self:None)


@pytest.mark.parametrize('value',[0,-1,10001,1.5,True,'2'])
def test_reject_invalid_new_limits(settings,value):
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        response=client.post('/api/v1/sources/refresh',json={**BASE_CONFIG,'max_new_papers':value})
        assert response.status_code==422


def test_legacy_hash_and_scope_key_stay_compatible():
    config=IngestionConfig(**BASE_CONFIG)
    before=config.model_dump(mode='json');before.pop('max_new_papers');before.pop('research_topics')
    expected=hashlib.sha256(json.dumps(before,sort_keys=True).encode()).hexdigest()
    assert config.key()==expected
    assert IngestionConfig(**BASE_CONFIG,max_new_papers=2).key(scope=True)==config.key(scope=True)
    assert IngestionConfig(**BASE_CONFIG,max_new_papers=2).key()!=config.key()


def test_cap_mid_page_and_later_cycles_keep_every_candidate(settings,monkeypatch):
    calls=[];records=[entry(71000+i) for i in range(5)]
    monkeypatch.setattr(service,'fetch',paged_fetch(records,calls))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        config={'page_size':5,'max_pages':3,'max_new_papers':2}
        first=run(client,config)
        assert first['status']=='limited' and first['stats']['inserted']==2
        assert first['stats']['deferred']==3 and not first['resumable']
        assert first['checkpoints']['arxiv']['offset']==0
        assert client.post('/api/v1/sources/jobs/'+first['id']+'/resume').status_code==409
        second=run(client,config,force=True)
        assert second['status']=='limited' and second['stats']['inserted']==2
        assert second['stats']['unchanged']==2 and second['continuation_from_job_id']==first['id']
        assert (second['window_start'],second['window_end'])==(first['window_start'],first['window_end'])
        third=run(client,config,force=True)
        assert third['status']=='completed' and third['stats']['inserted']==1
        assert third['checkpoints']['arxiv']['offset']==5
        assert client.get('/api/v1/sources/status').json()['live_records']==5
        assert [offset for offset,_ in calls]==[0,0,0]


def test_cap_is_shared_across_sources_and_duplicate_records(settings,monkeypatch):
    records=[entry(72000+i) for i in range(3)]
    crossref={'status':'ok','message':{'items':[{'DOI':f'10.9999/limit{i}', 'title':[f'Fixture formal neural architecture method {i}'],
        'type':'journal-article','container-title':['Fixture Journal'],'published':{'date-parts':[[2026,11,20]]},
        'author':[{'given':'Alice','family':'Fixture'},{'given':'Bob','family':'Example'}]} for i in range(3)],'total-results':3}}
    calls=[]
    def fetch(path,source):
        calls.append(source['id'])
        return (feed(records,total=3) if source['id']=='arxiv' else json.dumps(crossref).encode()),None,None
    monkeypatch.setattr(service,'fetch',fetch)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        config={'sources':['arxiv','crossref'],'page_size':5,'max_new_papers':4}
        first=run(client,config)
        assert first['status']=='limited' and first['stats']['inserted']==4
        second=run(client,config,force=True)
        assert second['status']=='completed' and second['stats']['inserted']==2
        assert second['stats']['unchanged']==1
        assert calls==['arxiv','crossref','crossref']


def test_fallback_feed_cannot_exceed_new_limit(settings,monkeypatch):
    def fetch(path,source):
        if source['kind']!='official_atom_feed':raise OSError('Fixture API unavailable')
        return feed([entry(73000+i) for i in range(8)]),None,None
    monkeypatch.setattr(service,'fetch',fetch)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        result=run(client,{'page_size':1,'max_new_papers':2})
        assert result['status']=='limited' and result['stats']['inserted']==2
        assert result['stats']['fetched']==8 and result['stats']['deferred']==6
        assert result['checkpoints']['arxiv']['offset']==0


def test_limit_survives_continuation_and_waits_for_normal_interval(settings,monkeypatch):
    # 增量窗口随运行日移动，合成记录的更新时间也应落在最近 30 天内。
    updated = (scheduler.utcnow() - timedelta(hours=1)).isoformat()
    calls = []
    records = [entry(74000+i, title=f'Efficient inference fixture number {i}', updated=updated)
               for i in range(5)]
    monkeypatch.setattr(service,'fetch',paged_fetch(records,calls))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        value={'enabled':True,'interval_minutes':360,'config':{'sources':['arxiv'],
            'research_topics':['inference'],'page_size':1,'max_pages':1,'max_new_papers':2}}
        assert client.put('/api/v1/sources/schedule',json=value).status_code==200
        response=client.post('/api/v1/sources/schedule/run'); identifier=response.json()['job_id']
        first=wait_for_job(client,identifier)
        client.app.state.source_executor.submit(lambda:None).result(timeout=2)
        assert first['status']=='paused' and first['stats']['inserted']==1
        with connect(settings.database_path) as db:
            db.execute('UPDATE source_schedule SET next_run_at=?',((scheduler.utcnow()-timedelta(seconds=1)).isoformat(),))
        result=scheduler.dispatch(client.app)
        second=wait_for_job(client,result['job_id'])
        client.app.state.source_executor.submit(lambda:None).result(timeout=2)
        state=scheduler.get_schedule(settings.database_path)
        assert second['id']==first['id'] and second['stats']['inserted']==2 and second['status']=='limited'
        assert state['next_run_at']>(scheduler.utcnow()+timedelta(minutes=350)).isoformat()
        assert scheduler.dispatch(client.app) is None


def test_saved_limit_persists_without_changing_switches(settings):
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        value={'enabled':False,'interval_minutes':360,'config':{'sources':['arxiv'],'research_topics':['inference'],'max_new_papers':17}}
        assert client.put('/api/v1/sources/schedule',json=value).status_code==200
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        saved=client.get('/api/v1/sources/schedule').json()
        assert saved['enabled'] is False and saved['config']['max_new_papers']==17
        assert client.get('/api/v1/sources/publications/status').json()['schedule']['enabled'] is False


def test_limit_waits_for_saved_interval_even_after_upstream_failure(settings,monkeypatch):
    def fetch(path,source):
        if source['kind']!='official_atom_feed':raise OSError('Fixture API unavailable')
        return feed([entry(75000+i,title=f'Efficient inference example {i}') for i in range(5)]),None,None
    monkeypatch.setattr(service,'fetch',fetch)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        value={'enabled':True,'interval_minutes':360,'config':{'sources':['arxiv'],
            'research_topics':['inference'],'page_size':1,'max_new_papers':2}}
        assert client.put('/api/v1/sources/schedule',json=value).status_code==200
        result=client.post('/api/v1/sources/schedule/run').json()
        job=wait_for_job(client,result['job_id'])
        client.app.state.source_executor.submit(lambda:None).result(timeout=2)
        state=scheduler.get_schedule(settings.database_path)
        assert job['status']=='limited' and job['errors'] and state['last_error']
        assert state['next_run_at']>(scheduler.utcnow()+timedelta(minutes=350)).isoformat()
        assert scheduler.dispatch(client.app) is None


def test_catalog_snapshot_is_retained_across_limited_cycles(settings,monkeypatch):
    from test_platform_paging import catalog
    calls=[]
    def fetch(path,source):
        calls.append(source['id'])
        return catalog('usenix_osdi25',5 if len(calls)==1 else 1),None,None
    monkeypatch.setattr(service,'fetch',fetch)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        config={'sources':['usenix_osdi25'],'page_size':5,'max_new_papers':2}
        first=run(client,config);second=run(client,config,force=True);third=run(client,config,force=True)
        assert [job['stats']['inserted'] for job in [first,second,third]]==[2,2,1]
        assert third['status']=='completed' and calls==['usenix_osdi25']


def test_canonical_duplicates_and_updates_do_not_consume_new_slots(settings):
    from app.sources.adapters import base_paper,SOURCES
    title='Fixture stable paper identity for efficient robot planning'
    def paper(identifier,heading=title):
        value=base_paper(identifier,heading,'2026','Crossref','https://doi.org/10.9999/fixture-limit')
        value.update(authors=['Alice Example','Bob Researcher'],doi='10.9999/fixture-limit',tags=[])
        return value
    with TestClient(create_app(settings)):
        stats=dict.fromkeys(ingestion.COUNTERS,0)
        with connect(settings.database_path) as db:
            ingestion.write_papers(db,[paper('fixture-existing')],SOURCES['crossref'],stats)
            stats=dict.fromkeys(ingestion.COUNTERS,0)
            duplicate=paper('fixture-other-source')
            fresh=paper('fixture-new','Fixture completely separate neural architecture method')
            fresh['doi']='10.9999/fixture-new-limit'
            assert ingestion.write_papers(db,[duplicate,fresh],SOURCES['icml2025'],stats,max_new_papers=1)==0
            assert stats['inserted']==1 and stats['updated']+stats['unchanged']==1
            assert db.execute("SELECT canonical_id FROM paper_aliases WHERE alias_id='fixture-other-source'").fetchone()[0]=='fixture-existing'
