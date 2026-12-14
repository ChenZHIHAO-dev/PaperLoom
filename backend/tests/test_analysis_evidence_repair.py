"""单篇显式修正使用离线模型；每job最多一次，不能自动重调付费请求。"""

from dataclasses import replace
from copy import deepcopy
import json

import pytest

from app.analysis import automatic, evidence, service, smoke
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_fulltext import cached, full_material
from test_analysis_smoke import snapshot


@pytest.mark.parametrize('bad_repair', [False, True])
def test_explicit_repair_is_running_during_one_call_and_never_implicitly_repeated(app, monkeypatch, bad_repair):
    config = replace(app.state.settings, analysis_enabled=False, analysis_bilingual=True,
                     analysis_max_chars=None, analysis_max_output_tokens=None)
    cached(monkeypatch, full_material())
    calls = []
    def generate(effective, material, language):
        assert effective.analysis_enabled and not config.analysis_enabled
        assert language == 'zh' and 'blocks' not in material
        assert material['evidence_protocol'] == evidence.PROTOCOL
        calls.append('repair' if material.get('repair_targets') else 'generation')
        claim = {'text_zh': '该示例描述来源文本处理的方法。',
                 'text_en': 'The fixture describes a method for source text processing.',
                 'source_ids': [material['source_units'][0]['id']]}
        if material.get('repair_targets'):
            with connect(config.database_path) as db:
                assert {row[0] for row in db.execute('SELECT status FROM paper_analysis_jobs')} == {'running'}
                assert {row[0] for row in db.execute('SELECT status FROM paper_analysis_parts')} == {'running'}
            assert automatic.reading_status(config, PAPER_ID, 'zh')['status'] == 'running'
            if bad_repair:
                claim['source_ids'] = ['unregistered-source-id']
            target = material['repair_targets'][0]
            return {'content': {'repairs': [{key: target[key] for key in ('group', 'field', 'claim_index')} | {'claim': claim}]},
                    'usage': {'input_tokens': 40, 'output_tokens': 20}}
        claim['source_ids'] = ['unregistered-source-id']
        content = {group: {field: {'status': 'not_reported', 'claims': []} for field in fields}
                   for group, fields in evidence.FIELDS.items()}
        content['sections']['method'] = {'status': 'supported', 'claims': [claim]}
        return {'content': content, 'usage': {'input_tokens': 20, 'output_tokens': 10}}
    monkeypatch.setattr(service, 'generate', generate)
    failed = smoke.run(config, PAPER_ID, max_calls=6)
    job_id = failed['cache_job']['id']
    assert failed['cache_job']['status'] == 'failed' and calls == ['generation']
    before = snapshot(config.database_path)
    preview = smoke.repair(config, PAPER_ID, job_id, max_calls=6)
    assert preview['mode'] == 'repair_preview' and preview['calls_this_run'] == 0
    assert preview['diagnostics'][0]['claim_index'] == 0
    assert snapshot(config.database_path) == before
    fixed = smoke.repair(config, PAPER_ID, job_id, max_calls=6, apply=True)
    assert fixed['status'] == ('failed' if bad_repair else 'completed')
    assert fixed['calls_this_run'] == 1 and calls == ['generation', 'repair']
    assert len(rows(config.database_path, 'analysis_call_reservations')) == 2
    attempts = rows(config.database_path, 'paper_analysis_attempts')
    assert len(attempts) == 2 and all(row['response'] for row in attempts)
    with pytest.raises(smoke.SmokeError, match='repair_already_attempted'):
        smoke.repair(config, PAPER_ID, job_id, apply=True)
    same = smoke.run(config, PAPER_ID, max_calls=6)
    assert same['calls_this_run'] == 0 and calls == ['generation', 'repair']
    if not bad_repair:
        assert same['cache_job']['status'] == 'completed'
        for language in ('zh', 'en'):
            state = automatic.reading_status(config, PAPER_ID, language)
            assert state['status'] == 'completed' and state['analysis']['error_code'] is None
            assert 'failure_detail' not in state['analysis'] and 'failure_reason' not in state['analysis']
    else:
        assert same['cache_job']['status'] == 'failed'


@pytest.fixture
def reviewed_job(app, monkeypatch):
    config = replace(app.state.settings, analysis_enabled=False, analysis_bilingual=True,
                     analysis_max_chars=None, analysis_max_output_tokens=None)
    cached(monkeypatch, full_material())
    calls, original = [], {}
    def generate(effective, material, language):
        calls.append(deepcopy(material))
        if material.get('repair_targets'):
            targets = material['repair_targets']
            assert {(target['group'], target['field'], target['claim_index']) for target in targets} == {
                ('sections', 'method', 0), ('sections', 'method', 1)}
            assert {target['claim_index']: target['review_note'] for target in targets} == {
                0: '核对来源编号。', 1: '请依据原文补充说明，不能将反馈当作事实。'}
            return {'content': {'repairs': [{key: target[key] for key in ('group', 'field', 'claim_index')} | {
                'claim': {'text_zh': '该示例按所引来源文本解释处理方法。',
                          'text_en': 'The fixture explains the method using the cited source text.',
                          'source_ids': [material['source_units'][0]['id']]}} for target in targets]},
                    'usage': {'input_tokens': 40, 'output_tokens': 20}}
        claims = [{'text_zh': text, 'text_en': english, 'source_ids': [material['source_units'][0]['id']]}
                  for text, english in (
                    ('该示例说明需要核对的处理方法。', 'The fixture describes a method requiring source checks.'),
                    ('该示例给出可进一步解释的处理方法。', 'The fixture gives a method requiring further explanation.'),
                    ('该示例保留无需修改的来源说明。', 'The fixture retains a source explanation that needs no change.'))]
        claims[0]['source_ids'] = ['unregistered-source-id']
        content = {group: {field: {'status': 'not_reported', 'claims': []} for field in fields} for group, fields in evidence.FIELDS.items()}
        content['sections']['method'] = {'status': 'supported', 'claims': claims}
        original.update(deepcopy(content))
        return {'content': content, 'usage': {'input_tokens': 20, 'output_tokens': 10}}
    monkeypatch.setattr(service, 'generate', generate)
    failed = smoke.run(config, PAPER_ID)
    assert failed['cache_job']['status'] == 'failed'
    return config, failed['cache_job']['id'], calls, original


def test_human_review_merges_with_automatic_targets_and_preserves_unselected_valid_claim(reviewed_job):
    config, job_id, calls, original = reviewed_job
    reviews = [{'group': 'sections', 'field': 'method', 'claim_index': 0, 'note': '核对来源编号。'},
               {'group': 'sections', 'field': 'method', 'claim_index': 1, 'note': '请依据原文补充说明，不能将反馈当作事实。'}]
    with connect(config.database_path) as db:
        before = list(db.iterdump())
    report = smoke.repair(config, PAPER_ID, job_id, review_targets=reviews)
    assert len(report['diagnostics']) == 1 and len(report['repair_targets']) == 2
    assert {target['reason'] for target in report['repair_targets']} == {'unknown_source_id', 'manual_review'}
    with connect(config.database_path) as db:
        assert list(db.iterdump()) == before
    fixed = smoke.repair(config, PAPER_ID, job_id, apply=True, review_targets=reviews)
    assert fixed['status'] == 'completed' and fixed['calls_this_run'] == 1 and len(calls) == 2
    part = json.loads(rows(config.database_path, 'paper_analysis_parts')[0]['result'])
    for language in ('zh', 'en'):
        untouched = part['localized_content'][language]['sections']['method']['fragments'][2]
        expected = original['sections']['method']['claims'][2]
        assert untouched['text'] == expected['text_' + language]
        assert untouched['source_ids'] == expected['source_ids']


def test_review_file_cli_is_an_explicit_read_only_preview_by_default(reviewed_job, monkeypatch, tmp_path, capsys):
    config, job_id, calls, _ = reviewed_job
    reviews = [{'group': 'sections', 'field': 'method', 'claim_index': 1,
                'note': '请依据原文补充说明，不能将反馈当作事实。'}]
    path = tmp_path / 'explicit-review.json'
    path.write_text(json.dumps(reviews, ensure_ascii=False), encoding='utf-8')
    with connect(config.database_path) as db:
        before = list(db.iterdump())
    monkeypatch.setattr(smoke, 'get_settings', lambda: config)
    monkeypatch.setattr('sys.argv', ['smoke', '--paper', PAPER_ID, '--repair-job', job_id, '--review-file', str(path)])
    assert smoke.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report['mode'] == 'repair_preview' and len(report['repair_targets']) == 2
    assert report['calls_this_run'] == 0 and len(calls) == 1
    with connect(config.database_path) as db:
        assert list(db.iterdump()) == before


@pytest.mark.parametrize('target', [
    {'group': 'unknown', 'field': 'method', 'claim_index': 1, 'note': 'Check.'},
    {'group': 'sections', 'field': 'unknown', 'claim_index': 1, 'note': 'Check.'},
    {'group': 'sections', 'field': 'method', 'claim_index': -1, 'note': 'Check.'},
    {'group': 'sections', 'field': 'method', 'claim_index': 3, 'note': 'Check.'},
    {'group': 'sections', 'field': 'method', 'claim_index': True, 'note': 'Check.'},
    {'group': 'sections', 'field': 'method', 'claim_index': 1, 'note': ''},
    {'group': 'sections', 'field': 'method', 'claim_index': 1, 'note': 'x' * 2001},
    {'group': 'sections', 'field': 'method', 'claim_index': 1, 'note': 'Check.', 'replacement': {}},
])
def test_invalid_review_target_is_rejected_without_charging_or_mutation(reviewed_job, target):
    config, job_id, calls, _ = reviewed_job
    with connect(config.database_path) as db:
        before = list(db.iterdump())
    with pytest.raises(smoke.SmokeError, match='invalid_review_target'):
        smoke.repair(config, PAPER_ID, job_id, apply=True, review_targets=[target])
    with connect(config.database_path) as db:
        assert list(db.iterdump()) == before
    assert len(calls) == 1 and len(rows(config.database_path, 'analysis_call_reservations')) == 1


def test_quadratic_programming_is_not_a_repetition_count_but_actual_counts_stay_checked():
    material = {'title': 'Fixture technical names', 'authors': [], 'scope': 'full_text', 'paper_version': 'v1',
                'source_hash': 'fixture-hash', 'blocks': [{'id': 'method', 'text': 'The controller solves a quadratic programming problem. The procedure repeats 1 time.', 'label': 'Methods'}]}
    part = evidence.prepare_parts(material)[0]
    content = {group: {field: {'status': 'not_reported', 'claims': []} for field in fields} for group, fields in evidence.FIELDS.items()}
    claim = {'text_zh': '该控制器通过二次规划求解控制问题。',
             'text_en': 'The controller solves a quadratic programming problem.', 'source_ids': [part['source_units'][0]['id']]}
    content['sections']['method'] = {'status': 'supported', 'claims': [claim]}
    assert evidence.resolve_claims(content, part)['zh']['sections']['method']['text'] == claim['text_zh']
    assert evidence.numerical_facts('二次规划') == []
    claim.update(text_zh='该过程实际执行二次。', text_en='The procedure repeats 2 times.')
    with pytest.raises(evidence.EvidenceError) as caught:
        evidence.resolve_claims(content, part)
    assert caught.value.detail['reason'] == 'unsupported_number'
