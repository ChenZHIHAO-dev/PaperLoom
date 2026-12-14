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
    calls = [] if calls is None else calls
    def generate(settings, material, language):
        calls.append({'material': deepcopy(material), 'language': language})
        absent = {'status': 'not_reported', 'text': '', 'evidence': []}
        content = {'sections': {key: deepcopy(absent) for key in service.FIELDS},
                   'conditions': {key: deepcopy(absent) for key in service.CONDITIONS}}
        block = material['blocks'][0]
        quote = block['text'][:150]
        content['sections']['method'] = {'status': 'supported', 'text': quote,
            'evidence': [{'block_id': block['id'], 'quote': quote}]}
        return {'content': content, 'usage': {'input_tokens': 30, 'output_tokens': 10}}
    monkeypatch.setattr(service, 'generate', generate)
    return calls


def test_fulltext_all_blocks_are_analyzed_with_links_and_pre_result_metadata(app, monkeypatch):
    app.state.settings = replace(app.state.settings, analysis_max_chars=1000)
    material = cached(monkeypatch, full_material())
    calls = small_model(monkeypatch)
    state = automatic.reading_status(app.state.settings, PAPER_ID, 'zh')
    assert state['analysis'] is None and state['material_metadata'] == material['metadata']
    ids = automatic.enqueue_due(app.state.settings)
    queued = automatic.reading_status(app.state.settings, PAPER_ID, 'zh')['analysis']
    assert queued['material_scope'] == 'full_text' and queued['material_metadata']['format'] == 'pdf'
    assert queued['result'] is None and queued['chunk_progress'] == {'completed': 0, 'total': 3}
    assert set(drive(app)) == set(ids) and len(calls) == 6
    for language in ('zh', 'en'):
        sent = [block for call in calls if call['language'] == language for block in call['material']['blocks']]
        assert sent == material['blocks']
        state = automatic.reading_status(app.state.settings, PAPER_ID, language)
        job = state['analysis']
        assert job['status'] == 'completed' and job['chunk_progress'] == {'completed': 3, 'total': 3}
        assert job['result']['material_blocks'] == material['blocks']
        assert job['result']['usage'] == {'input_tokens': 90, 'output_tokens': 30}
        assert {item['block_id'] for item in job['result']['sections']['method']['evidence']} == {block['id'] for block in material['blocks']}
        assert all(block['url'].endswith('#page=' + str(block['page'])) for block in job['result']['material_blocks'])
    assert drive(app) == [] and len(calls) == 6


def test_large_single_block_above_24k_is_split_completely_without_loss(app, monkeypatch):
    text = 'Synthetic readable source text. ' * 1100
    original = {'id': 'html-real-section', 'text': text, 'label': 'Method', 'url': 'https://arxiv.org/html/' + PAPER_ID + 'v1#S3'}
    material = full_material([original])
    material['metadata'].update(format='html', source_url='https://arxiv.org/html/' + PAPER_ID + 'v1')
    cached(monkeypatch, material)
    calls = small_model(monkeypatch)
    assert len(text) > 24000 and len(drive(app)) == 2
    for language in ('zh', 'en'):
        blocks = [block for call in calls if call['language'] == language for block in call['material']['blocks']]
        assert ''.join(block['text'] for block in blocks) == text
        assert len({block['id'] for block in blocks}) == 2
        assert all(block['source_block_id'] == original['id'] and block['url'] == original['url'] for block in blocks)
        assert all(sum(len(block['text']) for block in call['material']['blocks']) <= 24000 for call in calls)
        assert automatic.reading_status(app.state.settings, PAPER_ID, language)['analysis']['material_scope'] == 'full_text'


def test_exhausted_daily_budget_resumes_only_remaining_chunks_next_day(app, monkeypatch):
    app.state.settings = replace(app.state.settings, analysis_max_chars=1000, analysis_daily_requests=3)
    cached(monkeypatch, full_material())
    calls = small_model(monkeypatch)
    drive(app)
    path = app.state.settings.database_path
    assert len(calls) == 3 and len(rows(path, 'analysis_call_reservations')) == 3
    completed = [row for row in rows(path, 'paper_analysis_parts') if row['status'] == 'completed']
    assert len(completed) == 3
    assert {row['status'] for row in rows(path)} == {'budget_wait'}
    assert all(row['result'] is None for row in rows(path))
    assert drive(app) == [] and len(calls) == 3
    monkeypatch.setattr(service, 'stamp', lambda: '2099-01-02T00:00:01+00:00')
    assert len(drive(app)) == 2 and len(calls) == 6
    assert len(rows(path, 'analysis_call_reservations')) == 6
    assert all(row['status'] == 'completed' for row in rows(path))
    assert [row for row in rows(path, 'paper_analysis_parts') if row in completed] == completed
    for language in ('zh', 'en'):
        source_ids = [block['id'] for call in calls if call['language'] == language for block in call['material']['blocks']]
        assert len(source_ids) == len(set(source_ids)) == 3


def test_failed_chunk_retains_progress_and_explicit_retry_does_not_recall_completed_parts(app, monkeypatch):
    app.state.settings = replace(app.state.settings, analysis_max_chars=1000)
    cached(monkeypatch, full_material())
    calls = small_model(monkeypatch)
    valid = service.generate
    failed = []
    def generate(settings, material, language):
        if language == 'zh' and material['blocks'][0]['id'] == 'pdf-page-2':
            failed.append(material['blocks'][0]['id'])
            raise provider.ProviderError('provider_connection')
        return valid(settings, material, language)
    monkeypatch.setattr(service, 'generate', generate)
    drive(app)
    old = automatic.reading_status(app.state.settings, PAPER_ID, 'zh')['analysis']
    assert old['status'] == 'failed' and old['chunk_progress']['completed'] == 1
    assert drive(app) == [] and failed == ['pdf-page-2']
    monkeypatch.setattr(service, 'generate', valid)
    retry = automatic.retry_failed(app.state.settings, PAPER_ID, apply=True)
    assert retry['candidates'] == 1
    assert drive(app) == retry['queued']
    assert len([call for call in calls if call['language'] == 'zh' and call['material']['blocks'][0]['id'] == 'pdf-page-1']) == 1
    assert automatic.reading_status(app.state.settings, PAPER_ID, 'zh')['analysis']['status'] == 'completed'
    assert next(row for row in rows(app.state.settings.database_path) if row['id'] == old['id'])['status'] == 'failed'


def test_transient_fetch_metadata_does_not_trigger_paid_reanalysis(app, monkeypatch):
    app.state.settings = replace(app.state.settings, analysis_max_chars=1000)
    fallback = full_material(scope='abstract')
    fallback['metadata'].update(fallback_reason='network_error', retry_after='2000-01-01T00:00:00+00:00')
    material = cached(monkeypatch, fallback)
    calls = small_model(monkeypatch)
    drive(app)
    saved = rows(app.state.settings.database_path)
    material['metadata'].update(fallback_reason='access_denied', retry_after='2099-01-01T00:00:00+00:00', attempted_at='future')
    assert drive(app) == [] and rows(app.state.settings.database_path) == saved and len(calls) == 6
    assert automatic.reading_status(app.state.settings, PAPER_ID, 'zh')['status'] == 'completed'
    material['metadata']['parser_version'] = 'fixture-parser-v2'
    assert len(drive(app)) == 2 and len(calls) == 12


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
    assert {table: rows(path, table) for table in before} == before and len(calls) == 1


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
    assert len(drive(app)) == 2 and calls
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
