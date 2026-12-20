"""个人正文优先分析的单次执行引擎；兼容读取历史公开缓存。"""
import hashlib
import json
import threading
import uuid

from fastapi import HTTPException

from ..db import connect
from ..papers.identity import resolve_id
from . import service, materials, evidence, narrative, ownership, target_schema
from .provider import ProviderError, profile

LANGUAGES = ('zh', 'en')
BATCH_SIZE = 2


def queue_languages(settings):
    return ('zh',)


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def initialize(path):
    """只恢复尚未调用模型的队列；已开始的请求中断后不自动再次计费。"""
    target_schema.initialize(path, 'paper_analysis_jobs', """
        id TEXT PRIMARY KEY, paper_id TEXT NOT NULL REFERENCES papers(id),
        language TEXT NOT NULL, cache_key TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
        data TEXT NOT NULL, material TEXT NOT NULL, policy TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, result TEXT, error_code TEXT
    """)
    with connect(path) as db:
        db.executescript('''CREATE INDEX IF NOT EXISTS paper_analysis_lookup ON paper_analysis_jobs(paper_id,language);
        CREATE INDEX IF NOT EXISTS paper_analysis_queue ON paper_analysis_jobs(status,created_at);
        CREATE INDEX IF NOT EXISTS paper_analysis_catalog ON paper_analysis_jobs(catalog_paper_id);''')
        ownership.initialize(db)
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


def is_review_policy(policy):
    """只识别历史两阶段缓存，不再创建或执行该流程。"""
    return isinstance(policy, dict) and isinstance(policy.get('auto_review'), dict) and policy['auto_review'].get('workflow') == 'api-review-v1'


def parts_for(settings, material):
    """收费前确定完整输入计划；整篇单次解读不能静默截文或拆成多次收费。"""
    parts = evidence.prepare_parts(material, settings.analysis_max_chars)
    if len(parts) != 1:
        raise ProviderError('single_part_required')
    return [narrative.prepare_part(parts[0])]


def workflow_data(settings, policy):
    return {'analysis_workflow': narrative.WORKFLOW, 'analysis_stage': 'generating',
            'api_progress': {'completed': 0, 'total': 1}}


def policy_for(settings, language):
    return {'model': settings.analysis_model, 'endpoint': settings.analysis_api_base_url,
            'prompt': narrative.PROMPT_VERSION, 'language': 'zh',
            'output_limit': settings.analysis_max_output_tokens, 'chunk_chars': settings.analysis_max_chars,
            'merge_policy': 'coherent-section-prose-v1', 'language_policy': 'shared-narrative-zh-en-v1',
            'evidence_protocol': evidence.PROTOCOL, 'source_unit_version': evidence.UNIT_VERSION,
            'provider_profile': profile(settings), 'auto_review': None, 'narrative': narrative.policy()}


def raw_paper(db, paper_id):
    """只取公共书目原行；不经收藏、私人笔记或人工解读叠加。"""
    canonical = resolve_id(db, paper_id)
    row = db.execute('SELECT data FROM papers WHERE id=?', (canonical,)).fetchone()
    if not row:
        raise HTTPException(404, detail={'code': 'paper_not_found', 'message': 'Paper not found.'})
    paper = json.loads(row['data'])
    paper['id'] = canonical
    return paper


def current_job(db, paper_id, language, material, policy, owner_id=None):
    """按冻结材料复用任务；历史成功及已收费失败继续只读兼容。"""
    rows = db.execute('''SELECT * FROM paper_analysis_jobs
        WHERE paper_id=? AND language=? AND policy=? ORDER BY rowid DESC''',
        (paper_id, language, encoded(policy)))
    exact = next((row for row in ownership.visible_rows(db, rows, owner_id)
                  if material_identity(json.loads(row['material'])) == material_identity(material)), None)
    return exact if exact is not None else narrative.cached_job(db, paper_id, language, material, policy, owner_id)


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
            existing_rows = [current_job(db, paper['id'], language, selected, policy_for(settings, language), settings.analysis_owner_id)
                             for language in queue_languages(settings)] if selected else []
            existing_all = len(existing_rows) == len(queue_languages(settings)) and all(row is not None and row['status'] != 'superseded' for row in existing_rows)
            exhausted = service.used_budget(db, settings.analysis_owner_id) >= settings.analysis_daily_requests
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
        # Read-only cache compatibility comes before any image download. A new
        # visual preference never regenerates an existing paid text result.
        with connect(settings.database_path) as db:
            new_work = any(current_job(db, paper['id'], language, material,
                policy_for(settings, language), settings.analysis_owner_id) is None
                for language in queue_languages(settings))
        if new_work:
            from . import visuals
            material = {**material, 'visuals': visuals.prepare(settings, paper, material)}
        with connect(settings.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            for language in queue_languages(settings):
                policy = policy_for(settings, language)
                existing = current_job(db, paper['id'], language, material, policy, settings.analysis_owner_id)
                if existing and existing['status'] == 'superseded':
                    # 材料曾变化、现在又恢复；此前未发送的冻结任务可安全重排。
                    db.execute("UPDATE paper_analysis_jobs SET status='queued',updated_at=? WHERE id=?", (service.stamp(), existing['id']))
                    added.append(existing['id'])
                    if len(added) >= limit:
                        return added
                    continue
                if existing:
                    continue
                if service.used_budget(db, settings.analysis_owner_id) >= settings.analysis_daily_requests:
                    continue
                job_id, now = uuid.uuid4().hex, service.stamp()
                key = hashlib.sha256(encoded([paper['id'], material_identity(material), policy]).encode()).hexdigest()
                if settings.analysis_owner_id is not None:
                    key = hashlib.sha256(encoded([paper['id'], material_identity(material), policy, settings.analysis_owner_id]).encode()).hexdigest()
                chunks = parts_for(settings, material)
                data = {'language': language, 'material_scope': material['scope'],
                        'material_is_excerpt': material['abstract_is_excerpt'], 'paper_version': material['paper_version'],
                        'source_hash': material['source_hash'], 'model': settings.analysis_model, 'prompt_version': policy['prompt'],
                        'language_policy': policy['language_policy'],
                        'output_languages': ['zh', 'en'],
                        'material_metadata': material['metadata'], 'chunk_progress': {'completed': 0, 'total': len(chunks)},
                        'read_paper_figures': bool(getattr(settings, 'analysis_read_paper_figures', False)),
                        'visuals': material.get('visuals'),
                        **workflow_data(settings, policy)}
                db.execute('INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                           (job_id, paper['id'], language, key, 'queued', encoded(data), encoded(material),
                            encoded(policy), now, now, None, None))
                if settings.analysis_owner_id is not None:
                    db.execute('INSERT INTO analysis_job_owners VALUES(?,?,?)', (job_id, settings.analysis_owner_id, 'personal'))
                if material.get('visuals', {}).get('images'):
                    from ..vision import storage
                    storage.bind_analysis(db, job_id, material['visuals']['images'])
                db.executemany('INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)',
                               [(job_id, index, 'queued', encoded(chunk), None, None, now) for index, chunk in enumerate(chunks)])
                service.reserve_call(db, settings, 'public', job_id)
                added.append(job_id)
                if len(added) >= limit or service.used_budget(db, settings.analysis_owner_id) >= settings.analysis_daily_requests:
                    return added
    return added


def public_job(row, stale=False):
    """投影允许公开的结果字段；调用方须先按账户可见性筛选记录。"""
    from .visuals import public_manifest
    if not row:
        return None
    data = json.loads(row['data'])
    policy = json.loads(row['policy'])
    safe_result = row['status'] == 'completed' and (
        not is_review_policy(policy) or data.get('review_status') == 'automated_review_passed')
    if narrative.is_policy(policy):
        safe_result = row['status'] == 'completed' and data.get('review_status') == 'ai_generated'
    return {**data, 'id': row['id'], 'paper_id': row['paper_id'],
            'visuals': public_manifest(data['visuals'])
                if isinstance(data.get('visuals'), dict) else None,
            'status': row['status'], 'created_at': row['created_at'], 'updated_at': row['updated_at'],
            'error_code': row['error_code'], 'error': service.ERRORS.get(row['error_code']), 'stale': stale,
            'result': json.loads(row['result']) if row['result'] and safe_result else None}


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
        lookup_language = 'zh'
        policy = policy_for(settings, lookup_language)
        row = current_job(db, paper['id'], lookup_language, material, policy, settings.analysis_owner_id)
        def project(value, stale=False):
            return localized_job(value, language, True, stale=stale)
        if row:
            if row['status'] in {'queued', 'budget_wait'} and (not settings.analysis_enabled or not service.configured(settings)):
                return state('not_configured' if not service.configured(settings) else 'disabled', project(row))
            if row['status'] == 'superseded':
                return state('pending')
            projected = project(row)
            return state(projected['status'], projected)
        # 关闭服务/临时移除密钥时，已完成且材料一致的结果仍能阅读。
        if not settings.analysis_enabled or not service.configured(settings):
            completed = next((row for row in ownership.visible_rows(db, db.execute('''SELECT * FROM paper_analysis_jobs
                WHERE paper_id=? AND language=? AND status='completed' ORDER BY rowid DESC''', (paper['id'], lookup_language)), settings.analysis_owner_id)
                if material_identity(json.loads(row['material'])) == material_identity(material)), None)
            if completed:
                if completed['policy'] != encoded(policy):
                    return state('stale', project(completed, stale=True))
                projected = project(completed)
                return state(projected['status'], projected)
            return state('not_configured' if not service.configured(settings) else 'disabled')
        old = next(iter(ownership.visible_rows(db, db.execute('SELECT * FROM paper_analysis_jobs WHERE paper_id=? AND language=? ORDER BY rowid DESC',
                         (paper['id'], lookup_language)), settings.analysis_owner_id)), None)
        if old:
            return state('stale', project(old, stale=True))
        if not service.configured(settings):
            return state('not_configured')
        if not settings.analysis_enabled:
            return state('disabled')
        status = 'budget_wait' if service.used_budget(db, settings.analysis_owner_id) >= settings.analysis_daily_requests else 'pending'
        return state(status)


def run_queued(settings, job_id):
    """只派发单次连贯生成；历史队列/失败不再进入旧生成或修复流程。"""
    with connect(settings.database_path) as db:
        if not ownership.may_dispatch(db, job_id, settings.analysis_owner_id):
            return False
        queued = db.execute('SELECT policy FROM paper_analysis_jobs WHERE id=?', (job_id,)).fetchone()
    if not queued or not narrative.is_policy(json.loads(queued['policy'])):
        return False
    return narrative.run_queued(settings, job_id)


def tick(app):
    from . import management
    settings = app.state.settings
    if not management.needs_work(settings):
        return None
    future = getattr(app.state, 'automatic_analysis_future', None)
    if future is not None and not future.done():
        return None
    future = app.state.analysis_executor.submit(management.process_tick, settings)
    app.state.automatic_analysis_future = future
    return future


class Scheduler:
    """轮询个人管理任务；自动分析开关由各账户独立控制。"""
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
