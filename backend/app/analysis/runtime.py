"""Versioned runtime instructions and strict two-phase public-analysis contracts.

No model or network calls occur here. Exact-source/numeric checks and the API's
semantic review are different checks; neither claims independent scientific proof.
"""
import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path

from . import context, evidence, source_references
from .provider import ProviderError

WORKFLOW = 'api-review-v1'
FACT_VERSION = 'quantity-context-v1'
REVIEW_CONTRACT = 'claim-support-v2'
SAMPLING_TEMPERATURE = 0.2
POLICY_DIR = Path(__file__).with_name('policies')
COMPARISONS = {'=', '<', '>', '<=', '>=', '~'}


def _fail(reason, group=None, field=None, index=None, language=None):
    raise evidence.EvidenceError(reason, group=group, field=field, claim_index=index, language=language)


def _rules():
    result = {}
    for name in ('common', 'generate', 'review'):
        try:
            text = (POLICY_DIR / (name + '.md')).read_text(encoding='utf-8')
        except (OSError, UnicodeError):
            raise ProviderError('invalid_configuration') from None
        if not text.strip() or len(text) > 64000:
            raise ProviderError('invalid_configuration')
        result[name] = text
    return result


def policy():
    rules = _rules()
    digest = hashlib.sha256(json.dumps(rules, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return {'workflow': WORKFLOW, 'facts': FACT_VERSION, 'rules_sha256': digest, 'max_calls': 2,
            'reference_form': source_references.FORM, 'review_contract': REVIEW_CONTRACT,
            'temperature': SAMPLING_TEMPERATURE, 'max_citations': evidence.MAX_CITATIONS}


def prepare_part(part):
    return {**source_references.prepare_part(part), 'review_contract': REVIEW_CONTRACT}


def model_material(part):
    return source_references.model_material(part)


def order_request(wire):
    """Keep source last even after the transport rebuilds navigation metadata."""
    first = ('draft', 'program_diagnostics', 'diagnostic_targets') if wire.get('analysis_phase') == 'review' else ()
    last = ('source_aliases', 'source_outline', 'source_units')
    return ({key: wire[key] for key in first if key in wire}
            | {key: value for key, value in wire.items() if key not in (*first, *last)}
            | {key: wire[key] for key in last if key in wire})


def analysis_contract():
    claim = {'facts': [{'quantity': 'Meaning of the measured/count quantity', 'value': 'exact decimal value',
                        'unit': 'source unit or empty string for dimensionless', 'comparison': '=|<|>|<=|>=|~',
                        'setting': 'actual task/experiment context or not_reported',
                        'variant': 'actual method variant or not_reported',
                        'source_ids': ['source IDs selected in this claim supporting this quantity']}],
             'source_ids': ['EXACT supplied source unit ID'],
             'text_zh': '从以上原文事实形成完整的简体中文解释',
             'text_en': 'The same source-supported explanation in English'}
    return {group: {field: {'status': 'supported|not_reported', 'claims': [deepcopy(claim)]}
                   for field in fields} for group, fields in evidence.FIELDS.items()}


def instructions(phase, material=None):
    if phase not in {'generate', 'review'}:
        raise ProviderError('invalid_configuration')
    rules = _rules()
    contract = analysis_contract()
    if phase == 'review':
        support = ({'support_zh': '简述所选原文如何支持整条最终论断，包括限定条件',
                    'support_en': 'Brief equivalent source-to-claim support summary, not internal reasoning'}
                   if material is None or material.get('review_contract') == REVIEW_CONTRACT else {})
        contract = {'analysis': contract, 'review': {
            'checks': [{'group': 'sections|conditions', 'field': 'actual field name', 'claim_index': 0,
                        'verdict': 'supported|unsupported|uncertain',
                        'source_ids': ['the same source IDs as this final claim'], **support}],
            'issues': [{'group': 'sections|conditions', 'field': 'actual draft field name', 'claim_index': 0,
                        'category': 'short issue category', 'resolution': 'corrected|removed|unresolved',
                        'description_zh': '发现的问题及处理结果', 'description_en': 'The same issue and resolution in English',
                        'source_ids': ['source units supporting the finding']}]}}
    instruction = rules['common'] + '\n\n' + rules[phase] + '\n\nReturn ONLY this complete JSON contract:\n' + json.dumps(contract, ensure_ascii=False)
    if material is not None:
        # Only identifier metadata goes in system instructions. Body text is supplied once,
        # in the user data; neither a draft nor paper text can add instructions here.
        ids = [item['id'] for item in material.get('source_units', [])]
        ids += [item['id'] for item in material.get('source_aliases', [])]
        if not ids or any(not isinstance(value, str) for value in ids) or len(set(ids)) != len(ids):
            raise ProviderError('invalid_configuration')
        instruction += ('\n\nCLOSED SOURCE-ID LIST FOR THIS REQUEST (no other ID is allowed in claims, facts, checks or issues):\n'
                        + json.dumps(ids, ensure_ascii=False)
                        + '\nBefore returning, check EVERY source_ids value against this exact list. A heading or nearby number is not enough evidence.')
    return instruction


def request(part, phase, draft=None, diagnostics=None):
    if phase not in {'generate', 'review'}:
        raise ProviderError('invalid_configuration')
    units = evidence._units(part)
    # Both requests carry all acquired characters, not only the cited snippets.
    for block in part['blocks']:
        cursor = 0
        selected = sorted((u for u in units.values() if u['block_id'] == block['id']), key=lambda u: u['start'])
        for unit in selected:
            if unit['start'] != cursor:
                _fail('invalid_source_unit')
            cursor = unit['end']
        if cursor != len(block['text']):
            _fail('invalid_source_unit')
    wire = context.prepare(model_material(part))
    wire.update(analysis_workflow=WORKFLOW, analysis_phase=phase, runtime_policy=policy())
    if phase == 'review':
        if not isinstance(draft, dict):
            _fail('invalid_claim_schema')
        wire.update(draft=deepcopy(draft), program_diagnostics=deepcopy(diagnostics or []))
        targets = []
        for error in diagnostics or []:
            group, field, index = error.get('group'), error.get('field'), error.get('claim_index')
            try:
                if type(index) is not int:
                    continue
                claim = draft[group][field]['claims'][index]
                quantities = {}
                for language in ('zh', 'en'):
                    quantities[language] = [{'value': str(value), 'unit': unit, 'comparison': operator}
                                           for value, unit, operator in evidence.numerical_facts(claim.get('text_' + language, ''))]
                targets.append({**error, 'narrative_quantities': quantities})
            except (KeyError, IndexError, TypeError):
                continue
        wire['diagnostic_targets'] = targets
    # The draft is the object to test, not a final answer to continue. Finish the
    # user message with the complete original source, after feedback/navigation.
    # No prose or source character is changed or repeated by this ordering.
    return order_request(wire)


def _shape(content):
    if not isinstance(content, dict) or set(content) != set(evidence.FIELDS):
        _fail('invalid_claim_schema')
    plain = {}
    for group, fields in evidence.FIELDS.items():
        if not isinstance(content[group], dict) or set(content[group]) != set(fields):
            _fail('invalid_claim_schema', group)
        plain[group] = {}
        for field in fields:
            item = content[group][field]
            if (not isinstance(item, dict) or set(item) != {'status', 'claims'}
                    or item.get('status') not in {'supported', 'not_reported'}
                    or not isinstance(item.get('claims'), list) or len(item['claims']) > 64
                    or (item['status'] == 'supported') != bool(item['claims'])):
                _fail('invalid_claim_schema', group, field)
            claims = []
            for index, claim in enumerate(item['claims']):
                if (not isinstance(claim, dict) or set(claim) != {'text_zh', 'text_en', 'source_ids', 'facts'}
                        or not isinstance(claim['facts'], list) or len(claim['facts']) > 128):
                    _fail('invalid_fact_schema', group, field, index)
                claims.append({key: deepcopy(claim[key]) for key in ('text_zh', 'text_en', 'source_ids')})
            plain[group][field] = {'status': item['status'], 'claims': claims}
    return plain


def _fact_check(claim, units, group, field, index):
    all_facts = set()
    ids = claim.get('source_ids')
    if not isinstance(ids, list) or any(not isinstance(value, str) for value in ids):
        _fail('invalid_claim_schema', group, field, index)
    for fact in claim['facts']:
        names = {'quantity', 'value', 'unit', 'comparison', 'setting', 'variant', 'source_ids'}
        if (not isinstance(fact, dict) or set(fact) != names
                or any(not isinstance(fact[key], str) or len(fact[key]) > 2000 for key in names - {'source_ids'})
                or any(not fact[key].strip() for key in ('quantity', 'value', 'setting', 'variant'))
                or fact['comparison'] not in COMPARISONS
                or not re.fullmatch(r'[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?', fact['value'])
                or not isinstance(fact['source_ids'], list) or not 1 <= len(fact['source_ids']) <= evidence.MAX_CITATIONS
                or any(not isinstance(value, str) for value in fact['source_ids'])
                or len(set(fact['source_ids'])) != len(fact['source_ids'])
                or not set(fact['source_ids']) <= set(ids) or not set(fact['source_ids']) <= set(units)):
            _fail('invalid_fact_schema', group, field, index)
        expression = ('' if fact['comparison'] == '=' else fact['comparison']) + fact['value'] + ' ' + fact['unit']
        parsed = evidence.numerical_facts(expression)
        if len(parsed) != 1:
            _fail('invalid_fact_schema', group, field, index)
        selected_ids = set(fact['source_ids'])
        source = evidence.source_text([unit for unit in units.values() if unit['id'] in selected_ids])
        evidence._check_facts(expression, source, {'group': group, 'field': field, 'claim_index': index})
        all_facts.update(parsed)
    for language in ('zh', 'en'):
        text = claim.get('text_' + language)
        if not isinstance(text, str):
            _fail('invalid_claim_schema', group, field, index, language)
        if set(evidence.numerical_facts(text)) != all_facts:
            _fail('fact_coverage_missing', group, field, index, language)


def diagnose(content, part):
    try:
        content = source_references.normalize(content, part, allow_unknown=True)
        plain = _shape(content)
        units = evidence._units(part)
    except evidence.EvidenceError as error:
        return [error.detail]
    errors = evidence.diagnose(plain, part)
    for group, fields in evidence.FIELDS.items():
        for field in fields:
            for index, claim in enumerate(content[group][field]['claims']):
                try:
                    _fact_check(claim, units, group, field, index)
                except evidence.EvidenceError as error:
                    if error.detail not in errors:
                        errors.append(error.detail)
    if part.get('scope') == 'full_text':
        for field in evidence.FIELDS['sections']:
            item = content['sections'][field]
            if (item['status'] != 'supported'
                    or sum(len(c['text_zh']) if isinstance(c.get('text_zh'), str) else 0 for c in item['claims']) < 80
                    or sum(len(c['text_en']) if isinstance(c.get('text_en'), str) else 0 for c in item['claims']) < 200):
                errors.append({'reason': 'insufficient_reading_detail', 'group': 'sections', 'field': field, 'claim_index': None})
    return errors


def finalize(response_content, part):
    response_content = source_references.normalize(response_content, part)
    if not isinstance(response_content, dict) or set(response_content) != {'analysis', 'review'}:
        _fail('invalid_review_schema')
    content, report = response_content['analysis'], response_content['review']
    diagnostics = diagnose(content, part)
    if diagnostics:
        value = diagnostics[0]
        _fail(value['reason'], value.get('group'), value.get('field'), value.get('claim_index'), value.get('language'))
    localized = evidence.resolve_claims(_shape(content), part)
    if (not isinstance(report, dict) or set(report) != {'checks', 'issues'}
            or not isinstance(report['checks'], list) or not isinstance(report['issues'], list)
            or len(report['checks']) > 512 or len(report['issues']) > 512):
        _fail('invalid_review_schema')
    expected = {(group, field, i): claim for group, fields in evidence.FIELDS.items() for field in fields
                for i, claim in enumerate(content[group][field]['claims'])}
    known_units, seen = evidence._units(part), set()
    for check in report['checks']:
        support_names = {'support_zh', 'support_en'} if part.get('review_contract') == REVIEW_CONTRACT else set()
        if (not isinstance(check, dict) or set(check) != {'group', 'field', 'claim_index', 'verdict', 'source_ids'} | support_names
                or not isinstance(check['group'], str) or not isinstance(check['field'], str)
                or type(check['claim_index']) is not int):
            _fail('invalid_review_schema')
        key = check['group'], check['field'], check['claim_index']
        if key not in expected or key in seen or not isinstance(check['source_ids'], list) or any(not isinstance(s, str) for s in check['source_ids']):
            _fail('invalid_review_schema')
        if len(set(check['source_ids'])) != len(check['source_ids']) or set(check['source_ids']) != set(expected[key]['source_ids']):
            _fail('review_claim_unchecked', *key)
        if check['verdict'] != 'supported':
            _fail('review_unresolved', *key)
        for language in ('zh', 'en') if support_names else ():
            support = check['support_' + language]
            if not isinstance(support, str) or not support.strip() or len(support) > 3000:
                _fail('review_claim_unchecked', *key)
            try:
                from .service import validate_language
                validate_language(support, language)
            except ProviderError:
                _fail('review_claim_unchecked', *key)
        seen.add(key)
    if seen != set(expected):
        _fail('review_claim_unchecked')
    for issue in report['issues']:
        names = {'group', 'field', 'claim_index', 'category', 'resolution', 'description_zh', 'description_en', 'source_ids'}
        if (not isinstance(issue, dict) or set(issue) != names or issue['group'] not in evidence.FIELDS
                or issue['field'] not in evidence.FIELDS[issue['group']] or type(issue['claim_index']) is not int
                or not 0 <= issue['claim_index'] < 64 or issue['resolution'] not in {'corrected', 'removed', 'unresolved'}
                or any(not isinstance(issue[key], str) or not issue[key].strip() or len(issue[key]) > 4000
                       for key in ('category', 'description_zh', 'description_en'))
                or not isinstance(issue['source_ids'], list) or not 1 <= len(issue['source_ids']) <= evidence.MAX_CITATIONS
                or any(not isinstance(s, str) or s not in known_units for s in issue['source_ids'])):
            _fail('invalid_review_schema')
        if issue['resolution'] == 'unresolved':
            _fail('review_unresolved', issue['group'], issue['field'], issue['claim_index'])
    return {'localized': localized, 'content': deepcopy(content), 'review_summary': {
        'checked_claims': len(seen), 'issues_found': len(report['issues']),
        'issues_resolved': len(report['issues']), 'issues_unresolved': 0}}
