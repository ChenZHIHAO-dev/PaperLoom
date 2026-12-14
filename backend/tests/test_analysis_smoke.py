"""单篇费用验收离线检查：不连接真正的模型或论文网站。"""

import json
from copy import deepcopy
from dataclasses import replace

import pytest

from app.analysis import automatic, materials, provider, service, smoke
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows, put_paper
from test_analysis_fulltext import cached, full_material, small_model


@pytest.fixture
def smoke_settings(app, monkeypatch):
    value = replace(app.state.settings, analysis_enabled=False, analysis_max_chars=1000)
    app.state.settings = value
    cached(monkeypatch, full_material())
    monkeypatch.setattr(automatic, 'enqueue_due', lambda *args, **kwargs: pytest.fail('Smoke must never scan the catalog'))
    monkeypatch.setattr(automatic, 'process_batch', lambda *args: pytest.fail('Smoke must never drive another job'))
    return value


def snapshot(path):
    return {table: rows(path, table) for table in (
        'papers', 'analysis_jobs', 'paper_fulltexts', 'paper_analysis_jobs', 'paper_analysis_parts', 'analysis_call_reservations')}


def test_preview_is_read_only_without_model_configuration_and_does_not_reveal_secrets(smoke_settings, monkeypatch):
    config = replace(smoke_settings, analysis_api_key='', analysis_daily_requests=1)
    monkeypatch.setattr(materials, 'prepare', lambda *args: pytest.fail('Preview cannot download'))
    monkeypatch.setattr(service, 'generate', lambda *args: pytest.fail('Preview cannot charge'))
    before = snapshot(config.database_path)
    report = smoke.preview(config, PAPER_ID)
    assert report['mode'] == 'preview' and not report['configured']
    assert report['language'] == 'zh' and report['material_scope'] == 'full_text' and report['full_text_ready']
    assert report['blocks'] == report['chunks'] == 3 and report['characters'] > 1800
    assert report['daily_limit'] == 1 and report['used_budget'] == 0 and report['cache_job'] is None
    assert snapshot(config.database_path) == before
    output = json.dumps(report)
    assert smoke_settings.analysis_api_key not in output and smoke_settings.analysis_api_base_url not in output
    assert full_material()['blocks'][0]['text'] not in output


def test_missing_configuration_and_global_auto_enabled_refuse_before_any_effect(smoke_settings):
    before = snapshot(smoke_settings.database_path)
    with pytest.raises(smoke.SmokeError, match='analysis_not_configured'):
        smoke.run(replace(smoke_settings, analysis_api_key=''), PAPER_ID)
    for function in (smoke.preview, smoke.run):
        with pytest.raises(smoke.SmokeError, match='disable_global'):
            function(replace(smoke_settings, analysis_enabled=True), PAPER_ID)
    assert snapshot(smoke_settings.database_path) == before


def test_only_requested_canonical_paper_and_default_chinese_job_are_processed(smoke_settings, monkeypatch):
    path = smoke_settings.database_path
    other = put_paper(path, '2611.81099')
    with connect(path) as db:
        primary = automatic.raw_paper(db, PAPER_ID)
        db.execute('INSERT INTO paper_aliases VALUES(?,?,?,?,?)',
            ('fixture-smoke-alias', PAPER_ID, json.dumps(primary), 'fixture', service.stamp()))
        material = service.material_for(other)
        db.execute('INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            ('unrelated-queued', other['id'], 'en', 'unrelated-cache-key', 'queued', '{}',
             json.dumps(material), '{}', service.stamp(), service.stamp(), None, None))
    unrelated = next(row for row in rows(path) if row['id'] == 'unrelated-queued')
    calls = small_model(monkeypatch)
    report = smoke.run(smoke_settings, 'fixture-smoke-alias')
    assert report['paper_id'] == PAPER_ID and report['language'] == 'zh'
    assert report['cache_job']['status'] == 'completed' and report['calls_this_run'] == 3
    assert len(calls) == 3 and {call['language'] for call in calls} == {'zh'}
    saved = rows(path)
    assert len(saved) == 2 and next(row for row in saved if row['id'] == 'unrelated-queued') == unrelated
    assert {(row['paper_id'], row['language']) for row in saved if row['id'] != 'unrelated-queued'} == {(PAPER_ID, 'zh')}
    assert not smoke_settings.analysis_enabled


def test_fixed_daily_cap_shares_existing_calls_and_continues_only_remaining_chunks(smoke_settings, monkeypatch):
    calls = small_model(monkeypatch)
    path = smoke_settings.database_path
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        assert service.reserve_call(db, smoke_settings, 'private', 'fixture-already-paid', start=True)
        service.finish_call(db, 'private', 'fixture-already-paid', '0', 'completed')
    report = smoke.run(smoke_settings, PAPER_ID, max_calls=2)
    assert report['daily_limit'] == 2 and report['used_budget_before'] == 1
    assert report['calls_this_run'] == 1 and report['used_budget_after'] == 2
    assert report['cache_job']['status'] == 'budget_wait'
    assert report['cache_job']['chunk_progress'] == {'completed': 1, 'total': 3}
    before = snapshot(path)
    with pytest.raises(smoke.SmokeError, match='daily_call_budget_exhausted'):
        smoke.run(smoke_settings, PAPER_ID, max_calls=2)
    assert snapshot(path) == before and len(calls) == 1
    monkeypatch.setattr(service, 'stamp', lambda: '2099-03-03T00:00:00+00:00')
    report = smoke.run(smoke_settings, PAPER_ID, max_calls=2)
    assert report['cache_job']['status'] == 'completed' and report['calls_this_run'] == 2
    assert report['used_budget_after'] == 2 and len(calls) == 3
    assert len({call['material']['blocks'][0]['id'] for call in calls}) == 3
    assert len(rows(path)) == 1 and not smoke_settings.analysis_enabled


def test_completed_cache_reuses_result_without_calls_even_if_new_cap_is_already_exceeded(smoke_settings, monkeypatch):
    calls = small_model(monkeypatch)
    first = smoke.run(smoke_settings, PAPER_ID)
    before = snapshot(smoke_settings.database_path)
    again = smoke.run(smoke_settings, PAPER_ID, max_calls=1)
    assert again['cache_job']['id'] == first['cache_job']['id']
    assert again['action'] == 'completed_cache_reused' and again['calls_this_run'] == 0
    assert len(calls) == 3 and snapshot(smoke_settings.database_path) == before
    assert again['cache_job']['usage'] == {'input_tokens': 90, 'output_tokens': 30}


def test_failed_or_interrupted_job_is_not_retried_by_smoke(smoke_settings, monkeypatch):
    calls = []
    def fail(*args):
        calls.append('charged_attempt')
        raise provider.ProviderError('provider_connection')
    monkeypatch.setattr(service, 'generate', fail)
    failed = smoke.run(smoke_settings, PAPER_ID)
    assert failed['cache_job']['status'] == 'failed' and failed['calls_this_run'] == 1
    job_id = failed['cache_job']['id']
    for status in ('failed', 'interrupted'):
        with connect(smoke_settings.database_path) as db:
            db.execute('UPDATE paper_analysis_jobs SET status=? WHERE id=?', (status, job_id))
        before = snapshot(smoke_settings.database_path)
        report = smoke.run(smoke_settings, PAPER_ID)
        assert report['cache_job']['status'] == status and report['action'] == 'not_retried'
        assert report['calls_this_run'] == 0 and snapshot(smoke_settings.database_path) == before
    assert calls == ['charged_attempt'] and len(rows(smoke_settings.database_path)) == 1


def test_fulltext_acceptance_rejects_abstract_fallback_without_charging(smoke_settings, monkeypatch):
    material = full_material(scope='abstract')
    material['metadata']['fallback_reason'] = 'access_denied'
    prepared = []
    monkeypatch.setattr(materials, 'select', lambda *args: deepcopy(material))
    def prepare(settings, paper):
        prepared.append(paper['id'])
        return deepcopy(material)
    monkeypatch.setattr(materials, 'prepare', prepare)
    monkeypatch.setattr(service, 'generate', lambda *args: pytest.fail('An abstract is not fulltext acceptance'))
    report = smoke.preview(smoke_settings, PAPER_ID)
    assert not report['full_text_ready'] and report['material_scope'] == 'abstract'
    with pytest.raises(smoke.SmokeError) as caught:
        smoke.run(smoke_settings, PAPER_ID)
    assert caught.value.code == 'full_text_required' and caught.value.fallback_reason == 'access_denied'
    assert prepared == [PAPER_ID]
    assert rows(smoke_settings.database_path) == rows(smoke_settings.database_path, 'analysis_call_reservations') == []


def test_bilingual_smoke_normalizes_english_request_to_one_chinese_job_and_one_charge(smoke_settings, monkeypatch):
    config = replace(smoke_settings, analysis_bilingual=True, analysis_max_chars=None, analysis_max_output_tokens=None)
    calls = []
    def generate(settings, material, language):
        calls.append((material, language))
        if material.get('source_units'):
            wire = {group: {key: {'status': 'not_reported', 'claims': []} for key in fields}
                    for group, fields in (('sections', service.FIELDS), ('conditions', service.CONDITIONS))}
            wire['sections']['method'] = {'status': 'supported', 'claims': [{
                'text_zh': '该示例描述来源文本的处理方法。', 'text_en': 'The fixture describes how source text is handled.',
                'source_ids': [material['source_units'][0]['id']]}]}
            return {'content': wire, 'usage': {'input_tokens': 80, 'output_tokens': 40}}
        absent = {'status': 'not_reported', 'text': '', 'evidence': []}
        localized = {}
        for code in ('zh', 'en'):
            content = {'sections': {key: deepcopy(absent) for key in service.FIELDS},
                       'conditions': {key: deepcopy(absent) for key in service.CONDITIONS}}
            content['sections']['method'] = {'status': 'supported',
                'text': '该示例描述来源文本的处理方法。' if code == 'zh' else 'The fixture describes how source text is handled.',
                'evidence': [{'block_id': material['blocks'][0]['id'], 'quote': material['blocks'][0]['text'][:100]}]}
            localized[code] = content
        return {'content': localized['zh'], 'localized_content': localized, 'usage': {'input_tokens': 80, 'output_tokens': 40}}
    monkeypatch.setattr(service, 'generate', generate)
    first = smoke.run(config, PAPER_ID, language='en')
    assert first['language'] == 'zh' and first['requested_language'] == 'en'
    assert first['output_languages'] == ['zh', 'en'] and first['calls_this_run'] == 1
    assert len(calls) == 1 and calls[0][1] == 'zh' and calls[0][0]['output_languages'] == ['zh', 'en']
    second = smoke.run(config, PAPER_ID, language='zh')
    assert second['cache_job']['id'] == first['cache_job']['id'] and second['calls_this_run'] == 0
    saved = rows(config.database_path)
    assert len(saved) == 1 and saved[0]['language'] == 'zh'
    assert json.loads(saved[0]['data'])['output_languages'] == ['zh', 'en']
    assert smoke.preview(config, PAPER_ID, language='en')['cache_job']['id'] == saved[0]['id']
