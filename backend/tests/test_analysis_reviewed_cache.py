"""Prompt improvements keep an audited publication; all other policy guards remain."""
from dataclasses import replace
import json

import pytest

from app.analysis import automatic, provider, review
from app.db import connect
from test_analysis_automatic import PAPER_ID, app, settings, offline
from test_analysis_review import failed_job, document, dump


def test_prompt_only_upgrade_reuses_audited_result_without_writes_or_calls(failed_job, monkeypatch):
    job = failed_job
    review.publish(job.config, PAPER_ID, job.job_id, document(job), apply=True)
    before = dump(job.config.database_path)
    monkeypatch.setattr(automatic, 'PROMPT_VERSION', 'fixture-future-prompt')
    for language in ('zh', 'en'):
        result = automatic.reading_status(job.config, PAPER_ID, language)
        assert result['status'] == 'completed' and result['analysis']['id'] == job.job_id
        assert result['analysis']['prompt_version'] != 'fixture-future-prompt'
        assert result['analysis']['review_status'] == 'source_reviewed'
    assert dump(job.config.database_path) == before


@pytest.mark.parametrize('change', ['model', 'thinking', 'no_audit', 'wrong_hash', 'unreviewed'])
def test_prompt_only_exception_cannot_bypass_other_policy_or_source_audits(failed_job, monkeypatch, change):
    job = failed_job
    review.publish(job.config, PAPER_ID, job.job_id, document(job), apply=True)
    config = job.config
    if change == 'model':
        config = replace(config, analysis_model='another-model')
    elif change == 'thinking':
        monkeypatch.setenv('ANALYSIS_THINKING', 'true')
    else:
        with connect(config.database_path) as db:
            if change == 'no_audit':
                db.execute('DELETE FROM paper_analysis_reviews WHERE job_id=?', (job.job_id,))
            elif change == 'wrong_hash':
                db.execute("UPDATE paper_analysis_reviews SET source_hash='another-source' WHERE job_id=?", (job.job_id,))
            else:
                row = db.execute('SELECT data FROM paper_analysis_jobs WHERE id=?', (job.job_id,)).fetchone()
                data = json.loads(row['data']);data.pop('review_status')
                db.execute('UPDATE paper_analysis_jobs SET data=? WHERE id=?', (json.dumps(data), job.job_id))
    monkeypatch.setattr(automatic, 'PROMPT_VERSION', 'fixture-future-prompt')
    state = automatic.reading_status(config, PAPER_ID, 'zh')
    assert state['status'] == 'stale' and state['analysis']['result'] is None
