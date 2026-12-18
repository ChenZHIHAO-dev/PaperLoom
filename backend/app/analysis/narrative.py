"""一次模型请求生成连贯双语解读；只检查可展示格式，不判定科学正误。

来源仅供读者定位，未知编号不阻止正文展示。原文、模型响应与账本保持
独立；普通阅读只投影持久缓存，失败或不确定请求不会自动再次发送。
"""
import hashlib
import json
from pathlib import Path

from fastapi import HTTPException

from ..db import connect
from ..library.local_papers import is_local_id
from . import evidence, materials, service, source_references, ownership
from .provider import ProviderError

WORKFLOW = 'narrative-v1'
PROMPT_VERSION = 'coherent-bilingual-narrative-v1'
SAMPLING_TEMPERATURE = 0.2
POLICY_FILE = Path(__file__).with_name('policies') / 'narrative.md'


def is_policy(value):
    return isinstance(value, dict) and isinstance(value.get('narrative'), dict) and value['narrative'].get('workflow') == WORKFLOW


def _rules():
    try:
        text = POLICY_FILE.read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        raise ProviderError('invalid_configuration') from None
    if not text.strip() or len(text) > 64000:
        raise ProviderError('invalid_configuration')
    return text


def policy():
    return {'workflow': WORKFLOW, 'rules_sha256': hashlib.sha256(_rules().encode()).hexdigest(),
            'max_calls': 1, 'validation': 'format-only-v1', 'temperature': SAMPLING_TEMPERATURE}


def instructions():
    contract = {'sections': {field: {'text_zh': '连贯的简体中文解读，可用换行分自然段',
                                    'text_en': 'Equivalent connected English prose; paragraph breaks are allowed',
                                    'source_ids': []} for field in service.FIELDS}}
    return _rules() + '\n\n返回结构示例（请替换示例说明）：\n' + json.dumps(contract, ensure_ascii=False)


def prepare_part(part):
    return source_references.prepare_part(part)


def _units(part):
    """检查输入是否覆盖所有已取得字符；此处只保证材料没有被静默截断。"""
    units = evidence._units(part)
    for block in part['blocks']:
        selected = [unit for unit in units.values() if unit['block_id'] == block['id']]
        cursor = 0
        for unit in selected:
            if unit['start'] != cursor:
                raise ProviderError('invalid_model_output')
            cursor = unit['end']
        if cursor != len(block['text']) or ''.join(unit['text'] for unit in selected) != block['text']:
            raise ProviderError('invalid_model_output')
    return units


def request(part):
    _units(part)
    public = source_references.model_material(part)
    # 白名单限制请求只携带已获准的材料，正文只由 source_units 携带一份。
    wire = {key: public[key] for key in ('title', 'authors', 'scope', 'paper_version', 'source_hash',
            'metadata', 'evidence_protocol', 'source_units', 'source_aliases', 'visuals') if key in public}
    return {'analysis_workflow': WORKFLOW, 'analysis_phase': 'generate', 'runtime_policy': policy(),
            'output_languages': ['zh', 'en'], **wire}


def finalize(content, part):
    """仅要求四项和双语非空；引用错误单独记录，不扫描数值/单位/语义。"""
    if not isinstance(content, dict) or not isinstance(content.get('sections'), dict):
        raise ProviderError('invalid_model_output')
    units = _units(part)
    registered = source_references._registered(part)
    aliases = registered[1] if registered else {}
    localized = {language: {'sections': {}, 'conditions': {
        field: {'status': 'not_reported', 'text': '', 'evidence': []} for field in service.CONDITIONS}}
        for language in ('zh', 'en')}
    diagnostics = []
    for field in service.FIELDS:
        item = content['sections'].get(field)
        if not isinstance(item, dict) or any(not isinstance(item.get('text_' + language), str)
                or not item['text_' + language].strip() for language in ('zh', 'en')):
            raise ProviderError('invalid_model_output')
        refs = item.get('source_ids', [])
        if not isinstance(refs, list):
            diagnostics.append({'reason': 'invalid_source_ids_omitted', 'field': field})
            refs = []
        selected = set()
        for value in refs:
            if isinstance(value, str) and value in units:
                selected.add(value)
            elif isinstance(value, str) and value in aliases:
                selected.update(aliases[value])
            else:
                diagnostics.append({'reason': 'unknown_source_id_omitted', 'field': field})
        sources = [unit for value, unit in units.items() if value in selected]
        quotes = [{**{key: unit[key] for key in ('block_id', 'start', 'end')},
                   'source_id': unit['id'], 'quote': unit['text'],
                   **{key: unit[key] for key in ('url', 'page') if key in unit}} for unit in sources]
        for language in localized:
            localized[language]['sections'][field] = {'status': 'supported',
                'text': item['text_' + language], 'evidence': quotes,
                'source_ids': [unit['id'] for unit in sources]}
    return {'localized': localized, 'diagnostics': diagnostics}


def result_for(finalized, part, usage):
    """保留兼容阅读契约，但明确只检查格式，绝不标为科学核验通过。"""
    outputs = {language: {**content, 'material_blocks': part['blocks'], 'usage': usage,
                          'validation': 'format_checked'}
               for language, content in finalized['localized'].items()}
    if 'visuals' in part:
        from .visuals import public_manifest
        for output in outputs.values():
            output['visuals'] = public_manifest(part['visuals'])
    return {**outputs['zh'], 'localizations': outputs, 'output_languages': ['zh', 'en'],
            'language_validation': 'bilingual-fields-present-v1', 'evidence_protocol': 'optional-source-ids-v1'}


def cached_job(db, paper_id, language, material, current_policy, owner_id=None):
    """升级保留已付费缓存/失败；提示词改版和普通浏览都不会隐式重新收费。"""
    from . import automatic
    rows = [row for row in ownership.visible_rows(db, db.execute('SELECT * FROM paper_analysis_jobs WHERE paper_id=? AND language=? ORDER BY rowid DESC',
                                      (paper_id, language)), owner_id)
            if automatic.material_identity(json.loads(row['material'])) == automatic.material_identity(material)]
    def base(value):
        return {key: value.get(key) for key in ('model', 'endpoint', 'output_limit', 'chunk_chars', 'provider_profile')}
    for row in rows:
        old = json.loads(row['policy'])
        if is_policy(old) and base(old) == base(current_policy):
            sent = db.execute("SELECT 1 FROM paper_analysis_attempts WHERE job_id=? AND status<>'not_sent' LIMIT 1", (row['id'],)).fetchone()
            if row['status'] in {'completed', 'failed', 'interrupted'} or sent:
                return row
    for row in rows:
        data = json.loads(row['data'])
        accepted = data.get('review_status') in {'automated_review_passed', 'source_reviewed'} or (
            is_policy(json.loads(row['policy'])) and data.get('review_status') == 'ai_generated')
        # 环境 API 配置移走后，匿名阅读仍可投影同材料的合格共享结果。
        # rows 已按账户可见性过滤；绝不通过模型/材料相同共享别人的个人结果。
        if row['status'] == 'completed' and accepted and row['result']:
            result = json.loads(row['result'])
            if isinstance(result.get('localizations'), dict) and set(result['localizations']) == {'zh', 'en'}:
                return row
    for row in rows:
        if (automatic.is_review_policy(json.loads(row['policy']))
                and base(json.loads(row['policy'])) == base(current_policy)
                and row['status'] in {'failed', 'interrupted'}):
            return row
    return None


def _state(db, job, status, stage, completed, error=None):
    from .automatic import encoded
    data = json.loads(job['data'])
    data.update(analysis_workflow=WORKFLOW, analysis_stage=stage,
                api_progress={'completed': completed, 'total': 1})
    if error:
        data.update(failure_reason=error, failure_detail={'reason': error, 'group': None,
                    'field': None, 'claim_index': None})
    db.execute('UPDATE paper_analysis_jobs SET status=?,data=?,error_code=?,updated_at=? WHERE id=?',
               (status, encoded(data), error, service.stamp(), job['id']))


def _same_material(db, settings, job):
    from . import automatic, local_materials
    try:
        if is_local_id(job['paper_id']):
            target = local_materials.raw_paper(db, job['paper_id'], settings.analysis_owner_id)
            return local_materials.matches(target, json.loads(job['material']))
        latest = materials.select(settings, automatic.raw_paper(db, job['paper_id']))
    except HTTPException:
        return False
    return automatic.material_identity(latest) == automatic.material_identity(json.loads(job['material']))


def run_queued(settings, job_id):
    """在一个事务中领取唯一请求；运行中/失败/跨日均不重新获得调用机会。"""
    from . import automatic
    if not settings.analysis_enabled or not service.configured(settings):
        return False
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        job = db.execute("SELECT * FROM paper_analysis_jobs WHERE id=? AND status IN ('queued','budget_wait')", (job_id,)).fetchone()
        if (not job or not is_policy(json.loads(job['policy']))
                or not ownership.may_dispatch(db, job_id, settings.analysis_owner_id)):
            return False
        if db.execute("SELECT 1 FROM paper_analysis_attempts WHERE job_id=? AND status<>'not_sent'", (job_id,)).fetchone():
            _state(db, job, 'interrupted', 'generation_failed', 0, 'interrupted')
            return False
        if (json.loads(job['policy']) != automatic.policy_for(settings, 'zh')
                or not _same_material(db, settings, job)):
            _state(db, job, 'superseded', 'generation_failed', 0)
            # The owner can remove a local source after preparation and before dispatch.
            if is_local_id(job['paper_id']):
                db.execute("""UPDATE analysis_call_reservations SET status='released'
                              WHERE owner_type='public' AND job_id=? AND status='reserved'""", (job_id,))
            return False
        parts = db.execute('SELECT * FROM paper_analysis_parts WHERE job_id=? ORDER BY part_index', (job_id,)).fetchall()
        if len(parts) != 1 or parts[0]['part_index'] != 0:
            _state(db, job, 'failed', 'generation_failed', 0, 'single_part_required')
            return False
        part = json.loads(parts[0]['material'])
        try:
            wire = request(part)
        except ProviderError as error:
            _state(db, job, 'failed', 'generation_failed', 0, error.code)
            return False
        if not service.reserve_call(db, settings, 'public', job_id, 0, start=True):
            _state(db, job, 'budget_wait', 'generating', 0)
            return False
        now = service.stamp()
        db.execute('INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)',
                   (job_id, 0, 0, automatic.encoded(wire), None, None, 'running', now, now))
        db.execute("UPDATE paper_analysis_parts SET status='running',updated_at=? WHERE job_id=?", (now, job_id))
        _state(db, job, 'running', 'generating', 0)
    generated = None
    returned = False
    try:
        generated = service.generate(settings, wire, 'zh')
        if not isinstance(generated, dict) or not isinstance(generated.get('content'), dict):
            raise ProviderError('invalid_model_response')
        returned = True
        with connect(settings.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
            db.execute('UPDATE paper_analysis_attempts SET response=?,updated_at=? WHERE job_id=?',
                       (automatic.encoded(generated), service.stamp(), job_id))
            if job['status'] != 'running':
                return True
            _state(db, job, 'running', 'validating_format', 1)
        finalized = finalize(generated['content'], part)
        usage = generated.get('usage') or {}
        saved = {'content': finalized['localized']['zh'], 'localized_content': finalized['localized'],
                 'material': part, 'usage': usage}
        result = result_for(finalized, part, usage)
        with connect(settings.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
            # 请求返回期间材料变化时只留审计，不能将旧正文的结果挂到新版论文。
            if job['status'] != 'running' or not _same_material(db, settings, job):
                service.finish_call(db, 'public', job_id, 0, 'completed')
                db.execute("UPDATE paper_analysis_attempts SET status='completed',updated_at=? WHERE job_id=?", (service.stamp(), job_id))
                if job['status'] == 'running':
                    _state(db, job, 'superseded', 'generation_failed', 1)
                return True
            data = json.loads(job['data'])
            data.update(analysis_workflow=WORKFLOW, analysis_stage='completed', review_status='ai_generated',
                        api_progress={'completed': 1, 'total': 1}, chunk_progress={'completed': 1, 'total': 1})
            data.pop('failure_reason', None)
            data.pop('failure_detail', None)
            service.finish_call(db, 'public', job_id, 0, 'completed')
            db.execute("UPDATE paper_analysis_attempts SET status='completed',diagnostics=?,updated_at=? WHERE job_id=?",
                       (automatic.encoded(finalized['diagnostics']), service.stamp(), job_id))
            db.execute("UPDATE paper_analysis_parts SET status='completed',result=?,error_code=NULL,updated_at=? WHERE job_id=?",
                       (automatic.encoded(saved), service.stamp(), job_id))
            db.execute("UPDATE paper_analysis_jobs SET status='completed',data=?,result=?,error_code=NULL,updated_at=? WHERE id=?",
                       (automatic.encoded(data), automatic.encoded(result), service.stamp(), job_id))
        return True
    except Exception as error:
        code = error.code if isinstance(error, ProviderError) and error.code in service.ERRORS else 'analysis_failed'
        raw = getattr(error, 'raw_response', None)
        audit = generated if generated is not None else {'raw_response': raw} if raw is not None else None
        with connect(settings.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
            db.execute("UPDATE paper_analysis_attempts SET response=COALESCE(response,?),diagnostics=?,status='failed',updated_at=? WHERE job_id=?",
                       (automatic.encoded(audit) if audit is not None else None,
                        automatic.encoded([{'reason': code}]), service.stamp(), job_id))
            service.finish_call(db, 'public', job_id, 0, 'failed')
            if job['status'] == 'running':
                _state(db, job, 'failed', 'generation_failed', int(returned), code)
                db.execute("UPDATE paper_analysis_parts SET status='failed',error_code=?,updated_at=? WHERE job_id=?",
                           (code, service.stamp(), job_id))
        return True
