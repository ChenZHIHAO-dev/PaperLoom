"""Personal full-text jobs reuse the engine without entering the public cache."""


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
        return [row for row in rows if row['id'] not in owners or owners[row['id']]['visibility'] == 'shared']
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
    chats = {row['id']: row['user_id'] for row in db.execute('SELECT id,user_id FROM chat_turns WHERE user_id=?', (user_id,))} if user_id is not None and db.execute("SELECT 1 FROM sqlite_master WHERE name='chat_turns'").fetchone() else {}
    if user_id is None:
        return [row for row in rows if row['owner_type'] != 'chat' and (row['owner_type'] != 'public' or
                owners.get(row['job_id'], {}).get('visibility') != 'personal')]
    return [row for row in rows if
            (row['owner_type'] == 'public' and owners.get(row['job_id'], {}).get('user_id') == user_id) or
            (row['owner_type'] == 'private' and private.get(row['job_id']) == user_id) or
            (row['owner_type'] == 'chat' and chats.get(row['job_id']) == user_id)]
