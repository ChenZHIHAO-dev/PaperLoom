"""显式的新规则版本验收；不能由页面、采集或普通失败重试触发。

每个原失败任务永久只允许一个新验收child，仍由既有两阶段管线收费。
原因仅存内部审计，不进入公开data或模型；预览严格只读且不初始化表。
"""
import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from ..db import connect
from . import automatic, materials, service, smoke
from .provider import ProviderError

TABLE = 'paper_analysis_validation_runs'
AUTH_FAILURES = {'provider_auth', 'provider_model_not_enabled', 'provider_model_restricted', 'provider_ip_restricted'}


@contextmanager
def _read_only(path):
    target = Path(path).resolve()
    if not target.is_file():
        raise smoke.SmokeError('catalog_unavailable')
    db = sqlite3.connect(target.as_uri() + '?mode=ro', uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA query_only=ON')
        yield db
    finally:
        db.close()


def _reason(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 2000
            or any(ord(char) < 32 and char not in '\r\n\t' for char in value)):
        raise smoke.SmokeError('validation_reason_required')
    return value.strip()


def _base(policy):
    return {key: value for key, value in policy.items() if key not in {'prompt', 'auto_review'}}


def _child(db, parent, policy):
    """事务锁和唯一parent约束共同保证跨进程、跨日期都不能重复开轮。"""
    audit = db.execute(f'SELECT * FROM {TABLE} WHERE parent_job_id=?', (parent['id'],)).fetchone() if smoke._table(db, TABLE) else None
    candidates = []
    for row in db.execute('SELECT * FROM paper_analysis_jobs WHERE paper_id=?', (parent['paper_id'],)):
        value = json.loads(row['data']).get('validation_run') or {}
        if isinstance(value, dict) and value.get('parent_job_id') == parent['id']:
            candidates.append(row)
    if len(candidates) > 1 or (audit is None and candidates):
        raise smoke.SmokeError('validation_audit_mismatch')
    if audit is None:
        return None
    if len(candidates) != 1 or candidates[0]['id'] != audit['child_job_id']:
        raise smoke.SmokeError('validation_audit_mismatch')
    child = candidates[0]
    if child['policy'] != automatic.encoded(policy) or audit['policy'] != child['policy']:
        raise smoke.SmokeError('validation_round_already_used')
    return child


def _require_auth_parent(db, parent):
    """Only an explicitly rejected initial request without any model output."""
    if parent['status'] != 'failed' or parent['error_code'] not in AUTH_FAILURES or parent['result'] is not None:
        raise smoke.SmokeError('auth_recovery_parent_not_auth_failed')
    attempts = db.execute('SELECT * FROM paper_analysis_attempts WHERE job_id=? ORDER BY attempt_index', (parent['id'],)).fetchall()
    parts = db.execute('SELECT * FROM paper_analysis_parts WHERE job_id=?', (parent['id'],)).fetchall()
    if (len(attempts) != 1 or attempts[0]['attempt_index'] != 0 or attempts[0]['status'] != 'failed'
            or len(parts) != 1 or parts[0]['result'] is not None):
        raise smoke.SmokeError('auth_recovery_requires_no_model_output')
    if attempts[0]['response']:
        try:
            response = json.loads(attempts[0]['response'])
            raw = response['raw_response']
            if (set(response) != {'raw_response'} or not isinstance(raw, dict)
                    or not set(raw) <= {'http_status', 'provider_code'}
                    or raw.get('http_status') not in {401, 403}):
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            raise smoke.SmokeError('auth_recovery_requires_no_model_output') from None


def _plan(db, settings, paper_id, parent_id, *, allow_abstract, limit, auth_recovery=False):
    if not automatic.auto_review_enabled(settings):
        raise smoke.SmokeError('validation_workflow_required')
    if not all(smoke._table(db, name) for name in ('paper_analysis_jobs', 'paper_analysis_parts', 'paper_analysis_attempts', 'analysis_call_reservations')):
        raise smoke.SmokeError('analysis_storage_not_initialized')
    paper = automatic.raw_paper(db, paper_id)
    parent = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=? AND paper_id=?', (parent_id, paper['id'])).fetchone()
    if parent is None:
        raise smoke.SmokeError('validation_parent_not_found')
    if json.loads(parent['data']).get('validation_run') or (smoke._table(db, TABLE) and db.execute(f'SELECT 1 FROM {TABLE} WHERE child_job_id=?', (parent_id,)).fetchone()):
        raise smoke.SmokeError('validation_chain_forbidden')
    if parent['status'] not in {'failed', 'interrupted'} or parent['language'] != 'zh':
        raise smoke.SmokeError('validation_parent_not_failed')
    old_policy, policy = json.loads(parent['policy']), automatic.policy_for(settings, 'zh')
    if not automatic.is_review_policy(old_policy):
        raise smoke.SmokeError('validation_parent_workflow_required')
    old_base, base = _base(old_policy), _base(policy)
    if auth_recovery:
        _require_auth_parent(db, parent)
        # A maintainer may correct the region/endpoint while restoring access.
        old_base.pop('endpoint', None)
        base.pop('endpoint', None)
    if old_base != base:
        raise smoke.SmokeError('validation_policy_mismatch')
    old_rules = old_policy['auto_review'].get('rules_sha256')
    rules = policy['auto_review'].get('rules_sha256')
    if not isinstance(old_rules, str) or not old_rules or not isinstance(rules, str) or not rules:
        raise smoke.SmokeError('validation_rules_unavailable')
    if old_rules == rules and not auth_recovery:
        raise smoke.SmokeError('validation_rules_unchanged')
    material = smoke._select(settings, paper)
    if automatic.material_identity(material) != automatic.material_identity(json.loads(parent['material'])):
        raise smoke.SmokeError('validation_material_changed')
    smoke._require_material(material, allow_abstract)
    try:
        parts = automatic.parts_for(settings, material)
    except ProviderError as error:
        raise smoke.SmokeError(error.code) from None
    if len(parts) != 1:
        raise smoke.SmokeError('single_part_required')
    child = _child(db, parent, policy)
    identity = [paper['id'], automatic.material_identity(material), policy]
    if auth_recovery:
        identity.append({'provider_auth_recovery_of': parent['id']})
    key = hashlib.sha256(automatic.encoded(identity).encode()).hexdigest()
    if child is None and db.execute('SELECT 1 FROM paper_analysis_jobs WHERE cache_key=?', (key,)).fetchone():
        raise smoke.SmokeError('validation_cache_conflict')
    used = service.used_budget(db)
    configured = service.configured(settings)
    inactive = child is not None and child['status'] not in {'queued', 'budget_wait'}
    blocked = None
    if not inactive and not configured:
        blocked = 'analysis_not_configured'
    elif child is None and limit - used < 2:
        blocked = 'daily_call_budget_exhausted'
    elif child is not None and not inactive and (used > limit or (used == limit and not smoke._can_start_reserved(db, child))):
        blocked = 'daily_call_budget_exhausted'
    return {'paper': paper, 'parent': parent, 'child': child, 'policy': policy, 'material': material,
            'parts': parts, 'key': key, 'old_rules': old_rules, 'rules': rules, 'used': used,
            'configured': configured, 'blocked': blocked, 'inactive': inactive, 'auth_recovery': auth_recovery}


def _report(db, plan, limit, *, apply=False):
    kind = 'provider_auth_recovery' if plan['auth_recovery'] else 'new_validation'
    return {'mode': kind + ('_run' if apply else '_preview'),
            'paper_id': plan['paper']['id'], 'parent_job_id': plan['parent']['id'],
            'language': 'zh', 'output_languages': ['zh', 'en'],
            'rules_sha256': plan['rules'], 'parent_rules_sha256': plan['old_rules'],
            'validation_calls_max': 2, 'validation_rounds_max': 1,
            'configured': plan['configured'], 'ready': plan['blocked'] is None,
            'blocked_reason': plan['blocked'], 'daily_limit': limit,
            'used_budget': plan['used'], 'remaining_budget': max(0, limit - plan['used']),
            'cache_job': smoke._job_report(db, plan['child']), 'calls_this_run': 0,
            'max_calls_semantics': 'shared_utc_day_limit'}


def _initialize_audit(db):
    # 只有显式apply到达所有资格/两次额度检查后才建表；DDL也在同一事务。
    db.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE} (
        parent_job_id TEXT PRIMARY KEY REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE,
        child_job_id TEXT NOT NULL UNIQUE REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE,
        reason TEXT NOT NULL, parent_rules_sha256 TEXT NOT NULL, rules_sha256 TEXT NOT NULL,
        policy TEXT NOT NULL, created_at TEXT NOT NULL)''')


def _release_unused(settings, job_id):
    """仅退还新child终态后可证明未发送的预留，不碰实际/未知调用。"""
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT status FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
        if row is None or row['status'] not in {'failed', 'interrupted', 'completed'}:
            return
        for reservation in db.execute("SELECT id,part_id FROM analysis_call_reservations WHERE owner_type='public' AND job_id=? AND status='reserved'", (job_id,)).fetchall():
            if reservation['part_id'] not in {'0', '1'}:
                continue
            actual = db.execute("SELECT 1 FROM paper_analysis_attempts WHERE job_id=? AND attempt_index=? AND status<>'not_sent' LIMIT 1", (job_id, int(reservation['part_id']))).fetchone()
            if not actual:
                db.execute("DELETE FROM analysis_call_reservations WHERE id=? AND status='reserved'", (reservation['id'],))


def validate(settings, paper_id, parent_job_id, *, reason, max_calls=6, apply=False, allow_abstract=False, auth_recovery=False):
    """一次显式新版本验收。相同命令复用同child，失败或中断不再重发。"""
    reason = _reason(reason)
    limit = smoke._limit(settings, 'zh', max_calls)
    with _read_only(settings.database_path) as db:
        plan = _plan(db, settings, paper_id, parent_job_id, allow_abstract=allow_abstract, limit=limit, auth_recovery=auth_recovery)
        report = _report(db, plan, limit)
    if not apply:
        return report
    effective = replace(settings, analysis_enabled=True, analysis_daily_requests=limit)
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        # 再检查父记录、材料、当前规则和child，不能把预览当并发授权凭据。
        plan = _plan(db, settings, paper_id, parent_job_id, allow_abstract=allow_abstract, limit=limit, auth_recovery=auth_recovery)
        if plan['blocked']:
            raise smoke.SmokeError(plan['blocked'])
        report = _report(db, plan, limit, apply=True)
        before = plan['used']
        created = plan['child'] is None
        if created:
            _initialize_audit(db)
            job_id, now = uuid.uuid4().hex, service.stamp()
            material, policy = plan['material'], plan['policy']
            safe = {'parent_job_id': parent_job_id, 'parent_rules_sha256': plan['old_rules'],
                    'rules_sha256': plan['rules'], 'max_calls': 2,
                    'validation_type': 'provider_auth_recovery' if auth_recovery else 'explicit_new_rules'}
            data = {'language': 'zh', 'material_scope': material['scope'],
                    'material_is_excerpt': material['abstract_is_excerpt'], 'paper_version': material['paper_version'],
                    'source_hash': material['source_hash'], 'model': settings.analysis_model,
                    'language_policy': policy['language_policy'], 'output_languages': ['zh', 'en'],
                    'prompt_version': policy['prompt'], 'material_metadata': material['metadata'],
                    'chunk_progress': {'completed': 0, 'total': 1}, 'validation_run': safe,
                    **automatic.workflow_data(settings, policy)}
            db.execute('INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                       (job_id, plan['paper']['id'], 'zh', plan['key'], 'queued', automatic.encoded(data),
                        automatic.encoded(material), automatic.encoded(policy), now, now, None, None))
            db.execute('INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)',
                       (job_id, 0, 'queued', automatic.encoded(plan['parts'][0]), None, None, now))
            for index in (0, 1):
                if not service.reserve_call(db, effective, 'public', job_id, str(index)):
                    raise smoke.SmokeError('daily_call_budget_exhausted')
            db.execute(f'INSERT INTO {TABLE} VALUES(?,?,?,?,?,?,?)',
                       (parent_job_id, job_id, reason, plan['old_rules'], plan['rules'], automatic.encoded(policy), now))
        else:
            job_id = plan['child']['id']
        job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
        previous = smoke._calls(db, job_id)
        pending = job['status'] in {'queued', 'budget_wait'}
    if pending:
        automatic.run_queued(effective, job_id)
    _release_unused(settings, job_id)
    with _read_only(settings.database_path) as db:
        job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
        public = smoke._job_report(db, job)
        after = service.used_budget(db)
    return {**report, 'created': created,
            'action': 'new_rules_validation_processed' if pending else 'validation_cache_reused',
            'cache_job': public, 'used_budget_before': before, 'used_budget_after': after,
            'used_budget': after, 'remaining_budget': max(0, limit - after),
            'job_calls_before': previous, 'job_calls_after': public['model_calls'],
            'calls_this_run': public['model_calls'] - previous}
