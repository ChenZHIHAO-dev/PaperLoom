"""公开单篇两阶段API流程：一次初稿、一次来源审阅，无第三次请求。

初稿只进入内部响应审计；仅审阅响应通过完整校验才发布缓存。每次网络
边界前以事务预留共享额度并保存attempt，重启/未知结果绝不重新发送。
"""
import json

from fastapi import HTTPException

from ..db import connect
from . import automatic, materials, runtime, service
from .provider import ProviderError


def _data(row):
    return json.loads(row['data'])


def _save_state(db, job, *, status, stage, completed, error=None, detail=None):
    data = _data(job)
    data.update(analysis_stage=stage, api_progress={'completed': completed, 'total': 2})
    if detail:
        data.update(failure_reason=detail['reason'], failure_detail=detail)
    db.execute('UPDATE paper_analysis_jobs SET status=?,data=?,error_code=?,updated_at=? WHERE id=?',
               (status, automatic.encoded(data), error, service.stamp(), job['id']))


def _same_material(db, settings, job):
    try:
        paper = automatic.raw_paper(db, job['paper_id'])
        current = materials.select(settings, paper)
        return automatic.material_identity(current) == automatic.material_identity(json.loads(job['material']))
    except HTTPException:
        return False


def _unchanged(db, settings, job):
    return bool(automatic.auto_review_enabled(settings)
                and json.loads(job['policy']) == automatic.policy_for(settings, 'zh')
                and _same_material(db, settings, job))


def _rule_change_after_call(db, settings, job):
    """同材料已发初稿不能在规则升级后被丢弃并重建两次费用。"""
    if not automatic.auto_review_enabled(settings) or not _attempts(db, job['id']):
        return False
    old, new = json.loads(job['policy']), automatic.policy_for(settings, 'zh')
    base = lambda value: {key: item for key, item in value.items() if key not in {'prompt', 'auto_review'}}
    return bool(automatic.is_review_policy(old) and automatic.is_review_policy(new)
                and base(old) == base(new) and _same_material(db, settings, job))


def _attempts(db, job_id):
    return db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=? AND status<>'not_sent' ORDER BY attempt_index", (job_id,)).fetchall()


def _usage(db, job_id):
    values = []
    for row in _attempts(db, job_id):
        response = json.loads(row['response']) if row['response'] else {}
        values.append(response.get('usage') or {})
    return {key: sum(item[key] for item in values) if values and all(type(item.get(key)) is int and item[key] >= 0 for item in values) else None
            for key in ('input_tokens', 'output_tokens')}


def _has_model_response(value):
    """A private HTTP rejection audit is not a returned model result."""
    if not value:
        return False
    response = json.loads(value)
    raw = response.get('raw_response') or {}
    return isinstance(response.get('content'), dict) or (isinstance(raw, dict) and isinstance(raw.get('content'), str) and bool(raw['content']))


def _failure(settings, job_id, phase_index, error, generated=None, *, quality=False):
    code = 'quality_review_failed' if quality else (error.code if isinstance(error, ProviderError) and error.code in service.ERRORS else 'analysis_failed')
    detail = automatic.failure_detail(error, code)
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
        raw = getattr(error, 'raw_response', None)
        response = generated if generated is not None else ({'raw_response': raw} if raw is not None else None)
        db.execute("UPDATE paper_analysis_attempts SET response=COALESCE(response,?),diagnostics=?,status='failed',updated_at=? WHERE job_id=? AND part_index=0 AND attempt_index=?",
                   (automatic.encoded(response) if response is not None else None, automatic.encoded([detail]), service.stamp(), job_id, phase_index))
        service.finish_call(db, 'public', job_id, phase_index, 'failed')
        count = sum(_has_model_response(row['response']) for row in _attempts(db, job_id))
        _save_state(db, job, status='failed', stage='quality_review_failed', completed=count, error=code, detail=detail)
        db.execute("UPDATE paper_analysis_parts SET status='failed',error_code=?,updated_at=? WHERE job_id=?", (code, service.stamp(), job_id))
    return True


def run_queued(settings, job_id):
    """只消费同一公开任务的固定两个step；预算不足只续未发step。"""
    if not settings.analysis_enabled or not service.configured(settings):
        return False
    called = False
    while True:
        # Claim、唯一attempt、共享额度同一写事务，两个worker不能重复发送。
        with connect(settings.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
            if not job or job['status'] not in {'queued', 'budget_wait'}:
                return called
            if not automatic.is_review_policy(json.loads(job['policy'])):
                return called
            if not _unchanged(db, settings, job):
                if _rule_change_after_call(db, settings, job):
                    progress = _data(job).get('api_progress') or {}
                    completed = progress.get('completed')
                    if type(completed) is not int or not 0 <= completed <= 2:
                        completed = sum(_has_model_response(row['response']) for row in _attempts(db, job_id))
                    detail = {'reason': 'interrupted', 'group': None, 'field': None, 'claim_index': None}
                    _save_state(db, job, status='interrupted', stage='quality_review_failed', completed=completed, error='interrupted', detail=detail)
                    db.execute("UPDATE paper_analysis_parts SET status='interrupted',error_code='interrupted',updated_at=? WHERE job_id=? AND status<>'completed'", (service.stamp(), job_id))
                else:
                    db.execute("UPDATE paper_analysis_jobs SET status='superseded',updated_at=? WHERE id=?", (service.stamp(), job_id))
                return called
            parts = db.execute('SELECT * FROM paper_analysis_parts WHERE job_id=? ORDER BY part_index', (job_id,)).fetchall()
            if len(parts) != 1 or parts[0]['part_index'] != 0:
                detail = {'reason': 'single_part_required', 'group': None, 'field': None, 'claim_index': None}
                _save_state(db, job, status='failed', stage='quality_review_failed', completed=0, error='single_part_required', detail=detail)
                return called
            part = json.loads(parts[0]['material'])
            attempts = _attempts(db, job_id)
            # 失败、running或未知响应不是可重新调用的未发送step。
            if (len(attempts) > 1 or any(row['attempt_index'] != index or row['part_index'] != 0 or row['status'] != 'completed'
                                         for index, row in enumerate(attempts))):
                detail = {'reason': 'interrupted', 'group': None, 'field': None, 'claim_index': None}
                _save_state(db, job, status='interrupted', stage='quality_review_failed', completed=len(attempts), error='interrupted', detail=detail)
                return called
            index = len(attempts)
            phase = 'generate' if index == 0 else 'review'
            draft, diagnostics = None, None
            if index:
                try:
                    draft = json.loads(attempts[0]['response'])['content']
                    if not isinstance(draft, dict):
                        raise ValueError('invalid draft')
                    diagnostics = json.loads(attempts[0]['diagnostics']) if attempts[0]['diagnostics'] else []
                except (ValueError, KeyError, TypeError):
                    detail = {'reason': 'invalid_model_response', 'group': None, 'field': None, 'claim_index': None}
                    _save_state(db, job, status='failed', stage='quality_review_failed', completed=1, error='invalid_model_response', detail=detail)
                    return called
            # 构造wire也必须在收费前成功；正文只通过source_units发送一份。
            try:
                wire = runtime.request(part, phase, draft=draft, diagnostics=diagnostics)
            except Exception as error:
                # 请求尚未构建、更未交给provider，零调用终止；不能占住待运行队列。
                code = error.code if isinstance(error, ProviderError) and error.code in service.ERRORS else 'invalid_configuration'
                detail = automatic.failure_detail(error, code)
                now = service.stamp()
                db.execute('INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)',
                           (job_id, 0, -1 - index, automatic.encoded({'analysis_phase': phase, 'analysis_workflow': runtime.WORKFLOW}),
                            None, automatic.encoded([detail]), 'not_sent', now, now))
                db.execute("DELETE FROM analysis_call_reservations WHERE owner_type='public' AND job_id=? AND part_id=? AND status='reserved'", (job_id, str(index)))
                _save_state(db, job, status='failed', stage='quality_review_failed', completed=index, error=code, detail=detail)
                db.execute("UPDATE paper_analysis_parts SET status='failed',error_code=?,updated_at=? WHERE job_id=?", (code, now, job_id))
                return called
            if not service.reserve_call(db, settings, 'public', job_id, index, start=True):
                _save_state(db, job, status='budget_wait', stage='reviewing' if index else 'generating', completed=index)
                return called
            now = service.stamp()
            db.execute('INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)',
                       (job_id, 0, index, automatic.encoded(wire), None, None, 'running', now, now))
            _save_state(db, job, status='running', stage='reviewing' if index else 'generating', completed=index)
            db.execute("UPDATE paper_analysis_parts SET status='running',error_code=NULL,updated_at=? WHERE job_id=?", (now, job_id))
        generated = None
        try:
            generated = service.generate(settings, wire, 'zh')
            if not isinstance(generated, dict) or not isinstance(generated.get('content'), dict):
                raise ProviderError('invalid_model_response')
            with connect(settings.database_path) as db:
                db.execute('BEGIN IMMEDIATE')
                job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
                # 必须先落原响应，后做可能失败的质量检查；不公开报文。
                db.execute('UPDATE paper_analysis_attempts SET response=?,updated_at=? WHERE job_id=? AND part_index=0 AND attempt_index=?',
                           (automatic.encoded(generated), service.stamp(), job_id, index))
                _save_state(db, job, status='running', stage='validating_final' if index else 'validating_draft', completed=index + 1)
            called = True
        except Exception as error:
            return _failure(settings, job_id, index, error, generated)
        if index == 0:
            # 初稿即使程序诊断通过也必须进行第二次完整来源审阅。
            try:
                diagnostics = runtime.diagnose(generated['content'], part)
            except Exception:
                diagnostics = [{'reason': 'invalid_model_output', 'group': None, 'field': None, 'claim_index': None}]
            with connect(settings.database_path) as db:
                db.execute('BEGIN IMMEDIATE')
                job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
                db.execute("UPDATE paper_analysis_attempts SET diagnostics=?,status='completed',updated_at=? WHERE job_id=? AND part_index=0 AND attempt_index=0",
                           (automatic.encoded(diagnostics), service.stamp(), job_id))
                service.finish_call(db, 'public', job_id, 0, 'completed')
                _save_state(db, job, status='queued', stage='reviewing', completed=1)
                db.execute("UPDATE paper_analysis_parts SET status='queued',updated_at=? WHERE job_id=?", (service.stamp(), job_id))
            continue
        try:
            finalized = runtime.finalize(generated['content'], part)
            saved = {'content': finalized['localized']['zh'], 'localized_content': finalized['localized'], 'material': part}
            with connect(settings.database_path) as db:
                db.execute('BEGIN IMMEDIATE')
                job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
                saved['usage'] = _usage(db, job_id)
                result = service.combine_parts([saved])
                data = _data(job)
                data.update(analysis_stage='completed', api_progress={'completed': 2, 'total': 2},
                            chunk_progress={'completed': 1, 'total': 1}, review_status='automated_review_passed',
                            automated_review=finalized['review_summary'])
                data.pop('failure_reason', None)
                data.pop('failure_detail', None)
                db.execute("UPDATE paper_analysis_attempts SET diagnostics='[]',status='completed',updated_at=? WHERE job_id=? AND part_index=0 AND attempt_index=1", (service.stamp(), job_id))
                service.finish_call(db, 'public', job_id, 1, 'completed')
                db.execute("UPDATE paper_analysis_parts SET status='completed',result=?,error_code=NULL,updated_at=? WHERE job_id=? AND part_index=0", (automatic.encoded(saved), service.stamp(), job_id))
                db.execute("UPDATE paper_analysis_jobs SET status='completed',data=?,result=?,error_code=NULL,updated_at=? WHERE id=?",
                           (automatic.encoded(data), automatic.encoded(result), service.stamp(), job_id))
            return True
        except Exception as error:
            return _failure(settings, job_id, index, error, generated, quality=True)
