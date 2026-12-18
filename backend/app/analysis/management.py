"""Personal analysis operations: explicit intents, isolated queues and durable results.

An ordinary GET/preview never downloads or calls a model. A signed, expiring
intent creates at most one task; actual calls use the requesting user's profile
and quota. Original tasks, publications and charge records are kept intact.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from dataclasses import replace
from datetime import date

from fastapi import HTTPException

from ..db import connect
from ..library import local_papers
from . import automatic, control_settings as controls, local_materials, materials, narrative, ownership, service, target_schema, visuals

CANCELLABLE = {'queued', 'budget_wait', 'preparing'}
BUSY = CANCELLABLE | {'running'}
SCOPES = {'all', 'personal', 'private'}
TASK_GROUPS = {
    'active': frozenset({'queued', 'budget_wait', 'preparing', 'running'}),
    'success': frozenset({'completed'}),
    'failed': frozenset({'failed', 'interrupted'}),
    'other': frozenset({'cancelled', 'superseded'}),
}


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def initialize(base):
    controls.initialize(base)
    target_schema.initialize(base.database_path, 'analysis_managed_tasks', """
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
        paper_id TEXT NOT NULL REFERENCES papers(id), scope TEXT NOT NULL,
        action TEXT NOT NULL, status TEXT NOT NULL, parent_job_id TEXT,
        preview_key TEXT NOT NULL UNIQUE, data TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, error_code TEXT
    """)
    with connect(base.database_path) as db:
        db.executescript('''CREATE INDEX IF NOT EXISTS analysis_managed_queue ON analysis_managed_tasks(status,created_at);
        CREATE INDEX IF NOT EXISTS analysis_managed_owner ON analysis_managed_tasks(user_id);
        CREATE INDEX IF NOT EXISTS analysis_managed_catalog ON analysis_managed_tasks(catalog_paper_id);
        CREATE TABLE IF NOT EXISTS analysis_user_activity (
            user_id INTEGER PRIMARY KEY REFERENCES users(id), last_run_at TEXT NOT NULL
        );''')
        # Legacy public readings remain public. Attribution lets the original
        # maintainer inspect their historical calls without privatizing a cache.
        primary = db.execute('SELECT id FROM users WHERE username=?', (base.admin_username,)).fetchone()
        if primary:
            db.execute('''INSERT OR IGNORE INTO analysis_job_owners
                SELECT id,?,'shared' FROM paper_analysis_jobs WHERE catalog_paper_id IS NOT NULL''', (primary['id'],))
        db.execute("UPDATE analysis_managed_tasks SET status='queued' WHERE status='preparing' AND id NOT IN (SELECT id FROM paper_analysis_jobs UNION SELECT id FROM analysis_jobs)")


def _date_range(start, end):
    try:
        for value in (start, end):
            if value and date.fromisoformat(value).isoformat() != value:
                raise ValueError()
        if start and end and start > end:
            raise ValueError()
    except (ValueError, TypeError):
        controls.error('invalid_management_request')


def _rows(db, user_id, scope='all'):
    if scope not in SCOPES:
        controls.error('invalid_management_request')
    rows = []
    if scope in {'all', 'personal'}:
        rows.extend(('personal', row) for row in db.execute('''SELECT j.* FROM paper_analysis_jobs j
            JOIN analysis_job_owners o ON o.job_id=j.id WHERE o.user_id=?''', (user_id,)))
    if scope in {'all', 'private'}:
        rows.extend(('private', row) for row in db.execute('SELECT * FROM analysis_jobs WHERE user_id=?', (user_id,)))
    present = {(kind, row['id']) for kind, row in rows}
    rows.extend((row['scope'], row) for row in db.execute("SELECT * FROM analysis_managed_tasks WHERE user_id=? AND action<>'cancel'", (user_id,))
                if (scope == 'all' or row['scope'] == scope) and (row['scope'], row['id']) not in present)
    return rows


def _find(db, user_id, scope, job_id):
    return next((row for kind, row in _rows(db, user_id, scope) if kind == scope and row['id'] == job_id), None)


def _task(db, scope, row):
    from . import usage
    data = json.loads(row['data'])
    paper = db.execute('SELECT data FROM papers WHERE id=?', (row['paper_id'],)).fetchone()
    title = json.loads(paper['data']).get('title', row['paper_id']) if paper else data.get('paper_title', row['paper_id'])
    control = db.execute('SELECT parent_job_id FROM analysis_managed_tasks WHERE id=?', (row['id'],)).fetchone()
    metadata = data.get('material_metadata') or {}
    owner = ownership.mappings(db).get(row['id']) if scope == 'personal' else None
    code = row['error_code']
    safe_codes = set(service.ERRORS) | materials.FALLBACK_REASONS | {'configuration_changed', 'material_changed', 'private_material_unavailable', 'material_unavailable'}
    return {'id': row['id'], 'scope': scope, 'paper_id': row['paper_id'], 'title': title,
            'status': row['status'], 'stage': 'preparing_material' if row['status'] == 'preparing' else data.get('analysis_stage'),
            'created_at': row['created_at'], 'updated_at': row['updated_at'], 'model': data.get('model', ''),
            'material_scope': data.get('material_scope'), 'source_format': metadata.get('format'),
            'read_paper_figures': bool(data.get('read_paper_figures', False)),
            'visuals': visuals.public_manifest(data['visuals']) if isinstance(data.get('visuals'), dict) else None,
            'error_code': code if code in safe_codes else 'analysis_failed' if code else None,
            'can_cancel': row['status'] in CANCELLABLE,
            'can_regenerate': row['status'] not in BUSY,
            'parent_job_id': control['parent_job_id'] if control else None,
            'visibility': 'shared' if owner and owner['visibility'] == 'shared' else 'personal',
            **usage.for_job(db, scope, row)}


def group_counts(items):
    """状态组只用于导航计数；各组不重叠，缺省组也保留零值。"""
    return {name: sum(item['status'] in statuses for item in items)
            for name, statuses in TASK_GROUPS.items()}


def list_tasks(base, user_id, *, scope='all', group='all', status='all', q='', date_from=None, date_to=None, offset=0, limit=20):
    _date_range(date_from, date_to)
    if group != 'all' and group not in TASK_GROUPS:
        controls.error('invalid_management_request')
    if status not in {'all', 'queued', 'preparing', 'budget_wait', 'running', 'completed', 'failed', 'interrupted', 'cancelled', 'superseded'}:
        controls.error('invalid_management_request')
    with connect(base.database_path) as db:
        items = [_task(db, kind, row) for kind, row in _rows(db, user_id, scope)]
    words = q.casefold().split()
    items = [item for item in items if (not date_from or item['created_at'][:10] >= date_from)
             and (not date_to or item['created_at'][:10] <= date_to)
             and all(word in (item['title'] + ' ' + item['paper_id'] + ' ' + item['id']).casefold() for word in words)]
    # 导航数量受范围/检索/日期约束，但不随当前状态或组选择变化。
    # 精确状态与状态组仍同时约束实际列表，并在分页之前应用。
    groups = group_counts(items)
    items = [item for item in items if (status == 'all' or item['status'] == status)
             and (group == 'all' or item['status'] in TASK_GROUPS[group])]
    items.sort(key=lambda item: (item['created_at'], item['id']), reverse=True)
    return {**page(items, offset, limit), 'groups': groups}


def page(items, offset, limit):
    total = len(items)
    selected = items[offset:offset + limit]
    more = offset + len(selected) < total
    return {'items': selected, 'total': total, 'offset': offset, 'limit': limit,
            'has_more': more, 'next_offset': offset + limit if more else None}


def detail(base, user_id, scope, job_id):
    from . import usage
    with connect(base.database_path) as db:
        row = _find(db, user_id, scope, job_id)
        if row is None:
            controls.error('analysis_not_found', 404)
        return {**_task(db, scope, row), 'attempts': usage.attempts(db, scope, row)}


def papers(base, user_id, q='', offset=0, limit=10):
    words = q.casefold().split()
    with connect(base.database_path) as db:
        rows = db.execute('SELECT id,data FROM papers').fetchall()
        jobs = {row['paper_id']: row['status'] for _, row in _rows(db, user_id, 'personal')}
        items = []
        for row in rows:
            paper = json.loads(row['data'])
            title = paper.get('title', row['id'])
            if not all(word in (title + ' ' + row['id']).casefold() for word in words):
                continue
            try:
                material = materials.select(base, paper | {'id': row['id']})
            except HTTPException:
                material = None
            items.append({'id': row['id'], 'title': title, 'has_full_text': bool(material and material['scope'] == 'full_text'),
                          'analysis_status': jobs.get(row['id'])})
        uploads = db.execute('SELECT id,title FROM local_library_papers WHERE user_id=? ORDER BY created_at DESC,id DESC',
                             (user_id,)).fetchall()
        for record in uploads:
            if all(word in (record['title'] + ' ' + record['id']).casefold() for word in words):
                items.append({'id': record['id'], 'title': record['title'], 'has_full_text': False,
                              'analysis_status': jobs.get(record['id'])})
    return page(items, offset, limit)


def _paper_hash(paper):
    if local_papers.is_local_id(paper['id']):
        return paper['source_version']
    value = {key: paper.get(key) for key in ('id', 'title', 'authors', 'abstract', 'abstract_is_excerpt', 'arxiv_id', 'source_version', 'updated_at', 'pdf_url')}
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def _parent_hash(row):
    return hashlib.sha256(encoded(dict(row)).encode()).hexdigest() if row else None


def _private_material(db, row, paper):
    result = json.loads(row['result']) if 'result' in row.keys() and row['result'] else {}
    data = json.loads(row['data'])
    blocks = result.get('material_blocks')
    if not blocks or not all(isinstance(block, dict) and isinstance(block.get('text'), str) and block['text'] for block in blocks):
        return None
    digest = hashlib.sha256(encoded(blocks).encode()).hexdigest()
    if digest != data.get('source_hash'):
        return None
    return {'title': paper['title'], 'authors': paper.get('authors', []), 'scope': data['material_scope'],
            'blocks': blocks, 'source_hash': digest, 'paper_version': data['paper_version'],
            'abstract_is_excerpt': data.get('material_is_excerpt', data['material_scope'] == 'excerpt')}


def _state(base, user_id, action, scope, paper_id=None, job_id=None):
    settings = controls.effective(base, user_id)
    if scope not in {'personal', 'private'} or action not in {'generate', 'regenerate', 'cancel'}:
        controls.error('invalid_management_request')
    with connect(base.database_path) as db:
        parent = _find(db, user_id, scope, job_id) if job_id else None
        if action != 'generate' and parent is None:
            controls.error('analysis_not_found', 404)
        if action == 'generate' and (scope != 'personal' or job_id or not paper_id):
            controls.error('invalid_management_request')
        target_id = parent['paper_id'] if parent else paper_id
        is_upload = local_papers.is_local_id(target_id)
        if is_upload and scope != 'personal':
            controls.error('invalid_management_request')
        try:
            paper = local_materials.raw_paper(db, target_id, user_id)
        except HTTPException:
            if not is_upload or action != 'cancel':
                raise
            # 删除上传不会取消正在准备的任务，仍可显式释放其预留。
            old_data = json.loads(parent['data'])
            paper = {'id': target_id, 'title': old_data.get('paper_title', target_id),
                     'source_version': old_data.get('paper_hash') or old_data.get('paper_version')}
        active = next((row for _, row in _rows(db, user_id) if row['paper_id'] == paper['id'] and row['status'] in BUSY), None)
        reason = None
        if action == 'cancel':
            if parent['status'] not in CANCELLABLE:
                reason = 'job_not_cancellable'
        elif active:
            reason = 'job_busy'
        elif not service.configured(settings):
            reason = 'analysis_not_configured'
        private_material = _private_material(db, parent, paper) if scope == 'private' and parent and action == 'regenerate' else None
        if scope == 'private' and action == 'regenerate' and private_material is None:
            reason = reason or 'private_material_unavailable'
        material = private_material
        if scope == 'personal' and not is_upload:
            try:
                material = materials.select(settings, paper)
            except HTTPException:
                material = None
        material_scope = material['scope'] if material else None
        if is_upload:
            material_scope = 'full_text'
        previous = any(row['status'] == 'completed' and row['paper_id'] == paper['id']
                       for _, row in _rows(db, user_id, scope))
        snapshot = {'user_id': user_id, 'action': action, 'scope': scope, 'paper_id': paper['id'],
                    'job_id': job_id, 'paper_hash': _paper_hash(paper), 'parent_hash': _parent_hash(parent),
                    'read_paper_figures': bool(getattr(settings, 'analysis_read_paper_figures', False))
                        if scope == 'personal' and action != 'cancel' else False,
                    'configuration': controls.fingerprint(base, user_id)}
    return snapshot, {'allowed': reason is None, 'reason': reason, 'paper_id': paper['id'], 'title': paper['title'],
                      'missing_config_fields': service.missing_configuration_fields(settings),
                      'scope': scope, 'action': action, 'job_id': job_id,
                      'estimated_calls': 0 if action == 'cancel' else 1,
                      'material_scope': material_scope,
                      'read_paper_figures': snapshot['read_paper_figures'],
                      'will_prepare_full_text': action != 'cancel' and scope == 'personal' and (not material or material['scope'] != 'full_text'),
                      'budget': controls.budget(base, user_id), 'previous_result_preserved': previous}


def _secret(db):
    return bytes.fromhex(db.execute('SELECT secret FROM analysis_management_secret WHERE id=1').fetchone()[0])


def preview(base, user_id, action, scope='personal', paper_id=None, job_id=None):
    snapshot, result = _state(base, user_id, action, scope, paper_id, job_id)
    result.update(digest=None, expires_at=None)
    if result['allowed']:
        snapshot.update(expires=int(time.time()) + 600, nonce=secrets.token_hex(16))
        payload = base64.urlsafe_b64encode(encoded(snapshot).encode()).decode().rstrip('=')
        with connect(base.database_path) as db:
            signature = hmac.new(_secret(db), payload.encode(), hashlib.sha256).hexdigest()
        result['digest'] = payload + '.' + signature
        from datetime import datetime, timezone
        result['expires_at'] = datetime.fromtimestamp(snapshot['expires'], timezone.utc).isoformat()
    return result


def confirm(base, user_id, token):
    if not isinstance(token, str) or len(token) > 8192:
        controls.error('invalid_management_request')
    key = hashlib.sha256(token.encode()).hexdigest()
    with connect(base.database_path) as db:
        old = db.execute('SELECT * FROM analysis_managed_tasks WHERE preview_key=? AND user_id=?', (key, user_id)).fetchone()
        if old:
            target = json.loads(old['data']).get('target_id', old['id'])
            return {'job': detail(base, user_id, old['scope'], target), 'duplicate': True, 'action': old['action']}
        try:
            payload, signature = token.rsplit('.', 1)
            assert hmac.compare_digest(signature, hmac.new(_secret(db), payload.encode(), hashlib.sha256).hexdigest())
            snapshot = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
            assert snapshot['user_id'] == user_id and snapshot['expires'] >= time.time()
        except (ValueError, AssertionError, KeyError, TypeError):
            controls.error('stale_preview', 409)
    state, result = _state(base, user_id, snapshot['action'], snapshot['scope'], snapshot['paper_id'], snapshot['job_id'])
    if any(state[name] != snapshot.get(name) for name in state):
        controls.error('stale_preview', 409)
    if not result['allowed']:
        with connect(base.database_path) as db:
            old = db.execute('SELECT * FROM analysis_managed_tasks WHERE preview_key=? AND user_id=?', (key, user_id)).fetchone()
            if old:
                target = json.loads(old['data']).get('target_id', old['id'])
                return {'job': detail(base, user_id, old['scope'], target), 'duplicate': True, 'action': old['action']}
        controls.error(result['reason'], 409)
    now, job_id = service.stamp(), uuid.uuid4().hex
    settings = controls.effective(base, user_id)
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        duplicate = db.execute('SELECT * FROM analysis_managed_tasks WHERE preview_key=? AND user_id=?', (key, user_id)).fetchone()
        if duplicate:
            selected = json.loads(duplicate['data']).get('target_id', duplicate['id'])
        elif controls.fingerprint(base, user_id) != snapshot['configuration']:
            controls.error('stale_preview', 409)
        elif snapshot['action'] == 'cancel':
            target = _find(db, user_id, snapshot['scope'], snapshot['job_id'])
            if target is None or target['status'] not in CANCELLABLE:
                controls.error('job_not_cancellable', 409)
            if _parent_hash(target) != snapshot['parent_hash']:
                controls.error('stale_preview', 409)
            selected = target['id']
            table = 'paper_analysis_jobs' if snapshot['scope'] == 'personal' else 'analysis_jobs'
            exists = db.execute(f'SELECT 1 FROM {table} WHERE id=?', (selected,)).fetchone()
            if exists:
                db.execute(f"UPDATE {table} SET status='cancelled',updated_at=? WHERE id=?", (now, selected))
                if table == 'paper_analysis_jobs':
                    db.execute("UPDATE paper_analysis_parts SET status='cancelled',updated_at=? WHERE job_id=? AND status='queued'", (now, selected))
            db.execute("UPDATE analysis_managed_tasks SET status='cancelled',updated_at=? WHERE id=?", (now, selected))
            db.execute("UPDATE analysis_call_reservations SET status='released' WHERE job_id=? AND status='reserved'", (selected,))
            # Cancellation intent is remembered independently of the task's
            # original generation intent, making double confirmation idempotent.
            db.execute('''INSERT INTO analysis_managed_tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                       (job_id, user_id, state['paper_id'], state['scope'], 'cancel', 'cancelled', selected,
                        key, encoded({'target_id': selected, 'hidden_action': True}), now, now, None))
        else:
            paper = local_materials.raw_paper(db, state['paper_id'], user_id)
            if _paper_hash(paper) != snapshot['paper_hash']:
                controls.error('stale_preview', 409)
            # The write lock serializes two different preview intents too.
            if any(row['paper_id'] == paper['id'] and row['status'] in BUSY for _, row in _rows(db, user_id)):
                controls.error('job_busy', 409)
            data = {'model': settings.analysis_model, 'paper_hash': state['paper_hash'],
                    'configuration': state['configuration'], 'execution_configuration': controls.execution_fingerprint(base, user_id),
                    'read_paper_figures': bool(snapshot.get('read_paper_figures', False)),
                    'material_scope': result['material_scope']}
            if local_papers.is_local_id(paper['id']):
                data['paper_title'] = paper['title']
            if state['scope'] == 'private':
                parent = _find(db, user_id, 'private', snapshot['job_id'])
                data['private_material'] = _private_material(db, parent, paper)
            status = 'queued' if service.used_budget(db, user_id) < settings.analysis_daily_requests else 'budget_wait'
            db.execute('INSERT INTO analysis_managed_tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                       (job_id, user_id, paper['id'], state['scope'], state['action'], status,
                        snapshot['job_id'], key, encoded(data), now, now, None))
            if status == 'queued':
                service.reserve_call(db, settings, 'public' if state['scope'] == 'personal' else 'private', job_id)
            selected = job_id
    return {'job': detail(base, user_id, snapshot['scope'], selected), 'duplicate': bool(duplicate), 'action': snapshot['action']}


def _release(db, job_id):
    db.execute("UPDATE analysis_call_reservations SET status='released' WHERE job_id=? AND status='reserved'", (job_id,))


def _prepare_one(base, control):
    settings = controls.effective(base, control['user_id'])
    job_id = control['id']
    data = json.loads(control['data'])
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        current = db.execute('SELECT * FROM analysis_managed_tasks WHERE id=?', (job_id,)).fetchone()
        if current is None or current['status'] not in {'queued', 'budget_wait'}:
            return False
        if not service.configured(settings):
            return False
        if data.get('execution_configuration', data['configuration']) != controls.execution_fingerprint(base, control['user_id']):
            db.execute("UPDATE analysis_managed_tasks SET status='failed',error_code='configuration_changed',updated_at=? WHERE id=?", (service.stamp(), job_id))
            _release(db, job_id)
            return True
        if service.used_budget(db, control['user_id']) >= settings.analysis_daily_requests:
            reserved = db.execute("SELECT 1 FROM analysis_call_reservations WHERE job_id=? AND day=? AND status='reserved'", (job_id, service.stamp()[:10])).fetchone()
            if not reserved:
                db.execute("UPDATE analysis_managed_tasks SET status='budget_wait' WHERE id=?", (job_id,))
                return False
        db.execute("UPDATE analysis_managed_tasks SET status='preparing',updated_at=? WHERE id=?", (service.stamp(), job_id))
    try:
        is_upload = local_papers.is_local_id(control['paper_id'])
        with connect(base.database_path) as db:
            paper = local_materials.raw_paper(db, control['paper_id'], control['user_id'])
        if _paper_hash(paper) != data['paper_hash']:
            raise service.ProviderError('material_changed')
        # This is an authorized material range, not a live preference. Controls
        # confirmed before image support remain text-only when resumed.
        effective = replace(settings, analysis_enabled=True,
            analysis_read_paper_figures=bool(data.get('read_paper_figures', False)) if control['scope'] == 'personal' else False)
        if is_upload:
            material = local_materials.prepare(effective, paper)
        elif control['scope'] == 'private':
            material = data.get('private_material')
        else:
            material = materials.prepare(effective, paper)
        if not material:
            raise service.ProviderError('material_unavailable')
        if control['scope'] == 'personal':
            with connect(base.database_path) as db:
                current = db.execute('SELECT status FROM analysis_managed_tasks WHERE id=?', (job_id,)).fetchone()
                if not current or current['status'] == 'cancelled':
                    return False
            material = {**material, 'visuals': visuals.prepare(effective, paper, material)}
        with connect(base.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            current = db.execute('SELECT * FROM analysis_managed_tasks WHERE id=?', (job_id,)).fetchone()
            if current['status'] == 'cancelled':
                return False
            if data.get('execution_configuration', data['configuration']) != controls.execution_fingerprint(base, control['user_id']):
                raise service.ProviderError('configuration_changed')
            now = service.stamp()
            if control['scope'] == 'personal':
                policy = automatic.policy_for(effective, 'zh')
                chunks = automatic.parts_for(effective, material)
                job_data = {'language': 'zh', 'material_scope': material['scope'],
                            'material_is_excerpt': material['abstract_is_excerpt'], 'paper_version': material['paper_version'],
                            'source_hash': material['source_hash'], 'model': effective.analysis_model,
                            'prompt_version': policy['prompt'], 'language_policy': policy['language_policy'],
                            'output_languages': ['zh', 'en'], 'material_metadata': material['metadata'],
                            'read_paper_figures': effective.analysis_read_paper_figures,
                            'visuals': material.get('visuals'),
                            'chunk_progress': {'completed': 0, 'total': len(chunks)}, **automatic.workflow_data(effective, policy)}
                if is_upload:
                    job_data['paper_title'] = paper['title']
                db.execute('INSERT INTO paper_analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                           (job_id, paper['id'], 'zh', 'personal:' + job_id, 'queued', encoded(job_data), encoded(material), encoded(policy), now, now, None, None))
                db.execute('INSERT INTO analysis_job_owners VALUES(?,?,?)', (job_id, control['user_id'], 'personal'))
                if material.get('visuals', {}).get('images'):
                    from ..vision import storage
                    storage.bind_analysis(db, job_id, material['visuals']['images'])
                db.executemany('INSERT INTO paper_analysis_parts VALUES(?,?,?,?,?,?,?)',
                               [(job_id, i, 'queued', encoded(chunk), None, None, now) for i, chunk in enumerate(chunks)])
            else:
                parent = _find(db, control['user_id'], 'private', control['parent_job_id'])
                job_data = json.loads(parent['data']) | {'model': settings.analysis_model}
                db.execute('INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)',
                           (job_id, control['user_id'], paper['id'], 'personal-private:' + job_id, 'queued', encoded(job_data), now, now, None, None))
            db.execute("UPDATE analysis_managed_tasks SET status='queued',updated_at=? WHERE id=?", (now, job_id))
        if control['scope'] == 'personal':
            automatic.run_queued(effective, job_id)
        else:
            service.run(effective, job_id, material, job_data['language'])
        return True
    except Exception as exc:
        reason = exc.detail.get('code') if isinstance(exc, HTTPException) and isinstance(exc.detail, dict) else getattr(exc, 'code', None)
        safe = set(service.ERRORS) | materials.FALLBACK_REASONS | {'material_changed', 'configuration_changed', 'material_unavailable'}
        if reason == 'local_paper_not_found':
            reason = 'material_changed'
        reason = reason if reason in safe else 'analysis_failed'
        with connect(base.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("UPDATE analysis_managed_tasks SET status='failed',error_code=?,updated_at=? WHERE id=? AND status<>'cancelled'", (reason, service.stamp(), job_id))
            _release(db, job_id)
        return True


def needs_work(base):
    with connect(base.database_path) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='analysis_managed_tasks'").fetchone():
            return False
        return bool(db.execute("SELECT 1 FROM analysis_managed_tasks WHERE status IN ('queued','budget_wait') AND action<>'cancel' LIMIT 1").fetchone()
                    or db.execute("SELECT 1 FROM analysis_user_config WHERE json_extract(data,'$.enabled')=1 LIMIT 1").fetchone())


def process_pending(base, limit=2):
    processed = []
    with connect(base.database_path) as db:
        controls_rows = db.execute("SELECT * FROM analysis_managed_tasks WHERE status IN ('queued','budget_wait') AND action<>'cancel' ORDER BY created_at,id").fetchall()
    for row in controls_rows:
        if len(processed) >= limit:
            break
        with connect(base.database_path) as db:
            table = 'paper_analysis_jobs' if row['scope'] == 'personal' else 'analysis_jobs'
            existing = db.execute(f'SELECT * FROM {table} WHERE id=?', (row['id'],)).fetchone()
        if existing:
            # A prepared task may wait for tomorrow's quota. Its frozen source
            # and existing one-call attempt are reused, never regenerated.
            if existing['status'] in {'queued', 'budget_wait'}:
                settings = replace(controls.effective(base, row['user_id']), analysis_enabled=True)
                if row['scope'] == 'personal':
                    automatic.run_queued(settings, row['id'])
                else:
                    material = json.loads(row['data']).get('private_material')
                    service.run(settings, row['id'], material, json.loads(existing['data'])['language'])
            with connect(base.database_path) as db:
                state = db.execute(f'SELECT status FROM {table} WHERE id=?', (row['id'],)).fetchone()[0]
                db.execute('UPDATE analysis_managed_tasks SET status=?,updated_at=? WHERE id=?', (state, service.stamp(), row['id']))
            processed.append(row['id'])
        elif _prepare_one(base, row):
            processed.append(row['id'])
            with connect(base.database_path) as db:
                actual = db.execute(f'SELECT status FROM {table} WHERE id=?', (row['id'],)).fetchone()
                if actual:
                    db.execute('UPDATE analysis_managed_tasks SET status=? WHERE id=?', (actual['status'], row['id']))
    with connect(base.database_path) as db:
        users = [row['user_id'] for row in db.execute('''SELECT c.user_id FROM analysis_user_config c
            LEFT JOIN analysis_user_activity a ON a.user_id=c.user_id
            WHERE json_extract(c.data,'$.enabled')=1 ORDER BY COALESCE(a.last_run_at,''),c.user_id''')]
    for user_id in users:
        if len(processed) >= limit:
            break
        settings = controls.effective(base, user_id)
        if not settings.analysis_enabled or not service.configured(settings):
            continue
        with connect(base.database_path) as db:
            pending = [row['id'] for row in db.execute('''SELECT j.id FROM paper_analysis_jobs j JOIN analysis_job_owners o ON o.job_id=j.id
                WHERE o.user_id=? AND o.visibility='personal' AND j.status IN ('queued','budget_wait') ORDER BY j.created_at,j.id''', (user_id,))]
        if not pending:
            pending = automatic.enqueue_due(settings, limit=1)
        for job_id in pending[:1]:
            # Re-read the switch just before dispatch, independently of drafts.
            latest = controls.effective(base, user_id)
            if latest.analysis_enabled and automatic.run_queued(latest, job_id):
                processed.append(job_id)
        with connect(base.database_path) as db:
            db.execute('INSERT INTO analysis_user_activity VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET last_run_at=excluded.last_run_at', (user_id, service.stamp()))
    return processed


def process_tick(base):
    return process_pending(base)


def personal_reading(base, user_id, paper_id, language):
    """Read-only owner projection; a pending replacement keeps its last success."""
    settings = controls.effective(base, user_id)
    with connect(base.database_path) as db:
        paper = local_materials.raw_paper(db, paper_id, user_id)
        is_upload = local_papers.is_local_id(paper['id'])
        owned = [row for kind, row in _rows(db, user_id, 'personal') if row['paper_id'] == paper['id']]
        rows = [row for row in owned if 'result' in row.keys()]
        rows.sort(key=lambda row: (row['created_at'], row['id']), reverse=True)
        try:
            material = None if is_upload else materials.select(settings, paper)
        except HTTPException:
            material = None
        if is_upload:
            current = [row for row in rows if local_materials.matches(paper, json.loads(row['material']))]
        else:
            current = [row for row in rows if material and automatic.material_identity(json.loads(row['material'])) == automatic.material_identity(material)]
        completed = next((row for row in current if row['status'] == 'completed' and row['result']), None)
        chosen = completed or next(iter(current), None)
        if chosen:
            job = automatic.localized_job(chosen, language, True)
            return {'status': job['status'], 'analysis': job, 'material_metadata': json.loads(chosen['data']).get('material_metadata')}
        preparing = next(iter(sorted((row for row in owned if 'result' not in row.keys()),
                                    key=lambda row: (row['created_at'], row['id']), reverse=True)), None)
        if preparing:
            status = 'running' if preparing['status'] == 'preparing' else preparing['status']
            metadata = material.get('metadata') if material else None
            data = json.loads(preparing['data'])
            scope = material['scope'] if material else data.get('material_scope') or 'abstract'
            return {'status': status, 'material_metadata': metadata,
                    'analysis': {'id': preparing['id'], 'paper_id': paper['id'], 'language': language,
                                 'status': status, 'material_scope': scope,
                                 'material_metadata': metadata, 'material_is_excerpt': False,
                                 'model': data.get('model'), 'result': None, 'stale': False,
                                 'created_at': preparing['created_at'], 'updated_at': preparing['updated_at'],
                                 'error_code': preparing['error_code'],
                                 'analysis_stage': 'preparing_material' if status in {'queued', 'running', 'budget_wait'} else 'generation_failed',
                                 'api_progress': {'completed': 0, 'total': 1}}}
        if is_upload:
            return {'status': 'not_analyzed' if service.configured(settings) else 'not_configured', 'analysis': None}
    return None
