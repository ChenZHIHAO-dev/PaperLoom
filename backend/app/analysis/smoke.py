"""显式单篇全文验收。默认只读预览，--run 才能进行受日总额限制的模型调用。

本入口不启动应用生命周期、不扫描目录、不打开全局自动开关，也没有失败
重试选项。完成结果写正常公开缓存；失败/不确定调用留待人工复核。
"""

import hashlib
import json
import uuid
from copy import deepcopy
from dataclasses import replace

from fastapi import HTTPException

from ..db import connect
from ..settings import get_settings
from . import automatic, materials, service, evidence, narrative
from .provider import ProviderError


class SmokeError(Exception):
    """只有固定错误码和公开回退原因可输出，不能输出提供商响应或配置值。"""
    def __init__(self, code, *, fallback_reason=None):
        self.code, self.fallback_reason = code, fallback_reason
        super().__init__(code)


def _limit(settings, language, max_calls):
    if settings.analysis_enabled:
        raise SmokeError('disable_global_automatic_analysis_first')
    if language not in automatic.LANGUAGES:
        raise SmokeError('unsupported_language')
    if type(max_calls) is not int or max_calls < 1:
        raise SmokeError('invalid_call_limit')
    # 固定今日全局上限，绝不能把本次上限加到已有用量之上。
    return min(settings.analysis_daily_requests, max_calls)


def _table(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def _used(db):
    return service.used_budget(db) if _table(db, 'analysis_jobs') or _table(db, 'analysis_call_reservations') else 0


def _select(settings, paper):
    try:
        return materials.select(settings, paper)
    except HTTPException as error:
        if error.status_code != 422:
            raise
        return None


def _full_text(material):
    metadata = (material or {}).get('metadata') or {}
    return bool(material and material.get('scope') == 'full_text'
                and metadata.get('coverage') == 'full_text' and metadata.get('format') in {'html', 'pdf'}
                and not material.get('abstract_is_excerpt') and material.get('blocks')
                and all(isinstance(block.get('text'), str) and block['text'].strip() for block in material['blocks']))


def _require_full_text(material, reason=None):
    if not _full_text(material):
        fallback = (material or {}).get('metadata', {}).get('fallback_reason') or reason
        raise SmokeError('full_text_required', fallback_reason=fallback)


def _require_material(material, allow_abstract=False):
    if _full_text(material):
        return
    metadata = (material or {}).get('metadata') or {}
    if (allow_abstract and material and material.get('scope') == 'abstract'
            and metadata.get('coverage') == 'abstract' and metadata.get('format') == 'abstract'
            and metadata.get('fallback_reason') and not material.get('abstract_is_excerpt')
            and material.get('blocks')
            and all(isinstance(block.get('text'), str) and block['text'].strip() for block in material['blocks'])):
        return
    _require_full_text(material)


def _current(db, settings, paper, language, material):
    if material is None or not _table(db, 'paper_analysis_jobs'):
        return None
    canonical = 'zh' if settings.analysis_bilingual else language
    return automatic.current_job(db, paper['id'], canonical, material, automatic.policy_for(settings, canonical))


def _calls(db, job_id):
    if not job_id or not _table(db, 'analysis_call_reservations'):
        return 0
    return db.execute("SELECT COUNT(*) FROM analysis_call_reservations WHERE owner_type='public' AND job_id=? AND status<>'reserved'", (job_id,)).fetchone()[0]


def _job_report(db, row):
    if row is None:
        return None
    data = json.loads(row['data'])
    result = json.loads(row['result']) if row['result'] else {}
    states = {part['status']: part['n'] for part in db.execute(
        'SELECT status,COUNT(*) AS n FROM paper_analysis_parts WHERE job_id=? GROUP BY status', (row['id'],))} if _table(db, 'paper_analysis_parts') else {}
    completed = [json.loads(part[0]) for part in db.execute(
        "SELECT result FROM paper_analysis_parts WHERE job_id=? AND status='completed' AND result IS NOT NULL", (row['id'],))] if _table(db, 'paper_analysis_parts') else []
    usage = result.get('usage') or {}
    if not usage:
        for key in ('input_tokens', 'output_tokens'):
            values = [(part.get('usage') or {}).get(key) for part in completed]
            usage[key] = sum(values) if values and all(type(value) is int and value >= 0 for value in values) else None
    known = sum(all(type((part.get('usage') or {}).get(key)) is int and part['usage'][key] >= 0
                    for key in ('input_tokens', 'output_tokens')) for part in completed)
    calls = _calls(db, row['id'])
    # Count provider usage from each actual attempt, including failed responses.
    # A repaired part can contain two known calls; counting parts reports a false missing call.
    if _table(db, 'paper_analysis_attempts'):
        attempts = db.execute("SELECT response FROM paper_analysis_attempts WHERE job_id=? AND status<>'not_sent'", (row['id'],)).fetchall()
        if attempts:
            known = 0
            attempt_usage = []
            for attempt in attempts:
                try:
                    response = json.loads(attempt[0]) if attempt[0] else {}
                    values = response.get('usage') or (response.get('raw_response') or {}).get('usage') or {}
                    # A reused draft has no new network call; its zero usage must
                    # not hide missing usage from the actual review request.
                    known += int(response.get('usage_origin') != 'reused_no_network'
                                 and all(type(values.get(key)) is int and values[key] >= 0
                                         for key in ('input_tokens', 'output_tokens')))
                    attempt_usage.append(values)
                except (ValueError, TypeError, AttributeError):
                    attempt_usage.append({})
            if automatic.is_review_policy(json.loads(row['policy'])) or narrative.is_policy(json.loads(row['policy'])):
                usage = {key: sum(item[key] for item in attempt_usage)
                         if all(type(item.get(key)) is int and item[key] >= 0 for item in attempt_usage) else None
                         for key in ('input_tokens', 'output_tokens')}
    return {'id': row['id'], 'status': row['status'], 'chunk_progress': data.get('chunk_progress'),
            'part_states': states, 'model_calls': calls,
            'usage': {key: usage.get(key) for key in ('input_tokens', 'output_tokens')},
            'usage_scope': 'all_attempts' if automatic.is_review_policy(json.loads(row['policy'])) or narrative.is_policy(json.loads(row['policy']))
                           else 'all_parts' if row['status'] == 'completed' else 'completed_parts_only',
            'calls_with_unreported_usage': max(0, calls - known),
            'error_code': row['error_code'],
            **{key: data[key] for key in ('analysis_stage', 'api_progress', 'review_status', 'automated_review') if key in data}}


def preview(settings, paper_id, *, language='zh', max_calls=6):
    """严格只读，缺凭据也能查看范围/费用上限，不初始化表、不下载正文。"""
    limit = _limit(settings, language, max_calls)
    with connect(settings.database_path) as db:
        paper = automatic.raw_paper(db, paper_id)
        material = _select(settings, paper)
        row = _current(db, settings, paper, language, material)
        used = _used(db)
        metadata = (material or {}).get('metadata') or {}
        canonical = 'zh' if settings.analysis_bilingual else language
        return {'mode': 'preview', 'paper_id': paper['id'], 'language': canonical, 'requested_language': language,
                'output_languages': ['zh', 'en'] if settings.analysis_bilingual else [canonical],
                'configured': service.configured(settings), 'material_scope': (material or {}).get('scope'),
                'full_text_ready': _full_text(material),
                'material_metadata': {key: metadata.get(key) for key in ('format', 'coverage', 'fallback_reason', 'parser_version')},
                'characters': sum(len(block['text']) for block in (material or {}).get('blocks', [])),
                'blocks': len((material or {}).get('blocks', [])),
                'chunks': len(evidence.prepare_parts(material, settings.analysis_max_chars) if settings.analysis_bilingual else service.split_material(material, settings.analysis_max_chars)) if material else 0,
                'source_units': len(evidence.source_units(material)) if material and settings.analysis_bilingual else None,
                'used_budget': used, 'daily_limit': limit, 'remaining_budget': max(0, limit - used),
                'cache_job': _job_report(db, row)}


def _can_start_reserved(db, row):
    if row is None or not _table(db, 'paper_analysis_parts'):
        return False
    if automatic.is_review_policy(json.loads(row['policy'])):
        count = db.execute("SELECT COUNT(*) FROM paper_analysis_attempts WHERE job_id=? AND status<>'not_sent'", (row['id'],)).fetchone()[0]
        part = (count,) if count < 2 else None
    else:
        part = db.execute("SELECT part_index FROM paper_analysis_parts WHERE job_id=? AND status<>'completed' ORDER BY part_index LIMIT 1", (row['id'],)).fetchone()
    return bool(part and db.execute('''SELECT 1 FROM analysis_call_reservations
        WHERE owner_type='public' AND job_id=? AND part_id=? AND day=? AND status='reserved' ''',
        (row['id'], str(part[0]), service.stamp()[:10])).fetchone())


def _check_budget(db, settings, row=None):
    used = _used(db)
    if used > settings.analysis_daily_requests or (used == settings.analysis_daily_requests and not _can_start_reserved(db, row)):
        raise SmokeError('daily_call_budget_exhausted')


def _single_job(settings, paper_id, language, *, allow_abstract=False, single_part=False):
    """只为一个规范 ID 和一个语言建正常任务，与普通队列共用缓存键和额度。"""
    language = 'zh' if settings.analysis_bilingual else language
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        if not all(_table(db, name) for name in ('paper_analysis_jobs', 'paper_analysis_parts', 'analysis_call_reservations')):
            raise SmokeError('analysis_storage_not_initialized')
        paper = automatic.raw_paper(db, paper_id)
        material = _select(settings, paper)
        _require_material(material, allow_abstract)
        existing = _current(db, settings, paper, language, material)
        if existing is not None:
            return existing['id'], False
        _check_budget(db, settings)
        try:
            chunks = automatic.parts_for(settings, material)
        except ProviderError as error:
            raise SmokeError(error.code) from None
        if single_part and len(chunks) != 1:
            raise SmokeError('single_part_required')
        policy = automatic.policy_for(settings, language)
        job_id, now = uuid.uuid4().hex, service.stamp()
        key = hashlib.sha256(automatic.encoded([paper['id'], automatic.material_identity(material), policy]).encode()).hexdigest()
        data = {'language': language, 'material_scope': material['scope'],
                'material_is_excerpt': material['abstract_is_excerpt'], 'paper_version': material['paper_version'],
                'source_hash': material['source_hash'], 'model': settings.analysis_model,
                'language_policy': policy['language_policy'],
                'output_languages': ['zh', 'en'] if settings.analysis_bilingual else [language],
                'prompt_version': policy['prompt'], 'material_metadata': material['metadata'],
                'chunk_progress': {'completed': 0, 'total': len(chunks)},
                **automatic.workflow_data(settings, policy)}
        db.execute('INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                   (job_id, paper['id'], language, key, 'queued', automatic.encoded(data), automatic.encoded(material),
                    automatic.encoded(policy), now, now, None, None))
        db.executemany('INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)',
                       [(job_id, index, 'queued', automatic.encoded(chunk), None, None, now) for index, chunk in enumerate(chunks)])
        if not service.reserve_call(db, settings, 'public', job_id):
            raise SmokeError('daily_call_budget_exhausted')
        return job_id, True


def run(settings, paper_id, *, language='zh', max_calls=6, allow_abstract=False, single_part=False):
    """显式费用入口；局部启用一个调用配置，绝不写环境或派发目录扫描。"""
    limit = _limit(settings, language, max_calls)
    if not service.configured(settings):
        raise SmokeError('analysis_not_configured')
    effective = replace(settings, analysis_enabled=True, analysis_daily_requests=limit)
    before = preview(settings, paper_id, language=language, max_calls=max_calls)
    with connect(settings.database_path) as db:
        paper = automatic.raw_paper(db, paper_id)
        selected = _select(settings, paper)
        # A completed, honestly labelled fallback can be read without repeating acquisition/calls.
        eligible = _full_text(selected) or (allow_abstract and selected and selected.get('scope') == 'abstract')
        existing = _current(db, effective, paper, language, selected) if eligible else None
        # 完成缓存零费用复用；失败/中断/运行中均不隐式重发。
        inactive = existing is not None and existing['status'] not in {'queued', 'budget_wait'}
        if not inactive:
            _check_budget(db, effective, existing)
    if not inactive and not _full_text(selected):
        try:
            selected = materials.prepare(settings, paper)
        except HTTPException as error:
            if error.status_code != 422:
                raise
            raise SmokeError('full_text_required', fallback_reason=error.detail.get('fallback_reason')) from None
    _require_material(selected, allow_abstract)
    if not inactive:
        try:
            chunks = automatic.parts_for(effective, selected)
        except ProviderError as error:
            raise SmokeError(error.code) from None
        if single_part and len(chunks) != 1:
            raise SmokeError('single_part_required')
    if inactive:
        job_id, created = existing['id'], False
    else:
        job_id, created = _single_job(effective, paper['id'], language, allow_abstract=allow_abstract, single_part=single_part)
    with connect(settings.database_path) as db:
        current = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
        previous_calls = _calls(db, job_id)
        if current['status'] in {'queued', 'budget_wait'}:
            _check_budget(db, effective, current)
    if current['status'] in {'queued', 'budget_wait'}:
        automatic.run_queued(effective, job_id)
    after = preview(settings, paper['id'], language=language, max_calls=max_calls)
    with connect(settings.database_path) as db:
        row = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
        job = _job_report(db, row)
    return {**after, 'mode': 'run', 'created': created,
            'action': 'completed_cache_reused' if inactive and job['status'] == 'completed'
                      else 'not_retried' if inactive else 'single_job_processed',
            'used_budget_before': before['used_budget'], 'used_budget_after': after['used_budget'],
            'job_calls_before': previous_calls, 'job_calls_after': job['model_calls'],
            'calls_this_run': job['model_calls'] - previous_calls, 'cache_job': job}


def _review_targets(content, diagnostics, review_targets):
    """人工意见只定位已有claim，不是新的事实来源；与自动诊断按位置合并。"""
    if review_targets is not None and (not isinstance(review_targets, list) or len(review_targets) > 64):
        raise SmokeError('invalid_review_target')
    merged = {(value['group'], value['field'], value['claim_index']): dict(value) for value in diagnostics}
    seen = set()
    for value in review_targets or []:
        if not isinstance(value, dict) or set(value) != {'group', 'field', 'claim_index', 'note'}:
            raise SmokeError('invalid_review_target')
        group, field, index, note = (value[key] for key in ('group', 'field', 'claim_index', 'note'))
        if (not isinstance(group, str) or group not in evidence.FIELDS or not isinstance(field, str) or field not in evidence.FIELDS[group]
                or type(index) is not int or not isinstance(note, str) or not note.strip() or len(note) > 2000
                or any(ord(char) < 32 and char not in '\n\r\t' for char in note)):
            raise SmokeError('invalid_review_target')
        item = content.get(group, {}).get(field, {})
        claims = item.get('claims')
        if not isinstance(claims, list) or not 0 <= index < len(claims) or not isinstance(claims[index], dict):
            raise SmokeError('invalid_review_target')
        identity = group, field, index
        if identity in seen:
            raise SmokeError('invalid_review_target')
        seen.add(identity)
        target = merged.setdefault(identity, {'reason': 'manual_review', 'group': group, 'field': field, 'claim_index': index})
        target['review_note'] = note.strip()
    return list(merged.values())


def _read_review_file(path):
    try:
        with open(path, 'rb') as stream:
            raw = stream.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            raise SmokeError('invalid_review_file')
        value = json.loads(raw)
        if not isinstance(value, list):
            raise SmokeError('invalid_review_file')
        return value
    except (OSError, ValueError, TypeError):
        raise SmokeError('invalid_review_file') from None


def repair(settings, paper_id, job_id, *, max_calls=6, apply=False, review_targets=None):
    """单篇单part最多一次显式修正；默认只读，合格结构的初稿须给显式核对意见。"""
    limit = _limit(settings, 'zh', max_calls)
    effective = replace(settings, analysis_enabled=True, analysis_daily_requests=limit)
    with connect(settings.database_path) as db:
        paper = automatic.raw_paper(db, paper_id)
        job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=? AND paper_id=?', (job_id, paper['id'])).fetchone()
        if job is not None and (automatic.is_review_policy(json.loads(job['policy'])) or narrative.is_policy(json.loads(job['policy']))):
            raise SmokeError('api_review_manual_repair_forbidden')
        if not job or job['language'] != 'zh' or not settings.analysis_bilingual:
            raise SmokeError('repair_target_unavailable')
        if db.execute('SELECT 1 FROM paper_analysis_attempts WHERE job_id=? AND attempt_index=1', (job_id,)).fetchone():
            raise SmokeError('repair_already_attempted')
        parts = db.execute('SELECT * FROM paper_analysis_parts WHERE job_id=?', (job_id,)).fetchall()
        if (job['status'] not in {'failed', 'completed'} or len(parts) != 1
                or job['policy'] != automatic.encoded(automatic.policy_for(effective, 'zh'))
                or json.loads(job['data']).get('review_status') == 'source_reviewed'):
            raise SmokeError('repair_target_unavailable')
        if job['status'] == 'completed' and not review_targets:
            raise SmokeError('review_targets_required')
        part = parts[0]
        audit = db.execute('SELECT response FROM paper_analysis_attempts WHERE job_id=? AND part_index=? AND attempt_index=0', (job_id, part['part_index'])).fetchone()
        generated = json.loads(audit[0]) if audit and audit[0] else {}
        content, frozen = generated.get('content'), json.loads(part['material'])
        if not isinstance(content, dict) or frozen.get('evidence_protocol') != evidence.PROTOCOL:
            raise SmokeError('repair_response_unavailable')
        current = _select(settings, paper)
        if automatic.material_identity(current) != automatic.material_identity(json.loads(job['material'])):
            raise SmokeError('repair_material_changed')
        diagnostics = evidence.diagnose(content, frozen)
        if any(value['claim_index'] is None for value in diagnostics):
            raise SmokeError('repair_requires_claim_level_diagnostics')
        targets = _review_targets(content, diagnostics, review_targets)
        before = _used(db)
    report = {'mode': 'repair' if apply else 'repair_preview', 'paper_id': paper['id'], 'job_id': job_id,
              'daily_limit': limit, 'used_budget_before': before, 'diagnostics': diagnostics,
              'repair_targets': targets, 'calls_this_run': 0}
    if not apply:
        return report
    if not service.configured(settings):
        raise SmokeError('analysis_not_configured')
    request = evidence.request_material(frozen)
    request['repair_targets'] = [{**detail, 'claim': content[detail['group']][detail['field']]['claims'][detail['claim_index']]}
                                 for detail in targets]
    if targets:
        with connect(settings.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM paper_analysis_attempts WHERE job_id=? AND attempt_index=1', (job_id,)).fetchone():
                raise SmokeError('repair_already_attempted')
            live = db.execute('SELECT status,data,policy,material FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
            if not live or any(live[key] != job[key] for key in ('status', 'data', 'policy', 'material')):
                raise SmokeError('repair_target_unavailable')
            if not service.reserve_call(db, effective, 'public', job_id, 'repair:1:' + str(part['part_index']), start=True):
                raise SmokeError('daily_call_budget_exhausted')
            db.execute('INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)',
                       (job_id, part['part_index'], 1, automatic.encoded(request), None, None, 'running', service.stamp(), service.stamp()))
            data = json.loads(job['data'])
            data.pop('failure_reason', None)
            data.pop('failure_detail', None)
            db.execute("UPDATE paper_analysis_jobs SET status='running',data=?,error_code=NULL,updated_at=? WHERE id=?", (automatic.encoded(data), service.stamp(), job_id))
            db.execute("UPDATE paper_analysis_parts SET status='running',error_code=NULL,updated_at=? WHERE job_id=? AND part_index=?", (service.stamp(), job_id, part['part_index']))
    corrected, response = deepcopy(content), None
    try:
        if targets:
            response = service.generate(effective, request, 'zh')
            with connect(settings.database_path) as db:
                db.execute('UPDATE paper_analysis_attempts SET response=? WHERE job_id=? AND part_index=? AND attempt_index=1', (automatic.encoded(response), job_id, part['part_index']))
            raw = response.get('content')
            expected = {(value['group'], value['field'], value['claim_index']) for value in targets}
            replacements = raw.get('repairs') if isinstance(raw, dict) and set(raw) == {'repairs'} else None
            if not isinstance(replacements, list) or len(replacements) != len(expected):
                raise evidence.EvidenceError('invalid_claim_schema')
            seen = set()
            for value in replacements:
                if not isinstance(value, dict) or set(value) != {'group', 'field', 'claim_index', 'claim'}:
                    raise evidence.EvidenceError('invalid_claim_schema')
                identity = value['group'], value['field'], value['claim_index']
                if identity not in expected or identity in seen:
                    raise evidence.EvidenceError('invalid_claim_schema')
                seen.add(identity)
                corrected[value['group']][value['field']]['claims'][value['claim_index']] = value['claim']
        localized = evidence.resolve_claims(corrected, frozen)
        usage = generated.get('usage') or {}
        if response:
            usage = {key: usage.get(key, 0) + (response.get('usage') or {}).get(key, 0)
                     if type(usage.get(key)) is int and type((response.get('usage') or {}).get(key)) is int else None
                     for key in ('input_tokens', 'output_tokens')}
        saved = {'content': localized['zh'], 'localized_content': localized, 'usage': usage, 'material': frozen}
        result = service.combine_parts([saved])
        data = json.loads(job['data'])
        data.pop('failure_reason', None)
        data.pop('failure_detail', None)
        data['chunk_progress'] = {'completed': 1, 'total': 1}
        with connect(settings.database_path) as db:
            if targets:
                service.finish_call(db, 'public', job_id, 'repair:1:' + str(part['part_index']), 'completed')
                db.execute("UPDATE paper_analysis_attempts SET status='completed',updated_at=? WHERE job_id=? AND attempt_index=1", (service.stamp(), job_id))
            db.execute("UPDATE paper_analysis_parts SET status='completed',result=?,error_code=NULL,updated_at=? WHERE job_id=? AND part_index=?", (automatic.encoded(saved), service.stamp(), job_id, part['part_index']))
            db.execute("UPDATE paper_analysis_jobs SET status='completed',result=?,data=?,error_code=NULL,updated_at=? WHERE id=?", (automatic.encoded(result), automatic.encoded(data), service.stamp(), job_id))
        return {**report, 'status': 'completed', 'usage': usage, 'calls_this_run': 1 if targets else 0}
    except Exception as error:
        code = error.code if isinstance(error, service.ProviderError) and error.code in service.ERRORS else 'analysis_failed'
        detail = automatic.failure_detail(error, code)
        with connect(settings.database_path) as db:
            if targets:
                service.finish_call(db, 'public', job_id, 'repair:1:' + str(part['part_index']), 'failed')
                raw = getattr(error, 'raw_response', None)
                db.execute("UPDATE paper_analysis_attempts SET status='failed',response=COALESCE(response,?),diagnostics=?,updated_at=? WHERE job_id=? AND attempt_index=1",
                           (automatic.encoded({'raw_response': raw}) if raw is not None else None, automatic.encoded([detail]), service.stamp(), job_id))
            data = json.loads(job['data'])
            data.update(failure_reason=detail['reason'], failure_detail=detail)
            db.execute("UPDATE paper_analysis_jobs SET status='failed',data=?,error_code=?,updated_at=? WHERE id=?", (automatic.encoded(data), code, service.stamp(), job_id))
            db.execute("UPDATE paper_analysis_parts SET status='failed',error_code=?,updated_at=? WHERE job_id=? AND part_index=?", (code, service.stamp(), job_id, part['part_index']))
        return {**report, 'status': 'failed', 'failure_detail': detail, 'calls_this_run': 1 if targets else 0}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Preview or explicitly run one cost-bounded full-text analysis.')
    parser.add_argument('--paper', required=True)
    parser.add_argument('--language', choices=automatic.LANGUAGES, default='zh')
    parser.add_argument('--max-calls', type=int, default=6)
    parser.add_argument('--run', action='store_true', help='Explicitly permit model calls for only this paper/language.')
    maintenance = parser.add_mutually_exclusive_group()
    maintenance.add_argument('--repair-job', help='Preview one failed job correction; --run explicitly permits at most one correction call.')
    maintenance.add_argument('--new-validation-of', help='Explicitly validate one genuinely changed rule version after a failed parent; requires --validation-reason.')
    maintenance.add_argument('--recover-provider-auth', help='Explicitly recover one rejected initial request only after the maintainer confirms provider access was corrected; requires --validation-reason.')
    maintenance.add_argument('--resume-parsed-draft', help='Preview a deterministic format recovery of an existing paid initial response; --run may send only its unsent review.')
    parser.add_argument('--expected-digest', help='Required preview digest when applying --resume-parsed-draft.')
    parser.add_argument('--validation-reason', help='Bounded internal audit reason for the explicitly authorized new rule-version validation.')
    parser.add_argument('--review-file', help='Explicit local JSON list of existing claims and bounded human review notes; requires --repair-job.')
    parser.add_argument('--allow-abstract', action='store_true', help='Permit only a complete acquired abstract after body acquisition fails; never a fulltext acceptance.')
    parser.add_argument('--single-part', action='store_true', help='Require one whole-input part before any model request; pair with one explicit repair at most.')
    args = parser.parse_args()
    try:
        if args.expected_digest and not args.resume_parsed_draft:
            raise SmokeError('format_recovery_digest_requires_job')
        if args.validation_reason and not (args.new_validation_of or args.recover_provider_auth or args.resume_parsed_draft):
            raise SmokeError('validation_reason_requires_parent')
        if (args.new_validation_of or args.recover_provider_auth or args.resume_parsed_draft) and not args.validation_reason:
            raise SmokeError('validation_reason_required')
        if args.review_file and not args.repair_job:
            raise SmokeError('review_file_requires_repair_job')
        reviews = _read_review_file(args.review_file) if args.review_file else None
        if args.repair_job and (args.allow_abstract or args.single_part):
            raise SmokeError('generation_flags_do_not_apply_to_repair')
        if args.resume_parsed_draft:
            from . import format_recovery
            report = format_recovery.resume(get_settings(), args.paper, args.resume_parsed_draft, reason=args.validation_reason,
                                            max_calls=args.max_calls, apply=args.run, expected_digest=args.expected_digest)
        elif args.new_validation_of or args.recover_provider_auth:
            from . import validation_runs
            report = validation_runs.validate(get_settings(), args.paper, args.new_validation_of or args.recover_provider_auth, reason=args.validation_reason,
                                              max_calls=args.max_calls, apply=args.run, allow_abstract=args.allow_abstract,
                                              auth_recovery=bool(args.recover_provider_auth))
        elif args.repair_job:
            report = repair(get_settings(), args.paper, args.repair_job, max_calls=args.max_calls, apply=args.run, review_targets=reviews)
        elif args.run:
            report = run(get_settings(), args.paper, language=args.language, max_calls=args.max_calls,
                         allow_abstract=args.allow_abstract, single_part=args.single_part)
        else:
            report = preview(get_settings(), args.paper, language=args.language, max_calls=args.max_calls)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if not args.run or report.get('status') == 'completed' or (report.get('cache_job') or {}).get('status') == 'completed' else 1
    except SmokeError as error:
        print(json.dumps({'error_code': error.code, 'fallback_reason': error.fallback_reason}))
        return 2
    except HTTPException as error:
        code = error.detail.get('code', 'smoke_failed') if isinstance(error.detail, dict) else 'smoke_failed'
        print(json.dumps({'error_code': code}))
        return 2
    except Exception:
        # 不打印 traceback/异常正文，以免提供商响应或本机配置被命令输出泄露。
        print(json.dumps({'error_code': 'smoke_failed'}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
