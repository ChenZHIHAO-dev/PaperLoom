"""Frozen public book-pair acceptance plus independent adversarial topic/context checks."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.settings import Settings
from app.sources import scheduler
from app.papers.identity import deduplicate,match_reason,resolve_id
from app.topics.catalog import classify_paper

GOLD=json.loads((Path(__file__).parent/'fixtures/catalog_identity_gold.json').read_text(encoding='utf-8'))['cases']


@pytest.mark.parametrize('case',GOLD,ids=lambda value:value['case_id'])
def test_frozen_catalog_identity_acceptance(case):
    assert bool(match_reason(case['left'],case['right']))==case['expected_merge'],case['basis']


@pytest.mark.parametrize('title,tags,expected',[
    ('The Use of Photocycloaddition Reactions to Drive Mechanical Motions Resembling Humanoid Movements',[],None),
    ('Coordinated beak-tongue mechanics enable dexterous seed manipulation in songbirds',[],None),
    ('Bimanual manipulation in healthy human participants',[],None),
    ('Humanoid whole-body control',['cs.RO'],'embodied_locomotion'),
    ('Quadruped whole-body control for robot locomotion',[],'embodied_locomotion'),
    ('Dexterous manipulation with a tactile robotic hand',[],'embodied_manipulation'),
])
def test_research_scope_requires_robot_context_for_animal_or_chemistry_lookalikes(title,tags,expected):
    result=classify_paper({'title':title,'abstract':'','tags':tags})
    assert (expected in result) if expected else not result


def test_aliases_work_for_detail_saves_notes_export_and_restart(tmp_path,monkeypatch):
    monkeypatch.setattr(scheduler.Scheduler,'start',lambda self:None)
    monkeypatch.setattr(scheduler.Scheduler,'stop',lambda self:None)
    settings=Settings(tmp_path/'aliases.sqlite3','fixture-api-alias','fixture-api-alias-password')
    first=GOLD[0]
    with TestClient(create_app(settings)) as client:
        with connect(settings.database_path) as db:
            for value in [first['left'],first['right']]:
                paper={**value,'arxiv_id':value.get('arxiv_id') or '', 'abstract':'','tags':[],
                    'title_zh':'','summary_zh':'','summary_en':'','reading':{},'reading_scope':'metadata_only',
                    'published_at':'2025','url':value['source_url'],'cover_style':'attention'}
                db.execute('INSERT INTO papers VALUES(?,?)',(paper['id'],json.dumps(paper)))
        report=deduplicate(settings.database_path)
        assert report['merged']==1
        alias=report['groups'][0]['merged_ids'][0]
        canonical=report['groups'][0]['canonical_id']
        assert client.get('/api/v1/papers/'+alias).json()['id']==canonical
        assert client.post('/api/v1/auth/login',json={'username':settings.admin_username,'password':settings.admin_password}).status_code==200
        assert client.put('/api/v1/library/'+alias,json={'saved':True}).status_code==200
        assert client.patch('/api/v1/library/'+alias+'/note',json={'note':'Fixture API note'}).status_code==200
        assert client.get('/api/v1/papers/'+canonical).json()['note']=='Fixture API note'
        exported=client.get('/api/v1/export',params={'ids':alias+','+canonical})
        assert exported.status_code==200 and exported.text.count('@misc{')==1
        public=client.get('/api/v1/papers/'+alias).json()
        assert len(public['acquisition_sources'])>=2
    with TestClient(create_app(settings)) as client:
        assert resolve_id(settings.database_path,alias)==canonical
        assert client.get('/api/v1/papers/'+alias).json()['id']==canonical
