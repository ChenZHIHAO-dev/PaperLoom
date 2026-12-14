"""Runtime-enforced review support and trusted system metadata, without transport."""
import json
from copy import deepcopy

import pytest

from app.analysis import evidence, provider, runtime
from app.settings import Settings
from test_analysis_api_pipeline import public_material, rich_content, reviewed_content


def fixture():
    part = runtime.prepare_part(evidence.prepare_parts(public_material())[0])
    wire = runtime.request(part, 'generate')
    return part, wire, reviewed_content(wire)


@pytest.mark.parametrize('change', ['missing_zh', 'missing_en', 'empty_zh', 'wrong_language'])
def test_new_review_contract_requires_a_bilingual_support_summary_for_every_final_claim(change):
    part, _, final = fixture()
    check = final['review']['checks'][0]
    if change.startswith('missing_'):
        del check['support_' + change[-2:]]
    elif change == 'empty_zh':
        check['support_zh'] = ' '
    else:
        check['support_zh'] = 'This is English rather than a Chinese support summary.'
    before = deepcopy(final)
    with pytest.raises(evidence.EvidenceError):
        runtime.finalize(final, part)
    assert final == before


def test_support_summaries_are_audited_in_the_response_and_never_published_as_claim_prose():
    part, _, final = fixture()
    final['review']['checks'][0]['support_zh'] = '内部审阅记录：原文给出了处理步骤及适用条件，足以支持此处保留限定条件的解释。'
    checked = runtime.finalize(final, part)
    assert checked['review_summary']['checked_claims'] == len(final['review']['checks'])
    public = json.dumps(checked['localized'], ensure_ascii=False)
    assert '内部审阅记录' not in public and 'support_zh' not in public


def test_substantial_four_section_content_does_not_depend_on_an_arbitrary_paragraph_count():
    part, wire, final = fixture()
    for field in evidence.FIELDS['sections']:
        claims = final['analysis']['sections'][field]['claims']
        assert len(claims) == 2
        final['analysis']['sections'][field]['claims'] = [{
            'text_zh': ' '.join(claim['text_zh'] for claim in claims),
            'text_en': ' '.join(claim['text_en'] for claim in claims),
            'source_ids': claims[0]['source_ids'], 'facts': []}]
    final['review']['checks'] = [check for check in final['review']['checks'] if check['claim_index'] == 0]
    checked = runtime.finalize(final, part)
    for field in evidence.FIELDS['sections']:
        assert len(checked['localized']['zh']['sections'][field]['fragments']) == 1


def test_system_source_list_uses_only_identifiers_and_keeps_source_body_and_draft_in_user_data():
    part, wire, final = fixture()
    body = part['blocks'][0]['text']
    wire['draft'] = {'injected': 'PRIVATE_DRAFT_TEXT_MUST_STAY_USER_DATA'}
    instruction = runtime.instructions('review', wire)
    ids = json.loads(instruction.split('CLOSED SOURCE-ID LIST FOR THIS REQUEST (no other ID is allowed in claims, facts, checks or issues):\n')[1].split('\n')[0])
    assert ids == [unit['id'] for unit in wire['source_units']] + [alias['id'] for alias in wire['source_aliases']]
    assert body not in instruction and 'PRIVATE_DRAFT_TEXT_MUST_STAY_USER_DATA' not in instruction
    assert len(ids) == len(set(ids))


def test_review_diagnostics_show_quantities_from_both_actual_draft_languages_without_mutating_it():
    part, wire, _ = fixture()
    draft = rich_content(wire)
    draft['sections']['method']['claims'][0]['text_zh'] += ' 测量为 <2.5 ms。'
    draft['sections']['method']['claims'][0]['text_en'] += ' The measured value is <2.5 ms.'
    diagnostics = [{'reason': 'fact_coverage_missing', 'group': 'sections', 'field': 'method', 'claim_index': 0}]
    before = deepcopy(draft)
    review = runtime.request(part, 'review', draft=draft, diagnostics=diagnostics)
    target = review['diagnostic_targets'][0]
    expected = [{'value': '0.0025', 'unit': 's', 'comparison': '<'}]
    assert target['narrative_quantities'] == {'zh': expected, 'en': expected}
    assert draft == before and review['program_diagnostics'] == diagnostics


def test_auto_review_provider_sends_its_versioned_sampling_and_both_complete_messages(tmp_path, monkeypatch):
    part, wire, _ = fixture()
    requests = []
    class Response:
        headers = {'Content-Type': 'application/json'}
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, limit):
            return json.dumps({'choices': [{'finish_reason': 'stop', 'message': {'content': '{}'}}]}).encode()
    class Opener:
        def open(self, request, timeout):
            requests.append(json.loads(request.data))
            return Response()
    monkeypatch.setattr(provider, 'build_opener', lambda *args: Opener())
    monkeypatch.setenv('ANALYSIS_JSON_MODE', 'prompt')
    monkeypatch.setenv('ANALYSIS_THINKING', 'true')
    settings = Settings(tmp_path / 'unused.sqlite3', 'fixture-admin', 'fixture-password',
                        analysis_model='fixture-model', analysis_api_base_url='https://example.invalid/v1',
                        analysis_api_key='fixture-only', analysis_max_chars=None, analysis_max_output_tokens=None)
    provider.generate(settings, wire, 'zh')
    assert len(requests) == 1
    payload = requests[0]
    assert payload['temperature'] == wire['runtime_policy']['temperature'] == 0.2
    assert payload['chat_template_kwargs'] == {'thinking': True}
    assert 'max_tokens' not in payload and 'max_completion_tokens' not in payload
    assert json.loads(payload['messages'][1]['content']) == wire
    assert ''.join(unit['text'] for unit in wire['source_units']) == ''.join(block['text'] for block in part['blocks'])
