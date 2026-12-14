"""公开正文优先的后台分析；完整分块持久续跑，浏览只读缓存。"""
import hashlib
import json
import threading
import uuid

from fastapi import HTTPException

from ..db import connect
from ..papers.identity import resolve_id
from . import service, materials, evidence, narrative
from .provider import ProviderError, PROMPT_VERSION, profile

LANGUAGES = ('zh', 'en')
BATCH_SIZE = 2
BILINGUAL_POLICY = 'shared-source-id-claims-zh-en-v2'


def queue_languages(settings):
    return ('zh',) if settings.analysis_bilingual else LANGUAGES


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def initialize(path):
    """只恢复尚未调用模型的队列；已开始的请求中断后不自动再次计费。"""
    with connect(path) as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS paper_analysis_jobs (
            id TEXT PRIMARY KEY, paper_id TEXT NOT NULL REFERENCES papers(id),
            language TEXT NOT NULL, cache_key TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
            data TEXT NOT NULL, material TEXT NOT NULL, policy TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, result TEXT, error_code TEXT
        ); CREATE INDEX IF NOT EXISTS paper_analysis_lookup ON paper_analysis_jobs(paper_id,language);
        CREATE INDEX IF NOT EXISTS paper_analysis_queue ON paper_analysis_jobs(status,created_at);''')
        db.execute('''CREATE TABLE IF NOT EXISTS paper_analysis_parts (
            job_id TEXT NOT NULL REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE,
            part_index INTEGER NOT NULL, status TEXT NOT NULL, material TEXT NOT NULL,
            result TEXT, error_code TEXT, updated_at TEXT NOT NULL,
            PRIMARY KEY(job_id,part_index))''')
        db.execute('''CREATE TABLE IF NOT EXISTS paper_analysis_attempts (
            job_id TEXT NOT NULL REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE,
            part_index INTEGER NOT NULL, attempt_index INTEGER NOT NULL,
            request TEXT NOT NULL, response TEXT, diagnostics TEXT, status TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            PRIMARY KEY(job_id,part_index,attempt_index))''')
        db.execute('''CREATE TABLE IF NOT EXISTS paper_analysis_reviews (
            id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE,
            paper_id TEXT NOT NULL, expected_digest TEXT NOT NULL, document_hash TEXT NOT NULL,
            paper_version TEXT NOT NULL, source_hash TEXT NOT NULL, draft TEXT NOT NULL,
            document TEXT NOT NULL, summary TEXT NOT NULL, created_at TEXT NOT NULL,
            UNIQUE(job_id,document_hash))''')
        service.initialize_budget(db)
        db.execute("UPDATE paper_analysis_jobs SET status='interrupted',error_code='interrupted',updated_at=? WHERE status='running'", (service.stamp(),))
        db.execute("UPDATE paper_analysis_parts SET status='interrupted',error_code='interrupted',updated_at=? WHERE status='running'", (service.stamp(),))
        db.execute("UPDATE paper_analysis_attempts SET status='interrupted',updated_at=? WHERE status='running'", (service.stamp(),))
        db.execute("UPDATE analysis_call_reservations SET status='interrupted' WHERE status='started'")
        for row in db.execute('SELECT id,data,material FROM paper_analysis_jobs').fetchall():
            data, material = json.loads(row['data']), json.loads(row['material'])
            if 'material_metadata' not in data:
                metadata = {'source_url': '', 'format': 'abstract', 'coverage': 'abstract',
                            'fallback_reason': 'legacy_abstract_analysis', 'parser_version': 'legacy-abstract-v1'}
                data.update(material_scope='abstract', material_metadata=metadata)
                material.update(scope='abstract', metadata=metadata)
                db.execute('UPDATE paper_analysis_jobs SET data=?,material=? WHERE id=?', (encoded(data), encoded(material), row['id']))


def auto_review_enabled(settings):
    return bool(settings.analysis_bilingual and not narrative.enabled(settings)
                and getattr(settings, 'analysis_auto_review', False))


def is_review_policy(policy):
    return isinstance(policy, dict) and isinstance(policy.get('auto_review'), dict) and policy['auto_review'].get('workflow') == 'api-review-v1'


def parts_for(settings, material):
    """收费前确定完整输入计划；整篇单次解读不能静默截文或拆成多次收费。"""
    parts = evidence.prepare_parts(material, settings.analysis_max_chars) if settings.analysis_bilingual else service.split_material(material, settings.analysis_max_chars)
    if narrative.enabled(settings):
        if len(parts) != 1:
            raise ProviderError('single_part_required')
        return [narrative.prepare_part(parts[0])]
    if auto_review_enabled(settings):
        if len(parts) != 1:
            raise ProviderError('single_part_required')
        from . import runtime
        # 仅未来新part显式声明可用别名；绝不给已保存的旧失败材料补标记。
        parts = [runtime.prepare_part(part) for part in parts]
    return parts


def workflow_data(settings, policy):
    if narrative.is_policy(policy):
        return {'analysis_workflow': narrative.WORKFLOW, 'analysis_stage': 'generating',
                'api_progress': {'completed': 0, 'total': 1}}
    if not auto_review_enabled(settings):
        return {}
    return {'auto_review': policy['auto_review'], 'analysis_stage': 'generating',
            'api_progress': {'completed': 0, 'total': 2}}


def policy_for(settings, language):
    from . import runtime
    if narrative.enabled(settings):
        return {'model': settings.analysis_model, 'endpoint': settings.analysis_api_base_url,
                'prompt': narrative.PROMPT_VERSION, 'language': 'zh',
                'output_limit': settings.analysis_max_output_tokens, 'chunk_chars': settings.analysis_max_chars,
                'merge_policy': 'coherent-section-prose-v1', 'language_policy': 'shared-narrative-zh-en-v1',
                'evidence_protocol': evidence.PROTOCOL, 'source_unit_version': evidence.UNIT_VERSION,
                'provider_profile': profile(), 'auto_review': None, 'narrative': narrative.policy()}
    return {'model': settings.analysis_model, 'endpoint': settings.analysis_api_base_url,
            'prompt': PROMPT_VERSION, 'language': language, 'output_limit': settings.analysis_max_output_tokens,
            'chunk_chars': settings.analysis_max_chars, 'merge_policy': 'validated-source-fragments-v1',
            'language_policy': BILINGUAL_POLICY if settings.analysis_bilingual else 'independent-language-v1',
            'evidence_protocol': evidence.PROTOCOL if settings.analysis_bilingual else 'legacy-quotes',
            'source_unit_version': evidence.UNIT_VERSION if settings.analysis_bilingual else None,
            'provider_profile': profile(),
            'auto_review': runtime.policy() if auto_review_enabled(settings) else None}


def raw_paper(db, paper_id):
    """只取公共书目原行；不经收藏、私人笔记或人工解读叠加。"""
    canonical = resolve_id(db, paper_id)
    row = db.execute('SELECT data FROM papers WHERE id=?', (canonical,)).fetchone()
    if not row:
        raise HTTPException(404, detail={'code': 'paper_not_found', 'message': 'Paper not found.'})
    paper = json.loads(row['data'])
    paper['id'] = canonical
    return paper


def current_job(db, paper_id, language, material, policy):
    # 按实际材料/策略匹配，跨源合并只迁移ID时也可复用旧缓存键的任务。
    rows = db.execute('''SELECT * FROM paper_analysis_jobs
        WHERE paper_id=? AND language=? AND policy=? ORDER BY rowid DESC''',
        (paper_id, language, encoded(policy)))
    exact = next((row for row in rows if material_identity(json.loads(row['material'])) == material_identity(material)), None)
    if exact:
        return exact
    if narrative.is_policy(policy):
        return narrative.cached_job(db, paper_id, language, material, policy)
    compatible = {key: value for key, value in policy.items() if key not in {'prompt', 'auto_review'}}
    # 同一材料的两次API预算不会随提示词/规则版本重置。终态记录继续被读到，
    # 旧失败不会因未来别名协议上线而被补标记、冒充成功或自动派新job。
    if is_review_policy(policy):
        attempts_exist = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_analysis_attempts'").fetchone())
        for row in db.execute("SELECT * FROM paper_analysis_jobs WHERE paper_id=? AND language=? ORDER BY rowid DESC", (paper_id, language)):
            old_policy = json.loads(row['policy'])
            if (not is_review_policy(old_policy)
                    or {key: value for key, value in old_policy.items() if key not in {'prompt', 'auto_review'}} != compatible
                    or material_identity(json.loads(row['material'])) != material_identity(material)):
                continue
            if row['status'] in {'failed', 'interrupted'} or (row['status'] == 'completed' and json.loads(row['data']).get('review_status') == 'automated_review_passed'):
                return row
            # 已付费的初稿即使曾被旧逻辑supersede，也不能随规则升级重新派发。
            if (row['status'] in {'queued', 'budget_wait', 'running', 'superseded'} and attempts_exist
                    and db.execute("SELECT 1 FROM paper_analysis_attempts WHERE job_id=? AND status<>'not_sent' LIMIT 1", (row['id'],)).fetchone()):
                return row
    # A new prompt must not discard an explicitly source-corrected publication.
    # Only prompt text and the added workflow may differ; model/options, material and evidence version still bind reuse.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_analysis_reviews'").fetchone():
        return None
    for row in db.execute("SELECT * FROM paper_analysis_jobs WHERE paper_id=? AND language=? AND status='completed' ORDER BY rowid DESC", (paper_id, language)):
        old_policy, data, frozen = json.loads(row['policy']), json.loads(row['data']), json.loads(row['material'])
        if ({key: value for key, value in old_policy.items() if key not in {'prompt', 'auto_review'}} != compatible
                or material_identity(frozen) != material_identity(material) or data.get('review_status') != 'source_reviewed'):
            continue
        audit = db.execute('SELECT source_hash,paper_version FROM paper_analysis_reviews WHERE id=? AND job_id=?',
                           (data.get('review_id'), row['id'])).fetchone()
        if audit and audit['source_hash'] == frozen.get('source_hash') and audit['paper_version'] == frozen.get('paper_version'):
            return row
    return None


def material_identity(material):
    if material is None:
        return None
    metadata = material.get('metadata') or {}
    return {key: material.get(key) for key in ('title', 'authors', 'scope', 'blocks', 'source_hash', 'paper_version', 'abstract_is_excerpt')} | {
        'parser_version': metadata.get('parser_version'), 'format': metadata.get('format'), 'coverage': metadata.get('coverage')}


def enqueue_due(settings, limit=BATCH_SIZE):
    """仅后台获取材料；网络步骤在事务外，每次只准备有界的新论文。"""
    if not settings.analysis_enabled or not service.configured(settings):
        return []
    added, preparations = [], 0
    with connect(settings.database_path) as db:
        rows = db.execute('SELECT id,data FROM papers ORDER BY rowid DESC').fetchall()
    for row in rows:
        paper = json.loads(row['data'])
        paper['id'] = row['id']
        try:
            selected = materials.select(settings, paper)
        except HTTPException:
            selected = None
        preparation_due = materials.preparation_due(settings, paper)
        if selected is None and not preparation_due:
            continue
        # 已有当前策略结果/失败不反复联网；材料缓存到期后 prepare 可更新它。
        with connect(settings.database_path) as db:
            existing_rows = [current_job(db, paper['id'], language, selected, policy_for(settings, language))
                             for language in queue_languages(settings)] if selected else []
            existing_all = len(existing_rows) == len(queue_languages(settings)) and all(row is not None and row['status'] != 'superseded' for row in existing_rows)
            exhausted = service.used_budget(db) >= settings.analysis_daily_requests
        restoring = any(row is not None and row['status'] == 'superseded' for row in existing_rows)
        if exhausted and not restoring:
            continue
        if existing_all and not preparation_due:
            continue
        try:
            if restoring or not preparation_due:
                material = selected
            else:
                if preparations >= BATCH_SIZE:
                    return added
                preparations += 1
                material = materials.prepare(settings, paper)
        except HTTPException:
            continue
        with connect(settings.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            for language in queue_languages(settings):
                policy = policy_for(settings, language)
                existing = current_job(db, paper['id'], language, material, policy)
                if existing and existing['status'] == 'superseded':
                    # 材料曾变化、现在又恢复；此前未发送的冻结任务可安全重排。
                    db.execute("UPDATE paper_analysis_jobs SET status='queued',updated_at=? WHERE id=?", (service.stamp(), existing['id']))
                    added.append(existing['id'])
                    if len(added) >= limit:
                        return added
                    continue
                if existing:
                    continue
                if service.used_budget(db) >= settings.analysis_daily_requests:
                    continue
                job_id, now = uuid.uuid4().hex, service.stamp()
                key = hashlib.sha256(encoded([paper['id'], material_identity(material), policy]).encode()).hexdigest()
                chunks = parts_for(settings, material)
                data = {'language': language, 'material_scope': material['scope'],
                        'material_is_excerpt': material['abstract_is_excerpt'], 'paper_version': material['paper_version'],
                        'source_hash': material['source_hash'], 'model': settings.analysis_model, 'prompt_version': policy['prompt'],
                        'language_policy': policy['language_policy'],
                        'output_languages': ['zh', 'en'] if settings.analysis_bilingual else [language],
                        'material_metadata': material['metadata'], 'chunk_progress': {'completed': 0, 'total': len(chunks)},
                        **workflow_data(settings, policy)}
                db.execute('INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                           (job_id, paper['id'], language, key, 'queued', encoded(data), encoded(material),
                            encoded(policy), now, now, None, None))
                db.executemany('INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)',
                               [(job_id, index, 'queued', encoded(chunk), None, None, now) for index, chunk in enumerate(chunks)])
                service.reserve_call(db, settings, 'public', job_id)
                added.append(job_id)
                if len(added) >= limit or service.used_budget(db) >= settings.analysis_daily_requests:
                    return added
    return added


def public_job(row, stale=False):
    """表中只有公开摘要任务；凭据、提供商地址和私人任务不会出现在此投影。"""
    if not row:
        return None
    data = json.loads(row['data'])
    policy = json.loads(row['policy'])
    safe_result = bool(not is_review_policy(policy) or (row['status'] == 'completed' and data.get('review_status') == 'automated_review_passed'))
    if narrative.is_policy(policy):
        safe_result = row['status'] == 'completed' and data.get('review_status') == 'ai_generated'
    return {**data, 'id': row['id'], 'paper_id': row['paper_id'],
            'status': row['status'], 'created_at': row['created_at'], 'updated_at': row['updated_at'],
            'error_code': row['error_code'], 'error': service.ERRORS.get(row['error_code']), 'stale': stale,
            'result': json.loads(row['result']) if row['result'] and safe_result else None}


def failure_detail(error, code):
    """只暴露服务器定义的位置和原因，绝不回传提供商异常正文或原响应。"""
    value = getattr(error, 'detail', None)
    reasons = {'invalid_claim_schema', 'unknown_source_id', 'invalid_source_unit', 'invalid_claim_language',
               'unsupported_number', 'unsupported_unit', 'unsupported_comparison', 'unsupported_condition', 'bilingual_fact_mismatch',
               'invalid_fact_schema', 'fact_coverage_missing', 'insufficient_reading_detail', 'invalid_review_schema',
               'review_claim_unchecked', 'review_unresolved', 'quality_review_failed', 'single_part_required'}
    if not isinstance(value, dict) or value.get('reason') not in reasons:
        return {'reason': code, 'group': None, 'field': None, 'claim_index': None}
    group = value.get('group') if value.get('group') in evidence.FIELDS else None
    field = value.get('field') if group and value.get('field') in evidence.FIELDS[group] else None
    index = value.get('claim_index')
    detail = {'reason': value['reason'], 'group': group, 'field': field,
              'claim_index': index if type(index) is int and 0 <= index < 64 else None}
    if value.get('language') in LANGUAGES:
        detail['language'] = value['language']
    return detail


def localized_job(row, language, bilingual, stale=False):
    """只读投影缓存语言；缺少合格本地化时绝不拿中文/混语结果充当英文正文。"""
    job = public_job(row, stale=stale)
    if not job or not bilingual:
        return job
    job['language'] = language
    result = job['result'] or {}
    localized = result.get('localizations') or {}
    job['available_languages'] = [value for value in LANGUAGES if value in localized]
    if stale:
        job['result'] = None
    elif row['status'] == 'completed':
        try:
            if set(localized) != {'zh', 'en'}:
                raise ProviderError('invalid_output_language')
            selected = localized[language]
            for group, fields in [('sections', service.FIELDS), ('conditions', service.CONDITIONS)]:
                for field in fields:
                    item = selected[group][field]
                    if item['status'] == 'supported':
                        if narrative.is_policy(json.loads(row['policy'])):
                            if not isinstance(item.get('text'), str) or not item['text'].strip():
                                raise ProviderError('invalid_model_output')
                        else:
                            service.validate_language(item['text'], language)
            job['result'] = selected
        except (ProviderError, KeyError, TypeError):
            job.update(status='language_review_required', result=None)
    else:
        job['result'] = None
    return job


def reading_status(settings, paper_id, language):
    """公开只读查询：从不建队列、写数据库或请求模型。"""
    with connect(settings.database_path) as db:
        paper = raw_paper(db, paper_id)
        try:
            material = materials.select(settings, paper)
        except HTTPException as exc:
            return {'status': exc.detail['code'], 'analysis': None}
        def state(status, analysis=None):
            return {'status': status, 'analysis': analysis, 'material_metadata': material.get('metadata')}
        lookup_language = 'zh' if settings.analysis_bilingual else language
        policy = policy_for(settings, lookup_language)
        row = current_job(db, paper['id'], lookup_language, material, policy)
        def project(value, stale=False):
            return localized_job(value, language, settings.analysis_bilingual, stale=stale)
        if row:
            if row['status'] in {'queued', 'budget_wait'} and (not settings.analysis_enabled or not service.configured(settings)):
                return state('not_configured' if not service.configured(settings) else 'disabled', project(row))
            if row['status'] == 'superseded':
                return state('pending')
            projected = project(row)
            return state(projected['status'], projected)
        # 关闭服务/临时移除密钥时，已完成且材料一致的结果仍能阅读。
        if not settings.analysis_enabled or not service.configured(settings):
            completed = next((row for row in db.execute('''SELECT * FROM paper_analysis_jobs
                WHERE paper_id=? AND language=? AND status='completed' ORDER BY rowid DESC''', (paper['id'], lookup_language))
                if material_identity(json.loads(row['material'])) == material_identity(material)), None)
            if completed:
                if settings.analysis_bilingual and completed['policy'] != encoded(policy):
                    return state('stale', project(completed, stale=True))
                projected = project(completed)
                return state(projected['status'], projected)
            return state('not_configured' if not service.configured(settings) else 'disabled')
        old = db.execute('SELECT * FROM paper_analysis_jobs WHERE paper_id=? AND language=? ORDER BY rowid DESC LIMIT 1',
                         (paper['id'], lookup_language)).fetchone()
        if old:
            return state('stale', project(old, stale=True))
        if not service.configured(settings):
            return state('not_configured')
        if not settings.analysis_enabled:
            return state('disabled')
        status = 'budget_wait' if service.used_budget(db) >= settings.analysis_daily_requests else 'pending'
        return state(status)


def run_queued(settings, job_id):
    """按冻结的任务策略分派；新任务单次生成，旧审阅任务保留原有边界。"""
    from . import pipeline
    with connect(settings.database_path) as db:
        queued = db.execute('SELECT policy FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
    if queued and narrative.is_policy(json.loads(queued['policy'])):
        return narrative.run_queued(settings, job_id)
    if queued and is_review_policy(json.loads(queued['policy'])):
        return pipeline.run_queued(settings, job_id)
    if not settings.analysis_enabled or not service.configured(settings):
        return False
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT * FROM paper_analysis_jobs WHERE id=? AND status IN ('queued','budget_wait')", (job_id,)).fetchone()
        if not row:
            return False
        paper = raw_paper(db, row['paper_id'])
        try:
            current = materials.select(settings, paper)
        except HTTPException:
            current = None
        if material_identity(current) != material_identity(json.loads(row['material'])) or encoded(policy_for(settings, row['language'])) != row['policy']:
            db.execute("UPDATE paper_analysis_jobs SET status='superseded',updated_at=? WHERE id=?", (service.stamp(), job_id))
            return False
        if row['status'] == 'budget_wait' and service.used_budget(db) >= settings.analysis_daily_requests:
            pending = db.execute("SELECT part_index FROM paper_analysis_parts WHERE job_id=? AND status<>'completed' ORDER BY part_index LIMIT 1", (job_id,)).fetchone()
            if pending and not db.execute('''SELECT 1 FROM analysis_call_reservations
                WHERE owner_type='public' AND job_id=? AND part_id=? AND day=? AND status='reserved' ''',
                (job_id, str(pending[0]), service.stamp()[:10])).fetchone():
                return False
        db.execute("UPDATE paper_analysis_jobs SET status='running',updated_at=? WHERE id=?", (service.stamp(), job_id))
        # 老的未发送任务可能没有分块行；只为尚未开始的任务补齐计划。
        if not db.execute('SELECT 1 FROM paper_analysis_parts WHERE job_id=?', (job_id,)).fetchone():
            source = json.loads(row['material'])
            chunks = evidence.prepare_parts(source, settings.analysis_max_chars) if settings.analysis_bilingual else service.split_material(source, settings.analysis_max_chars)
            db.executemany('INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)',
                [(job_id, index, 'queued', encoded(chunk), None, None, service.stamp())
                 for index, chunk in enumerate(chunks)])
            data = json.loads(row['data'])
            data['chunk_progress'] = {'completed': 0, 'total': len(chunks)}
            db.execute('UPDATE paper_analysis_jobs SET data=? WHERE id=?', (encoded(data), job_id))
    called = False
    while True:
        with connect(settings.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
            if not job or job['status'] != 'running':
                return called
            try:
                latest = materials.select(settings, raw_paper(db, job['paper_id']))
            except HTTPException:
                latest = None
            if material_identity(latest) != material_identity(json.loads(job['material'])):
                db.execute("UPDATE paper_analysis_jobs SET status='superseded',updated_at=? WHERE id=?", (service.stamp(), job_id))
                return called
            part = db.execute("SELECT * FROM paper_analysis_parts WHERE job_id=? AND status<>'completed' ORDER BY part_index LIMIT 1", (job_id,)).fetchone()
            if not part:
                completed = [json.loads(value[0]) for value in db.execute('SELECT result FROM paper_analysis_parts WHERE job_id=? ORDER BY part_index', (job_id,))]
                result = service.combine_parts(completed)
                data = json.loads(job['data'])
                data.pop('failure_reason', None)
                data.pop('failure_detail', None)
                db.execute("UPDATE paper_analysis_jobs SET status='completed',updated_at=?,result=?,data=? WHERE id=?", (service.stamp(), encoded(result), encoded(data), job_id))
                return True
            if part['status'] != 'queued':
                db.execute("UPDATE paper_analysis_jobs SET status='interrupted',error_code='interrupted',updated_at=? WHERE id=?", (service.stamp(), job_id))
                return called
            if not service.reserve_call(db, settings, 'public', job_id, part['part_index'], start=True):
                db.execute("UPDATE paper_analysis_jobs SET status='budget_wait',updated_at=? WHERE id=?", (service.stamp(), job_id))
                return called
            db.execute("UPDATE paper_analysis_parts SET status='running',updated_at=? WHERE job_id=? AND part_index=?", (service.stamp(), job_id, part['part_index']))
        generated = None
        try:
            chunk = json.loads(part['material'])
            request_material = evidence.request_material(chunk) if settings.analysis_bilingual else chunk
            with connect(settings.database_path) as db:
                db.execute('INSERT INTO paper_analysis_attempts VALUES(?,?,?,?,?,?,?,?,?)',
                           (job_id, part['part_index'], 0, encoded(request_material), None, None, 'running', service.stamp(), service.stamp()))
            generated = service.generate(settings, request_material, row['language'])
            with connect(settings.database_path) as db:
                db.execute('UPDATE paper_analysis_attempts SET response=?,updated_at=? WHERE job_id=? AND part_index=? AND attempt_index=0',
                           (encoded(generated), service.stamp(), job_id, part['part_index']))
            localized = service.validate_bilingual_output(generated, chunk) if settings.analysis_bilingual else None
            content = localized['zh'] if localized else service.validate_output(generated['content'], chunk)
            saved = {'content': content, 'usage': generated.get('usage') or {}, 'material': chunk}
            if localized:
                saved['localized_content'] = localized
            with connect(settings.database_path) as db:
                db.execute("UPDATE paper_analysis_attempts SET status='completed',updated_at=? WHERE job_id=? AND part_index=? AND attempt_index=0", (service.stamp(), job_id, part['part_index']))
                service.finish_call(db, 'public', job_id, part['part_index'], 'completed')
                db.execute("UPDATE paper_analysis_parts SET status='completed',result=?,updated_at=? WHERE job_id=? AND part_index=? AND status='running'",
                           (encoded(saved), service.stamp(), job_id, part['part_index']))
                count = db.execute("SELECT COUNT(*) FROM paper_analysis_parts WHERE job_id=? AND status='completed'", (job_id,)).fetchone()[0]
                data = json.loads(job['data'])
                data['chunk_progress']['completed'] = count
                db.execute('UPDATE paper_analysis_jobs SET data=?,updated_at=? WHERE id=?', (encoded(data), service.stamp(), job_id))
            called = True
        except Exception as exc:
            code = exc.code if isinstance(exc, ProviderError) and exc.code in service.ERRORS else 'analysis_failed'
            detail = failure_detail(exc, code)
            diagnostics = evidence.diagnose(generated.get('content'), chunk) if generated is not None and chunk.get('evidence_protocol') == evidence.PROTOCOL else [detail]
            if not diagnostics:
                diagnostics = [detail]
            with connect(settings.database_path) as db:
                raw = getattr(exc, 'raw_response', None)
                db.execute("UPDATE paper_analysis_attempts SET response=COALESCE(response,?),diagnostics=?,status='failed',updated_at=? WHERE job_id=? AND part_index=? AND attempt_index=0",
                           (encoded({'raw_response': raw}) if raw is not None else None, encoded(diagnostics), service.stamp(), job_id, part['part_index']))
                failed = db.execute('SELECT data FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
                data = json.loads(failed[0])
                data.update(failure_reason=detail['reason'], failure_detail=detail)
                db.execute('UPDATE paper_analysis_jobs SET data=? WHERE id=?', (encoded(data), job_id))
                service.finish_call(db, 'public', job_id, part['part_index'], 'failed')
                db.execute("UPDATE paper_analysis_parts SET status='failed',error_code=?,updated_at=? WHERE job_id=? AND part_index=?", (code, service.stamp(), job_id, part['part_index']))
                db.execute("UPDATE paper_analysis_jobs SET status='failed',updated_at=?,error_code=? WHERE id=? AND status='running'", (service.stamp(), code, job_id))
            return True


def process_batch(settings):
    if not settings.analysis_enabled or not service.configured(settings):
        return []
    # 先恢复此前尚未发送的队列，再创建小批量任务，避免重启积累无界队列。
    with connect(settings.database_path) as db:
        pending = [row[0] for row in db.execute("SELECT id FROM paper_analysis_jobs WHERE status IN ('queued','budget_wait') ORDER BY created_at,rowid LIMIT ?", (BATCH_SIZE,))]
    if not pending:
        pending = enqueue_due(settings)
    return [job_id for job_id in pending if run_queued(settings, job_id)]


def retry_failed(settings, paper_id, *, apply=False):
    """后台维护入口：预览默认只读，显式重试才预留新额度并保留旧失败记录。"""
    with connect(settings.database_path) as db:
        if apply:
            db.execute('BEGIN IMMEDIATE')
        paper = raw_paper(db, paper_id)
        material = materials.select(settings, paper)
        candidates = []
        for language in queue_languages(settings):
            policy = policy_for(settings, language)
            row = current_job(db, paper['id'], language, material, policy)
            if row and row['status'] in {'failed', 'interrupted'}:
                candidates.append(row)
        blocked = any(is_review_policy(json.loads(row['policy'])) for row in candidates)
        if not apply:
            return {'candidates': 0 if blocked else len(candidates), 'queued': [],
                    **({'blocked_reason': 'api_review_retry_forbidden'} if blocked else {})}
        if blocked:
            raise ValueError('api_review_retry_forbidden')
        if not settings.analysis_enabled or not service.configured(settings):
            raise ValueError('Configure and enable analysis before retrying.')
        if service.used_budget(db) + len(candidates) > settings.analysis_daily_requests:
            raise ValueError('The daily analysis request budget would be exceeded.')
        queued = []
        for row in candidates:
            job_id, now = uuid.uuid4().hex, service.stamp()
            data = json.loads(row['data'])
            data.pop('failure_reason', None)
            data.pop('failure_detail', None)
            if narrative.is_policy(json.loads(row['policy'])):
                data.update(workflow_data(settings, json.loads(row['policy'])))
                data.pop('review_status', None)
            db.execute('INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                       (job_id, row['paper_id'], row['language'], row['cache_key'] + ':retry:' + job_id,
                        'queued', encoded(data), row['material'], row['policy'], now, now, None, None))
            parts = db.execute('SELECT * FROM paper_analysis_parts WHERE job_id=? ORDER BY part_index', (row['id'],)).fetchall()
            for part in parts:
                complete = part['status'] == 'completed'
                db.execute('INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)',
                           (job_id, part['part_index'], 'completed' if complete else 'queued', part['material'], part['result'] if complete else None, None, now))
            next_part = next((part['part_index'] for part in parts if part['status'] != 'completed'), 0)
            service.reserve_call(db, settings, 'public', job_id, next_part)
            queued.append(job_id)
        return {'candidates': len(candidates), 'queued': queued}


def tick(app):
    settings = app.state.settings
    if not settings.analysis_enabled or not service.configured(settings):
        return None
    future = getattr(app.state, 'automatic_analysis_future', None)
    if future is not None and not future.done():
        return None
    future = app.state.analysis_executor.submit(process_batch, settings)
    app.state.automatic_analysis_future = future
    return future


class Scheduler:
    """独立轮询新入库与待补齐记录；与采集/发表核验开关无关。"""
    def __init__(self, app):
        self.app = app
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self.run, name='paperloom-analysis-scheduler', daemon=True)

    def run(self):
        while not self.stop_event.wait(20):
            try:
                tick(self.app)
            except Exception:
                # 不在日志中泄露源材料/凭据；下一次轮询仍可恢复未发送任务。
                continue

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.thread.join(timeout=5)


def main():
    """容器内维护命令，无前端表单；默认预览，不直接调用模型。"""
    import argparse
    from ..settings import get_settings
    parser = argparse.ArgumentParser(description='Preview or explicitly requeue failed public analysis.')
    parser.add_argument('--retry-paper', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        print(json.dumps(retry_failed(get_settings(), args.retry_paper, apply=args.apply)))
    except HTTPException as exc:
        parser.exit(2, exc.detail['message'] + '\n')
    except (ValueError, RuntimeError) as exc:
        parser.exit(2, str(exc) + '\n')


if __name__ == '__main__':
    main()
