"""Public-only formatting recovery never invents a field or changes model values."""
import hashlib
import json
from copy import deepcopy

import pytest

from app.analysis import evidence, provider, runtime
from test_analysis_provider_options import capture


def analysis():
    value = {group: {field: {'status': 'not_reported', 'claims': []} for field in fields}
             for group, fields in evidence.FIELDS.items()}
    value['sections']['method'] = {'status': 'supported', 'claims': [{
        'text_zh': '原文保留 {数组[]} 与转义引号 "引文"；所报延迟约为 2.5 ms。',
        'text_en': 'The source retains {array[]} and "quoted text"; reported delay is approximately 2.5 ms.',
        'source_ids': ['s-original-unchanged'], 'facts': [{'quantity': 'reported delay', 'value': '2.5',
            'unit': 'ms', 'comparison': '~', 'setting': 'reported setup', 'variant': 'reported method',
            'source_ids': ['s-original-unchanged']}]}]}
    return value


def document(phase):
    value = analysis()
    return value if phase == 'generate' else {'analysis': value, 'review': {'checks': [], 'issues': []}}


def misplaced(value, phase):
    value = deepcopy(value)
    target = value if phase == 'generate' else value['analysis']
    target['sections']['conditions'] = target.pop('conditions')
    return value


def encode(value):
    return json.dumps(value, ensure_ascii=False)


@pytest.mark.parametrize('phase', ['generate', 'review'])
@pytest.mark.parametrize('finish', ['stop', None])
@pytest.mark.parametrize('complete', [True, False])
def test_strictly_valid_dict_without_format_changes_preserves_existing_runtime_responsibility(phase, finish, complete):
    value = document(phase) if complete else {'fixture': True}
    raw = encode(value)
    assert provider.parse_public_content(raw, phase, finish) == {'content': value, 'format_normalization': None}
    assert provider.parse_public_content('```json\n' + raw + '\n```', phase, finish) == {'content': value, 'format_normalization': None}


@pytest.mark.parametrize('phase', ['generate', 'review'])
@pytest.mark.parametrize('kind', ['root_close', 'move_conditions', 'both'])
def test_only_complete_known_containers_are_recovered_with_exact_unchanged_values_and_private_hashes(phase, kind):
    expected = document(phase)
    source = misplaced(expected, phase) if kind != 'root_close' else deepcopy(expected)
    before = deepcopy(source)
    raw = encode(source)
    if kind != 'move_conditions':
        raw = raw[:-1]
    parsed = provider.parse_public_content(raw, phase)
    assert parsed['content'] == expected and source == before
    record = parsed['format_normalization']
    assert set(record) == {'version', 'phase', 'operations', 'raw_sha256', 'normalized_sha256'}
    assert record['version'] == 'public-format-v1' and record['phase'] == phase
    operations = []
    if kind != 'move_conditions':
        operations.append({'operation': 'append_root_object_close', 'count': 1})
    if kind != 'root_close':
        prefix = 'analysis.' if phase == 'review' else ''
        operations.append({'operation': 'move_container', 'from': prefix + 'sections.conditions', 'to': prefix + 'conditions'})
    assert record['operations'] == operations
    assert record['raw_sha256'] == hashlib.sha256(raw.encode()).hexdigest()
    assert record['normalized_sha256'] == hashlib.sha256(json.dumps(expected, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    assert '2.5' not in json.dumps(record) and '原文' not in json.dumps(record, ensure_ascii=False)


@pytest.mark.parametrize('kind', ['root_close', 'move_conditions', 'both'])
def test_a_recovery_requires_stop_even_though_unmodified_valid_dicts_keep_none_compatibility(kind):
    value = misplaced(analysis(), 'generate') if kind != 'root_close' else analysis()
    raw = encode(value)
    if kind != 'move_conditions': raw = raw[:-1]
    with pytest.raises(provider.ProviderError) as caught:
        provider.parse_public_content(raw, 'generate', None)
    assert caught.value.code == 'incomplete_model_output'


@pytest.mark.parametrize('finish', ['length', 'content_filter', 'tool_calls'])
@pytest.mark.parametrize('recover', [True, False])
def test_reported_truncation_or_non_stop_finish_is_never_repaired(finish, recover):
    raw = encode(analysis())
    with pytest.raises(provider.ProviderError) as caught:
        provider.parse_public_content(raw[:-1] if recover else raw, 'generate', finish)
    assert caught.value.code == 'incomplete_model_output'


@pytest.mark.parametrize('invalid', ['missing_section', 'missing_condition', 'missing_claim_key', 'missing_fact_key',
    'unknown_section', 'unknown_root', 'conflicting_conditions', 'unknown_container', 'two_closes_missing',
    'unclosed_array', 'unclosed_string', 'invalid_escape', 'multiple_json', 'prose', 'nan', 'infinity'])
def test_recovery_rejects_incomplete_unknown_ambiguous_or_invalid_json_without_guessing_content(invalid):
    value, phase = analysis(), 'generate'
    if invalid == 'missing_section': del value['sections']['problem']
    elif invalid == 'missing_condition': del value['conditions']['hardware']
    elif invalid == 'missing_claim_key': del value['sections']['method']['claims'][0]['text_en']
    elif invalid == 'missing_fact_key': del value['sections']['method']['claims'][0]['facts'][0]['unit']
    elif invalid == 'unknown_section': value['sections']['extra'] = {'status': 'not_reported', 'claims': []}
    elif invalid == 'unknown_root': value['extra'] = {}
    elif invalid == 'conflicting_conditions': value['sections']['conditions'] = deepcopy(value['conditions'])
    elif invalid == 'unknown_container': value['other'] = value.pop('conditions')
    raw = encode(value)[:-1]
    if invalid == 'two_closes_missing': raw = encode(value)[:-2]
    elif invalid == 'unclosed_array': raw += ',"extra":['
    elif invalid == 'unclosed_string': raw += ',"extra":"unfinished'
    elif invalid == 'invalid_escape': raw = raw.replace('reported delay', 'bad\\q')
    elif invalid == 'multiple_json': raw = encode(value) + '{}'
    elif invalid == 'prose': raw = 'Here is the result: ' + raw
    elif invalid in {'nan', 'infinity'}: raw = raw.replace('"2.5"', 'NaN' if invalid == 'nan' else 'Infinity')
    with pytest.raises(provider.ProviderError) as caught:
        provider.parse_public_content(raw, phase)
    assert caught.value.code == 'invalid_model_response'


@pytest.mark.parametrize('same_value', [True, False])
@pytest.mark.parametrize('close_root', [True, False])
def test_duplicate_json_keys_are_not_resolved_by_last_value_wins(same_value, close_root):
    value = analysis()
    other = value['sections'] if same_value else {}
    raw = '{"sections":' + encode(value['sections']) + ',"sections":' + encode(other) + ',"conditions":' + encode(value['conditions'])
    if close_root: raw += '}'
    with pytest.raises(provider.ProviderError) as caught:
        provider.parse_public_content(raw, 'generate')
    assert caught.value.code == 'invalid_model_response'


@pytest.mark.parametrize('missing', ['review', 'checks', 'issues', 'analysis'])
def test_review_recovery_never_supplies_missing_review_fields(missing):
    value = document('review')
    if missing in {'review', 'analysis'}: value.pop(missing)
    else: value['review'].pop(missing)
    with pytest.raises(provider.ProviderError) as caught:
        provider.parse_public_content(encode(value)[:-1], 'review')
    assert caught.value.code == 'invalid_model_response'


def test_original_parse_content_remains_strict_and_does_not_lift_containers():
    original = misplaced(analysis(), 'generate')
    raw = encode(original)
    assert provider.parse_content(raw) == original
    with pytest.raises(provider.ProviderError) as caught:
        provider.parse_content(raw[:-1])
    assert caught.value.code == 'invalid_model_response'


@pytest.mark.parametrize('phase', ['generate', 'review'])
def test_generate_uses_recovery_only_for_the_public_workflow_and_preserves_original_response_audit(capture, phase):
    part = runtime.prepare_part(evidence.prepare_parts(capture.material)[0])
    request = runtime.request(part, phase, draft=analysis() if phase == 'review' else None)
    expected = document(phase)
    raw = encode(misplaced(expected, phase))[:-1]
    capture.response_type.content = raw
    result = provider.generate(capture.settings, request, 'zh')
    assert len(capture.requests) == 1 and result['content'] == expected
    assert result['raw_response'] == {'content': raw, 'finish_reason': 'stop',
                                     'usage': {'input_tokens': None, 'output_tokens': None}}
    assert result['format_normalization'] == provider.parse_public_content(raw, phase)['format_normalization']
    assert 'format_normalization' not in result['raw_response']


def test_legacy_generate_never_enters_the_new_public_recovery_path(capture, monkeypatch):
    raw = encode(misplaced(analysis(), 'generate'))[:-1]
    capture.response_type.content = raw
    monkeypatch.setattr(provider, 'parse_public_content', lambda *args: pytest.fail('Legacy response cannot gain public recovery'))
    with pytest.raises(provider.ProviderError) as caught:
        provider.generate(capture.settings, capture.material, 'zh')
    assert caught.value.code == 'invalid_model_response'
    assert caught.value.raw_response['content'] == raw and len(capture.requests) == 1


def test_already_valid_public_probe_returns_its_dict_without_a_normalization_record(capture):
    part = runtime.prepare_part(evidence.prepare_parts(capture.material)[0])
    request = runtime.request(part, 'generate')
    result = provider.generate(capture.settings, request, 'zh')
    assert result['content'] == {'fixture': True}
    assert 'format_normalization' not in result and len(capture.requests) == 1
