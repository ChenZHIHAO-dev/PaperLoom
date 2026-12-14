"""只读、零调用的单篇核对包：先汇总所有反馈，再显式决定至多一次修正。

stdout只输出摘要；显式--output独占创建本地私有包。包包含冻结原文和模型
论断，不能作为公共API输出。没有模型/网络/初始化/数据库写入入口。
"""

import json
import sqlite3
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

from fastapi import HTTPException

from ..settings import get_settings
from ..topics.catalog import classify_paper
from . import automatic, context, evidence, materials, review, runtime, service
from .provider import ProviderError

SCHEMA_VERSION = 'paperloom-source-preflight-v1'


class PreflightError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@contextmanager
def _read_only(path):
    target = Path(path).resolve()
    if not target.is_file():
        raise PreflightError('catalog_unavailable')
    try:
        db = sqlite3.connect(target.as_uri() + '?mode=ro', uri=True, timeout=10)
    except sqlite3.Error:
        raise PreflightError('catalog_unavailable') from None
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA query_only=ON')
        yield db
    finally:
        db.close()


def _table(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def _today_budget(db):
    if _table(db, 'analysis_call_reservations'):
        return db.execute("SELECT COUNT(*) FROM analysis_call_reservations WHERE day=? AND status<>'not_sent'", (service.stamp()[:10],)).fetchone()[0]
    return 0


def _facts(text):
    return [{'value': str(value), 'unit': unit, 'operator': operator}
            for value, unit, operator in evidence.numerical_facts(text)]


def _claim_packet(content, units):
    """只提供原有label、位置和词法数量供核对，不编语义反馈/替换建议。"""
    known = {unit['id']: unit for unit in units}
    claims, targets = [], []
    for group, fields in evidence.FIELDS.items():
        for field in fields:
            item = content[group][field]
            for index, claim in enumerate(item['claims']):
                ids = claim['source_ids']
                selected = [unit for unit in units if unit['id'] in ids]
                text, previous = '', None
                for unit in selected:
                    if previous:
                        text += '' if previous['block_id'] == unit['block_id'] and previous['end'] == unit['start'] else '\n[separate source unit]\n'
                    text += unit['text']
                    previous = unit
                location = {'group': group, 'field': field, 'claim_index': index}
                claims.append({**location, 'status': item['status'], 'text_zh': claim['text_zh'], 'text_en': claim['text_en'],
                    'source_ids': list(ids), 'unknown_source_ids': [value for value in ids if value not in known],
                    'contexts': [{'source_id': unit['id'], **{key: unit[key] for key in ('block_id', 'start', 'end', 'label', 'url', 'page') if key in unit}} for unit in selected],
                    'quantities': {'zh': _facts(claim['text_zh']), 'en': _facts(claim['text_en']), 'cited_source': _facts(text)}})
                targets.append({**location, 'claim': deepcopy(claim)})
    return claims, targets


def _material_packet(material, settings, paper):
    if material is None:
        excerpt = bool(paper.get('abstract_is_excerpt') and str(paper.get('abstract') or '').strip())
        return {'classification': 'excerpt' if excerpt else 'unavailable', 'scope': 'excerpt' if excerpt else None,
                'metadata': {}, 'characters': 0, 'blocks': 0, 'source_unit_count': 0, 'parts': 0,
                'complete_coverage': False, 'single_part': False, 'paper_version': None, 'source_hash': None}, []
    metadata = deepcopy(material.get('metadata') or {})
    scope = material.get('scope')
    if scope == 'full_text' and metadata.get('coverage') == 'full_text' and metadata.get('format') in {'html', 'pdf'} and not material.get('abstract_is_excerpt'):
        classification = 'full_text'
    elif scope == 'abstract' and metadata.get('coverage') == 'abstract' and metadata.get('format') == 'abstract' and not material.get('abstract_is_excerpt'):
        classification = 'complete_abstract'
    elif material.get('abstract_is_excerpt') or scope == 'excerpt':
        classification = 'excerpt'
    else:
        classification = 'unverified'
    blocks = material.get('blocks') or []
    if classification not in {'full_text', 'complete_abstract'} or not blocks:
        return {'classification': classification, 'scope': scope, 'metadata': metadata,
                'characters': sum(len(block.get('text') or '') for block in blocks), 'blocks': len(blocks),
                'source_unit_count': 0, 'parts': 0, 'complete_coverage': False, 'single_part': False,
                'paper_version': material.get('paper_version'), 'source_hash': material.get('source_hash')}, []
    parts = evidence.prepare_parts(material, settings.analysis_max_chars)
    units = [unit for part in parts for unit in part['source_units']]
    whole = {**material, 'evidence_protocol': evidence.PROTOCOL, 'source_units': units}
    review._coverage(whole)
    return {'classification': classification, 'scope': scope, 'metadata': metadata,
            'characters': sum(len(block['text']) for block in blocks), 'blocks': len(blocks),
            'source_unit_count': len(units), 'parts': len(parts), 'complete_coverage': True,
            'single_part': len(parts) == 1, 'paper_version': material.get('paper_version'),
            'source_hash': material.get('source_hash')}, units


def _response_error(error):
    return {'review_response_unavailable': 'response_unavailable',
            'review_response_incomplete': 'response_incomplete',
            'invalid_review_draft': 'invalid_draft_schema',
            'invalid_review_attempts': 'invalid_attempt_chain',
            'incomplete_review_repairs': 'incomplete_repairs',
            'single_part_review_required': 'single_part_required'}.get(error.code, error.code)


def _api_drafts(db, settings, paper, job, actual_rows):
    """读取两步流程自己的报文，绝不套用旧targeted-repairs重建协议。"""
    base = json.loads(job['material'])
    policy = json.loads(job['policy'])
    metadata, scope = base.get('metadata') or {}, base.get('scope')
    complete = ((scope == 'full_text' and metadata.get('coverage') == 'full_text' and metadata.get('format') in {'html', 'pdf'})
                or (scope == 'abstract' and metadata.get('coverage') == 'abstract' and metadata.get('format') == 'abstract'))
    if job['language'] != 'zh' or policy.get('evidence_protocol') != evidence.PROTOCOL:
        raise PreflightError('public_source_id_review_required')
    if not complete or base.get('abstract_is_excerpt') or not base.get('blocks'):
        raise PreflightError('complete_review_material_required')
    parts = db.execute('SELECT * FROM paper_analysis_parts WHERE job_id=? ORDER BY part_index', (job['id'],)).fetchall()
    if len(parts) != 1 or parts[0]['part_index'] != 0:
        raise PreflightError('single_part_required')
    frozen = json.loads(parts[0]['material'])
    try:
        review._coverage(frozen)
    except (review.ReviewError, ProviderError, KeyError, TypeError):
        raise PreflightError('incomplete_review_material') from None
    if automatic.material_identity(frozen) != automatic.material_identity(base):
        raise PreflightError('review_material_changed')
    try:
        current = materials.select(settings, paper)
    except HTTPException:
        raise PreflightError('review_material_changed') from None
    if automatic.material_identity(current) != automatic.material_identity(base):
        raise PreflightError('review_material_changed')
    if (len(actual_rows) > 2 or any(row['part_index'] != 0 or row['attempt_index'] != index
                                    for index, row in enumerate(actual_rows))):
        raise PreflightError('invalid_attempt_chain')
    initial, final, errors = None, None, {}
    expected_wire = runtime.model_material(frozen)
    for index, row in enumerate(actual_rows):
        phase = 'generate' if index == 0 else 'review'
        try:
            request = json.loads(row['request'])
        except (ValueError, TypeError):
            raise PreflightError('invalid_attempt_chain') from None
        if (not isinstance(request, dict) or request.get('analysis_workflow') != runtime.WORKFLOW
                or request.get('analysis_phase') != phase or request.get('source_units') != expected_wire['source_units']
                or request.get('source_aliases') != expected_wire.get('source_aliases')
                or request.get('evidence_protocol') != evidence.PROTOCOL):
            raise PreflightError('review_material_changed')
        if not row['response']:
            errors[phase] = 'response_unavailable'
            continue
        try:
            json.loads(row['response'])
        except (ValueError, TypeError):
            errors[phase] = 'invalid_response_json'
            continue
        try:
            content, _ = review._response(row)
        except review.ReviewError as error:
            errors[phase] = _response_error(error)
            continue
        if index == 0:
            initial = deepcopy(content)
        elif isinstance(content.get('analysis'), dict):
            final = deepcopy(content['analysis'])
        else:
            errors[phase] = 'invalid_draft_schema'
    if not actual_rows:
        errors['generate'] = 'response_unavailable'
    if len(actual_rows) < 2:
        errors['review'] = 'response_unavailable'
    digest = review._hash({'job_id': job['id'], 'paper_id': paper['id'], 'material': base,
                          'part_material': frozen, 'attempts': [{key: row[key] for key in ('attempt_index', 'request', 'response')} for row in actual_rows]})
    return {'frozen': frozen, 'initial': initial, 'final': final, 'digest': digest, 'response_errors': errors}


def _rich_claim_packet(content, units, frozen):
    # facts保留在rich draft中；旧定位包只需已有双语文字/来源ID。
    # 有结构错误时保留完整原稿和runtime诊断，不猜测补齐claim。
    if content is None:
        return [], []
    try:
        normalized = runtime.source_references.normalize(content, frozen, allow_unknown=True)
        return _claim_packet(runtime._shape(normalized), units)
    except (ProviderError, KeyError, TypeError, ValueError):
        return [], []


def inspect(settings, paper_id, job_id=None):
    """固定源核对包接口。字段中的数量和ID关系都是检查材料，不是语义证明。"""
    with _read_only(settings.database_path) as db:
        try:
            paper = automatic.raw_paper(db, paper_id)
        except HTTPException as error:
            raise PreflightError(error.detail.get('code', 'paper_not_found')) from None
        try:
            material = materials.select(settings, paper)
        except HTTPException:
            material = None
        material_info, units = _material_packet(material, settings, paper)
        budget = _today_budget(db)
        draft, initial, digest, diagnostics, initial_diagnostics, claims = None, None, None, [], [], []
        job_status, review_status, repair_used, charged = None, None, 0, 0
        attempt_summary, ignored = [], 0
        api_workflow, response_errors, targets = False, {}, []
        if job_id is not None:
            if not _table(db, 'paper_analysis_jobs'):
                raise PreflightError('public_job_required')
            job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=? AND paper_id=?', (job_id, paper['id'])).fetchone()
            if not job:
                raise PreflightError('public_job_required')
            rows = db.execute('SELECT * FROM paper_analysis_attempts WHERE job_id=? ORDER BY attempt_index', (job_id,)).fetchall()
            for row in rows:
                actual = row['status'] != 'not_sent'
                charged += int(actual)
                ignored += int(not actual)
                repair_used = max(repair_used, int(actual and row['attempt_index'] == 1))
                attempt_summary.append({'part_index': row['part_index'], 'attempt_index': row['attempt_index'],
                                        'status': row['status'], 'charged_or_uncertain': actual,
                                        'response_available': bool(row['response'])})
            actual_rows = [row for row in rows if row['status'] != 'not_sent']
            api_workflow = automatic.is_review_policy(json.loads(job['policy']))
            if api_workflow:
                loaded = _api_drafts(db, settings, paper, job, actual_rows)
                frozen = loaded['frozen']
                initial, draft, digest = loaded['initial'], loaded['final'], loaded['digest']
                response_errors = loaded['response_errors']
                initial_diagnostics = runtime.diagnose(initial, frozen) if initial is not None else []
                diagnostics = runtime.diagnose(draft, frozen) if draft is not None else deepcopy(initial_diagnostics)
                units = deepcopy(frozen['source_units'])
                material_info.update(characters=sum(len(block['text']) for block in frozen['blocks']),
                    blocks=len(frozen['blocks']), source_unit_count=len(units), parts=1,
                    complete_coverage=True, single_part=True, current_matches=True)
                claims, targets = _rich_claim_packet(draft if draft is not None else initial, units, frozen)
            else:
                first = next((row for row in actual_rows if row['attempt_index'] == 0), None)
                if first is None:
                    raise PreflightError('response_unavailable')
                if not first['response']:
                    raise PreflightError('response_unavailable')
                try:
                    json.loads(first['response'])
                except (ValueError, TypeError):
                    raise PreflightError('invalid_response_json') from None
                try:
                    loaded = review._load(db, settings, paper['id'], job_id)
                    initial, _ = review._response(first)
                except review.ReviewError as error:
                    raise PreflightError(_response_error(error)) from None
                frozen = loaded['frozen']
                units = deepcopy(frozen['source_units'])
                material_info.update(characters=sum(len(block['text']) for block in frozen['blocks']),
                    blocks=len(frozen['blocks']), source_unit_count=len(units), parts=1,
                    complete_coverage=True, single_part=True, current_matches=True)
                draft, digest = deepcopy(loaded['content']), loaded['digest']
                diagnostics = evidence.diagnose(draft, frozen)
                initial_diagnostics = evidence.diagnose(initial, frozen)
                claims, _ = _claim_packet(draft, units)
            job_status = job['status']
            review_status = json.loads(job['data']).get('review_status')
        usable = material_info['classification'] in {'full_text', 'complete_abstract'} and material_info['complete_coverage']
        if material_info['classification'] == 'excerpt':
            blocked = 'excerpt_not_allowed'
        elif not usable:
            blocked = 'material_unavailable'
        elif not material_info['single_part']:
            blocked = 'multiple_input_parts'
        elif api_workflow:
            blocked = 'auto_review_completed_result' if job_status == 'completed' and review_status == 'automated_review_passed' else 'api_review_workflow'
        elif job_id is not None and review_status == 'source_reviewed':
            blocked = 'source_reviewed_result'
        elif job_id is not None and repair_used:
            blocked = 'repair_already_attempted'
        elif job_id is not None and job_status == 'completed':
            blocked = 'explicit_review_targets_required'
        elif job_id is not None and job_status != 'failed':
            blocked = 'job_not_failed'
        else:
            blocked = None
        policy = {'initial_calls_max': 1, 'repair_calls_max': 1, 'repair_calls_used': repair_used,
                  'repair_calls_remaining': 1 - repair_used, 'shared_daily_limit': settings.analysis_daily_requests,
                  'used_budget_today': budget, 'max_calls_semantics': 'shared_utc_day_limit',
                  'semantic_verification': False, 'automatic_retry': False,
                  'repair_requires_explicit_review_targets': blocked == 'explicit_review_targets_required',
                  **({'analysis_workflow': runtime.WORKFLOW, 'review_calls_used': repair_used, 'review_calls_remaining': 1 - repair_used} if api_workflow else {})}
        summary = {'schema_version': SCHEMA_VERSION, 'paper_id': paper['id'], 'job_id': job_id,
                   'classification': material_info['classification'], 'scope': material_info['scope'],
                   'characters': material_info['characters'], 'blocks': material_info['blocks'],
                   'source_unit_count': len(units), 'parts': material_info['parts'],
                   'complete_coverage': material_info['complete_coverage'], 'single_part': material_info['single_part'],
                   'diagnostic_count': len(diagnostics), 'diagnostic_reasons': sorted({item['reason'] for item in diagnostics}),
                   'diagnostic_scope': 'saved_api_review_drafts' if api_workflow else ('saved_model_draft_not_source_corrections' if job_id is not None else 'not_generated'),
                   'charged_attempts': charged, 'not_sent_records': ignored, 'job_status': job_status,
                   'review_status': review_status, 'repair_calls_remaining': 1 - repair_used,
                   'ready_for_initial_call': job_id is None and usable and material_info['single_part'],
                   'ready_for_repair': job_id is not None and blocked is None,
                   'repair_requires_explicit_review_targets': blocked == 'explicit_review_targets_required',
                   'repair_available_with_review_targets': blocked == 'explicit_review_targets_required',
                   'blocked_reason': blocked, 'model_calls': 0, 'network_requests': 0,
                   'database_writes': 0, 'semantic_verification': False,
                   **({'analysis_workflow': runtime.WORKFLOW, 'api_progress': {'completed': sum(item['response_available'] and item['charged_or_uncertain'] for item in attempt_summary), 'total': 2},
                       'review_calls_used': repair_used, 'review_calls_remaining': 1 - repair_used} if api_workflow else {})}
        navigator = context.prepare({'source_units': units}) if units else {}
        if api_workflow and targets:
            navigator = context.prepare({'source_units': units, 'repair_targets': targets})
        elif draft is not None and not api_workflow:
            _, targets = _claim_packet(draft, units)
            navigator = context.prepare({'source_units': units, 'repair_targets': targets})
        return {'schema_version': SCHEMA_VERSION, 'paper_id': paper['id'], 'job_id': job_id,
                'summary': summary, 'policy': policy, 'material': material_info,
                'topic_ids': classify_paper(paper), 'source_units': units,
                'source_outline': navigator.get('source_outline', []),
                'repair_hints': navigator.get('repair_hints'),
                'draft': draft, 'initial_draft': deepcopy(initial), 'digest': digest,
                'diagnostics': diagnostics, 'initial_diagnostics': initial_diagnostics,
                'claims': claims, 'attempts': attempt_summary,
                **({'response_errors': response_errors} if api_workflow else {}),
                'handling': 'Local source-checking package only; no raw provider envelopes/reasoning, no automatic review notes, no semantic proof.'}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Read-only one-paper source-checking package; never dispatches models.')
    parser.add_argument('--paper', required=True)
    parser.add_argument('--job')
    parser.add_argument('--output', help='Exclusive local private JSON package; stdout otherwise contains summary only.')
    args = parser.parse_args()
    try:
        package = inspect(get_settings(), args.paper, args.job)
        if args.output:
            with open(args.output, 'x', encoding='utf-8') as stream:
                json.dump(package, stream, ensure_ascii=False, indent=2, allow_nan=False)
                stream.write('\n')
        print(json.dumps(package['summary'], ensure_ascii=False))
        return 0
    except PreflightError as error:
        code = error.code
    except (ProviderError, HTTPException):
        code = 'preflight_validation_failed'
    except FileExistsError:
        code = 'output_already_exists'
    except Exception:
        code = 'preflight_failed'
    print(json.dumps({'error_code': code, 'model_calls': 0, 'network_requests': 0, 'database_writes': 0}))
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
