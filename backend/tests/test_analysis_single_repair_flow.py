"""Actual mock-call accounting for one initial response and one semantic repair."""
from copy import deepcopy
from dataclasses import replace
import json

import pytest

from app.analysis import automatic, evidence, materials, review, service, smoke
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_fulltext import cached, full_material
from test_analysis_review import failed_job, document, dump


def model(monkeypatch, *, repair_fails=False):
    calls = []
    def generate(config, source, language):
        calls.append(deepcopy(source))
        claim = {'text_zh': '该控制器按所述方法处理来源数据。',
                 'text_en': 'The controller processes source data using the described method.',
                 'source_ids': [source['source_units'][0]['id']]}
        if source.get('repair_targets'):
            if repair_fails:
                claim['source_ids'] = ['invalid-id']
            target = source['repair_targets'][0]
            content = {'repairs': [{key: target[key] for key in ('group', 'field', 'claim_index')} | {'claim': claim}]}
        else:
            content = {group: {field: {'status': 'not_reported', 'claims': []} for field in fields}
                       for group, fields in evidence.FIELDS.items()}
            content['sections']['method'] = {'status': 'supported', 'claims': [claim]}
        return {'content': content, 'usage': {'input_tokens': 20, 'output_tokens': 10}}
    monkeypatch.setattr(service, 'generate', generate)
    return calls


def config_for(app):
    return replace(app.state.settings, analysis_enabled=False, analysis_bilingual=True,
                   analysis_max_chars=None, analysis_max_output_tokens=None)


@pytest.mark.parametrize('repair_fails', [False, True])
def test_structurally_completed_draft_can_use_only_one_explicit_semantic_repair(app, monkeypatch, repair_fails):
    config = config_for(app)
    cached(monkeypatch, full_material())
    calls = model(monkeypatch, repair_fails=repair_fails)
    first = smoke.run(config, PAPER_ID, single_part=True)
    job_id = first['cache_job']['id']
    assert first['cache_job']['status'] == 'completed' and len(calls) == 1
    with connect(config.database_path) as db:
        original = tuple(db.execute('SELECT * FROM paper_analysis_attempts WHERE job_id=? AND attempt_index=0', (job_id,)).fetchone())
    targets = [{'group': 'sections', 'field': 'method', 'claim_index': 0,
                'note': 'Check the actual implementation and its source support, not just the numerical tokens.'}]
    before = dump(config.database_path)
    preview = smoke.repair(config, PAPER_ID, job_id, review_targets=targets)
    assert preview['calls_this_run'] == 0 and dump(config.database_path) == before
    result = smoke.repair(config, PAPER_ID, job_id, review_targets=targets, apply=True)
    assert result['status'] == ('failed' if repair_fails else 'completed') and len(calls) == 2
    with connect(config.database_path) as db:
        assert tuple(db.execute('SELECT * FROM paper_analysis_attempts WHERE job_id=? AND attempt_index=0', (job_id,)).fetchone()) == original
        assert service.used_budget(db) == 2
    monkeypatch.setattr(service, 'stamp', lambda: '2099-03-03T00:00:00+00:00')
    with pytest.raises(smoke.SmokeError, match='repair_already_attempted'):
        smoke.repair(config, PAPER_ID, job_id, review_targets=targets, apply=True)
    assert len(calls) == 2
    again = smoke.run(config, PAPER_ID, single_part=True)
    assert again['calls_this_run'] == 0 and len(calls) == 2
    assert again['cache_job']['calls_with_unreported_usage'] == 0


def test_completed_draft_without_feedback_never_reserves_a_repair(app, monkeypatch):
    config = config_for(app)
    cached(monkeypatch, full_material())
    calls = model(monkeypatch)
    first = smoke.run(config, PAPER_ID, single_part=True)
    before = dump(config.database_path)
    with pytest.raises(smoke.SmokeError, match='review_targets_required'):
        smoke.repair(config, PAPER_ID, first['cache_job']['id'], apply=True)
    assert dump(config.database_path) == before and len(calls) == 1


def test_a_source_corrected_publication_cannot_be_overwritten_by_model_repair(failed_job):
    job = failed_job
    review.publish(job.config, PAPER_ID, job.job_id, document(job), apply=True)
    before = dump(job.config.database_path)
    targets = [{'group': 'sections', 'field': 'method', 'claim_index': 0, 'note': 'Change this.'}]
    with pytest.raises(smoke.SmokeError, match='repair_target_unavailable'):
        smoke.repair(job.config, PAPER_ID, job.job_id, review_targets=targets, apply=True)
    assert dump(job.config.database_path) == before


def test_single_part_refuses_split_before_any_model_reservation(app, monkeypatch):
    config = replace(config_for(app), analysis_max_chars=700)
    cached(monkeypatch, full_material())
    calls = model(monkeypatch)
    before = dump(config.database_path)
    with pytest.raises(smoke.SmokeError, match='single_part_required'):
        smoke.run(config, PAPER_ID, single_part=True)
    assert calls == [] and dump(config.database_path) == before


def test_complete_abstract_is_only_allowed_after_body_preparation_and_labeled_honestly(app, monkeypatch):
    config = config_for(app)
    with connect(config.database_path) as db:
        paper = automatic.raw_paper(db, PAPER_ID)
    abstract = materials._abstract(config, paper, 'network_error')
    cached(monkeypatch, abstract)
    preparations = []
    def prepare(*args):
        preparations.append(True)
        return deepcopy(abstract)
    monkeypatch.setattr(materials, 'prepare', prepare)
    calls = model(monkeypatch)
    result = smoke.run(config, PAPER_ID, single_part=True, allow_abstract=True)
    assert len(preparations) == len(calls) == 1 and result['material_scope'] == 'abstract'
    assert result['material_metadata']['fallback_reason'] == 'network_error'
    assert result['cache_job']['status'] == 'completed' and not result['full_text_ready']
    assert ''.join(unit['text'] for unit in calls[0]['source_units']) == ''.join(b['text'] for b in abstract['blocks'])
    again = smoke.run(config, PAPER_ID, single_part=True, allow_abstract=True)
    assert again['calls_this_run'] == 0 and len(calls) == len(preparations) == 1


def test_fulltext_is_kept_when_fallback_is_allowed(app, monkeypatch):
    config = config_for(app)
    full = cached(monkeypatch, full_material())
    calls = model(monkeypatch)
    report = smoke.run(config, PAPER_ID, allow_abstract=True, single_part=True)
    assert report['material_scope'] == 'full_text' and len(calls) == 1
    assert ''.join(unit['text'] for unit in calls[0]['source_units']) == ''.join(b['text'] for b in full['blocks'])


def test_excerpt_cannot_be_promoted_to_complete_abstract(app, monkeypatch):
    config = config_for(app)
    bad = full_material(scope='abstract')
    bad['metadata']['fallback_reason'] = 'network_error'
    bad['abstract_is_excerpt'] = True
    cached(monkeypatch, bad)
    calls = model(monkeypatch)
    before = dump(config.database_path)
    with pytest.raises(smoke.SmokeError, match='full_text_required'):
        smoke.run(config, PAPER_ID, allow_abstract=True, single_part=True)
    assert calls == [] and dump(config.database_path) == before
