"""One active configuration source and provider compatibility, without HTTP."""
import pytest

from app.analysis import control_settings
from app.db import connect
from app.settings import get_settings
from test_analysis_management import BASE, config, harness, save, setup_user


def test_retired_environment_cannot_enable_models_or_supply_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv('ADMIN_PASSWORD', 'fixture-admin-password')
    monkeypatch.setenv('DB_PATH', str(tmp_path / 'config.sqlite3'))
    for name, value in {
        'ANALYSIS_ENABLED': 'true', 'ANALYSIS_API_KEY': 'retired-credential',
        'ANALYSIS_API_BASE_URL': 'https://retired.fixture.invalid/v1',
        'ANALYSIS_MODEL': 'retired-model', 'ANALYSIS_DAILY_REQUESTS': 'bad-integer',
        'ANALYSIS_TIMEOUT_SECONDS': 'bad-integer', 'ANALYSIS_WORKFLOW': 'invalid',
        'ANALYSIS_JSON_MODE': 'invalid', 'ANALYSIS_THINKING': 'invalid',
        'ANALYSIS_PROXY_URL': 'http://retired.fixture.invalid:8787',
    }.items():
        monkeypatch.setenv(name, value)
    settings = get_settings()
    assert not settings.analysis_enabled and not settings.analysis_api_key
    assert not settings.analysis_api_base_url and not settings.analysis_model
    assert settings.analysis_daily_requests == 20 and settings.analysis_proxy_url == ''


def test_fresh_maintainer_does_not_inherit_runtime_credentials(harness):
    user_id = harness.users['fixture-maintainer']['id']
    with connect(harness.settings.database_path) as db:
        db.execute('DELETE FROM analysis_user_config WHERE user_id=?', (user_id,))
    snapshot = config(harness, 'fixture-maintainer')
    assert not snapshot['config']['has_api_key'] and snapshot['config']['api_base_url'] == ''
    assert snapshot['config']['model'] == '' and snapshot['budget']['limit'] == 20
    assert not snapshot['config']['enabled']
    assert not harness.calls


def test_provider_compatibility_is_personal_and_hot(harness):
    setup_user(harness)
    saved = save(harness, output_token_parameter='max_tokens', proxy_url='https://proxy.fixture.invalid:8443')
    assert saved['config']['max_output_tokens'] is None
    effective = control_settings.effective(harness.settings, harness.users['alice']['id'])
    assert effective.analysis_output_token_parameter == 'max_tokens'
    assert effective.analysis_proxy_url == 'https://proxy.fixture.invalid:8443'
    assert config(harness, 'bob')['config']['proxy_url'] == ''
    assert config(harness, 'bob')['config']['output_token_parameter'] == 'max_completion_tokens'
    assert not saved['config']['enabled'] and not harness.calls


@pytest.mark.parametrize('changes', [
    {'output_token_parameter': 'arbitrary-field'},
    {'output_token_parameter': ['max_tokens']},
    {'json_mode': ['json_object']},
    {'proxy_url': 'http://name:fixture-secret@proxy.fixture.invalid'},
    {'proxy_url': 'socks5://proxy.fixture.invalid:1080'},
    {'proxy_url': 'https://proxy.fixture.invalid?key=fixture-secret'},
    {'proxy_url': 'https://proxy.fixture.invalid/path'},
    {'proxy_url': 'https://proxy.fixture.invalid:65536'},
    {'proxy_url': 'https://proxy.fixture.invalid:0'},
    {'proxy_url': 'http://127.0.0.1:8787'},
])
def test_invalid_provider_options_never_echo_sensitive_input(harness, changes):
    setup_user(harness)
    prior = config(harness)
    response = harness.clients['alice'].put(BASE + '/config', json={
        'expected_revision': prior['revision'], **changes})
    assert response.status_code == 400
    assert 'fixture-secret' not in response.text
    assert config(harness)['revision'] == prior['revision'] and not harness.calls


def test_retired_unconfirmed_job_creation_route_is_absent(harness):
    response = harness.primary.post('/api/v1/analysis/papers/2611.81000', json={})
    assert response.status_code in {404, 405} and not harness.calls
