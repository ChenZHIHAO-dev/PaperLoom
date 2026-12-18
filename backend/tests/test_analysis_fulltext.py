"""完整正文分块/共享调用预算使用离线合成材料，不能替代科学质量评估。"""

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace

import pytest

from app.analysis import automatic, materials, provider, service
from app.db import connect
from test_analysis_automatic import (PAPER_ID, ABSTRACT, app, settings, offline, drive, rows,
                                      put_paper, private_job, fake_model)


def full_material(blocks=None, scope='full_text'):
    blocks = blocks or [{'id': f'pdf-page-{index}', 'page': index,
        'url': f'https://arxiv.org/pdf/{PAPER_ID}v1#page={index}', 'label': f'PDF page {index}',
        'text': f'Fixture text from page {index}. ' + 'source context ' * 40} for index in range(1, 4)]
    return {'title': 'Synthetic source fixture', 'authors': ['Fixture Author'], 'scope': scope, 'blocks': blocks,
            'source_hash': hashlib.sha256(json.dumps(blocks, sort_keys=True).encode()).hexdigest(),
            'paper_version': PAPER_ID + 'v1', 'abstract_is_excerpt': False,
            'metadata': {'source_url': f'https://arxiv.org/pdf/{PAPER_ID}v1',
                         'format': 'pdf' if scope == 'full_text' else 'abstract', 'coverage': scope,
                         'fallback_reason': None, 'parser_version': 'fixture-parser-v1'}}


def cached(monkeypatch, material):
    value = deepcopy(material)
    original = materials.select
    def select(settings, paper):
        return deepcopy(value) if paper['id'] == PAPER_ID else original(settings, paper)
    monkeypatch.setattr(materials, 'select', select)
    monkeypatch.setattr(materials, 'prepare', select)
    return value


def small_model(monkeypatch, calls=None):
    return fake_model(monkeypatch, calls)


def test_transient_fetch_metadata_does_not_trigger_paid_reanalysis(app, monkeypatch):
    app.state.settings = replace(app.state.settings, analysis_max_chars=None)
    fallback = full_material(scope='abstract')
    fallback['metadata'].update(fallback_reason='network_error', retry_after='2000-01-01T00:00:00+00:00')
    material = cached(monkeypatch, fallback)
    calls = small_model(monkeypatch)
    drive(app)
    saved = rows(app.state.settings.database_path)
    material['metadata'].update(fallback_reason='access_denied', retry_after='2099-01-01T00:00:00+00:00', attempted_at='future')
    assert drive(app) == [] and rows(app.state.settings.database_path) == saved and len(calls) == 1
    assert automatic.reading_status(app.state.settings, PAPER_ID, 'zh')['status'] == 'completed'
    material['metadata']['parser_version'] = 'fixture-parser-v2'
    assert len(drive(app)) == 1 and len(calls) == 2


def test_reading_poll_is_read_only_and_no_private_material_is_transmitted(app, monkeypatch):
    cached(monkeypatch, full_material())
    calls = small_model(monkeypatch)
    path = app.state.settings.database_path
    # Private legacy tasks stay in their own table and do not become public sources.
    private_job(app)
    app.state.analysis_executor.run_all()
    before = {table: rows(path, table) for table in ('analysis_jobs', 'paper_analysis_jobs', 'paper_analysis_parts', 'analysis_call_reservations')}
    monkeypatch.setattr(materials, 'prepare', lambda *args: pytest.fail('GET must not prepare sources'))
    for _ in range(5):
        state = automatic.reading_status(app.state.settings, PAPER_ID, 'zh')
        assert state['analysis'] is None and state['material_metadata']['coverage'] == 'full_text'
        assert 'Private manual' not in json.dumps(state)
    assert {table: rows(path, table) for table in before} == before and len(calls) == 0


def test_fulltext_without_an_abstract_is_prepared_before_model_material_validation(app, monkeypatch):
    put_paper(app.state.settings.database_path, abstract='')
    original = materials.select
    ready, material = {}, full_material()
    def select(settings, paper):
        return deepcopy(material) if ready.get(paper['id']) else original(settings, paper)
    def prepare(settings, paper):
        if paper['id'] == PAPER_ID:
            ready[paper['id']] = True
            return deepcopy(material)
        return original(settings, paper)
    monkeypatch.setattr(materials, 'select', select)
    monkeypatch.setattr(materials, 'prepare', prepare)
    monkeypatch.setattr(materials, 'preparation_due', lambda settings, paper: paper['id'] == PAPER_ID and not ready.get(PAPER_ID))
    calls = small_model(monkeypatch)
    assert automatic.reading_status(app.state.settings, PAPER_ID, 'zh')['status'] == 'material_unavailable'
    assert len(drive(app)) == 1 and calls
    assert automatic.reading_status(app.state.settings, PAPER_ID, 'zh')['analysis']['material_scope'] == 'full_text'


def test_shared_per_call_allowance_is_atomic_for_public_and_private(app):
    config = replace(app.state.settings, analysis_daily_requests=1)
    barrier = threading.Barrier(2)
    def reserve(owner):
        barrier.wait(timeout=2)
        with connect(config.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            return service.reserve_call(db, config, owner, 'fixture-' + owner, 1, start=True)
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(reserve, ('public', 'private')))
    assert sorted(results) == [False, True]
    assert len(rows(config.database_path, 'analysis_call_reservations')) == 1


def test_legacy_public_abstract_is_explicit_and_never_reused_as_fulltext(app, monkeypatch):
    path = app.state.settings.database_path
    with connect(path) as db:
        paper = automatic.raw_paper(db, PAPER_ID)
        material = service.material_for(paper)
        data = {'language': 'zh', 'material_scope': 'abstract', 'material_is_excerpt': False,
                'source_hash': material['source_hash'], 'paper_version': material['paper_version']}
        db.execute('INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            ('legacy-public', PAPER_ID, 'zh', 'legacy-cache', 'completed', json.dumps(data), json.dumps(material),
             json.dumps(automatic.policy_for(app.state.settings, 'zh')), service.stamp(), service.stamp(), '{}', None))
    automatic.initialize(path)
    cached(monkeypatch, full_material())
    state = automatic.reading_status(app.state.settings, PAPER_ID, 'zh')
    assert state['status'] == 'stale' and state['analysis']['material_scope'] == 'abstract'
    assert state['analysis']['material_metadata']['coverage'] == 'abstract'
    assert state['analysis']['material_metadata']['parser_version'] == 'legacy-abstract-v1'
    assert state['material_metadata']['coverage'] == 'full_text'
