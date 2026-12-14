"""显式跨模型复用初稿：目标只发一次review，不生成初稿、不重写来源任务。

预览严格只读；apply绑定源快照摘要并原子预留阶段1。原因与来源行哈希
仅进私有审计，seed0明确无网络/零新增usage，原模型raw响应只留原任务。
"""
import hashlib
import json
import uuid
from copy import deepcopy
from dataclasses import replace

from ..db import connect
from . import automatic, evidence, provider, review, runtime, service, smoke, validation_runs

TABLE = 'paper_analysis_review_transfers'
TRANSPORT_FAILURES = {'provider_connection', 'provider_timeout'}


def _hash(value):
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def _reason(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 2000
            or any(ord(char) < 32 and char not in '\r\n\t' for char in value)):
        raise smoke.SmokeError('review_transfer_reason_required')
    return value.strip()


def _no_review_output(row):
    if not row['response']:
        return
    try:
        value = json.loads(row['response'])
        if not isinstance(value, dict):
            raise ValueError()
        if value.get('content') is not None:
            raise smoke.SmokeError('review_transfer_review_has_output')
        raw = value.get('raw_response') or {}
        if not isinstance(raw, dict):
            raise ValueError()
        if raw.get('content') not in (None, '') or raw.get('finish_reason') is not None:
            raise smoke.SmokeError('review_transfer_review_has_output')
        for usage in (value.get('usage'), raw.get('usage')):
            if usage is not None:
                if not isinstance(usage, dict):
                    raise ValueError()
                if any(number is not None for number in usage.values()):
                    raise smoke.SmokeError('review_transfer_review_has_output')
    except (ValueError, TypeError, KeyError):
        raise smoke.SmokeError('review_transfer_source_incomplete') from None


def _source(db, settings, paper_id, source_id):
    if not automatic.auto_review_enabled(settings):
        raise smoke.SmokeError('review_transfer_workflow_required')
    if not all(smoke._table(db, name) for name in ('paper_analysis_jobs', 'paper_analysis_parts', 'paper_analysis_attempts', 'analysis_call_reservations')):
        raise smoke.SmokeError('analysis_storage_not_initialized')
    paper = automatic.raw_paper(db, paper_id)
    job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=? AND paper_id=?', (source_id, paper['id'])).fetchone()
    if job is None:
        raise smoke.SmokeError('review_transfer_source_unavailable')
    data = json.loads(job['data'])
    if data.get('draft_origin') or (smoke._table(db, TABLE) and db.execute(f'SELECT 1 FROM {TABLE} WHERE child_job_id=?', (source_id,)).fetchone()):
        raise smoke.SmokeError('review_transfer_chain_forbidden')
    if (job['language'] != 'zh' or job['status'] != 'failed' or job['error_code'] not in TRANSPORT_FAILURES
            or job['result'] is not None or data.get('review_status') in {'source_reviewed', 'automated_review_passed'}):
        raise smoke.SmokeError('review_transfer_source_unavailable')
    old_policy, policy = json.loads(job['policy']), automatic.policy_for(settings, 'zh')
    if not automatic.is_review_policy(old_policy):
        raise smoke.SmokeError('review_transfer_source_incomplete')
    if policy['model'] == old_policy.get('model'):
        raise smoke.SmokeError('review_transfer_model_unchanged')
    same = lambda value: {key: item for key, item in value.items() if key not in {'model', 'endpoint'}}
    if same(old_policy) != same(policy):
        raise smoke.SmokeError('review_transfer_policy_mismatch')
    base = json.loads(job['material'])
    material = smoke._select(settings, paper)
    if not smoke._full_text(base) or not smoke._full_text(material):
        raise smoke.SmokeError('review_transfer_full_text_required')
    if automatic.material_identity(base) != automatic.material_identity(material):
        raise smoke.SmokeError('review_transfer_material_changed')
    parts = db.execute('SELECT * FROM paper_analysis_parts WHERE job_id=? ORDER BY part_index', (source_id,)).fetchall()
    all_attempts = db.execute('SELECT * FROM paper_analysis_attempts WHERE job_id=? ORDER BY part_index,attempt_index', (source_id,)).fetchall()
    attempts = [row for row in all_attempts if row['status'] != 'not_sent']
    if (len(parts) != 1 or parts[0]['part_index'] != 0 or parts[0]['result'] is not None
            or len(attempts) != 2 or any(row['part_index'] != 0 or row['attempt_index'] != index for index, row in enumerate(attempts))
            or attempts[0]['status'] != 'completed' or attempts[1]['status'] != 'failed'):
        raise smoke.SmokeError('review_transfer_source_incomplete')
    _no_review_output(attempts[1])
    part = parts[0]
    try:
        frozen = json.loads(part['material'])
        if automatic.material_identity(frozen) != automatic.material_identity(base):
            raise smoke.SmokeError('review_transfer_material_changed')
        if not smoke._full_text(frozen) or frozen.get('evidence_protocol') != evidence.PROTOCOL:
            raise ValueError()
        review._coverage(frozen)
        expected_wire = runtime.model_material(frozen)
        response = json.loads(attempts[0]['response'])
        content = response['content']
        provider._public_analysis_structure(content)
        request = json.loads(attempts[0]['request'])
        if (not isinstance(request, dict) or request.get('analysis_workflow') != runtime.WORKFLOW
                or request.get('analysis_phase') != 'generate' or request.get('evidence_protocol') != evidence.PROTOCOL
                or request.get('source_units') != expected_wire['source_units']
                or request.get('source_aliases') != expected_wire.get('source_aliases')
                or request.get('runtime_policy') != old_policy['auto_review']):
            raise ValueError()
    except (ValueError, TypeError, KeyError, review.ReviewError, provider.ProviderError):
        raise smoke.SmokeError('review_transfer_source_incomplete') from None
    # 只重新诊断，绝不修正初稿的文字、facts或引用；错误也交目标模型统一审阅。
    diagnostics = runtime.diagnose(content, frozen)
    ledger = db.execute("SELECT * FROM analysis_call_reservations WHERE owner_type='public' AND job_id=? ORDER BY rowid", (source_id,)).fetchall()
    snapshot = {'job': dict(job), 'parts': [dict(row) for row in parts],
                'attempts': [dict(row) for row in all_attempts], 'ledger': [dict(row) for row in ledger]}
    hashes = {'source_response_sha256': hashlib.sha256(attempts[0]['response'].encode()).hexdigest(),
              'source_rows_sha256': _hash(snapshot), 'source_content_sha256': _hash(content)}
    digest = _hash({'source_rows_sha256': hashes['source_rows_sha256'], 'target_policy': policy,
                    'material_identity': automatic.material_identity(material), 'diagnostics': diagnostics})
    return {'paper': paper, 'source': job, 'part': part, 'frozen': frozen, 'content': content,
            'source_request': request, 'policy': policy, 'material': material,
            'origin': {'model': old_policy['model'], 'job_id': source_id, 'attempt_index': 0},
            'diagnostics': diagnostics, 'hashes': hashes, 'digest': digest}


def _existing(db, plan):
    source_id, model = plan['source']['id'], plan['policy']['model']
    audit = db.execute(f'SELECT * FROM {TABLE} WHERE source_job_id=? AND target_model=?', (source_id, model)).fetchone() if smoke._table(db, TABLE) else None
    candidates = []
    for row in db.execute('SELECT * FROM paper_analysis_jobs WHERE paper_id=?', (plan['paper']['id'],)):
        data = json.loads(row['data'])
        if data.get('draft_origin') == plan['origin'] and data.get('model') == model:
            candidates.append(row)
    if audit is None:
        if candidates:
            raise smoke.SmokeError('review_transfer_audit_mismatch')
        return None
    if len(candidates) != 1 or candidates[0]['id'] != audit['child_job_id']:
        raise smoke.SmokeError('review_transfer_audit_mismatch')
    child = candidates[0]
    if child['policy'] != automatic.encoded(plan['policy']) or audit['target_policy'] != child['policy']:
        raise smoke.SmokeError('review_transfer_already_used')
    if audit['transfer_digest'] != plan['digest']:
        raise smoke.SmokeError('review_transfer_digest_changed')
    return child


def _plan(db, settings, paper_id, source_id, limit):
    plan = _source(db, settings, paper_id, source_id)
    child = _existing(db, plan)
    identity = [plan['paper']['id'], automatic.material_identity(plan['material']), plan['policy']]
    key = hashlib.sha256(automatic.encoded(identity).encode()).hexdigest()
    if child is None and db.execute('SELECT 1 FROM paper_analysis_jobs WHERE cache_key=?', (key,)).fetchone():
        raise smoke.SmokeError('review_transfer_cache_conflict')
    used = service.used_budget(db)
    configured = service.configured(settings)
    inactive = child is not None and child['status'] not in {'queued', 'budget_wait'}
    blocked = None
    if not inactive:
        if not getattr(settings, 'analysis_stream', False):
            blocked = 'review_transfer_stream_required'
        elif settings.analysis_timeout_seconds != 900:
            blocked = 'review_transfer_timeout_required'
        elif not configured:
            blocked = 'analysis_not_configured'
        elif used > limit or (used == limit and not (child is not None and smoke._can_start_reserved(db, child))):
            blocked = 'daily_call_budget_exhausted'
    return {**plan, 'child': child, 'key': key, 'used': used, 'configured': configured, 'blocked': blocked}


def _report(db, plan, limit, *, apply=False):
    return {'mode': 'review_transfer_run' if apply else 'review_transfer_preview',
            'paper_id': plan['paper']['id'], 'source_job_id': plan['source']['id'],
            'target_model': plan['policy']['model'], 'language': 'zh', 'output_languages': ['zh', 'en'],
            'transfer_digest': plan['digest'], 'draft_origin': plan['origin'],
            'new_calls_max': 1, 'review_calls_max': 1, 'generation_calls': 0, 'reuses_existing_draft': True,
            'ready': plan['blocked'] is None, 'blocked_reason': plan['blocked'], 'configured': plan['configured'],
            'daily_limit': limit, 'used_budget': plan['used'], 'remaining_budget': max(0, limit - plan['used']),
            'cache_job': smoke._job_report(db, plan['child']), 'calls_this_run': 0,
            'max_calls_semantics': 'shared_utc_day_limit'}


def _initialize_audit(db):
    db.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE} (
        source_job_id TEXT NOT NULL REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE,
        target_model TEXT NOT NULL, child_job_id TEXT NOT NULL UNIQUE REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE,
        reason TEXT NOT NULL, source_response_sha256 TEXT NOT NULL, source_rows_sha256 TEXT NOT NULL,
        source_content_sha256 TEXT NOT NULL, transfer_digest TEXT NOT NULL, target_policy TEXT NOT NULL,
        created_at TEXT NOT NULL, PRIMARY KEY(source_job_id,target_model))''')


def transfer(settings, paper_id, source_job_id, *, reason, max_calls=10, apply=False, expected_digest=None):
    """仅由显式维护调用创建一次跨模型review；已有child不重发失败请求。"""
    reason = _reason(reason)
    limit = smoke._limit(settings, 'zh', max_calls)
    if apply and (not isinstance(expected_digest, str) or not expected_digest):
        raise smoke.SmokeError('review_transfer_digest_required')
    with validation_runs._read_only(settings.database_path) as db:
        plan = _plan(db, settings, paper_id, source_job_id, limit)
        report = _report(db, plan, limit)
    if not apply:
        return report
    if expected_digest != plan['digest']:
        raise smoke.SmokeError('review_transfer_digest_changed')
    effective = replace(settings, analysis_enabled=True, analysis_daily_requests=limit)
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        plan = _plan(db, settings, paper_id, source_job_id, limit)
        if expected_digest != plan['digest']:
            raise smoke.SmokeError('review_transfer_digest_changed')
        if plan['blocked']:
            raise smoke.SmokeError(plan['blocked'])
        report = _report(db, plan, limit, apply=True)
        created, before = plan['child'] is None, plan['used']
        if created:
            _initialize_audit(db)
            job_id, now = uuid.uuid4().hex, service.stamp()
            material, policy = json.loads(plan['source']['material']), plan['policy']
            data = {'language': 'zh', 'material_scope': material['scope'],
                    'material_is_excerpt': False, 'paper_version': material['paper_version'],
                    'source_hash': material['source_hash'], 'model': settings.analysis_model,
                    'language_policy': policy['language_policy'], 'output_languages': ['zh', 'en'],
                    'prompt_version': policy['prompt'], 'material_metadata': material['metadata'],
                    'chunk_progress': {'completed': 0, 'total': 1}, **automatic.workflow_data(settings, policy),
                    'analysis_stage': 'reviewing', 'api_progress': {'completed': 1, 'total': 2},
                    'draft_origin': plan['origin'], 'review_calls_max': 1,
                    'generation_calls': 0, 'reuses_existing_draft': True}
            db.execute('INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                       (job_id, plan['paper']['id'], 'zh', plan['key'], 'queued', automatic.encoded(data),
                        plan['source']['material'], automatic.encoded(policy), now, now, None, None))
            db.execute('INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)',
                       (job_id, 0, 'queued', plan['part']['material'], None, None, now))
            request = deepcopy(plan['source_request'])
            request.update(reused_from=plan['origin'], no_network=True)
            response = {'content': deepcopy(plan['content']), 'usage': {'input_tokens': 0, 'output_tokens': 0},
                        'usage_origin': 'reused_no_network'}
            db.execute('INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)',
                       (job_id, 0, 0, automatic.encoded(request), automatic.encoded(response),
                        automatic.encoded(plan['diagnostics']), 'completed', now, now))
            if not service.reserve_call(db, effective, 'public', job_id, '1'):
                raise smoke.SmokeError('daily_call_budget_exhausted')
            hashes = plan['hashes']
            db.execute(f'INSERT INTO {TABLE} VALUES(?,?,?,?,?,?,?,?,?,?)',
                       (source_job_id, settings.analysis_model, job_id, reason, hashes['source_response_sha256'],
                        hashes['source_rows_sha256'], hashes['source_content_sha256'], plan['digest'],
                        automatic.encoded(policy), now))
        else:
            job_id = plan['child']['id']
        child = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
        previous = smoke._calls(db, job_id)
        pending = child['status'] in {'queued', 'budget_wait'}
    if pending:
        automatic.run_queued(effective, job_id)
    with validation_runs._read_only(settings.database_path) as db:
        child = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
        result, after = smoke._job_report(db, child), service.used_budget(db)
    return {**report, 'created': created, 'cache_job': result,
            'action': 'review_only_transfer_processed' if pending else 'review_transfer_cache_reused',
            'used_budget_before': before, 'used_budget_after': after, 'used_budget': after,
            'remaining_budget': max(0, limit - after), 'job_calls_before': previous,
            'job_calls_after': result['model_calls'], 'calls_this_run': result['model_calls'] - previous}
