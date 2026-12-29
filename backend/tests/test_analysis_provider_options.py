"""兼容模型选项只检验离线请求，不访问提供商、不产生费用。"""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import provider
from app.settings import Settings


@pytest.fixture
def capture(tmp_path, monkeypatch):
    for key in ('ANALYSIS_JSON_MODE', 'ANALYSIS_THINKING', 'ANALYSIS_OUTPUT_TOKEN_PARAMETER', 'ANALYSIS_PROXY_URL'):
        monkeypatch.delenv(key, raising=False)
    requests = []
    class Response:
        headers = {'Content-Type': 'application/json'}
        content = '{"fixture":true}'
        finish_reason = 'stop'
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self, limit):
            return json.dumps({'choices': [{'finish_reason': self.finish_reason, 'message': {'content': self.content}}]}).encode()
    class Opener:
        def open(self, request, timeout):
            requests.append({'payload': json.loads(request.data), 'url': request.full_url, 'timeout': timeout})
            return Response()
    clients = []
    def build(*handlers):
        clients.append(handlers)
        return Opener()
    monkeypatch.setattr(provider, 'build_opener', build)
    settings = Settings(tmp_path / 'fixture.sqlite3', 'fixture-provider-admin', 'fixture-provider-password',
                        analysis_api_base_url='https://model.fixture.invalid/v1', analysis_api_key='fixture-secret',
                        analysis_model='fixture-exact-model-name', analysis_max_output_tokens=512)
    material = {'title': 'Synthetic source fixture', 'authors': ['Fixture Author'], 'scope': 'full_text',
                'blocks': [{'id': 'fixture-block', 'text': 'A source fixture supports no scientific claim.'}]}
    return SimpleNamespace(requests=requests, clients=clients, settings=settings, material=material, response_type=Response)


@pytest.mark.parametrize("thinking", [True, False])
def test_deepseek_official_payload_and_compatible_gateway(capture, thinking):
    settings = replace(capture.settings, analysis_thinking=thinking,
                       analysis_api_base_url="https://api.deepseek.com", analysis_model="deepseek-flash")
    provider.generate(settings, capture.material, "zh")
    request = capture.requests[-1]
    assert request["url"] == "https://api.deepseek.com/chat/completions"
    body = request["payload"]
    assert body["thinking"] == {"type": "enabled" if thinking else "disabled"}
    assert body["max_tokens"] == 512 and "max_completion_tokens" not in body
    assert "chat_template_kwargs" not in body
    provider.generate(replace(settings, analysis_api_base_url="https://api.deepseek.com.example.org"), capture.material, "zh")
    compatible = capture.requests[-1]["payload"]
    assert compatible["chat_template_kwargs"] == {"thinking": thinking}
    assert compatible["max_completion_tokens"] == 512 and "thinking" not in compatible


def test_default_payload_retains_json_mode_without_thinking_or_provider_changes(capture):
    result = provider.generate(capture.settings, capture.material, 'zh')
    assert result['content'] == {'fixture': True}
    assert len(capture.requests) == len(capture.clients) == 1
    request = capture.requests[0]
    payload = request['payload']
    assert set(payload) == {'model', 'messages', 'max_completion_tokens', 'stream', 'response_format'}
    assert payload['response_format'] == {'type': 'json_object'} and payload['max_completion_tokens'] == 512
    assert payload['model'] == 'fixture-exact-model-name' and request['url'] == 'https://model.fixture.invalid/v1/chat/completions'
    assert payload['stream'] is False and 'chat_template_kwargs' not in payload
    assert 'Return ONE JSON object' in payload['messages'][0]['content']
    assert json.loads(payload['messages'][1]['content']) == capture.material


def test_prompt_mode_omits_only_response_format_and_retains_strict_evidence_prompt(capture, monkeypatch):
    provider.generate(replace(capture.settings, analysis_json_mode='prompt'), capture.material, 'zh')
    payload = capture.requests[0]['payload']
    assert set(payload) == {'model', 'messages', 'max_completion_tokens', 'stream'}
    assert 'Return ONE JSON object' in payload['messages'][0]['content']
    assert 'exact source quotations' in payload['messages'][0]['content']
    assert 'valid block IDs' in payload['messages'][0]['content']
    assert 'Schema:' in payload['messages'][0]['content']
    assert 'chat_template_kwargs' not in payload


@pytest.mark.parametrize('value,expected', [('false', False), ('true', True)])
def test_explicit_thinking_option_is_a_boolean(capture, monkeypatch, value, expected):
    provider.generate(replace(capture.settings, analysis_json_mode='prompt', analysis_thinking=expected), capture.material, 'en')
    payload = capture.requests[0]['payload']
    assert payload['chat_template_kwargs'] == {'thinking': expected}
    assert type(payload['chat_template_kwargs']['thinking']) is bool
    assert 'response_format' not in payload
    assert len(capture.requests) == 1


@pytest.mark.parametrize('key,value', [
    ('analysis_json_mode', ''), ('analysis_json_mode', 'auto'), ('analysis_json_mode', 'PROMPT'),
    ('analysis_thinking', ''), ('analysis_thinking', '0'), ('analysis_thinking', 'yes'),
])
def test_invalid_explicit_options_fail_locally_without_creating_a_client_or_request(capture, monkeypatch, key, value):
    with pytest.raises(provider.ProviderError) as caught:
        provider.generate(replace(capture.settings, **{key: value}), capture.material, 'zh')
    assert caught.value.code == 'invalid_configuration'
    assert capture.clients == capture.requests == []


@pytest.mark.parametrize('raw', [' \n{"fixture":true}\n ', '```json\n{"fixture":true}\n```', '```\n{"fixture":true}\n```'])
def test_complete_json_object_or_one_complete_fence_is_parsed_without_changing_content(raw):
    assert provider.parse_content(raw) == {'fixture': True}


@pytest.mark.parametrize('raw', [
    'Here is the result:\n```json\n{"fixture":true}\n```',
    '```json\n{"fixture":true}\n```\nMore explanation.',
    '```json\n{"fixture":true}',
    '```json\n{"fixture":true}\n```\n```json\n{"other":true}\n```',
    '```python\n{"fixture":true}\n```',
    '{"fixture":true}\n{"other":true}',
    '```json\n{"fixture":\n```',
])
def test_explanations_multiple_blocks_and_incomplete_json_are_rejected(raw):
    with pytest.raises(provider.ProviderError) as caught:
        provider.parse_content(raw)
    assert caught.value.code == 'invalid_model_response'


def test_generate_accepts_complete_json_fence_from_one_offline_response(capture):
    capture.response_type.content = '```json\n{"fixture":true}\n```'
    assert provider.generate(capture.settings, capture.material, 'zh')['content'] == {'fixture': True}
    assert len(capture.requests) == 1


def test_truncated_finish_reason_is_rejected_before_fence_parsing(capture, monkeypatch):
    capture.response_type.content = '```json\n{"fixture":true}\n```'
    capture.response_type.finish_reason = 'length'
    monkeypatch.setattr(provider, 'parse_content', lambda *args: pytest.fail('Truncation cannot be repaired by parsing'))
    with pytest.raises(provider.ProviderError) as caught:
        provider.generate(capture.settings, capture.material, 'zh')
    assert caught.value.code == 'incomplete_model_output' and len(capture.requests) == 1


def test_environment_options_never_override_personal_profile(capture, monkeypatch):
    monkeypatch.setenv('ANALYSIS_JSON_MODE', 'invalid-old-option')
    monkeypatch.setenv('ANALYSIS_THINKING', 'invalid-old-option')
    monkeypatch.setenv('ANALYSIS_OUTPUT_TOKEN_PARAMETER', 'max_tokens')
    monkeypatch.setenv('ANALYSIS_PROXY_URL', 'http://stale.proxy.invalid:9999')
    provider.generate(capture.settings, capture.material, 'zh')
    payload = capture.requests[0]['payload']
    assert payload['response_format'] == {'type': 'json_object'}
    assert 'chat_template_kwargs' not in payload and payload['max_completion_tokens'] == 512
    assert capture.clients[0][0].proxies == {}


@pytest.mark.parametrize('parameter', ['max_tokens', 'max_completion_tokens'])
def test_personal_output_parameter_and_proxy_are_used(capture, parameter):
    settings = replace(capture.settings, analysis_output_token_parameter=parameter,
                       analysis_proxy_url='http://fixture.proxy.invalid:8787')
    provider.generate(settings, capture.material, 'zh')
    payload = capture.requests[0]['payload']
    assert payload[parameter] == 512
    assert ('max_tokens' if parameter == 'max_completion_tokens' else 'max_completion_tokens') not in payload
    assert capture.clients[0][0].proxies == {'http': settings.analysis_proxy_url, 'https': settings.analysis_proxy_url}
