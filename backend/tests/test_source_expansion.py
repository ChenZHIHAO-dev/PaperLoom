"""New source wiring, shared filtering and transport bounds use synthetic material."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.settings import Settings
from app.sources.adapters import SOURCES, base_paper
from app.sources.config import IngestionConfig
from app.sources import service, scheduler
from app.sources.ingestion import COUNTERS, write_papers, filter_reason
from app.sources.platforms import platform_request, parse_platform_page
from app.papers.presentation import publication_info
from test_extra_catalogs import directory, cvf_record, corl_record


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler.Scheduler, 'start', lambda self: None)
    monkeypatch.setattr(scheduler.Scheduler, 'stop', lambda self: None)
    settings = Settings(tmp_path / 'extra-sources.sqlite3', 'fixture-extra', 'fixture-extra-password')
    with TestClient(create_app(settings)):
        yield settings.database_path


def test_all_registered_sources_fit_one_scope_without_forcing_arxiv(database):
    config = IngestionConfig(sources=list(SOURCES), research_topics=['inference'])
    assert len(config.sources) == 11
    assert {'cvpr2025','corl2025','iclr2025','neurips2025','tmlr'} <= set(config.sources)
    assert IngestionConfig(sources=['tmlr'], research_topics=['inference']).sources == ['tmlr']


@pytest.mark.parametrize('source_id,record', [('cvpr2025',cvf_record),('corl2025',corl_record)])
def test_new_catalogs_use_shared_paging_and_actual_publication_type(source_id, record):
    config = IngestionConfig(sources=[source_id], page_size=2, max_pages=1)
    source = platform_request(SOURCES[source_id], config, {'offset':0})
    assert source['url'] == SOURCES[source_id]['url']
    body = directory(source_id, [record(index) for index in range(3)])
    first = parse_platform_page(source_id, body, config, {'offset':0})
    last = parse_platform_page(source_id, body, config, {'offset':2})
    assert first.total == last.total == 3 and first.raw_count == 2 and last.raw_count == 1
    assert not first.checkpoint['complete'] and last.checkpoint['complete']
    paper = {**first.papers[0], 'fetch_channel':source['kind']}
    assert publication_info(paper)['kind'] == 'conference'
    assert publication_info(paper)['status'] == 'source_record'


def test_openreview_time_filter_counts_outside_window_and_bootstraps_fixed_venues():
    config = IngestionConfig(sources=['iclr2025'], research_topics=['inference'])
    paper = {'title':'FlashAttention', 'abstract':'', 'tags':[], 'openreview_source_id':'iclr2025',
             'updated_at':'2025-01-01T00:00:00+00:00'}
    cp = {'window_start':'2026-11-01T00:00:00+00:00','window_end':'2026-12-01T00:00:00+00:00'}
    job = {'checkpoints':{'iclr2025':cp}}
    assert filter_reason(paper, config, job) == 'outside_window'
    cp['bootstrap_catalog'] = True
    assert filter_reason(paper, config, job) is None
    assert publication_info({**paper,'venue':'ICLR 2025','publication_type':'proceedings-article',
                             'fetch_channel':'official_openreview_api'})['kind'] == 'conference'
    assert publication_info({**paper,'venue':'Transactions on Machine Learning Research',
        'publication_type':'journal-article','fetch_channel':'official_openreview_api'})['kind'] == 'journal'


def test_old_openreview_snapshots_cannot_overwrite_new_metadata_or_private_records(database):
    paper = base_paper('openreview-fixture-public-note', 'FlashAttention synthetic fixture', '2025',
                       'OpenReview', 'https://openreview.net/forum?id=fixture-public-note')
    paper.update({'openreview_source_id':'iclr2025','source_version':'openreview-tmdate-1760000000000',
                  'updated_at':'2026-11-20T00:00:00+00:00'})
    with connect(database) as db:
        write_papers(db, [paper.copy()], SOURCES['iclr2025'], dict.fromkeys(COUNTERS,0))
        user = db.execute('SELECT id FROM users').fetchone()[0]
        db.execute('INSERT INTO library(user_id,paper_id,saved,note) VALUES(?,?,1,?)',
                   (user,paper['id'],'Fixture private note'))
        stats = dict.fromkeys(COUNTERS,0)
        write_papers(db, [{**paper,'title':'Older fixture','source_version':'openreview-tmdate-1750000000000',
                          'updated_at':'2026-11-19T00:00:00+00:00'}], SOURCES['iclr2025'], stats)
        current = json.loads(db.execute('SELECT data FROM papers WHERE id=?',(paper['id'],)).fetchone()[0])
        assert current['title'] == paper['title'] and stats['older_skipped'] == 1
        assert db.execute('SELECT note FROM library WHERE paper_id=?',(paper['id'],)).fetchone()[0] == 'Fixture private note'


def test_only_registered_cvf_catalog_receives_larger_response_budget(database, monkeypatch):
    requested = []
    class Response:
        headers = {'Content-Type':'text/html'}
        def __enter__(self): return self
        def __exit__(self,*args): return False
        def read(self,size):
            requested.append(size)
            return b'x' * min(5 * 1024 * 1024, size)
    class Opener:
        def open(self,*args,**kwargs): return Response()
    monkeypatch.setattr(service,'build_opener',lambda *args:Opener())
    monkeypatch.setattr(service,'reserve_request',lambda path:None)
    assert len(service.fetch(database,SOURCES['cvpr2025'])[0]) == 5 * 1024 * 1024
    with pytest.raises(ValueError,match='4 MiB'):
        service.fetch(database,{**SOURCES['corl2025'],'max_bytes':100 * 1024 * 1024})
    assert requested == [12 * 1024 * 1024 + 1, 4 * 1024 * 1024 + 1]
