import json
import sqlite3
from contextlib import closing

import pytest
from app import db as database
from app.db import connect
from app.settings import Settings
from app.sources import service, scheduler
from app.papers import enrichment, identity
from app.papers.development import prune_abstract_scope
from app.analysis import service as analysis, automatic


@pytest.fixture
def catalog(tmp_path):
    settings=Settings(tmp_path/'development.sqlite3','fixture-scope-admin','fixture-scope-password')
    database.initialize(settings)
    service.initialize(settings.database_path)
    scheduler.initialize(settings.database_path)
    enrichment.initialize(settings.database_path)
    identity.initialize(settings.database_path)
    analysis.initialize(settings.database_path)
    automatic.initialize(settings.database_path)
    with connect(settings.database_path) as db:
        for identifier, abstract, excerpt in [('good','A complete acquired abstract.',False),('missing','',False),('excerpt','An excerpt.',True)]:
            db.execute('INSERT INTO papers VALUES(?,?)',(identifier,json.dumps({'id':identifier,'title':'Fixture '+identifier,'abstract':abstract,'abstract_is_excerpt':excerpt,'last_synced_at':'fixture'})))
    return settings


def snapshot(settings, tmp_path):
    backup=tmp_path/'recovery # complete.sqlite3'
    with closing(sqlite3.connect(settings.database_path)) as src,closing(sqlite3.connect(backup)) as dst:
        src.backup(dst)
    return backup


def test_scope_preview_is_pure_and_missing_or_excerpt_are_explicit(catalog):
    report=prune_abstract_scope(catalog.database_path)
    assert report['retained']==1 and report['removed']==16
    assert report['reasons']=={'abstract_excerpt':15,'abstract_missing':1}
    with connect(catalog.database_path) as db:
        assert db.execute('SELECT COUNT(*) FROM catalog_exclusions').fetchone()[0]==0
        assert db.execute('SELECT COUNT(*) FROM papers').fetchone()[0]==17


def test_scope_apply_retains_only_acquired_abstract_and_prevents_seed_resurrection(catalog,tmp_path):
    with connect(catalog.database_path) as db:
        owner=db.execute('SELECT id FROM users').fetchone()[0]
        db.execute('INSERT INTO library(user_id,paper_id,note) VALUES(?,?,?)',(owner,'excerpt','private recovery fixture'))
        users=[tuple(r) for r in db.execute('SELECT * FROM users')]
        kept=db.execute("SELECT data FROM papers WHERE id='good'").fetchone()[0]
    backup=snapshot(catalog,tmp_path)
    report=prune_abstract_scope(catalog.database_path,backup_path=backup,apply=True)
    assert report['applied'] and report['retained']==1
    database.initialize(catalog)
    with connect(catalog.database_path) as db:
        assert [r[0] for r in db.execute('SELECT id FROM papers')]==['good']
        assert db.execute("SELECT data FROM papers WHERE id='good'").fetchone()[0]==kept
        assert [tuple(r) for r in db.execute('SELECT * FROM users')]==users
        assert db.execute('SELECT COUNT(*) FROM catalog_exclusions').fetchone()[0]==16
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    with closing(sqlite3.connect(backup)) as saved:
        assert saved.execute('SELECT COUNT(*) FROM papers').fetchone()[0]==17
        assert saved.execute('SELECT note FROM library').fetchone()[0]=='private recovery fixture'


def test_scope_refuses_stale_private_recovery_backup_atomically(catalog,tmp_path):
    backup=snapshot(catalog,tmp_path)
    with connect(catalog.database_path) as db:
        owner=db.execute('SELECT id FROM users').fetchone()[0]
        db.execute('INSERT INTO library(user_id,paper_id,note) VALUES(?,?,?)',(owner,'missing','new private note'))
    with pytest.raises(ValueError,match='stale'):
        prune_abstract_scope(catalog.database_path,backup_path=backup,apply=True)
    with connect(catalog.database_path) as db:
        assert db.execute('SELECT COUNT(*) FROM papers').fetchone()[0]==17
        assert db.execute('SELECT COUNT(*) FROM catalog_exclusions').fetchone()[0]==0


@pytest.mark.parametrize('table',['source_schedule','publication_check_schedule'])
def test_scope_requires_idle_disabled_background_schedules(catalog,tmp_path,table):
    with connect(catalog.database_path) as db:
        db.execute('UPDATE '+table+' SET enabled=1')
    backup=snapshot(catalog,tmp_path)
    with pytest.raises(ValueError,match='Disable'):
        prune_abstract_scope(catalog.database_path,backup_path=backup,apply=True)


def test_scope_requires_recovery_file(catalog):
    with pytest.raises(ValueError,match='backup'):
        prune_abstract_scope(catalog.database_path,apply=True)
