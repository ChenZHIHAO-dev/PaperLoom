"""Server-side personal model configuration; secrets never enter a GET response."""
import hashlib
import ipaddress
import json
import secrets
from dataclasses import replace
from urllib.parse import urlsplit

from fastapi import HTTPException

from ..db import connect
from . import provider, service


def error(code, status=400):
    raise HTTPException(status, detail={'code': code, 'message': 'The analysis management request could not be completed.'})


def initialize(base):
    with connect(base.database_path) as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS analysis_user_config (
            user_id INTEGER PRIMARY KEY REFERENCES users(id), revision INTEGER NOT NULL,
            data TEXT NOT NULL, api_key TEXT, updated_at TEXT NOT NULL
        ); CREATE TABLE IF NOT EXISTS analysis_management_secret (
            id INTEGER PRIMARY KEY CHECK(id=1), secret TEXT NOT NULL
        );''')
        db.execute('INSERT OR IGNORE INTO analysis_management_secret VALUES(1,?)', (secrets.token_hex(32),))
    # The SQLite database already contains private notes/session data. Personal
    # provider credentials receive the same owner-only server storage boundary.
    for path in (base.database_path, base.database_path.with_name(base.database_path.name + '-wal'), base.database_path.with_name(base.database_path.name + '-shm')):
        if path.exists():
            path.chmod(0o600)


def user_record(base, user_id):
    with connect(base.database_path) as db:
        user = db.execute('SELECT id,username,role FROM users WHERE id=?', (user_id,)).fetchone()
        if not user:
            error('login_required', 401)
        row = db.execute('SELECT * FROM analysis_user_config WHERE user_id=?', (user_id,)).fetchone()
    return dict(user), row


def effective(base, user_id):
    user, row = user_record(base, user_id)
    data = json.loads(row['data']) if row else {}
    # Runtime has one source of truth. Legacy environment settings are migrated
    # explicitly once; no account inherits deployment credentials while reading.
    initial = dict(api_base_url='', model='', enabled=False, daily_requests=20,
                   thinking=None, json_mode='json_object', stream=True,
                   timeout_seconds=900, max_output_tokens=None,
                   output_token_parameter='max_completion_tokens', proxy_url='', read_paper_figures=True)
    initial.update(data)
    key = row['api_key'] if row and row['api_key'] is not None else ''
    return replace(base, analysis_owner_id=user_id, analysis_api_base_url=initial['api_base_url'],
                   analysis_model=initial['model'], analysis_api_key=key,
                   analysis_enabled=initial['enabled'], analysis_daily_requests=initial['daily_requests'],
                   analysis_thinking=initial['thinking'], analysis_json_mode=initial['json_mode'],
                   analysis_stream=initial['stream'], analysis_timeout_seconds=initial['timeout_seconds'],
                   analysis_max_output_tokens=initial['max_output_tokens'],
                   analysis_output_token_parameter=initial['output_token_parameter'],
                   analysis_proxy_url=initial['proxy_url'], analysis_read_paper_figures=initial['read_paper_figures'],
                   analysis_public_network_only=user['role'] != 'admin')


def budget(base, user_id):
    settings = effective(base, user_id)
    from . import ownership
    day = service.stamp()[:10]
    with connect(base.database_path) as db:
        rows = [row for row in ownership.reservations(db, user_id) if row['day'] == day and row['status'] != 'released']
    used = len(rows)
    return {'day': day, 'timezone': 'UTC', 'limit': settings.analysis_daily_requests,
            'used': used, 'reserved': sum(row['status'] == 'reserved' for row in rows),
            'in_flight': sum(row['status'] == 'started' for row in rows),
            'remaining': max(0, settings.analysis_daily_requests - used)}


def get_config(base, user_id):
    user, row = user_record(base, user_id)
    settings = effective(base, user_id)
    key_source = 'ui' if settings.analysis_api_key else 'none'
    return {'is_admin': user['role'] == 'admin', 'can_configure': True,
            'revision': row['revision'] if row else 0,
            'config': {'api_base_url': settings.analysis_api_base_url, 'model': settings.analysis_model,
                       'has_api_key': bool(settings.analysis_api_key), 'key_source': key_source,
                       'enabled': settings.analysis_enabled, 'daily_requests': settings.analysis_daily_requests,
                       'thinking': settings.analysis_thinking, 'stream': settings.analysis_stream,
                       'timeout_seconds': settings.analysis_timeout_seconds,
                       'json_mode': settings.analysis_json_mode, 'max_output_tokens': settings.analysis_max_output_tokens,
                       'output_token_parameter': settings.analysis_output_token_parameter,
                       'proxy_url': settings.analysis_proxy_url, 'read_paper_figures': settings.analysis_read_paper_figures,
                       'workflow': 'narrative'}, 'budget': budget(base, user_id)}


def fingerprint(base, user_id):
    settings = effective(base, user_id)
    public = get_config(base, user_id)
    value = [public['revision'], public['config'], hashlib.sha256(settings.analysis_api_key.encode()).hexdigest()]
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def execution_fingerprint(base, user_id):
    """Budget/switch edits do not invalidate an already authorized manual task."""
    settings = effective(base, user_id)
    value = {name: getattr(settings, name) for name in (
        'analysis_api_base_url', 'analysis_model', 'analysis_thinking', 'analysis_json_mode',
        'analysis_stream', 'analysis_timeout_seconds', 'analysis_max_output_tokens',
        'analysis_output_token_parameter', 'analysis_proxy_url')}
    value['key_hash'] = hashlib.sha256(settings.analysis_api_key.encode()).hexdigest()
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def save(base, user_id, value):
    user, _ = user_record(base, user_id)
    allowed = {'expected_revision', 'api_base_url', 'model', 'api_key', 'clear_api_key', 'daily_requests',
               'thinking', 'stream', 'timeout_seconds', 'json_mode', 'max_output_tokens',
               'output_token_parameter', 'proxy_url', 'read_paper_figures'}
    if not isinstance(value, dict) or set(value) - allowed:
        error('invalid_management_request')
    old = get_config(base, user_id)['config']
    data = {key: value.get(key, old[key]) for key in allowed - {'expected_revision', 'api_key', 'clear_api_key'}}
    for key, bound in (('api_base_url', 2048), ('model', 512), ('proxy_url', 2048)):
        if not isinstance(data[key], str) or len(data[key]) > bound or any(ord(c) < 32 for c in data[key]):
            error('invalid_management_request')
        data[key] = data[key].strip()
    if not isinstance(data['output_token_parameter'], str) or data['output_token_parameter'] not in {'max_tokens', 'max_completion_tokens'}:
        error('invalid_management_request')
    if data['proxy_url']:
        try:
            url = urlsplit(data['proxy_url'])
            if (url.scheme not in {'http', 'https'} or not url.hostname or url.username is not None
                    or url.password is not None or url.query or url.fragment or url.path not in {'', '/'}
                    or (url.port is not None and not 0 < url.port < 65536)):
                error('invalid_configuration')
            if user['role'] != 'admin':
                try:
                    address = ipaddress.ip_address(url.hostname)
                except ValueError:
                    address = None
                if (address is not None and not address.is_global) or url.hostname in {'localhost', 'metadata.google.internal'}:
                    error('invalid_configuration')
        except ValueError:
            error('invalid_configuration')
    try:
        if data['api_base_url']:
            provider.endpoint(data['api_base_url'])
            url = urlsplit(data['api_base_url'])
            if user['role'] != 'admin':
                try:
                    address = ipaddress.ip_address(url.hostname)
                except ValueError:
                    address = None
                if url.scheme != 'https' or (address is not None and not address.is_global) or url.hostname in {'localhost', 'metadata.google.internal'}:
                    error('invalid_configuration')
    except (provider.ProviderError, ValueError):
        error('invalid_configuration')
    for key, low, high in (('daily_requests', 1, 1000), ('timeout_seconds', 5, 3600)):
        if type(data[key]) is not int or not low <= data[key] <= high:
            error('invalid_management_request')
    if data['max_output_tokens'] is not None and (type(data['max_output_tokens']) is not int or not 1 <= data['max_output_tokens'] <= 1000000):
        error('invalid_management_request')
    if ((data['thinking'] is not None and type(data['thinking']) is not bool)
            or type(data['stream']) is not bool or type(data['read_paper_figures']) is not bool or not isinstance(data['json_mode'], str)
            or data['json_mode'] not in {'prompt', 'json_object'}):
        error('invalid_management_request')
    key = value.get('api_key')
    clear = value.get('clear_api_key', False)
    if type(clear) is not bool or (key is not None and (not isinstance(key, str) or len(key) > 8192 or any(ord(c) < 32 for c in key))):
        error('invalid_management_request')
    if clear and key and key.strip():
        error('invalid_management_request')
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM analysis_user_config WHERE user_id=?', (user_id,)).fetchone()
        revision = row['revision'] if row else 0
        if type(value.get('expected_revision')) is not int or value['expected_revision'] != revision:
            error('stale_configuration', 409)
        previous = json.loads(row['data']) if row else {}
        data['enabled'] = previous.get('enabled', False)
        stored_key = '' if clear else key.strip() if key and key.strip() else row['api_key'] if row else None
        db.execute('''INSERT INTO analysis_user_config VALUES(?,?,?,?,?)
            ON CONFLICT(user_id) DO UPDATE SET revision=excluded.revision,data=excluded.data,
            api_key=excluded.api_key,updated_at=excluded.updated_at''',
            (user_id, revision + 1, json.dumps(data), stored_key, service.stamp()))
    return get_config(base, user_id)


def toggle(base, user_id, enabled, expected_revision=None):
    if type(enabled) is not bool:
        error('invalid_management_request')
    if enabled and not service.configured(effective(base, user_id)):
        error('analysis_not_configured', 409)
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM analysis_user_config WHERE user_id=?', (user_id,)).fetchone()
        revision = row['revision'] if row else 0
        if expected_revision is not None and expected_revision != revision:
            error('stale_configuration', 409)
        data = json.loads(row['data']) if row else {}
        data['enabled'] = enabled
        db.execute('''INSERT INTO analysis_user_config VALUES(?,?,?,?,?) ON CONFLICT(user_id)
            DO UPDATE SET revision=excluded.revision,data=excluded.data,updated_at=excluded.updated_at''',
            (user_id, revision + 1, json.dumps(data), row['api_key'] if row else None, service.stamp()))
    return get_config(base, user_id)
