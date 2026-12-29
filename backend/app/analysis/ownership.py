"""Personal full-text jobs reuse the engine without entering the public cache."""

from ..library.local_papers import is_local_id


def initialize(db):
    db.execute('''CREATE TABLE IF NOT EXISTS analysis_job_owners (
        job_id TEXT PRIMARY KEY REFERENCES paper_analysis_jobs(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES users(id), visibility TEXT NOT NULL DEFAULT 'personal'
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS analysis_jobs_by_owner ON analysis_job_owners(user_id)')


def mappings(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='analysis_job_owners'").fetchone():
        return {}
    return {row['job_id']: dict(row) for row in db.execute('SELECT * FROM analysis_job_owners')}


def visible_rows(db, rows, user_id=None):
    owners = mappings(db)
    if user_id is None:
        return [row for row in rows if not is_local_id(row['paper_id'])
                and (row['id'] not in owners or owners[row['id']]['visibility'] == 'shared')]
    return [row for row in rows if owners.get(row['id'], {}).get('user_id') == user_id]


def may_dispatch(db, job_id, user_id=None):
    owner = mappings(db).get(job_id)
    if user_id is None:
        return owner is None or owner['visibility'] == 'shared'
    return owner is not None and owner['user_id'] == user_id and owner['visibility'] == 'personal'


def reservations(db, user_id=None):
    """Return only this quota owner's ledger; never change historical charges."""
    owners = mappings(db)
    private = {row['id']: row['user_id'] for row in db.execute('SELECT id,user_id FROM analysis_jobs')} if db.execute("SELECT 1 FROM sqlite_master WHERE name='analysis_jobs'").fetchone() else {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='analysis_managed_tasks'").fetchone():
        for row in db.execute("SELECT id,user_id,scope FROM analysis_managed_tasks WHERE action<>'cancel'"):
            if row['scope'] == 'personal':
                owners.setdefault(row['id'], {'user_id': row['user_id'], 'visibility': 'personal'})
            else:
                private.setdefault(row['id'], row['user_id'])
    rows = db.execute('SELECT * FROM analysis_call_reservations').fetchall()
    if user_id is None:
        return [row for row in rows if row['owner_type'] not in {'chat', 'translation', 'card'} and
                (row['owner_type'] != 'public' or owners.get(row['job_id'], {}).get('visibility') != 'personal')]
    personal_calls = set()
    for owner_type, table in (('chat', 'chat_turns'), ('translation', 'reader_translation_jobs'), ('card', 'card_draft_calls')):
        if db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
            personal_calls.update((owner_type, row['id']) for row in db.execute(
                f'SELECT id FROM {table} WHERE user_id=?', (user_id,)))
    return [row for row in rows if
            (row['owner_type'] == 'public' and owners.get(row['job_id'], {}).get('user_id') == user_id) or
            (row['owner_type'] == 'private' and private.get(row['job_id']) == user_id) or
            (row['owner_type'], row['job_id']) in personal_calls]
