"""HTTP错误只保留安全状态/厂商码；离线单请求，无重试或正文泄漏。"""
import json
from copy import deepcopy
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from app.analysis import automatic, materials, provider, service
from app.settings import Settings
from test_analysis_automatic import PAPER_ID, app, offline, rows, settings
from test_analysis_api_pipeline import api_app, config, dump

PRIVATE_KEY = 'fixture-private-key-never-persist'
PRIVATE_MESSAGE = 'fixture-private-error-body-192.0.2.123'
PRIVATE_HTTP_REASON = 'fixture-private-http-reason'


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    for name in ('ANALYSIS_THINKING', 'ANALYSIS_JSON_MODE', 'ANALYSIS_PROXY_URL', 'ANALYSIS_OUTPUT_TOKEN_PARAMETER'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(provider, 'build_opener', lambda *args: pytest.fail('Only the explicit offline HTTPError opener may be used'))
    monkeypatch.setattr(materials, 'fetch_transport', lambda *args: pytest.fail('No material network in HTTP error tests'))


@pytest.fixture
def http_fixture(tmp_path, monkeypatch):
    settings = Settings(tmp_path / 'never-created.sqlite3', 'fixture-admin', 'fixture-password',
        analysis_api_base_url='https://model.fixture.invalid/v1', analysis_api_key=PRIVATE_KEY,
        analysis_model='fixture-model', analysis_max_output_tokens=None)
    material = {'title': 'Synthetic HTTP error fixture', 'authors': ['Fixture Author'], 'scope': 'full_text',
                'blocks': [{'id': 'original-1', 'text': 'Public source data only.'}]}

    def install(body, *, status=403, content_type='application/json', read_error=False):
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        state = SimpleNamespace(calls=[], reads=[], closes=0)
        class Body:
            def read(self, limit):
                state.reads.append(limit)
                if read_error:
                    raise OSError(PRIVATE_MESSAGE)
                return raw[:limit]
            def close(self):
                state.closes += 1
        class Opener:
            def open(self, request, timeout):
                state.calls.append((request, timeout))
                raise HTTPError(request.full_url, status, PRIVATE_HTTP_REASON,
                                {'Content-Type': content_type}, Body())
        monkeypatch.setattr(provider, 'build_opener', lambda *args: Opener())
        return state

    def invoke(body, **kwargs):
        state = install(body, **kwargs)
        with pytest.raises(provider.ProviderError) as caught:
            provider.generate(settings, material, 'zh')
        assert len(state.calls) == 1  # No credential change, fallback or retry.
        assert state.reads == [provider.HTTP_ERROR_BODY_LIMIT + 1]
        assert state.closes >= 1
        assert not settings.database_path.exists()
        error = caught.value
        exposed = json.dumps({'code': error.code, 'detail': error.detail, 'raw_response': error.raw_response}) + str(error) + repr(error)
        assert PRIVATE_KEY not in exposed and PRIVATE_MESSAGE not in exposed and PRIVATE_HTTP_REASON not in exposed
        assert set(error.raw_response) <= {'http_status', 'provider_code'}
        assert error.detail is None and error.code in service.ERRORS
        return error, state

    return SimpleNamespace(install=install, invoke=invoke, settings=settings, material=material)


@pytest.mark.parametrize('vendor,expected', [
    ('ModelArts.81004', 'provider_model_not_enabled'),
    ('ModelArts.81011', 'provider_content_rejected'),
    ('ModelArts.81006', 'provider_resource_frozen'),
    ('ModelArts.81017', 'provider_model_blocked'),
])
@pytest.mark.parametrize('envelope', ['official', 'nested', 'compatible'])
def test_known_modelarts_errors_have_fixed_safe_classification_without_body_or_retry(http_fixture, vendor, expected, envelope):
    detail = PRIVATE_MESSAGE + ' token=' + PRIVATE_KEY
    body = ({'error_code': vendor, 'error_msg': detail} if envelope == 'official'
            else {'error': {'code': vendor, 'message': detail}} if envelope == 'nested'
            else {'code': vendor, 'message': detail})
    original = deepcopy(body)
    error, _ = http_fixture.invoke(body, status=400 if vendor == 'ModelArts.81011' else 403)
    assert error.code == expected
    assert error.raw_response == {'http_status': 400 if vendor == 'ModelArts.81011' else 403, 'provider_code': vendor}
    assert body == original


@pytest.mark.parametrize('message,expected', [
    ('API key is not allowed to access this model. ' + PRIVATE_MESSAGE, 'provider_model_restricted'),
    ('当前密钥无权访问指定模型。' + PRIVATE_MESSAGE, 'provider_model_restricted'),
    ('The source IP is not allowed for the model. ' + PRIVATE_MESSAGE, 'provider_ip_restricted'),
    ('The IP allowlist rejected the request. ' + PRIVATE_MESSAGE, 'provider_ip_restricted'),
    ('服务器IP地址不在白名单。' + PRIVATE_MESSAGE, 'provider_ip_restricted'),
    ('Access denied. ' + PRIVATE_MESSAGE, 'provider_auth'),
])
def test_81015_uses_only_static_model_or_ip_classification_and_never_stores_the_message(http_fixture, message, expected):
    error, _ = http_fixture.invoke({'error_code': 'ModelArts.81015', 'error_msg': message})
    assert error.code == expected
    assert error.raw_response == {'http_status': 403, 'provider_code': 'ModelArts.81015'}
    assert message not in json.dumps(error.raw_response, ensure_ascii=False)


@pytest.mark.parametrize('status,expected', [(401, 'provider_auth'), (403, 'provider_auth'), (429, 'provider_rate_limited'), (500, 'provider_unavailable')])
@pytest.mark.parametrize('vendor', ['ModelArts.99999', 'APIG.0301'])
def test_unknown_but_well_formed_vendor_codes_stay_private_and_use_generic_http_errors(http_fixture, status, expected, vendor):
    error, _ = http_fixture.invoke({'error_code': vendor, 'error_msg': PRIVATE_MESSAGE}, status=status)
    assert error.code == expected and error.raw_response == {'http_status': status, 'provider_code': vendor}
    public = str(error) + repr(error) + service.ERRORS[error.code]
    assert vendor not in public


@pytest.mark.parametrize('vendor', ['ModelArts.81004 ' + PRIVATE_KEY, 'ModelArts.81004\n' + PRIVATE_MESSAGE,
    'ModelArts.810040', 'APIG.81004', 'modelarts.81004', 'Other.81004', '81004', 81004, None, ['ModelArts.81004']])
def test_unrecognized_code_shapes_are_never_copied_into_audit_or_error_output(http_fixture, vendor):
    error, _ = http_fixture.invoke({'error_code': vendor, 'error_msg': PRIVATE_MESSAGE})
    assert error.code == 'provider_auth' and error.raw_response == {'http_status': 403}


@pytest.mark.parametrize('kind', ['invalid_json', 'html', 'html_type', 'list', 'oversized', 'read_error', 'conflict', 'unrelated_nested_code', 'deep_json'])
def test_non_json_html_oversized_or_ambiguous_errors_preserve_only_generic_http_status(http_fixture, kind):
    body, kwargs = {'error_code': 'ModelArts.81004', 'error_msg': PRIVATE_MESSAGE}, {}
    if kind == 'invalid_json': body = b'{not-json ' + PRIVATE_MESSAGE.encode()
    elif kind == 'html': body = ('<html>' + PRIVATE_MESSAGE + '</html>').encode()
    elif kind == 'html_type': kwargs['content_type'] = 'text/html'
    elif kind == 'list': body = [body]
    elif kind == 'oversized': body = json.dumps({**body, 'padding': 'x' * provider.HTTP_ERROR_BODY_LIMIT}).encode()
    elif kind == 'read_error': kwargs['read_error'] = True
    elif kind == 'conflict': body['error'] = {'code': 'ModelArts.81011', 'message': PRIVATE_MESSAGE}
    elif kind == 'deep_json': body = (('{"error":' * 1100) + '0' + ('}' * 1100)).encode()
    else: body = {'untrusted': body, 'message': PRIVATE_MESSAGE}
    error, _ = http_fixture.invoke(body, **kwargs)
    assert error.code == 'provider_auth' and error.raw_response == {'http_status': 403}


def test_unknown_81015_message_remains_generic_auth_even_for_a_different_http_status(http_fixture):
    error, _ = http_fixture.invoke({'error_code': 'ModelArts.81015', 'error_msg': PRIVATE_MESSAGE}, status=400)
    assert error.code == 'provider_auth' and error.raw_response == {'http_status': 400, 'provider_code': 'ModelArts.81015'}


def test_content_rejection_is_not_mislabeled_as_authentication(http_fixture):
    error, _ = http_fixture.invoke({'error_code': 'ModelArts.81011', 'error_msg': PRIVATE_MESSAGE}, status=401)
    assert error.code == 'provider_content_rejected' and 'content' in service.ERRORS[error.code].lower()


def test_pipeline_persists_only_safe_private_http_audit_without_model_progress_or_get_calls(api_app, monkeypatch, http_fixture):
    settings = config(api_app)
    state = http_fixture.install({'error_code': 'ModelArts.81004', 'error_msg': PRIVATE_MESSAGE + PRIVATE_KEY})
    monkeypatch.setattr(service, 'generate', provider.generate)
    result = automatic.process_batch(settings)
    assert len(result) == 1 and len(state.calls) == 1
    path = settings.database_path
    jobs, attempts, ledger = rows(path), rows(path, 'paper_analysis_attempts'), rows(path, 'analysis_call_reservations')
    assert len(jobs) == len(attempts) == len(ledger) == 1
    job = jobs[0]
    assert job['status'] == 'failed' and job['error_code'] == 'provider_model_not_enabled' and job['result'] is None
    assert json.loads(job['data'])['api_progress'] == {'completed': 0, 'total': 2}
    assert json.loads(attempts[0]['response']) == {'raw_response': {'http_status': 403, 'provider_code': 'ModelArts.81004'}}
    assert attempts[0]['status'] == ledger[0]['status'] == 'failed'
    before = dump(path)
    for language in ('zh', 'en'):
        public = automatic.reading_status(settings, PAPER_ID, language)
        assert public['status'] == 'failed' and public['analysis']['error_code'] == 'provider_model_not_enabled'
        serialized = json.dumps(public, ensure_ascii=False)
        assert 'provider_code' not in serialized and 'http_status' not in serialized and 'ModelArts.81004' not in serialized
        assert PRIVATE_KEY not in serialized and PRIVATE_MESSAGE not in serialized and settings.analysis_api_key not in serialized
    assert dump(path) == before
    monkeypatch.setattr(service, 'stamp', lambda: '2099-07-30T00:00:01+00:00')
    assert automatic.process_batch(settings) == []
    assert len(state.calls) == 1 and rows(path, 'paper_analysis_attempts') == attempts and rows(path, 'analysis_call_reservations') == ledger
