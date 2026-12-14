"""Zero-model publication of an existing final response after lossless parsing.

Only an initial parse failure is eligible. The original failure/raw response and
all billing rows remain audited; every final content/review gate still applies.
"""
import hashlib
import json

from ..db import connect
from . import automatic, materials, provider, runtime, service, smoke, validation_runs

TABLE = 'paper_analysis_final_revalidations'


def _hash(value):
    return hashlib.sha256(automatic.encoded(value).encode()).hexdigest()


def _plan(db, settings, paper_id, job_id):
    if settings.analysis_enabled:
        raise smoke.SmokeError('disable_global_automatic_analysis_first')
    if not automatic.auto_review_enabled(settings):
        raise smoke.SmokeError('final_revalidation_workflow_required')
    paper = automatic.raw_paper(db, paper_id)
    job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=? AND paper_id=?', (job_id, paper['id'])).fetchone()
    if job is None or job['language'] != 'zh':
        raise smoke.SmokeError('final_revalidation_job_unavailable')
    policy = automatic.policy_for(settings, 'zh')
    if json.loads(job['policy']) != policy:
        raise smoke.SmokeError('final_revalidation_policy_changed')
    material = materials.select(settings, paper)
    if automatic.material_identity(material) != automatic.material_identity(json.loads(job['material'])):
        raise smoke.SmokeError('final_revalidation_material_changed')
    current = automatic.current_job(db, paper['id'], 'zh', material, policy)
    if current is None or current['id'] != job_id:
        raise smoke.SmokeError('final_revalidation_not_current')
    parts = db.execute('SELECT * FROM paper_analysis_parts WHERE job_id=? ORDER BY part_index', (job_id,)).fetchall()
    attempts = db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=? AND status<>'not_sent' ORDER BY attempt_index", (job_id,)).fetchall()
    if (len(parts) != 1 or parts[0]['part_index'] != 0 or len(attempts) != 2
            or any(row['part_index'] != 0 or row['attempt_index'] != i for i, row in enumerate(attempts))
            or attempts[0]['status'] != 'completed'):
        raise smoke.SmokeError('final_revalidation_complete_review_required')
    audit = db.execute(f'SELECT * FROM {TABLE} WHERE job_id=?', (job_id,)).fetchone() if smoke._table(db, TABLE) else None
    if audit is None:
        if (job['status'] != 'failed' or job['error_code'] != 'invalid_model_response' or job['result'] is not None
                or attempts[1]['status'] != 'failed' or parts[0]['result'] is not None):
            raise smoke.SmokeError('final_revalidation_parse_failure_required')
        original = attempts[1]['response']
    else:
        if job['status'] != 'completed' or attempts[1]['status'] != 'completed':
            raise smoke.SmokeError('final_revalidation_audit_mismatch')
        original = audit['original_response']
    try:
        raw = json.loads(original)['raw_response']
        if not isinstance(raw, dict) or raw.get('finish_reason') != 'stop' or not isinstance(raw.get('content'), str):
            raise ValueError()
        parsed = provider.parse_public_content(raw['content'], 'review', finish_reason='stop')
        if not parsed['format_normalization']:
            raise ValueError()
    except (ValueError, TypeError, KeyError, provider.ProviderError):
        raise smoke.SmokeError('final_revalidation_complete_review_required') from None
    if audit is not None:
        saved = json.loads(attempts[1]['response'])
        if (saved.get('raw_response') != raw or saved.get('content') != parsed['content']
                or saved.get('format_normalization') != parsed['format_normalization']
                or _hash(parsed['content']) != audit['normalized_digest']):
            raise smoke.SmokeError('final_revalidation_audit_mismatch')
    part = json.loads(parts[0]['material'])
    if automatic.material_identity(part) != automatic.material_identity(material):
        raise smoke.SmokeError('final_revalidation_material_changed')
    diagnostics = runtime.diagnose(parsed['content']['analysis'], part)
    finalized, blocked = None, None
    try:
        finalized = runtime.finalize(parsed['content'], part)
    except provider.ProviderError as error:
        blocked = error.code
        if not diagnostics:
            diagnostics = [automatic.failure_detail(error, error.code)]
    ledger = db.execute("SELECT * FROM analysis_call_reservations WHERE owner_type='public' AND job_id=? ORDER BY rowid", (job_id,)).fetchall()
    digest = _hash({'job': dict(job), 'part': dict(parts[0]), 'attempts': [dict(x) for x in attempts],
                    'ledger': [dict(x) for x in ledger], 'normalization': parsed['format_normalization']})
    return {'job': job, 'part_row': parts[0], 'attempt': attempts[1], 'part': part, 'audit': audit,
            'first_usage': (json.loads(attempts[0]['response']).get('usage') or {}),
            'original': original, 'raw': raw, 'parsed': parsed, 'finalized': finalized,
            'diagnostics': diagnostics, 'blocked': blocked, 'digest': digest}


def _report(db, plan):
    return {'mode': 'final_revalidation_preview', 'job_id': plan['job']['id'], 'paper_id': plan['job']['paper_id'],
            'revalidation_digest': plan['digest'], 'ready': plan['blocked'] is None,
            'blocked_reason': plan['blocked'], 'diagnostics': plan['diagnostics'],
            'format_normalization': plan['parsed']['format_normalization'],
            'cache_job': smoke._job_report(db, plan['job']), 'calls_this_run': 0}


def revalidate(settings, paper_id, job_id, *, reason, apply=False, expected_digest=None):
    reason = validation_runs._reason(reason)
    with validation_runs._read_only(settings.database_path) as db:
        plan = _plan(db, settings, paper_id, job_id)
        report = _report(db, plan)
    if not apply:
        return report
    accepted = {plan['digest']} | ({plan['audit']['preview_digest']} if plan['audit'] is not None else set())
    if not isinstance(expected_digest, str) or expected_digest not in accepted:
        raise smoke.SmokeError('final_revalidation_digest_required')
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        plan = _plan(db, settings, paper_id, job_id)
        accepted = {plan['digest']} | ({plan['audit']['preview_digest']} if plan['audit'] is not None else set())
        if expected_digest not in accepted:
            raise smoke.SmokeError('final_revalidation_digest_changed')
        if plan['blocked']:
            raise smoke.SmokeError(plan['blocked'])
        if plan['audit'] is not None:
            return {**_report(db, plan), 'mode': 'final_revalidation_run', 'created': False}
        db.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE} (
            job_id TEXT PRIMARY KEY REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE,
            original_response TEXT NOT NULL, original_data TEXT NOT NULL,
            original_diagnostics TEXT, original_status TEXT NOT NULL,
            preview_digest TEXT NOT NULL, normalized_digest TEXT NOT NULL,
            normalization TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL)''')
        now = service.stamp()
        db.execute(f'INSERT INTO {TABLE} VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (job_id, plan['original'], plan['job']['data'], plan['attempt']['diagnostics'],
                    plan['attempt']['status'], plan['digest'], _hash(plan['parsed']['content']),
                    automatic.encoded(plan['parsed']['format_normalization']), reason, now))
        final = plan['finalized']
        usage = plan['raw'].get('usage') or {}
        normalized = {'content': plan['parsed']['content'], 'raw_response': plan['raw'],
                      'usage': usage, 'format_normalization': plan['parsed']['format_normalization']}
        total_usage = {key: plan['first_usage'][key] + usage[key]
                       if all(type(v.get(key)) is int and v[key] >= 0 for v in (plan['first_usage'], usage)) else None
                       for key in ('input_tokens', 'output_tokens')}
        saved = {'content': final['localized']['zh'], 'localized_content': final['localized'],
                 'material': plan['part'], 'usage': total_usage}
        result = service.combine_parts([saved])
        data = json.loads(plan['job']['data'])
        data.update(analysis_stage='completed', api_progress={'completed': 2, 'total': 2},
                    chunk_progress={'completed': 1, 'total': 1}, review_status='automated_review_passed',
                    automated_review=final['review_summary'])
        data.pop('failure_reason', None)
        data.pop('failure_detail', None)
        db.execute("UPDATE paper_analysis_attempts SET response=?,diagnostics='[]',status='completed',updated_at=? WHERE job_id=? AND part_index=0 AND attempt_index=1",
                   (automatic.encoded(normalized), now, job_id))
        db.execute("UPDATE paper_analysis_parts SET status='completed',result=?,error_code=NULL,updated_at=? WHERE job_id=? AND part_index=0",
                   (automatic.encoded(saved), now, job_id))
        db.execute("UPDATE paper_analysis_jobs SET status='completed',data=?,result=?,error_code=NULL,updated_at=? WHERE id=?",
                   (automatic.encoded(data), automatic.encoded(result), now, job_id))
    with validation_runs._read_only(settings.database_path) as db:
        row = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
        return {**report, 'mode': 'final_revalidation_run', 'created': True,
                'cache_job': smoke._job_report(db, row), 'calls_this_run': 0}
