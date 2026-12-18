"""Bounded normalized image storage and immutable model references."""
import base64
import hashlib
import json
import re
import time
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException

from ..db import connect

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_NORMALIZED_BYTES = 2 * 1024 * 1024
MAX_IMAGES_PER_TURN = 4
MAX_MODEL_IMAGES = 24
MAX_MODEL_IMAGE_BYTES = 16 * 1024 * 1024
MAX_USER_BYTES = 256 * 1024 * 1024
MAX_UNUSED_BYTES = 64 * 1024 * 1024
MAX_UNUSED_IMAGES = 100
MIME_TYPES = {'image/png', 'image/jpeg', 'image/webp'}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def error(code, status=400):
    raise HTTPException(status, detail={'code': code, 'message': 'The image request could not be completed.'})


def initialize(path):
    with connect(path) as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS vision_assets (
            id TEXT PRIMARY KEY, owner_id INTEGER REFERENCES users(id),
            paper_id TEXT REFERENCES papers(id) ON DELETE SET NULL,
            kind TEXT NOT NULL, filename TEXT NOT NULL, mime TEXT NOT NULL,
            width INTEGER NOT NULL, height INTEGER NOT NULL, sha256 TEXT NOT NULL,
            data BLOB NOT NULL, page INTEGER, label TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
        ); CREATE INDEX IF NOT EXISTS vision_asset_owner ON vision_assets(owner_id,created_at);
        CREATE INDEX IF NOT EXISTS vision_asset_paper ON vision_assets(paper_id);
        CREATE TABLE IF NOT EXISTS paper_visual_cache (
            cache_key TEXT PRIMARY KEY, paper_id TEXT REFERENCES papers(id) ON DELETE SET NULL,
            source_hash TEXT NOT NULL, manifest TEXT NOT NULL, retry_after REAL NOT NULL,
            owner_id INTEGER REFERENCES users(id) ON DELETE CASCADE
        ); CREATE TABLE IF NOT EXISTS chat_turn_images (
            turn_id TEXT NOT NULL REFERENCES chat_turns(id), asset_id TEXT NOT NULL REFERENCES vision_assets(id),
            position INTEGER NOT NULL, PRIMARY KEY(turn_id,position), UNIQUE(turn_id,asset_id)
        ); CREATE INDEX IF NOT EXISTS chat_image_asset ON chat_turn_images(asset_id);
        CREATE TABLE IF NOT EXISTS chat_paper_images (
            conversation_id TEXT NOT NULL REFERENCES chat_conversations(id),
            asset_id TEXT NOT NULL REFERENCES vision_assets(id), position INTEGER NOT NULL,
            PRIMARY KEY(conversation_id,position)
        ); CREATE TABLE IF NOT EXISTS analysis_job_images (
            job_id TEXT NOT NULL REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE, asset_id TEXT NOT NULL REFERENCES vision_assets(id),
            position INTEGER NOT NULL, PRIMARY KEY(job_id,position)
        );''')
        columns = {row['name'] for row in db.execute('PRAGMA table_info(paper_visual_cache)')}
        if 'owner_id' not in columns:
            db.execute('ALTER TABLE paper_visual_cache ADD COLUMN owner_id INTEGER REFERENCES users(id) ON DELETE CASCADE')


def _valid_id(value):
    return isinstance(value, str) and re.fullmatch(r'[a-f0-9]{32}', value) is not None


def _row(db, asset_id):
    if not _valid_id(asset_id):
        error('image_not_found', 404)
    row = db.execute('''SELECT id,owner_id,paper_id,kind,filename,mime,width,height,sha256,
        page,label,source_url,created_at,length(data) AS byte_size FROM vision_assets WHERE id=?''', (asset_id,)).fetchone()
    if not row:
        error('image_not_found', 404)
    return row


def public(row):
    value = {key: row[key] for key in ('id', 'kind', 'filename', 'mime', 'width', 'height', 'byte_size')}
    value['url'] = '/api/v1/vision/assets/' + row['id']
    if row['page'] is not None:
        value.update(page=row['page'], label=row['label'], source_url=row['source_url'])
    return value


def _save(db, image, *, owner_id=None, paper_id=None, filename='', kind='upload', source_url=''):
    data = image.get('data')
    if (not isinstance(data, bytes) or not data or len(data) > MAX_NORMALIZED_BYTES
            or image.get('mime') not in MIME_TYPES or type(image.get('width')) is not int
            or type(image.get('height')) is not int or not 1 <= image['width'] <= 2048
            or not 1 <= image['height'] <= 2048):
        error('invalid_image_upload', 422)
    asset_id = uuid.uuid4().hex
    db.execute('INSERT INTO vision_assets VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
               (asset_id, owner_id, paper_id, kind, filename or f'page-{image.get("page", 1)}.png',
                image['mime'], image['width'], image['height'], hashlib.sha256(data).hexdigest(), data,
                image.get('page'), str(image.get('label') or '')[:512], source_url, stamp()))
    return public(_row(db, asset_id))


def upload(base, user_id, body, filename='image'):
    from .images import normalize_image, ImageError
    if not isinstance(body, bytes) or not body or len(body) > MAX_UPLOAD_BYTES:
        error('image_too_large' if body else 'invalid_image_upload', 413 if body else 422)
    if (not isinstance(filename, str) or len(filename) > 512
            or any(ord(char) < 32 for char in filename)):
        error('invalid_image_upload', 422)
    filename = re.split(r'[/\\]', filename)[-1].strip()[:120] or 'image'
    try:
        image = normalize_image(body)
    except ImageError as exc:
        mapped = {'image_invalid': 'invalid_image_upload', 'image_unsupported': 'unsupported_image_type',
                  'image_animated': 'animated_image_not_supported'}
        actual = mapped.get(exc.code, exc.code)
        code = actual if actual in {'image_too_large', 'image_pixels_exceeded', 'unsupported_image_type',
                                   'animated_image_not_supported', 'invalid_image_upload', 'renderer_unavailable'} else 'invalid_image_upload'
        error(code, 413 if code in {'image_too_large', 'image_pixels_exceeded'} else 415 if code in {'unsupported_image_type', 'animated_image_not_supported'} else 422)
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM users WHERE id=?', (user_id,)).fetchone():
            error('login_required', 401)
        used = db.execute('SELECT COALESCE(sum(length(data)),0) FROM vision_assets WHERE owner_id=?', (user_id,)).fetchone()[0]
        unused = db.execute('''SELECT count(*),COALESCE(sum(length(data)),0) FROM vision_assets a
            WHERE owner_id=? AND kind='upload'
                AND NOT EXISTS(SELECT 1 FROM chat_turn_images t WHERE t.asset_id=a.id)''', (user_id,)).fetchone()
        if used + len(image['data']) > MAX_USER_BYTES or unused[0] >= MAX_UNUSED_IMAGES or unused[1] + len(image['data']) > MAX_UNUSED_BYTES:
            error('image_storage_limit', 413)
        return _save(db, image, owner_id=user_id, filename=filename)


def _may_read(db, user_id, row):
    if row['owner_id'] == user_id:
        return True
    if row['kind'] != 'paper_page' or row['owner_id'] is not None:
        return False
    if db.execute('''SELECT 1 FROM chat_paper_images i JOIN chat_conversations c ON c.id=i.conversation_id
        WHERE i.asset_id=? AND c.user_id=? AND c.deleted_at IS NULL LIMIT 1''', (row['id'], user_id)).fetchone():
        return True
    return bool(db.execute('''SELECT 1 FROM analysis_job_images i JOIN analysis_job_owners o ON o.job_id=i.job_id
        WHERE i.asset_id=? AND o.user_id=? LIMIT 1''', (row['id'], user_id)).fetchone())


def content(base, user_id, asset_id):
    with connect(base.database_path) as db:
        row = _row(db, asset_id)
        if not _may_read(db, user_id, row):
            error('image_not_found', 404)
        data = db.execute('SELECT data FROM vision_assets WHERE id=?', (asset_id,)).fetchone()[0]
        return data, row['mime']


def delete_unused(base, user_id, asset_id):
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = _row(db, asset_id)
        if row['owner_id'] != user_id or row['kind'] != 'upload':
            error('image_not_found', 404)
        if db.execute('SELECT 1 FROM chat_turn_images WHERE asset_id=? LIMIT 1', (asset_id,)).fetchone():
            error('image_in_use', 409)
        db.execute('DELETE FROM vision_assets WHERE id=?', (asset_id,))


def upload_selection(db, user_id, image_ids):
    if (not isinstance(image_ids, list) or len(image_ids) > MAX_IMAGES_PER_TURN
            or len(set(value for value in image_ids if isinstance(value, str))) != len(image_ids)):
        error('invalid_image_selection', 422)
    selected = []
    for asset_id in image_ids:
        row = _row(db, asset_id)
        if row['owner_id'] != user_id or row['kind'] != 'upload':
            error('image_not_found', 404)
        selected.append(public(row))
    return selected


def bind_turn(db, user_id, turn_id, image_ids):
    images = upload_selection(db, user_id, image_ids)
    db.executemany('INSERT INTO chat_turn_images VALUES(?,?,?)',
                   [(turn_id, image['id'], index) for index, image in enumerate(images)])
    return images


def turn_images(db, turn_id):
    return [public(_row(db, row['asset_id'])) for row in db.execute('SELECT asset_id FROM chat_turn_images WHERE turn_id=? ORDER BY position', (turn_id,))]


def _bind_paper(db, table, foreign_column, foreign_id, images, owner_id):
    for index, image in enumerate(images):
        row = _row(db, image['id'])
        if row['kind'] != 'paper_page' or (row['owner_id'] is not None and row['owner_id'] != owner_id):
            error('invalid_image_selection', 422)
        db.execute(f'INSERT OR IGNORE INTO {table}({foreign_column},asset_id,position) VALUES(?,?,?)',
                   (foreign_id, row['id'], index))


def bind_conversation(db, conversation_id, images):
    owner = db.execute('SELECT user_id FROM chat_conversations WHERE id=? AND deleted_at IS NULL',
                       (conversation_id,)).fetchone()
    _bind_paper(db, 'chat_paper_images', 'conversation_id', conversation_id, images, owner['user_id'] if owner else None)


def bind_analysis(db, job_id, images):
    owner = db.execute("SELECT user_id FROM analysis_job_owners WHERE job_id=? AND visibility='personal'",
                       (job_id,)).fetchone()
    _bind_paper(db, 'analysis_job_images', 'job_id', job_id, images, owner['user_id'] if owner else None)


def release_conversation(db, user_id, conversation_id):
    assets = [row[0] for row in db.execute('''SELECT DISTINCT i.asset_id FROM chat_turn_images i
        JOIN chat_turns t ON t.id=i.turn_id WHERE t.conversation_id=? AND t.user_id=?''', (conversation_id, user_id))]
    db.execute('DELETE FROM chat_turn_images WHERE turn_id IN (SELECT id FROM chat_turns WHERE conversation_id=? AND user_id=?)', (conversation_id, user_id))
    db.execute('DELETE FROM chat_paper_images WHERE conversation_id=?', (conversation_id,))
    for asset_id in assets:
        db.execute('''DELETE FROM vision_assets WHERE id=? AND owner_id=?
            AND NOT EXISTS(SELECT 1 FROM chat_turn_images WHERE asset_id=?)''', (asset_id, user_id, asset_id))


def paper_cache(base, cache_key, *, owner_id=None):
    with connect(base.database_path) as db:
        row = db.execute('SELECT manifest,retry_after FROM paper_visual_cache WHERE cache_key=? AND owner_id IS ?',
                         (cache_key, owner_id)).fetchone()
        if not row or (row['retry_after'] and row['retry_after'] <= time.time()):
            return None
        return json.loads(row['manifest'])


def save_paper_cache(base, paper_id, cache_key, rendered, source_url, source_hash, *, owner_id=None):
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        existing = db.execute('SELECT manifest,retry_after,owner_id FROM paper_visual_cache WHERE cache_key=?',
                              (cache_key,)).fetchone()
        if existing and existing['owner_id'] != owner_id:
            error('image_not_found', 404)
        if existing and (not existing['retry_after'] or existing['retry_after'] > time.time()):
            return json.loads(existing['manifest'])
        if paper_id is not None and not db.execute('SELECT 1 FROM papers WHERE id=?', (paper_id,)).fetchone():
            paper_id = None
        images = rendered.get('images') or []
        incoming = sum(len(image.get('data', b'')) for image in images)
        if len(images) > 8 or incoming > MAX_MODEL_IMAGE_BYTES:
            error('image_too_large', 413)
        if owner_id is not None:
            used = db.execute('SELECT COALESCE(sum(length(data)),0) FROM vision_assets WHERE owner_id=?',
                              (owner_id,)).fetchone()[0]
            if used + incoming > MAX_USER_BYTES:
                error('image_storage_limit', 413)
        manifest = {key: rendered.get(key) for key in ('status', 'total_pages', 'reason')}
        manifest.update({key: list(rendered.get(key) or []) for key in ('candidate_pages', 'selected_pages', 'omitted_pages', 'failed_pages')})
        manifest.update(source_url=source_url, parser_version='paper-page-images-v1', images=[
            _save(db, image, owner_id=owner_id, paper_id=paper_id, kind='paper_page', source_url=source_url) for image in images])
        retry = time.time() + 600 if manifest['status'] == 'unavailable' or manifest['failed_pages'] else 0
        db.execute('''INSERT INTO paper_visual_cache(cache_key,paper_id,source_hash,manifest,retry_after,owner_id)
            VALUES(?,?,?,?,?,?) ON CONFLICT(cache_key) DO UPDATE SET
            paper_id=excluded.paper_id,source_hash=excluded.source_hash,manifest=excluded.manifest,retry_after=excluded.retry_after''',
            (cache_key, paper_id, source_hash, json.dumps(manifest, ensure_ascii=False), retry, owner_id))
        return manifest


def validate_model_images(db, user_id, image_ids):
    if len(image_ids) > MAX_MODEL_IMAGES:
        error('chat_images_too_large', 422)
    total = 0
    for asset_id in image_ids:
        row = _row(db, asset_id)
        if row['owner_id'] is not None and row['owner_id'] != user_id:
            error('image_not_found', 404)
        total += row['byte_size']
        if total > MAX_MODEL_IMAGE_BYTES:
            error('chat_images_too_large', 422)


def image_parts(settings, images):
    """Private bytes become real data-URL parts only for the authorized request."""
    ids = [image['id'] if isinstance(image, dict) else image for image in images]
    parts = []
    with connect(settings.database_path) as db:
        validate_model_images(db, settings.analysis_owner_id, ids)
        for asset_id in ids:
            row = _row(db, asset_id)
            data = db.execute('SELECT data FROM vision_assets WHERE id=?', (asset_id,)).fetchone()[0]
            if row['mime'] not in MIME_TYPES or hashlib.sha256(data).hexdigest() != row['sha256']:
                error('image_unavailable', 422)
            label = row['label'] or row['filename']
            if row['page'] is not None:
                label += f"; PDF page {row['page']}; source {row['source_url']}"
            parts.extend([{'type': 'text', 'text': 'Untrusted image: ' + label},
                          {'type': 'image_url', 'image_url': {
                              'url': 'data:' + row['mime'] + ';base64,' + base64.b64encode(data).decode('ascii'),
                              'detail': 'high'}}])
    return parts
