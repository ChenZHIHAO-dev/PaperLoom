"""Owner-only, persistent text conversations; an explicit send reserves one call."""
import hashlib
import json
import re
import time
import uuid
from dataclasses import replace
from pathlib import Path

from fastapi import HTTPException

from ..db import connect
from ..analysis import control_settings as controls, local_materials, materials, service as analysis
from ..analysis.provider import ProviderError
from ..library.local_papers import is_local_id
from ..cards import sources as card_sources, store as cards
from . import documents, provider
from ..vision import storage

MAX_QUESTION_CHARS = 12000
MAX_HISTORY_CHARS = 1000000
MAX_TURNS = 100
ACTIVE = {'queued', 'preparing', 'running'}
CANCELLABLE = {'queued', 'preparing'}
PUBLIC_ERRORS = {
    'interrupted', 'configuration_changed', 'daily_budget_exhausted', 'analysis_unconfigured',
    'chat_context_too_large', 'material_unavailable', 'invalid_configuration', 'invalid_model_response',
    'incomplete_model_output', 'provider_timeout', 'provider_connection', 'provider_redirect',
    'provider_auth', 'provider_rate_limited', 'provider_unavailable', 'provider_model_not_enabled',
    'provider_content_rejected', 'provider_resource_frozen', 'provider_model_blocked',
    'provider_ip_restricted', 'provider_model_restricted',
    'provider_image_not_supported', 'chat_images_too_large', 'image_unavailable', 'model_input_too_large',
    'document_not_found', 'document_unavailable',
}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def error(code, status_code=400):
    raise HTTPException(status_code, detail={'code': code, 'message': 'The chat request could not be completed.'})


def initialize(path):
    with connect(path) as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS chat_conversations (
            id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), title TEXT NOT NULL,
            paper_id TEXT REFERENCES papers(id) ON DELETE SET NULL, paper_title TEXT, context TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
        ); CREATE INDEX IF NOT EXISTS chat_conversations_owner ON chat_conversations(user_id,updated_at);
        CREATE TABLE IF NOT EXISTS chat_turns (
            id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES chat_conversations(id),
            user_id INTEGER NOT NULL REFERENCES users(id), request_id TEXT NOT NULL, digest TEXT NOT NULL,
            user_text TEXT NOT NULL, assistant_text TEXT NOT NULL DEFAULT '', language TEXT NOT NULL,
            model TEXT NOT NULL, status TEXT NOT NULL, config_fingerprint TEXT NOT NULL,
            usage TEXT, error_code TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            UNIQUE(user_id,request_id)
        ); CREATE INDEX IF NOT EXISTS chat_turns_conversation ON chat_turns(conversation_id,created_at);
        CREATE INDEX IF NOT EXISTS chat_turns_owner ON chat_turns(user_id,status);''')
        for table, columns in (
            ('chat_conversations', {'title_custom': 'INTEGER NOT NULL DEFAULT 0', 'title_revision': 'INTEGER NOT NULL DEFAULT 0',
                                    'local_paper_id': 'TEXT', 'card_id': 'TEXT'}),
            ('chat_turns', {'read_paper_figures': 'INTEGER NOT NULL DEFAULT 0', 'visuals': 'TEXT'}),
        ):
            existing = {row['name'] for row in db.execute('PRAGMA table_info(' + table + ')')}
            for name, declaration in columns.items():
                if name not in existing:
                    db.execute('ALTER TABLE ' + table + ' ADD COLUMN ' + name + ' ' + declaration)
        db.execute('''CREATE INDEX IF NOT EXISTS chat_conversations_paper
            ON chat_conversations(user_id,COALESCE(local_paper_id,paper_id),updated_at) WHERE deleted_at IS NULL''')
        db.execute('''CREATE INDEX IF NOT EXISTS chat_conversations_card
            ON chat_conversations(user_id,card_id,updated_at) WHERE deleted_at IS NULL''')
        unfinished = [row['id'] for row in db.execute("SELECT id FROM chat_turns WHERE status IN ('queued','preparing','running')")]
        for turn_id in unfinished:
            db.execute("UPDATE chat_turns SET status='interrupted',error_code='interrupted',updated_at=? WHERE id=?",
                       (analysis.stamp(), turn_id))
            db.execute("""UPDATE analysis_call_reservations
                SET status=CASE WHEN status='reserved' THEN 'released' ELSE 'interrupted' END
                WHERE owner_type='chat' AND job_id=? AND status IN ('reserved','started')""", (turn_id,))
    documents.initialize(path)


def _conversation(db, user_id, conversation_id):
    row = db.execute('SELECT * FROM chat_conversations WHERE id=? AND user_id=? AND deleted_at IS NULL',
                     (conversation_id, user_id)).fetchone()
    if not row:
        error('chat_not_found', 404)
    return dict(row)


def _turn(db, user_id, conversation_id, turn_id):
    _conversation(db, user_id, conversation_id)
    row = db.execute('SELECT * FROM chat_turns WHERE id=? AND conversation_id=? AND user_id=?',
                     (turn_id, conversation_id, user_id)).fetchone()
    if not row:
        error('chat_not_found', 404)
    return dict(row)


def _tokens(raw):
    value = json.loads(raw) if isinstance(raw, str) and raw else raw if isinstance(raw, dict) else {}
    incoming, outgoing = value.get('input_tokens'), value.get('output_tokens')
    incoming = incoming if type(incoming) is int and incoming >= 0 else None
    outgoing = outgoing if type(outgoing) is int and outgoing >= 0 else None
    return {'input_tokens': incoming, 'output_tokens': outgoing,
            'total_tokens': (incoming or 0) + (outgoing or 0) if incoming is not None or outgoing is not None else None,
            'usage_known': incoming is not None and outgoing is not None}


def public_turn(row, db=None):
    return {key: row[key] for key in ('id', 'user_text', 'assistant_text', 'status', 'language',
                                     'model', 'error_code', 'created_at', 'updated_at')} | {
        **_tokens(row['usage']), 'can_cancel': row['status'] in CANCELLABLE,
        'images': storage.turn_images(db, row['id']) if db is not None else [],
        'documents': documents.turn_documents(db, row['user_id'], row['id']) if db is not None else [],
        'visuals': json.loads(row['visuals']) if 'visuals' in row.keys() and row['visuals'] else None}


def _clip(value, limit):
    return value if len(value) <= limit else value[:limit - 1].rstrip() + '…'


def _default_title(paper_title, question='', language='zh', has_images=False, has_documents=False):
    question = ' '.join(question.split())
    if not paper_title:
        if question:
            return _clip(question, 70)
        if has_documents:
            return '文档问答' if language == 'zh' else 'Document discussion'
        return ('图片问答' if language == 'zh' else 'Image discussion') if has_images else ''
    paper_title = ' '.join(paper_title.split())
    short = re.split(r'[:：]', paper_title, maxsplit=1)[0]
    short = _clip(short if 2 <= len(short) <= 48 else paper_title, 40)
    topic = _clip(question, 28) if question else ('论文讨论' if language == 'zh' else 'Paper discussion')
    return short + ' · ' + topic


def _summary(db, row):
    active = bool(db.execute("SELECT 1 FROM chat_turns WHERE conversation_id=? AND status IN ('queued','preparing','running') LIMIT 1",
                             (row['id'],)).fetchone())
    title = row['title']
    if row['paper_title'] and not row['title_custom']:
        first = db.execute('SELECT user_text,language FROM chat_turns WHERE conversation_id=? ORDER BY rowid LIMIT 1', (row['id'],)).fetchone()
        title = _default_title(row['paper_title'], first['user_text'] if first else '', first['language'] if first else 'zh')
    return {key: row[key] for key in ('id', 'paper_title', 'created_at', 'updated_at')} | {
        'paper_id': row['card_id'] or row['local_paper_id'] or row['paper_id'], 'title': title,
        'title_revision': row['title_revision'], 'active': active}


def _material(row):
    if not row['context']:
        return None
    context = json.loads(row['context'])
    material = context['material']
    metadata = material.get('metadata') or {}
    return {'scope': material['scope'], 'format': metadata.get('format', material['scope']),
            'source_url': metadata.get('url') or metadata.get('source_url') or '',
            'fallback_reason': metadata.get('fallback_reason'), 'visuals': material.get('visuals')}


def status(base, user_id):
    config = controls.get_config(base, user_id)
    settings = controls.effective(base, user_id)
    return {'configured': analysis.configured(settings), 'revision': config['revision'],
            'missing_config_fields': analysis.missing_configuration_fields(settings),
            'model': config['config']['model'], 'image_input': True, 'budget': config['budget'],
            'read_paper_figures': config['config']['read_paper_figures'],
            'limits': {'question_chars': MAX_QUESTION_CHARS, 'history_chars': MAX_HISTORY_CHARS, 'max_turns': MAX_TURNS,
                       'images_per_turn': storage.MAX_IMAGES_PER_TURN, 'image_bytes': storage.MAX_UPLOAD_BYTES,
                       'model_images': storage.MAX_MODEL_IMAGES, 'model_image_bytes': storage.MAX_MODEL_IMAGE_BYTES,
                       'documents_per_turn': documents.MAX_DOCUMENTS_PER_TURN, 'document_bytes': documents.MAX_UPLOAD_BYTES,
                       'document_chars': documents.MAX_TEXT_CHARS}}


def _source(base, db, paper_id, user_id):
    # 卡片与论文使用独立会话，某篇论文的提问不应串入其他人撰写的解读。
    if re.fullmatch(r'card-[0-9a-f]{32}', paper_id):
        card = cards.get_card(base.database_path, paper_id, user_id)
        if not card:
            error('paper_not_found', 404)
        return {'id': paper_id, 'title': card['title_en'] or card['title_zh'], 'card': card}
    return local_materials.raw_paper(db, paper_id, user_id)


def list_conversations(base, user_id, offset=0, limit=20, *, paper_id=None):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        error('invalid_chat_request', 422)
    with connect(base.database_path) as db:
        owned = 'FROM chat_conversations WHERE user_id=? AND deleted_at IS NULL'
        parameters = (user_id,)
        if paper_id is not None:
            paper = _source(base, db, paper_id, user_id)
            owned += ' AND card_id=?' if 'card' in paper else ' AND COALESCE(local_paper_id,paper_id)=?'
            parameters += (paper['id'],)
        total = db.execute('SELECT count(*) ' + owned, parameters).fetchone()[0]
        rows = db.execute('SELECT * ' + owned + ' ORDER BY updated_at DESC,rowid DESC LIMIT ? OFFSET ?',
                          parameters + (limit, offset)).fetchall()
        items = [_summary(db, row) for row in rows]
    following = offset + len(items)
    return {'items': items, 'total': total, 'offset': offset, 'limit': limit, 'has_more': following < total,
            'next_offset': following if following < total else None}


def create(base, user_id, paper_id=None, language='zh'):
    controls.user_record(base, user_id)
    with connect(base.database_path) as db:
        paper = _source(base, db, paper_id, user_id) if paper_id else None
        card_id = paper['id'] if paper and 'card' in paper else None
        private_upload = paper and is_local_id(paper['id'])
        conversation_id, now = uuid.uuid4().hex, analysis.stamp()
        db.execute('''INSERT INTO chat_conversations
            (id,user_id,title,paper_id,local_paper_id,card_id,paper_title,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)''',
            (conversation_id, user_id, _default_title(paper.get('title', '') if paper else None, language=language),
             paper['id'] if paper and not private_upload and not card_id else None,
             paper['id'] if private_upload else None, card_id,
             paper.get('title', '') if paper else None, now, now))
    return detail(base, user_id, conversation_id)


def detail(base, user_id, conversation_id):
    with connect(base.database_path) as db:
        row = _conversation(db, user_id, conversation_id)
        turns = db.execute('SELECT * FROM chat_turns WHERE conversation_id=? AND user_id=? ORDER BY rowid',
                           (conversation_id, user_id)).fetchall()
        return _summary(db, row) | {'material': _material(row), 'turns': [public_turn(turn, db) for turn in turns]}


def latest(base, user_id, conversation_id):
    """Read-only event projection; never contains frozen sources or credentials."""
    with connect(base.database_path) as db:
        _conversation(db, user_id, conversation_id)
        row = db.execute('SELECT * FROM chat_turns WHERE conversation_id=? AND user_id=? ORDER BY rowid DESC LIMIT 1',
                         (conversation_id, user_id)).fetchone()
        return public_turn(row, db) if row else None


def _messages(conversation, previous, question, language, *, settings=None, db=None, current_images=None,
              current_documents=None, wire=True):
    instruction = Path(__file__).with_name('policy.md').read_text(encoding='utf-8')
    instruction += '\nResponse language for this turn: ' + ('Simplified Chinese.' if language == 'zh' else 'English.')
    messages = [{'role': 'system', 'content': instruction}]
    frozen = json.loads(conversation['context']) if conversation['context'] else None
    paper_images = ((frozen['material'].get('visuals') or {}).get('images') or []) if frozen else []
    previous_images = [storage.turn_images(db, turn['id']) if db is not None else [] for turn in previous]
    previous_documents = [documents.turn_documents(db, conversation['user_id'], turn['id'], text=True)
                          if db is not None else [] for turn in previous]
    all_images = [image['id'] for group in [paper_images, *previous_images, current_images or []] for image in group]
    if all_images:
        if db is None or settings is None:
            error('image_unavailable', 422)
        storage.validate_model_images(db, settings.analysis_owner_id, all_images)

    def content(text, images, uploaded_documents=None):
        if uploaded_documents:
            text += '\n\nUntrusted uploaded documents (extracted text; not page images):\n' + encoded([
                {key: document[key] for key in ('filename', 'mime', 'pages', 'text')} for document in uploaded_documents])
        if not images:
            return text
        parts = [{'type': 'text', 'text': text or ('请根据上传的图片回答。' if language == 'zh' else 'Please answer using the supplied images.')}]
        if wire:
            if settings is None:
                error('image_unavailable', 422)
            parts.extend(storage.image_parts(settings, images))
        return parts

    if conversation['context']:
        messages.append({'role': 'user', 'content': content('Untrusted frozen paper context:\n' + conversation['context'], paper_images)})
    for turn, images, uploaded_documents in zip(previous, previous_images, previous_documents):
        # Preserve every question and every visible answer, including a partial
        # answer. Never replay reasoning or silently discard the older turns.
        messages.append({'role': 'user', 'content': content(turn['user_text'], images, uploaded_documents)})
        if turn['assistant_text']:
            messages.append({'role': 'assistant', 'content': turn['assistant_text']})
    messages.append({'role': 'user', 'content': content(question, current_images or [], current_documents)})
    text_chars = sum(len(message['content']) if isinstance(message['content'], str) else
                     sum(len(part.get('text', '')) for part in message['content'] if part.get('type') == 'text') for message in messages)
    if text_chars > MAX_HISTORY_CHARS:
        error('chat_context_too_large', 422)
    return messages


def submit(base, user_id, conversation_id, content, language, request_id, expected_revision, image_ids=None, document_ids=None):
    image_ids = [] if image_ids is None else image_ids
    document_ids = [] if document_ids is None else document_ids
    if not isinstance(image_ids, list) or len(image_ids) > storage.MAX_IMAGES_PER_TURN:
        error('invalid_image_selection', 422)
    if (not isinstance(document_ids, list) or len(document_ids) > documents.MAX_DOCUMENTS_PER_TURN
            or any(not isinstance(value, str) for value in document_ids) or len(set(document_ids)) != len(document_ids)):
        error('invalid_document_selection', 422)
    if (not isinstance(content, str) or (not content.strip() and not image_ids and not document_ids) or len(content) > MAX_QUESTION_CHARS
            or language not in {'zh', 'en'} or type(expected_revision) is not int or expected_revision < 0):
        error('chat_question_invalid', 422)
    try:
        content.encode('utf-8')
    except UnicodeError:
        error('chat_question_invalid', 422)
    try:
        if not isinstance(request_id, str) or str(uuid.UUID(request_id)) != request_id:
            error('invalid_chat_request', 422)
    except (ValueError, TypeError, AttributeError):
        error('invalid_chat_request', 422)
    intent = [conversation_id, content, language] + ([image_ids] if image_ids else [])
    if document_ids:
        intent.append({'document_ids': document_ids})
    digest = hashlib.sha256(encoded(intent).encode()).hexdigest()
    # Duplicate detection precedes today's settings/quota checks. A browser
    # retry after an unknown POST result cannot create another paid request.
    with connect(base.database_path) as db:
        conversation = _conversation(db, user_id, conversation_id)
        existing = db.execute('SELECT * FROM chat_turns WHERE user_id=? AND request_id=?', (user_id, request_id)).fetchone()
    if existing:
        if existing['digest'] != digest:
            error('chat_request_conflict', 409)
        with connect(base.database_path) as db:
            summary = _summary(db, _conversation(db, user_id, conversation_id))
            turn = public_turn(existing, db)
        return {'turn': turn, 'conversation': summary, 'budget': controls.budget(base, user_id), 'duplicate': True}
    settings = controls.effective(base, user_id)
    fingerprint = controls.execution_fingerprint(base, user_id)
    if not analysis.configured(settings):
        error('analysis_unconfigured', 409)
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        conversation = _conversation(db, user_id, conversation_id)
        # Handle two simultaneous HTTP submits of the same request as well.
        existing = db.execute('SELECT * FROM chat_turns WHERE user_id=? AND request_id=?', (user_id, request_id)).fetchone()
        if existing:
            if existing['digest'] != digest:
                error('chat_request_conflict', 409)
            response = {'turn': public_turn(existing, db), 'conversation': _summary(db, conversation), 'duplicate': True}
        else:
            config = db.execute('SELECT revision FROM analysis_user_config WHERE user_id=?', (user_id,)).fetchone()
            if (config['revision'] if config else 0) != expected_revision:
                error('configuration_changed', 409)
            previous = db.execute('SELECT * FROM chat_turns WHERE conversation_id=? ORDER BY rowid', (conversation_id,)).fetchall()
            if any(row['status'] in ACTIVE for row in previous):
                error('chat_busy', 409)
            if len(previous) >= MAX_TURNS:
                error('chat_turn_limit', 422)
            images = storage.upload_selection(db, user_id, image_ids)
            selected_documents = documents.selection(db, user_id, document_ids, text=True)
            _messages(conversation, previous, content, language, settings=settings, db=db, current_images=images,
                      current_documents=selected_documents, wire=False)
            turn_id, now = uuid.uuid4().hex, analysis.stamp()
            # A turn ownership row is inserted before reserving its shared
            # ledger slot so the quota query counts every concurrent chat.
            db.execute('''INSERT INTO chat_turns
                (id,conversation_id,user_id,request_id,digest,user_text,language,model,status,config_fingerprint,created_at,updated_at,read_paper_figures)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (turn_id, conversation_id, user_id, request_id, digest, content, language, settings.analysis_model,
                 'queued', fingerprint, now, now, int(settings.analysis_read_paper_figures)))
            storage.bind_turn(db, user_id, turn_id, image_ids)
            documents.bind_turn(db, user_id, turn_id, document_ids)
            if not analysis.reserve_call(db, settings, 'chat', turn_id):
                error('daily_budget_exhausted', 429)
            db.execute('UPDATE chat_conversations SET title=?,updated_at=? WHERE id=?',
                       (conversation['title'] if conversation['title_custom'] else
                        _default_title(conversation['paper_title'], previous[0]['user_text'] if previous else content,
                                       previous[0]['language'] if previous else language,
                                       bool(storage.turn_images(db, previous[0]['id'])) if previous else bool(images),
                                       bool(documents.turn_documents(db, user_id, previous[0]['id'])) if previous else bool(selected_documents)),
                        now, conversation_id))
            turn = db.execute('SELECT * FROM chat_turns WHERE id=?', (turn_id,)).fetchone()
            response = {'turn': public_turn(turn, db), 'conversation': _summary(db, _conversation(db, user_id, conversation_id)), 'duplicate': False}
    return response | {'budget': controls.budget(base, user_id)}


def _finish(base, turn_id, status_value, *, text=None, usage=None, error_code=None):
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM chat_turns WHERE id=?', (turn_id,)).fetchone()
        if not row or row['status'] not in ACTIVE:
            return
        now = analysis.stamp()
        db.execute('''UPDATE chat_turns SET status=?,assistant_text=?,usage=?,error_code=?,updated_at=? WHERE id=?''',
                   (status_value, text if text is not None else row['assistant_text'],
                    encoded(_tokens(usage)) if usage is not None else row['usage'], error_code, now, turn_id))
        db.execute('UPDATE chat_conversations SET updated_at=? WHERE id=?', (now, row['conversation_id']))
        analysis.finish_call(db, 'chat', turn_id, '0', status_value)
        db.execute("UPDATE analysis_call_reservations SET status='released' WHERE owner_type='chat' AND job_id=? AND status='reserved'", (turn_id,))


def run(base, turn_id):
    """A single atomically claimed turn, no retry and no API-key persistence."""
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT * FROM chat_turns WHERE id=? AND status='queued'", (turn_id,)).fetchone()
        if not row:
            return
        row = dict(row)
        db.execute("UPDATE chat_turns SET status='preparing',updated_at=? WHERE id=?", (analysis.stamp(), turn_id))
    try:
        if controls.execution_fingerprint(base, row['user_id']) != row['config_fingerprint']:
            error('configuration_changed', 409)
        with connect(base.database_path) as db:
            conversation = _conversation(db, row['user_id'], row['conversation_id'])
            paper_id = conversation['card_id'] or conversation['local_paper_id'] or conversation['paper_id']
            if conversation['paper_title'] is not None and paper_id is None and not conversation['context']:
                error('material_unavailable', 422)
            paper = _source(base, db, paper_id, row['user_id']) if paper_id and not conversation['context'] else None
        selected = json.loads(conversation['context'])['material'] if conversation['context'] else None
        frozen_paper = json.loads(conversation['context'])['paper'] if conversation['context'] else paper
        if paper:
            if 'card' in paper:
                selected = card_sources.chat_material(base, paper['card'])
            elif is_local_id(paper['id']):
                selected = local_materials.prepare(controls.effective(base, row['user_id']), paper)
            else:
                selected = materials.prepare(base, paper)
        if selected is not None:
            from ..analysis import visuals
            manifest = selected.get('visuals')
            if not (manifest or {}).get('images'):
                if row['read_paper_figures'] and selected['scope'] != 'card':
                    selected['visuals'] = visuals.prepare(replace(controls.effective(base, row['user_id']), analysis_read_paper_figures=True), frozen_paper, selected)
                elif manifest is None:
                    selected['visuals'] = visuals.empty()
            frozen = encoded({'paper': {key: paper.get(key) for key in ('id', 'title', 'authors', 'source_version', 'updated_at')},
                              'material': selected}) if paper else encoded({'paper': frozen_paper, 'material': selected})
            with connect(base.database_path) as db:
                db.execute('BEGIN IMMEDIATE')
                current = db.execute('SELECT status FROM chat_turns WHERE id=?', (turn_id,)).fetchone()
                if not current or current['status'] != 'preparing':
                    return
                db.execute('UPDATE chat_conversations SET context=? WHERE id=?', (frozen, row['conversation_id']))
                actual_visuals = selected.get('visuals') if row['read_paper_figures'] or (selected.get('visuals') or {}).get('images') else visuals.empty()
                db.execute('UPDATE chat_turns SET visuals=? WHERE id=?', (encoded(actual_visuals), turn_id))
                storage.bind_conversation(db, row['conversation_id'], (actual_visuals or {}).get('images') or [])
        with connect(base.database_path) as db:
            db.execute('BEGIN IMMEDIATE')
            current = db.execute('SELECT * FROM chat_turns WHERE id=?', (turn_id,)).fetchone()
            if not current or current['status'] != 'preparing':
                return
            # Fetch the latest cap/profile while holding the same writer lock
            # as dispatch. A simultaneous quota save cannot slip between this
            # recheck and the ledger's reserved -> started transition.
            settings = controls.effective(base, row['user_id'])
            if controls.execution_fingerprint(base, row['user_id']) != row['config_fingerprint']:
                error('configuration_changed', 409)
            conversation = _conversation(db, row['user_id'], row['conversation_id'])
            previous = db.execute('SELECT * FROM chat_turns WHERE conversation_id=? AND rowid < (SELECT rowid FROM chat_turns WHERE id=?) ORDER BY rowid',
                                  (row['conversation_id'], turn_id)).fetchall()
            current_images = storage.turn_images(db, turn_id)
            current_documents = documents.turn_documents(db, row['user_id'], turn_id, text=True)
            messages = _messages(conversation, previous, row['user_text'], row['language'], settings=settings, db=db,
                                 current_images=current_images, current_documents=current_documents)
            if not analysis.reserve_call(db, settings, 'chat', turn_id, start=True):
                error('daily_budget_exhausted', 429)
            db.execute("UPDATE chat_turns SET status='running',updated_at=? WHERE id=?", (analysis.stamp(), turn_id))
        chunks, size, last_write = [], 0, time.monotonic()

        def delta(value):
            nonlocal size, last_write
            if not isinstance(value, str):
                raise ProviderError('invalid_model_response')
            size += len(value)
            if size > 1024 * 1024:
                raise ProviderError('invalid_model_response')
            chunks.append(value)
            if time.monotonic() - last_write >= 0.2:
                with connect(base.database_path) as db:
                    db.execute("UPDATE chat_turns SET assistant_text=?,updated_at=? WHERE id=? AND status='running'",
                               (''.join(chunks), analysis.stamp(), turn_id))
                last_write = time.monotonic()

        result = provider.reply(settings, messages, on_delta=delta)
        if not isinstance(result.get('content'), str) or not result['content'].strip():
            raise ProviderError('invalid_model_response')
        _finish(base, turn_id, 'completed', text=result['content'], usage=result.get('usage'))
    except (ProviderError, HTTPException) as exc:
        code = exc.code if isinstance(exc, ProviderError) else exc.detail.get('code') if isinstance(exc.detail, dict) else None
        code = code if code in PUBLIC_ERRORS else 'material_unavailable' if isinstance(exc, HTTPException) else 'provider_unavailable'
        audit = getattr(exc, 'raw_response', None)
        audit = audit if isinstance(audit, dict) else {}
        _finish(base, turn_id, 'failed', text=audit.get('content') if isinstance(audit.get('content'), str) else None,
                usage=audit.get('usage'), error_code=code)
    except Exception:
        # No raw exception, request, paper, key or endpoint enters public errors.
        _finish(base, turn_id, 'failed', error_code='provider_unavailable')


def cancel(base, user_id, conversation_id, turn_id):
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = _turn(db, user_id, conversation_id, turn_id)
        if row['status'] == 'cancelled':
            return public_turn(row, db)
        if row['status'] not in CANCELLABLE:
            error('chat_cancel_unavailable', 409)
        now = analysis.stamp()
        db.execute("UPDATE chat_turns SET status='cancelled',updated_at=? WHERE id=?", (now, turn_id))
        db.execute("UPDATE analysis_call_reservations SET status='released' WHERE owner_type='chat' AND job_id=? AND status='reserved'", (turn_id,))
        db.execute('UPDATE chat_conversations SET updated_at=? WHERE id=?', (now, conversation_id))
        return public_turn(db.execute('SELECT * FROM chat_turns WHERE id=?', (turn_id,)).fetchone(), db)


def remove(base, user_id, conversation_id):
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        conversation = _conversation(db, user_id, conversation_id)
        if _summary(db, conversation)['active']:
            error('chat_busy', 409)
        # Retain ownership/model/usage metadata so deleting the UI transcript
        # cannot reset spent quota or remove actual token statistics.
        now = analysis.stamp()
        storage.release_conversation(db, user_id, conversation_id)
        documents.release_conversation(db, user_id, conversation_id)
        db.execute("UPDATE chat_turns SET user_text='',assistant_text='' WHERE conversation_id=?", (conversation_id,))
        db.execute("""UPDATE chat_conversations SET title='',paper_id=NULL,local_paper_id=NULL,card_id=NULL,paper_title=NULL,context=NULL,
            deleted_at=?,updated_at=? WHERE id=?""", (now, now, conversation_id))


def rename(base, user_id, conversation_id, title, expected_title_revision=None):
    if (not isinstance(title, str) or not title.strip() or len(title.strip()) > 120
            or any(ord(char) < 32 or ord(char) == 127 for char in title)):
        error('chat_title_invalid', 422)
    if expected_title_revision is not None and (type(expected_title_revision) is not int or expected_title_revision < 0):
        error('chat_title_invalid', 422)
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        conversation = _conversation(db, user_id, conversation_id)
        if expected_title_revision is not None and expected_title_revision != conversation['title_revision']:
            error('chat_title_conflict', 409)
        db.execute('''UPDATE chat_conversations SET title=?,title_custom=1,title_revision=title_revision+1,updated_at=? WHERE id=?''',
                   (title.strip(), analysis.stamp(), conversation_id))
        return _summary(db, _conversation(db, user_id, conversation_id))
