"""私有上传、已有管理流程和读取端的集成验收，模型端使用离线替身。"""

import sqlite3
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.analysis import target_schema
from app.db import connect
from test_analysis_management import BASE as MANAGE, PAPER_ID, config, drive, harness, setup_user, submit
from test_chat import BASE as CHAT, chat, conversation, create, finish, payload_text, post_turn
from test_chat_documents import pdf_bytes

LIBRARY = '/api/v1/library/local'
READING = '/api/v1/analysis/reading/'
FIRST = 'Private uploaded introduction with an overview of the method.'
SECOND = 'Private uploaded evaluation recorded on page two.'


def upload(state, user='alice', *, raw=None):
    response = state.clients[user].post(LIBRARY, content=raw if raw is not None else pdf_bytes(FIRST, SECOND),
                                        headers={'Content-Type': 'application/pdf',
                                                 'X-Filename': quote('个人阅读原件.pdf', safe='')})
    assert response.status_code == 201, response.text
    return response.json()['item']


def test_missing_api_address_is_reported_for_both_reader_sources_and_chat(harness):
    owner = harness.clients["alice"]
    incomplete = setup_user(harness, api_base_url="", daily_requests=50)
    assert incomplete["config"]["has_api_key"]
    local_id = upload(harness)["id"]

    def preview(identifier):
        response = owner.post(MANAGE + "/actions/preview",
                              json={"action": "generate", "paper_id": identifier})
        assert response.status_code == 200, response.text
        return response.json()

    for paper_id in (local_id, PAPER_ID):
        value = preview(paper_id)
        assert not value["allowed"] and value["reason"] == "analysis_not_configured"
        assert value["missing_config_fields"] == ["api_base_url"]
        assert value["budget"]["remaining"] == 50
    status = owner.get(CHAT + "/status").json()
    assert not status["configured"] and status["missing_config_fields"] == ["api_base_url"]

    saved = owner.put(MANAGE + "/config", json={
        "expected_revision": incomplete["revision"], "api_base_url": "https://model.fixture.invalid/v1",
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["config"]["has_api_key"] and not saved.json()["config"]["enabled"]
    for paper_id in (local_id, PAPER_ID):
        value = preview(paper_id)
        assert value["allowed"] and value["missing_config_fields"] == []
        assert value["budget"]["remaining"] == 50
    status = owner.get(CHAT + "/status").json()
    assert status["configured"] and status["budget"]["used"] == 0
    assert not harness.calls


def test_uploaded_pdf_analysis_uses_all_pages_and_projects_same_bilingual_result(harness):
    owner, other = harness.clients['alice'], harness.clients['bob']
    setup_user(harness)
    item = upload(harness)
    local_id = item['id']
    assert owner.get(READING + local_id).json()['status'] == 'not_analyzed'
    assert other.get(READING + local_id).status_code == 404
    assert other.post(MANAGE + '/actions/preview', json={'action': 'generate', 'paper_id': local_id}).status_code == 404
    assert owner.get('/api/v1/papers/' + local_id).status_code == 404
    guest = TestClient(harness.app)
    try:
        assert guest.get(READING + local_id).status_code == 404
    finally:
        guest.close()
    assert not harness.calls

    task = submit(harness, paper_id=local_id)
    drive(harness)
    assert len(harness.calls) == 1
    request = harness.calls[0]['request']
    assert request['scope'] == 'full_text'
    assert [unit['text'] for unit in request['source_units']] == [FIRST, SECOND]
    assert [unit['page'] for unit in request['source_units']] == [1, 2]
    assert request['metadata']['format'] == 'pdf'
    for language in ('zh', 'en'):
        result = owner.get(READING + local_id, params={'language': language}).json()
        assert result['status'] == 'completed', result
        job = result['analysis']
        assert job['id'] == task['id'] and job['language'] == language
        assert len(job['result']['sections']) == 4
        assert job['result']['sections']['problem']['evidence'][0]['url'] == item['pdf_url'] + '#page=1'
    assert len(harness.calls) == config(harness)['budget']['used'] == 1
    assert config(harness, 'bob')['budget']['used'] == 0
    assert other.get(READING + local_id).status_code == 404
    with connect(harness.settings.database_path) as db:
        assert not db.execute('SELECT 1 FROM papers WHERE id=?', (local_id,)).fetchone()
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_reader_chat_freezes_owned_pdf_and_filters_by_paper(chat):
    owner, other = chat.clients['alice'], chat.clients['bob']
    setup_user(chat)
    item = upload(chat)
    local_id = item['id']
    assert other.post(CHAT + '/conversations', json={'paper_id': local_id}).status_code == 404
    assert other.get(CHAT + '/conversations', params={'paper_id': local_id}).status_code == 404
    prior = create(chat)
    session = create(chat, paper_id=local_id)
    identifier = session['id']
    assert session['paper_id'] == local_id and session['material'] is None
    assert owner.get(CHAT + '/conversations', params={'paper_id': local_id}).json()['total'] == 1
    assert [row['id'] for row in owner.get(CHAT + '/conversations', params={'paper_id': local_id}).json()['items']] == [identifier]
    assert owner.get(CHAT + '/conversations').json()['total'] == 2
    assert other.get(CHAT + '/conversations/' + identifier).status_code == 404
    assert not chat.chat_calls

    post_turn(chat, identifier, content='Explain the second page.')
    finish(chat)
    assert len(chat.chat_calls) == 1
    text = payload_text(chat.chat_calls[0]['messages'], role='user')
    assert FIRST in text and SECOND in text
    assert not chat.chat_prepares
    assert conversation(chat, identifier)['material']['source_url'] == item['pdf_url']
    assert owner.delete(f'{LIBRARY}/{local_id}').status_code == 204
    post_turn(chat, identifier, content='How is the evaluation phrased?')
    finish(chat)
    assert len(chat.chat_calls) == 2
    assert SECOND in payload_text(chat.chat_calls[-1]['messages'], role='user')
    assert conversation(chat, prior['id'])['material'] is None
    assert config(chat)['budget']['used'] == 2


def test_unreadable_uploaded_pdf_releases_attempts_before_model_dispatch(chat):
    setup_user(chat)
    item = upload(chat, raw=pdf_bytes(''))
    local_id = item['id']
    submit(chat, paper_id=local_id)
    drive(chat)
    result = chat.clients['alice'].get(READING + local_id).json()
    assert result['status'] == 'failed'
    assert result['analysis']['error_code'] == 'material_unavailable'
    session = create(chat, paper_id=local_id)
    post_turn(chat, session['id'])
    finish(chat)
    result = conversation(chat, session['id'])['turns'][0]
    assert result['status'] == 'failed' and result['error_code'] == 'material_unavailable'
    assert not chat.calls and not chat.chat_calls
    assert config(chat)['budget']['used'] == 0


def test_uploaded_page_assets_and_cache_require_same_account(chat):
    from app.vision import images, storage
    from test_analysis_visuals import synthetic_pdf

    if not images.renderer_available():
        pytest.skip('Native PDF renderer is unavailable')
    setup_user(chat, read_paper_figures=True)
    item = upload(chat, raw=synthetic_pdf())
    local_id = item['id']
    owner, other = chat.clients['alice'], chat.clients['bob']
    submit(chat, paper_id=local_id)
    drive(chat)
    result = owner.get(READING + local_id).json()
    assert result['status'] == 'completed', result
    manifest = result['analysis']['result']['visuals']
    assert manifest['images'] and all(image['page'] >= 1 for image in manifest['images'])
    image_url = manifest['images'][0]['url']
    assert owner.get(image_url).headers['content-type'].startswith('image/')
    assert other.get(image_url).status_code == 404
    with connect(chat.settings.database_path) as db:
        entry = db.execute('SELECT cache_key,owner_id,paper_id FROM paper_visual_cache').fetchone()
        assert entry['owner_id'] == chat.users['alice']['id'] and entry['paper_id'] is None
    assert storage.paper_cache(chat.settings, entry['cache_key']) is None
    assert storage.paper_cache(chat.settings, entry['cache_key'], owner_id=chat.users['bob']['id']) is None

    session = create(chat, paper_id=local_id)
    post_turn(chat, session['id'])
    finish(chat)
    materials = conversation(chat, session['id'])['material']
    assert materials['visuals']['images'][0]['url'] == image_url
    assert any(isinstance(message['content'], list) and
               any(part['type'] == 'image_url' for part in message['content'])
               for message in chat.chat_calls[-1]['messages'])


def test_task_target_schema_preserves_old_rows_and_both_foreign_keys(tmp_path):
    path = tmp_path / 'legacy.sqlite3'
    table = 'paper_analysis_jobs'
    schema = 'id TEXT PRIMARY KEY, paper_id TEXT NOT NULL REFERENCES papers(id), payload TEXT NOT NULL'
    with connect(path) as db:
        db.executescript(f'''CREATE TABLE papers(id TEXT PRIMARY KEY);
            INSERT INTO papers VALUES('existing');
            CREATE TABLE {table} ({schema});
            CREATE INDEX legacy_lookup ON {table}(paper_id);
            CREATE TABLE legacy_children(job_id TEXT REFERENCES {table}(id) ON DELETE CASCADE, payload TEXT);
            INSERT INTO {table}(rowid,id,paper_id,payload) VALUES(7,'completed','existing','reading');
            INSERT INTO legacy_children VALUES('completed','usage');''')
    target_schema.initialize(path, table, schema)
    target_schema.initialize(path, table, schema)
    with connect(path) as db:
        assert db.execute(f'SELECT rowid,payload FROM {table}').fetchone()[0] == 7
        assert db.execute('SELECT payload FROM legacy_children').fetchone()[0] == 'usage'
        assert db.execute("SELECT 1 FROM sqlite_schema WHERE name='legacy_lookup'").fetchone()
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM papers WHERE id='existing'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(f"INSERT INTO {table} VALUES('job-two','missing-public-paper','new')")
        db.execute(f"INSERT INTO {table} VALUES(?,?,?)", ('private', 'local-' + 'a' * 32, 'reading'))
        assert db.execute(f"SELECT catalog_paper_id FROM {table} WHERE id='private'").fetchone()[0] is None
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
