"""Resume only the unsent review after a deterministic draft-envelope repair.

The paid raw response, first reservation and previous failure remain in private
audit. This never generates another draft or publishes an unreviewed result.
"""
import hashlib
import json
from dataclasses import replace

from ..db import connect
from . import automatic, materials, provider, runtime, service, smoke
from .validation_runs import _read_only, _reason, _release_unused

TABLE = 'paper_analysis_format_recoveries'


def _digest(value):
    return hashlib.sha256(automatic.encoded(value).encode()).hexdigest()


def _plan(db, settings, paper_id, job_id, limit):
    if not automatic.auto_review_enabled(settings):
        raise smoke.SmokeError('format_recovery_workflow_required')
    paper = automatic.raw_paper(db, paper_id)
    job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=? AND paper_id=?', (job_id, paper['id'])).fetchone()
    if job is None or job['language'] != 'zh':
        raise smoke.SmokeError('format_recovery_job_not_found')
    if json.loads(job['policy']) != automatic.policy_for(settings, 'zh'):
        raise smoke.SmokeError('format_recovery_policy_changed')
    material = materials.select(settings, paper)
    if automatic.material_identity(material) != automatic.material_identity(json.loads(job['material'])):
        raise smoke.SmokeError('format_recovery_material_changed')
    selected = automatic.current_job(db, paper['id'], 'zh', material, automatic.policy_for(settings, 'zh'))
    if selected is None or selected['id'] != job_id:
        raise smoke.SmokeError('format_recovery_job_not_current')
    parts = db.execute('SELECT * FROM paper_analysis_parts WHERE job_id=?', (job_id,)).fetchall()
    if len(parts) != 1 or parts[0]['part_index'] != 0:
        raise smoke.SmokeError('single_part_required')
    attempts = db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=? AND status<>'not_sent' ORDER BY attempt_index", (job_id,)).fetchall()
    audit = db.execute(f'SELECT * FROM {TABLE} WHERE job_id=?', (job_id,)).fetchone() if smoke._table(db, TABLE) else None
    if audit is None:
        if (job['status'] != 'failed' or job['error_code'] != 'invalid_model_response' or job['result'] is not None
                or len(attempts) != 1 or attempts[0]['attempt_index'] != 0 or attempts[0]['status'] != 'failed'):
            raise smoke.SmokeError('format_recovery_initial_parse_failure_required')
        original = attempts[0]['response']
    else:
        if not attempts or attempts[0]['attempt_index'] != 0 or attempts[0]['status'] != 'completed':
            raise smoke.SmokeError('format_recovery_audit_mismatch')
        original = audit['original_response']
    try:
        envelope = json.loads(original)
        raw = envelope['raw_response']
        if not isinstance(raw, dict) or raw.get('finish_reason') != 'stop' or not isinstance(raw.get('content'), str):
            raise ValueError()
        parsed = provider.parse_public_content(raw['content'], 'generate', finish_reason='stop')
        content, normalization = parsed['content'], parsed['format_normalization']
        if not normalization:
            raise ValueError()
    except (provider.ProviderError, ValueError, KeyError, TypeError):
        raise smoke.SmokeError('format_recovery_complete_draft_required') from None
    if audit is not None:
        saved = json.loads(attempts[0]['response'])
        if (saved.get('raw_response') != raw or _digest(saved.get('content')) != audit['normalized_digest']
                or _digest(content) != audit['normalized_digest']
                or saved.get('format_normalization') != normalization):
            raise smoke.SmokeError('format_recovery_audit_mismatch')
    diagnostics = runtime.diagnose(content, json.loads(parts[0]['material']))
    digest = _digest({'job': {key: job[key] for key in job.keys()},
                      'part': {key: parts[0][key] for key in parts[0].keys()},
                      'first_attempt': {key: attempts[0][key] for key in attempts[0].keys()},
                      'normalization': normalization})
    used = service.used_budget(db)
    inactive = audit is not None and job['status'] not in {'queued', 'budget_wait'}
    blocked = None
    if not inactive and not service.configured(settings):
        blocked = 'analysis_not_configured'
    elif not inactive and (used > limit or (used == limit and not smoke._can_start_reserved(db, job))):
        blocked = 'daily_call_budget_exhausted'
    return {'job': job, 'part': parts[0], 'attempt': attempts[0], 'audit': audit,
            'raw': raw, 'original': original, 'content': content, 'normalization': normalization,
            'diagnostics': diagnostics, 'digest': digest, 'used': used, 'blocked': blocked}


def _report(db, plan, limit):
    return {'mode': 'format_recovery_preview', 'paper_id': plan['job']['paper_id'], 'job_id': plan['job']['id'],
            'ready': plan['blocked'] is None, 'blocked_reason': plan['blocked'], 'recovery_digest': plan['digest'],
            'format_normalization': plan['normalization'], 'diagnostic_count': len(plan['diagnostics']),
            'review_calls_remaining_max': 1 if plan['job']['status'] in {'queued', 'budget_wait'} or plan['audit'] is None else 0,
            'used_budget': plan['used'], 'daily_limit': limit, 'remaining_budget': max(0, limit - plan['used']),
            'cache_job': smoke._job_report(db, plan['job']), 'calls_this_run': 0}


def resume(settings, paper_id, job_id, *, reason, max_calls=6, apply=False, expected_digest=None):
    """Preview is read-only. Apply may send only the original unsent review."""
    reason = _reason(reason)
    limit = smoke._limit(settings, 'zh', max_calls)
    with _read_only(settings.database_path) as db:
        plan = _plan(db, settings, paper_id, job_id, limit)
        report = _report(db, plan, limit)
    if not apply:
        return report
    accepted = {plan['digest']} | ({plan['audit']['preview_digest']} if plan['audit'] is not None else set())
    if not isinstance(expected_digest, str) or expected_digest not in accepted:
        raise smoke.SmokeError('format_recovery_digest_required')
    effective = replace(settings, analysis_enabled=True, analysis_daily_requests=limit)
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        plan = _plan(db, settings, paper_id, job_id, limit)
        accepted = {plan['digest']} | ({plan['audit']['preview_digest']} if plan['audit'] is not None else set())
        if expected_digest not in accepted:
            raise smoke.SmokeError('format_recovery_digest_changed')
        if plan['blocked']:
            raise smoke.SmokeError(plan['blocked'])
        report = _report(db, plan, limit)
        created = plan['audit'] is None
        if created:
            if not service.reserve_call(db, effective, 'public', job_id, 1):
                raise smoke.SmokeError('daily_call_budget_exhausted')
            db.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE} (
                job_id TEXT PRIMARY KEY REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE,
                original_response TEXT NOT NULL, original_data TEXT NOT NULL,
                original_diagnostics TEXT, original_status TEXT NOT NULL,
                preview_digest TEXT NOT NULL,
                normalized_digest TEXT NOT NULL, normalization TEXT NOT NULL,
                reason TEXT NOT NULL, created_at TEXT NOT NULL)''')
            now = service.stamp()
            db.execute(f'INSERT INTO {TABLE} VALUES(?,?,?,?,?,?,?,?,?,?)',
                       (job_id, plan['original'], plan['job']['data'], plan['attempt']['diagnostics'],
                        plan['attempt']['status'], plan['digest'], _digest(plan['content']), automatic.encoded(plan['normalization']), reason, now))
            normalized = {'raw_response': plan['raw'], 'content': plan['content'],
                          'usage': plan['raw'].get('usage') or {}, 'format_normalization': plan['normalization']}
            db.execute("UPDATE paper_analysis_attempts SET response=?,diagnostics=?,status='completed',updated_at=? WHERE job_id=? AND part_index=0 AND attempt_index=0",
                       (automatic.encoded(normalized), automatic.encoded(plan['diagnostics']), now, job_id))
            data = json.loads(plan['job']['data'])
            data.pop('failure_reason', None)
            data.pop('failure_detail', None)
            data.update(analysis_stage='reviewing', api_progress={'completed': 1, 'total': 2})
            db.execute("UPDATE paper_analysis_jobs SET data=?,status='queued',error_code=NULL,updated_at=? WHERE id=?",
                       (automatic.encoded(data), now, job_id))
            db.execute("UPDATE paper_analysis_parts SET status='queued',error_code=NULL,updated_at=? WHERE job_id=? AND part_index=0", (now, job_id))
        before_calls = smoke._calls(db, job_id)
        pending = db.execute('SELECT status FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()['status'] in {'queued', 'budget_wait'}
    if pending:
        automatic.run_queued(effective, job_id)
    _release_unused(settings, job_id)
    with _read_only(settings.database_path) as db:
        row = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
        public = smoke._job_report(db, row)
        used = service.used_budget(db)
    return {**report, 'mode': 'format_recovery_run', 'created': created, 'cache_job': public,
            'calls_this_run': public['model_calls'] - before_calls, 'used_budget': used,
            'remaining_budget': max(0, limit - used)}
