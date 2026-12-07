"""A development reduction must be recoverable, deterministic and preserve private data."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.settings import Settings
from app.sources import scheduler
from app.sources.adapters import base_paper
from app.papers.maintenance import reduce_catalog,select_sample


@pytest.fixture
def catalog(tmp_path,monkeypatch):
    monkeypatch.setattr(scheduler.Scheduler,'start',lambda self:None)
    monkeypatch.setattr(scheduler.Scheduler,'stop',lambda self:None)
    path=tmp_path/'catalog.sqlite3'
    with TestClient(create_app(Settings(path,'fixture-sample','fixture-sample-password'))):
        with connect(path) as db:
            for index in range(360):
                paper=base_paper('fixture-sample-'+str(index),'Fixture robot policy '+str(index),'2025','Fixture',
                                 'https://example.com/fixture/'+str(index))
                paper.update(import_source='fixture-source-'+str(index%3),authors=['Fixture Author'],abstract='A robot diffusion policy.')
                db.execute('INSERT INTO papers VALUES(?,?)',(paper['id'],json.dumps(paper)))
                db.execute('INSERT INTO source_items VALUES(?,?)',('fixture-source-'+str(index%3),paper['id']))
                db.execute('INSERT INTO source_versions VALUES(?,?,?,?)',(paper['id'],'fixture-v1',json.dumps(paper),'2025'))
            user=db.execute('SELECT id FROM users').fetchone()[0]
            db.execute('INSERT INTO library(user_id,paper_id,saved,note) VALUES(?,?,1,?)',
                       (user,'fixture-sample-359','Fixture private note must survive.'))
        backup=tmp_path/'full.sqlite3'
        with closing(sqlite3.connect(path)) as src, closing(sqlite3.connect(backup)) as dst:src.backup(dst)
        yield path,backup


def test_preview_is_deterministic_and_does_not_change_data(catalog):
    path,_=catalog
    kept,report=select_sample(path)
    assert len(kept)==300 and 'fixture-sample-359' in kept
    assert select_sample(path)[0]==kept
    assert reduce_catalog(path)['applied'] is False and report['before']==374
    with connect(path) as db:assert db.execute('SELECT COUNT(*) FROM papers').fetchone()[0]==374


def test_apply_requires_backup_and_disabled_idle_collection(catalog):
    path,backup=catalog
    with pytest.raises(ValueError,match='backup'):reduce_catalog(path,apply=True)
    with connect(path) as db:db.execute('UPDATE source_schedule SET enabled=1')
    with pytest.raises(ValueError,match='Disable'):reduce_catalog(path,apply=True,backup_path=backup)


def test_apply_preserves_notes_and_foreign_keys_and_archives_old_scopes(catalog):
    path,backup=catalog
    with connect(path) as db:
        db.execute("INSERT INTO source_jobs(id,status,started_at) VALUES('fixture-old','paused','2025')")
    result=reduce_catalog(path,apply=True,backup_path=backup)
    assert result['applied']
    with connect(path) as db:
        assert db.execute('SELECT COUNT(*) FROM papers').fetchone()[0]==300
        assert db.execute('SELECT note FROM library').fetchone()[0]=='Fixture private note must survive.'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        assert db.execute('SELECT status FROM source_jobs').fetchone()[0]=='archived'
    with closing(sqlite3.connect(backup)) as db:assert db.execute('SELECT COUNT(*) FROM papers').fetchone()[0]==374


@pytest.mark.parametrize('name', ['backup#1.sqlite3', 'backup %25 with spaces.sqlite3'])
def test_backup_reserved_characters_open_exact_file(catalog, name):
    path, backup = catalog
    renamed = backup.with_name(name)
    backup.rename(renamed)
    assert reduce_catalog(path, apply=True, backup_path=renamed)['applied']
    assert not renamed.with_name('backup').exists()


@pytest.mark.parametrize('table', ['papers', 'source_versions'])
def test_stale_same_id_backup_rejected_before_any_deletion(catalog, table):
    path, backup = catalog
    kept, _ = select_sample(path)
    with connect(path) as db:
        excluded = sorted(row[0] for row in db.execute('SELECT id FROM papers') if row[0] not in kept)[0]
        if table == 'papers':
            data = json.loads(db.execute('SELECT data FROM papers WHERE id=?', (excluded,)).fetchone()[0])
            data['abstract'] = 'Updated metadata after the backup.'
            db.execute('UPDATE papers SET data=? WHERE id=?', (json.dumps(data), excluded))
        else:
            db.execute('UPDATE source_versions SET data=? WHERE paper_id=?', ('{"new_evidence":true}', excluded))
    assert excluded not in select_sample(path)[0]
    with pytest.raises(ValueError, match='backup is stale'):
        reduce_catalog(path, apply=True, backup_path=backup)
    with connect(path) as db:
        assert db.execute('SELECT COUNT(*) FROM papers').fetchone()[0] == 374
        assert db.execute('SELECT COUNT(*) FROM source_items').fetchone()[0] == 360
        assert db.execute('SELECT note FROM library').fetchone()[0] == 'Fixture private note must survive.'

    # 新快照含有最新内容后，同一个缩减请求才可执行，备份仍能恢复删除前数据。
    with closing(sqlite3.connect(path)) as src, closing(sqlite3.connect(backup)) as dst:
        src.backup(dst)
    assert reduce_catalog(path, apply=True, backup_path=backup)['applied']
    with closing(sqlite3.connect(backup)) as saved:
        assert saved.execute('SELECT COUNT(*) FROM papers').fetchone()[0] == 374
        if table == 'papers':
            assert json.loads(saved.execute('SELECT data FROM papers WHERE id=?', (excluded,)).fetchone()[0])['abstract'] == 'Updated metadata after the backup.'
        else:
            assert saved.execute('SELECT data FROM source_versions WHERE paper_id=?', (excluded,)).fetchone()[0] == '{"new_evidence":true}'
