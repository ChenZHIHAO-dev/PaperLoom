"""Source navigation may suggest locators, never repair claims or prove meaning."""
from copy import deepcopy
from dataclasses import replace
import json

import pytest

from app.analysis import context, evidence, provider
from test_analysis_provider_options import capture


def wire():
    material = {'scope': 'full_text', 'paper_version': 'fixture-v1', 'source_hash': 'fixture', 'blocks': [
        {'id': 'm1', 'label': 'Method', 'text': 'The controller uses 2 GPU workers.'},
        {'id': 's1', 'label': 'Simulation', 'text': r'The simulated force magnitude is at least 1 N. Error is less than 5\%.'},
        {'id': 'h1', 'label': 'Hardware', 'text': 'The normal force is 0 N in a failed physical run.'},
    ]}
    return evidence.request_material(evidence.prepare_parts(material)[0])


def test_outline_preserves_source_order_labels_and_single_body_without_mutation():
    value = wire()
    before = deepcopy(value)
    prepared = context.prepare(value)
    assert value == before and prepared['source_units'] == value['source_units']
    assert [entry['label'] for entry in prepared['source_outline']] == ['Method', 'Simulation', 'Hardware']
    assert 'blocks' not in prepared and 'repair_hints' not in prepared
    assert context.prepare(prepared) == prepared
    index = json.dumps(prepared['source_outline'])
    assert all(unit['text'] not in index for unit in value['source_units'])


def test_numeric_candidates_do_not_become_claim_evidence_or_semantic_approval():
    value = wire()
    value['repair_targets'] = [{'group': 'sections', 'field': 'validation', 'claim_index': 0,
        'claim': {'text_zh': '实机法向力至少1 N，误差小于5%。',
                  'text_en': 'Physical normal force is at least 1 N, with error less than 5%.',
                  'source_ids': [value['source_units'][2]['id']]}}]
    prepared = context.prepare(value)
    assert prepared['repair_targets'] == value['repair_targets']
    hints = prepared['repair_hints']['targets'][0]
    assert hints['existing_valid_source_ids'] == [value['source_units'][2]['id']]
    assert hints['quantities'][0]['candidate_source_ids'] == [value['source_units'][1]['id']]
    assert hints['quantities'][1]['unit'] == 'percent'
    assert 'not semantic evidence' in prepared['repair_hints']['meaning']


def test_navigation_rejects_duplicate_identifiers():
    value = wire()
    value['source_units'].append(deepcopy(value['source_units'][0]))
    with pytest.raises(evidence.EvidenceError):
        context.prepare(value)


@pytest.mark.parametrize('repair', [False, True])
def test_deep_uncapped_provider_keeps_all_text_once_and_one_response_contract(capture, monkeypatch, repair):
    value = wire()
    if repair:
        value['repair_targets'] = [{'group': 'sections', 'field': 'method', 'claim_index': 0,
            'claim': {'text_zh': '方法采用2 GPU。', 'text_en': 'The method uses 2 GPU.',
                      'source_ids': [value['source_units'][0]['id']]}}]
    monkeypatch.setenv('ANALYSIS_THINKING', 'true')
    monkeypatch.setenv('ANALYSIS_JSON_MODE', 'prompt')
    provider.generate(replace(capture.settings, analysis_max_output_tokens=None), value, 'zh')
    assert len(capture.requests) == 1
    payload = capture.requests[0]['payload']
    assert payload['chat_template_kwargs'] == {'thinking': True}
    assert 'max_tokens' not in payload and 'max_completion_tokens' not in payload
    sent = json.loads(payload['messages'][1]['content'])
    assert sent['source_units'] == value['source_units'] and 'blocks' not in sent
    assert len(sent['source_outline']) == 3
    instruction = payload['messages'][0]['content']
    if repair:
        assert '"repairs": [' in instruction and '"sections": {' not in instruction
        assert sent['repair_hints']['targets']
    else:
        assert '"sections": {' in instruction and 'repair_hints' not in sent
