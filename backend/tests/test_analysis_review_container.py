"""Only move an existing complete review container; never rewrite model leaves."""
import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path

import pytest

from app.analysis import evidence, provider, runtime
from test_analysis_provider_options import capture
from test_analysis_public_format import analysis


def complete_document():
    return {'analysis': analysis(), 'review': {
        'checks': [{'group': 'sections', 'field': 'method', 'claim_index': 0, 'verdict': 'supported',
                    'source_ids': ['s-original-unchanged'], 'support_zh': '原文的测量及其条件支持该表述。',
                    'support_en': 'The source measurement and conditions support this statement.'}],
        'issues': [{'group': 'sections', 'field': 'method', 'claim_index': 0, 'category': 'qualification',
                    'resolution': 'corrected', 'description_zh': '保留原文约 2.5 ms 的限定语。',
                    'description_en': 'Retain the original approximately 2.5 ms qualification.',
                    'source_ids': ['s-original-unchanged']}]}}


def wrong_layer(value):
    value = deepcopy(value)
    value['analysis']['review'] = value.pop('review')
    return value


def encode(value):
    return json.dumps(value, ensure_ascii=False)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


@pytest.mark.parametrize('root_missing', [False, True])
@pytest.mark.parametrize('conditions_misplaced', [False, True])
def test_known_review_container_moves_preserve_every_leaf_and_compose_with_existing_repairs(root_missing, conditions_misplaced):
    expected = complete_document()
    nested = wrong_layer(expected)
    if conditions_misplaced:
        nested['analysis']['sections']['conditions'] = nested['analysis'].pop('conditions')
    before = deepcopy(nested)
    raw = encode(nested)
    if root_missing: raw = raw[:-1]
    result = provider.parse_public_content(raw, 'review')
    assert result['content'] == expected and nested == before
    record = result['format_normalization']
    expected_operations = []
    if root_missing: expected_operations.append({'operation': 'append_root_object_close', 'count': 1})
    expected_operations.append({'operation': 'move_container', 'from': 'analysis.review', 'to': 'review'})
    if conditions_misplaced:
        expected_operations.append({'operation': 'move_container', 'from': 'analysis.sections.conditions', 'to': 'analysis.conditions'})
    assert record['operations'] == expected_operations
    assert record['phase'] == 'review' and record['raw_sha256'] == hashlib.sha256(raw.encode()).hexdigest()
    assert record['normalized_sha256'] == digest(expected)
    assert 'qualification' not in json.dumps(record) and '原文' not in json.dumps(record, ensure_ascii=False)


@pytest.mark.parametrize('root_missing', [False, True])
@pytest.mark.parametrize('finish', [None, 'length', 'content_filter', 'tool_calls'])
def test_review_container_recovery_requires_an_explicit_stop(finish, root_missing):
    raw = encode(wrong_layer(complete_document()))
    if root_missing: raw = raw[:-1]
    with pytest.raises(provider.ProviderError) as caught:
        provider.parse_public_content(raw, 'review', finish)
    assert caught.value.code == 'incomplete_model_output'


@pytest.mark.parametrize('invalid', ['root_review_conflict', 'root_review_conflict_identical', 'missing_sections',
    'missing_section_field', 'missing_conditions', 'missing_condition_field', 'missing_review_checks',
    'missing_review_issues', 'missing_check_field', 'partial_support_fields', 'missing_issue_field', 'wrong_checks_type',
    'unknown_analysis_field', 'unknown_review_field', 'wrong_review_type', 'more_than_one_close',
    'unclosed_array', 'duplicate_review_key', 'multiple_json', 'unknown_review_container'])
def test_unknown_conflicting_or_incomplete_review_layers_are_rejected_without_guessing(invalid):
    value = wrong_layer(complete_document())
    if invalid == 'root_review_conflict': value['review'] = {'checks': [], 'issues': []}
    elif invalid == 'root_review_conflict_identical': value['review'] = deepcopy(value['analysis']['review'])
    elif invalid == 'missing_sections': value['analysis'].pop('sections')
    elif invalid == 'missing_section_field': value['analysis']['sections'].pop('problem')
    elif invalid == 'missing_conditions': value['analysis'].pop('conditions')
    elif invalid == 'missing_condition_field': value['analysis']['conditions'].pop('hardware')
    elif invalid == 'missing_review_checks': value['analysis']['review'].pop('checks')
    elif invalid == 'missing_review_issues': value['analysis']['review'].pop('issues')
    elif invalid == 'missing_check_field': value['analysis']['review']['checks'][0].pop('verdict')
    elif invalid == 'partial_support_fields': value['analysis']['review']['checks'][0].pop('support_en')
    elif invalid == 'missing_issue_field': value['analysis']['review']['issues'][0].pop('resolution')
    elif invalid == 'wrong_checks_type': value['analysis']['review']['checks'] = {}
    elif invalid == 'unknown_analysis_field': value['analysis']['other'] = []
    elif invalid == 'unknown_review_field': value['analysis']['review']['other'] = []
    elif invalid == 'wrong_review_type': value['analysis']['review'] = []
    elif invalid == 'unknown_review_container': value['analysis']['other_review'] = value['analysis'].pop('review')
    raw = encode(value)
    if invalid == 'more_than_one_close': raw = raw[:-2]
    elif invalid == 'unclosed_array': raw = raw[:-1] + ',"extra":['
    elif invalid == 'duplicate_review_key': raw = raw.replace('"review":', '"review":{},"review":', 1)
    elif invalid == 'multiple_json': raw += '{}'
    elif invalid == 'unknown_review_container': raw = raw[:-1]  # Require a repair rather than a strict-dict pass-through.
    before = deepcopy(value)
    with pytest.raises(provider.ProviderError) as caught:
        provider.parse_public_content(raw, 'review')
    assert caught.value.code == 'invalid_model_response'
    assert value == before


def test_the_new_movement_is_not_applied_to_generate_or_legacy_parser():
    value = wrong_layer(complete_document())
    raw = encode(value)
    assert provider.parse_public_content(raw, 'generate') == {'content': value, 'format_normalization': None}
    assert provider.parse_content(raw) == value
    with pytest.raises(provider.ProviderError): provider.parse_content(raw[:-1])


def test_complete_correct_review_needs_no_format_record_even_with_none_finish():
    value = complete_document()
    assert provider.parse_public_content(encode(value), 'review', None) == {'content': value, 'format_normalization': None}


def test_provider_preserves_the_exact_original_model_response_when_it_lifts_the_container(capture):
    part = runtime.prepare_part(evidence.prepare_parts(capture.material)[0])
    wire = runtime.request(part, 'review', draft=analysis())
    expected = complete_document()
    raw = encode(wrong_layer(expected))[:-1]
    capture.response_type.content = raw
    result = provider.generate(capture.settings, wire, 'zh')
    assert result['content'] == expected and len(capture.requests) == 1
    assert result['raw_response']['content'] == raw
    assert result['format_normalization']['operations'][-1] == {
        'operation': 'move_container', 'from': 'analysis.review', 'to': 'review'}
    assert 'format_normalization' not in result['raw_response']


def test_private_paid_response_offline_preserves_all_leaf_values_and_raw_file_bytes():
    configured = os.getenv('PAPERLOOM_PAID_REVIEW_RESPONSE')
    if not configured:
        pytest.skip('The private paid-response fixture is provided explicitly outside the repository.')
    path = Path(configured)
    before = path.read_bytes()
    raw = json.loads(before)['raw_response']
    assert raw['finish_reason'] == 'stop'
    result = provider.parse_public_content(raw['content'], 'review', raw['finish_reason'])
    original = provider._strict_public_json(raw['content'] + '}')['analysis']
    assert digest(result['content']['analysis']) == digest({key: value for key, value in original.items() if key != 'review'})
    assert digest(result['content']['review']) == digest(original['review'])
    assert len(result['content']['analysis']['sections']) == len(result['content']['analysis']['conditions']) == 4
    assert len(result['content']['review']['checks']) == 30 and len(result['content']['review']['issues']) == 12
    assert result['format_normalization']['operations'] == [
        {'operation': 'append_root_object_close', 'count': 1},
        {'operation': 'move_container', 'from': 'analysis.review', 'to': 'review'}]
    assert hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(before).digest()
