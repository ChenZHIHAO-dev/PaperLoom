"""独立开关不改写保存范围，也不取消当前工作或私人记录。"""
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.settings import Settings
from app.sources import scheduler


@pytest.fixture
def scheduled(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler.Scheduler, "start", lambda self: None)
    monkeypatch.setattr(scheduler.Scheduler, "stop", lambda self: None)
    settings = Settings(tmp_path / 'toggle.sqlite3', 'fixture-toggle', 'fixture-toggle-password')
    with TestClient(create_app(settings)) as client:
        yield client, settings.database_path


def login(client):
    assert client.post('/api/v1/auth/login', json={'username':'fixture-toggle',
        'password':'fixture-toggle-password'}).status_code == 200


def test_toggle_requires_administrator_and_rejects_non_boolean_or_scope(scheduled):
    client, path = scheduled
    assert client.patch('/api/v1/sources/schedule', json={'enabled':False}).status_code == 401
    login(client)
    for body in [{'enabled':1}, {'enabled':'false'}, {'enabled':False,'config':{}}, {}]:
        assert client.patch('/api/v1/sources/schedule', json=body).status_code == 422
    with connect(path) as db:
        db.execute("UPDATE users SET role='reader' WHERE username='fixture-toggle'")
    assert client.patch('/api/v1/sources/schedule', json={'enabled':False}).status_code == 403


def test_toggle_preserves_saved_scope_interval_and_active_lease(scheduled):
    client, path = scheduled
    login(client)
    with connect(path) as db:
        db.execute("UPDATE source_schedule SET enabled=1,interval_minutes=720,lease_token='fixture-token',lease_until=?",
                   ((scheduler.utcnow()+timedelta(minutes=5)).isoformat(),))
    before = scheduler.get_schedule(path)
    disabled = client.patch('/api/v1/sources/schedule', json={'enabled':False}).json()
    assert disabled['enabled'] is False and disabled['next_run_at'] is None and disabled['running'] is True
    assert disabled['config'] == before['config'] and disabled['interval_minutes'] == 720
    with connect(path) as db:
        assert db.execute('SELECT lease_token FROM source_schedule').fetchone()[0] == 'fixture-token'
    assert scheduler._claim(path) is None
    assert client.patch('/api/v1/sources/schedule', json={'enabled':False}).json()['updated_at'] == disabled['updated_at']
    enabled = client.patch('/api/v1/sources/schedule', json={'enabled':True}).json()
    assert enabled['enabled'] is True and enabled['next_run_at']
    assert enabled['config'] == before['config'] and enabled['interval_minutes'] == 720
    assert scheduler._claim(path) is None  # 已运行批次的租约仍有效，不能并发派发。


def test_disable_succeeds_even_when_a_saved_credential_is_missing(scheduled, monkeypatch):
    client, path = scheduled
    login(client)
    state = scheduler.get_schedule(path)
    state['config']['sources'] = ['ieee_xplore']
    with connect(path) as db:
        db.execute('UPDATE source_schedule SET enabled=1,config=?', (json.dumps(state['config']),))
    monkeypatch.delenv('IEEE_XPLORE_API_KEY', raising=False)
    disabled = client.patch('/api/v1/sources/schedule', json={'enabled':False})
    assert disabled.status_code == 200 and disabled.json()['enabled'] is False
    assert client.patch('/api/v1/sources/schedule', json={'enabled':True}).status_code == 422
    assert scheduler.get_schedule(path)['config']['sources'] == ['ieee_xplore']
