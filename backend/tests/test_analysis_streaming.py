"""可选SSE传输的离线费用/边界检查，不表示真实论文审阅质量合格。"""

import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analysis import automatic, evidence, materials, provider, runtime, service, streaming
from app.settings import Settings, get_settings
from test_analysis_automatic import PAPER_ID, app, settings, offline, rows
from test_analysis_api_pipeline import api_app, config, dump, public_material, rich_content, reviewed_content, assert_full_source


PRIVATE_THOUGHT = "PRIVATE-STREAM-REASONING-NEVER-PERSIST"
PRIVATE_ERROR = "PRIVATE-STREAM-ERROR-MESSAGE-NEVER-PUBLISH"


def event(value, newline="\n"):
    return ("data: " + json.dumps(value, ensure_ascii=False, separators=(",", ":")) + newline * 2).encode("utf-8")


def delta(text=None, *, reasoning=False, index=0):
    value = {"content": text}
    if reasoning:
        value.update(reasoning_content=PRIVATE_THOUGHT, reasoning=PRIVATE_THOUGHT, thinking=PRIVATE_THOUGHT)
    return {"choices": [{"index": index, "delta": value, "finish_reason": None}]}


def stop():
    return {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}


def stream_bytes(content, *, done=True, finish="stop", newline="\n", usage=None):
    pieces = [event(delta(None, reasoning=True), newline)]
    for cursor in range(0, len(content), 137):
        pieces.append(event(delta(content[cursor:cursor + 137]), newline))
    if finish is not None:
        pieces.append(event({"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}, newline))
    if usage is not None:
        pieces.append(event({"choices": [], "usage": usage}, newline))
    if done:
        pieces.append(("data: [DONE]" + newline * 2).encode())
    return b"".join(pieces)


class ByteResponse:
    """read1边界可切开UTF8/SSE行，并可精确模拟读超时，无实际socket。"""

    def __init__(self, body, *, content_type="text/event-stream; charset=utf-8", chunks=None, fail_read=None, on_read=None):
        self.headers = {"Content-Type": content_type}
        self.pending = list(chunks) if chunks is not None else [body]
        self.reads = 0
        self.fail_read, self.on_read = fail_read, on_read

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read1(self, size):
        self.reads += 1
        if self.on_read:
            self.on_read(self.reads)
        if self.reads == self.fail_read:
            raise TimeoutError("PRIVATE SOCKET TIMEOUT")
        if not self.pending:
            return b""
        value = self.pending.pop(0)
        if len(value) > size:
            self.pending.insert(0, value[size:])
        return value[:size]

    def read(self, size):
        return self.read1(size)


@pytest.fixture(autouse=True)
def no_live_transport(monkeypatch):
    for key in ("ANALYSIS_JSON_MODE", "ANALYSIS_THINKING", "ANALYSIS_OUTPUT_TOKEN_PARAMETER", "ANALYSIS_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(provider, "build_opener", lambda *args: pytest.fail("Use the offline stream transport"))
    monkeypatch.setattr(materials, "fetch_transport", lambda *args: pytest.fail("No source network in SSE tests"))


@pytest.fixture
def transport(tmp_path, monkeypatch):
    state = SimpleNamespace(requests=[], responses=[])

    class Opener:
        def open(self, request, timeout):
            payload = json.loads(request.data)
            state.requests.append({"payload": payload, "headers": dict(request.header_items()), "timeout": timeout})
            assert state.responses, "A retry or unexpected HTTP request exhausted the offline responses"
            response = state.responses.pop(0)
            return response(payload) if callable(response) else response

    monkeypatch.setattr(provider, "build_opener", lambda *args: Opener())
    state.settings = Settings(tmp_path / "stream.sqlite3", "fixture-admin", "fixture-password",
                              analysis_api_base_url="https://model.fixture.invalid/v1", analysis_api_key="fixture-secret",
                              analysis_model="fixture-stream-model", analysis_stream=True)
    state.material = {"title": "Synthetic transport fixture", "authors": ["Fixture Author"], "scope": "abstract",
                      "blocks": [{"id": "abstract-1", "text": "An acquired source used only for transport tests."}]}
    return state


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_exact_utf8_content_survives_arbitrary_read_boundaries_and_usage_is_cumulative(newline):
    text = '{"解释":"中文引文🙂保持原样","escaped":"\\n"}'
    body = (b": heartbeat\n\n" + event(delta(None, reasoning=True), newline)
            + event({"choices": [{"index": 1, "delta": {"content": "IGNORE-OTHER-CHOICE"}},
                                    {"index": 0, "delta": {"content": text[:9]}, "finish_reason": None}],
                     "usage": {"prompt_tokens": 1, "completion_tokens": 2}}, newline)
            + event(delta(text[9:]), newline)
            + event({**stop(), "usage": {"prompt_tokens": 10, "completion_tokens": 20}}, newline)
            + event({"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 21}}, newline)
            + ("data: [DONE]" + newline * 2).encode())
    response = ByteResponse(b"", chunks=[body[index:index + 1] for index in range(len(body))])
    audit = streaming.consume(response, deadline=100, clock=lambda: 0)
    assert audit == {"content": text, "finish_reason": "stop", "usage": {"input_tokens": 11, "output_tokens": 21}}
    assert PRIVATE_THOUGHT not in json.dumps(audit)


def test_invalid_later_usage_never_erases_a_valid_total_or_invents_an_unknown_total():
    body = (event({**delta("complete content"), "usage": {"prompt_tokens": 42}})
            + event({"choices": [], "usage": {"prompt_tokens": None, "completion_tokens": None}})
            + event({"choices": [], "usage": {"prompt_tokens": -1, "completion_tokens": False}})
            + event({**stop(), "usage": {"prompt_tokens": "invalid", "completion_tokens": "invalid"}})
            + b"data: [DONE]\n\n")
    audit = streaming.consume(ByteResponse(body), deadline=100, clock=lambda: 0)
    assert audit["content"] == "complete content" and audit["finish_reason"] == "stop"
    assert audit["usage"] == {"input_tokens": 42, "output_tokens": None}


@pytest.mark.parametrize("finish,done", [(None, True), ("stop", False), ("length", True), ("content_filter", True)])
def test_complete_json_is_not_success_without_stop_and_done(finish, done):
    response = ByteResponse(stream_bytes('{"fixture":true}', finish=finish, done=done))
    with pytest.raises(provider.ProviderError) as caught:
        streaming.consume(response, deadline=100, clock=lambda: 0)
    assert caught.value.code == "incomplete_model_output"
    assert PRIVATE_THOUGHT not in json.dumps(getattr(caught.value, "raw_response", {}))


@pytest.mark.parametrize("bad_event,code", [
    (b"data: not-json\n\n", "invalid_model_response"),
    (event([]), "invalid_model_response"),
    (event({"choices": None}), "invalid_model_response"),
    (event({"choices": "bad"}), "invalid_model_response"),
    (event({"choices": [{"index": 0, "delta": {"content": 123}}]}), "invalid_model_response"),
    (b"event: error\ndata: " + json.dumps({"error": {"message": PRIVATE_ERROR}}).encode() + b"\n\n", "provider_unavailable"),
    (b"data: \xff\n\n", "invalid_model_response"),
])
def test_malformed_or_error_events_fail_without_retaining_provider_message(bad_event, code):
    with pytest.raises(provider.ProviderError) as caught:
        streaming.consume(ByteResponse(bad_event), deadline=100, clock=lambda: 0)
    assert caught.value.code == code
    assert PRIVATE_ERROR not in json.dumps(getattr(caught.value, "raw_response", {}))


@pytest.mark.parametrize("bound", ["MAX_CONTENT_BYTES", "MAX_LINE_BYTES", "MAX_EVENT_BYTES", "MAX_WIRE_BYTES"])
def test_stream_limits_fail_closed_instead_of_growing_without_bound(monkeypatch, bound):
    monkeypatch.setattr(streaming, bound, 64)
    body = stream_bytes("x" * 65)
    with pytest.raises(provider.ProviderError) as caught:
        streaming.consume(ByteResponse(body), deadline=100, clock=lambda: 0)
    assert caught.value.code == "invalid_model_response"
    assert PRIVATE_THOUGHT not in json.dumps(getattr(caught.value, "raw_response", {}))


@pytest.mark.parametrize("timeout", ["deadline", "socket"])
def test_deadline_and_socket_timeout_keep_only_safe_partial_content(timeout):
    clock = SimpleNamespace(now=0)
    initial = event(delta('{"partial":"中文', reasoning=True))
    response = ByteResponse(b"", chunks=[initial, event(delta("not-read"))],
                            fail_read=2 if timeout == "socket" else None,
                            on_read=(lambda count: setattr(clock, "now", 2) if count == 2 else None) if timeout == "deadline" else None)
    with pytest.raises(provider.ProviderError) as caught:
        streaming.consume(response, deadline=1, clock=lambda: clock.now)
    assert caught.value.code == "provider_timeout"
    audit = caught.value.raw_response
    assert audit["content"] == '{"partial":"中文' and audit["finish_reason"] is None
    assert audit["usage"] == {"input_tokens": None, "output_tokens": None}
    assert set(audit) == {"content", "finish_reason", "usage"}
    assert PRIVATE_THOUGHT not in json.dumps(audit) and "PRIVATE SOCKET" not in json.dumps(audit)


@pytest.mark.parametrize("limit", [None, 512])
@pytest.mark.parametrize("phase", ["generate", "review"])
def test_stream_flag_changes_only_transport_and_preserves_sources_fact_order_and_thinking(transport, monkeypatch, limit, phase):
    monkeypatch.setenv("ANALYSIS_THINKING", "true")
    monkeypatch.setenv("ANALYSIS_JSON_MODE", "prompt")
    part = runtime.prepare_part(evidence.prepare_parts(public_material())[0])
    draft = rich_content(runtime.request(part, "generate"))
    wire = runtime.request(part, phase, draft=draft if phase == "review" else None, diagnostics=[])
    settings = replace(transport.settings, analysis_max_output_tokens=limit, analysis_timeout_seconds=1800)
    transport.responses.extend([ByteResponse(stream_bytes('{"fixture":true}')),
                                ByteResponse(json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": '{"fixture":true}'}}]}).encode(), content_type="application/json")])
    provider.generate(settings, wire, "zh")
    provider.generate(replace(settings, analysis_stream=False), wire, "zh")
    stream, legacy = transport.requests
    assert stream["payload"]["stream"] is True and stream["payload"]["stream_options"] == {"include_usage": True}
    assert legacy["payload"]["stream"] is False and "stream_options" not in legacy["payload"]
    comparable = deepcopy(stream["payload"])
    comparable.pop("stream_options")
    comparable["stream"] = False
    assert comparable == legacy["payload"]
    assert comparable["chat_template_kwargs"] == {"thinking": True}
    assert "response_format" not in comparable
    assert ("max_completion_tokens" in comparable) == (limit is not None) and "max_tokens" not in comparable
    if limit is not None: assert comparable["max_completion_tokens"] == limit
    assert stream["timeout"] <= 60 and stream["timeout"] > 0
    assert "text/event-stream" in next(value for name, value in stream["headers"].items() if name.lower() == "accept")
    sent = json.loads(stream["payload"]["messages"][1]["content"])
    assert list(sent)[-1] == "source_units"
    if phase == "review": assert list(sent)[:3] == ["draft", "program_diagnostics", "diagnostic_targets"]
    assert_full_source(public_material(), sent)
    system = comparable["messages"][0]["content"]
    assert system.index('"facts":') < system.index('"text_zh":')
    assert "stream" not in provider.profile()
    assert automatic.policy_for(settings, "zh") == automatic.policy_for(replace(settings, analysis_stream=False), "zh")


def test_json_content_type_fallback_uses_the_same_request_and_keeps_legacy_false_unchanged(transport, monkeypatch):
    text = '{"fixture":"中文"}'
    body = json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": text, "reasoning_content": PRIVATE_THOUGHT}}],
                       "usage": {"prompt_tokens": 8, "completion_tokens": 13}}, ensure_ascii=False).encode()
    transport.responses.append(ByteResponse(body, content_type="application/json"))
    result = provider.generate(transport.settings, transport.material, "zh")
    assert result["content"] == {"fixture": "中文"} and result["usage"] == {"input_tokens": 8, "output_tokens": 13}
    assert PRIVATE_THOUGHT not in json.dumps(result)
    assert len(transport.requests) == 1 and transport.responses == []
    transport.responses.append(ByteResponse(body, content_type="application/json"))
    monkeypatch.setattr(streaming, "consume", lambda *args, **kwargs: pytest.fail("Legacy false must not consume SSE"))
    result = provider.generate(replace(transport.settings, analysis_stream=False), transport.material, "zh")
    assert result["content"] == {"fixture": "中文"} and len(transport.requests) == 2
    assert transport.requests[-1]["payload"]["stream"] is False and "stream_options" not in transport.requests[-1]["payload"]


@pytest.mark.parametrize("failure,code", [("missing_done", "incomplete_model_output"), ("error", "provider_unavailable"), ("timeout", "provider_timeout")])
def test_provider_never_retries_a_broken_stream_and_keeps_partial_audit_private(transport, failure, code):
    content = '{"fixture":true}'
    body = stream_bytes(content, done=failure != "missing_done")
    if failure == "error": body = event({"error": {"message": PRIVATE_ERROR}})
    response = ByteResponse(body)
    if failure == "timeout":
        response = ByteResponse(b"", chunks=[event(delta(content[:8], reasoning=True))], fail_read=2)
    transport.responses.append(response)
    with pytest.raises(provider.ProviderError) as caught:
        provider.generate(transport.settings, transport.material, "zh")
    assert caught.value.code == code and len(transport.requests) == 1
    assert PRIVATE_THOUGHT not in json.dumps(getattr(caught.value, "raw_response", {}))
    assert PRIVATE_ERROR not in json.dumps(getattr(caught.value, "raw_response", {}))


@pytest.mark.parametrize("failure", [None, "missing_done", "timeout", "initial_missing_done", "initial_timeout"])
def test_real_offline_pipeline_has_only_two_phases_and_get_restart_or_locale_never_add_http(api_app, monkeypatch, transport, failure):
    api_app.state.settings = replace(config(api_app), analysis_stream=True, analysis_timeout_seconds=1800)
    monkeypatch.setattr(service, "generate", provider.generate)

    def model_response(payload):
        request = json.loads(payload["messages"][1]["content"])
        phase = request["analysis_phase"]
        content = rich_content(request) if phase == "generate" else reviewed_content(request)
        text = json.dumps(content, ensure_ascii=False)
        failed_phase = "generate" if failure and failure.startswith("initial_") else "review"
        kind = failure.removeprefix("initial_") if failure else None
        if phase == failed_phase and kind == "timeout":
            return ByteResponse(b"", chunks=[event(delta(text[:40], reasoning=True))], fail_read=2)
        return ByteResponse(stream_bytes(text, done=not (phase == failed_phase and kind == "missing_done"),
                                         usage={"prompt_tokens": 100, "completion_tokens": 50}))

    transport.responses.extend([model_response, model_response])
    automatic.process_batch(config(api_app))
    path = config(api_app).database_path
    expected_phases = ["generate"] if failure and failure.startswith("initial_") else ["generate", "review"]
    assert len(transport.requests) == len(expected_phases)
    assert [json.loads(request["payload"]["messages"][1]["content"])["analysis_phase"] for request in transport.requests] == expected_phases
    assert len(rows(path)) == 1 and len(rows(path, "paper_analysis_attempts")) == len(expected_phases)
    assert len(rows(path, "analysis_call_reservations")) == len(expected_phases)
    assert rows(path)[0]["status"] == ("completed" if failure is None else "failed")
    assert PRIVATE_THOUGHT not in dump(path)
    for language in ("zh", "en", "zh"):
        result = automatic.reading_status(config(api_app), PAPER_ID, language)
        assert result["analysis"]["id"] == rows(path)[0]["id"]
        assert bool(result["analysis"]["result"]) is (failure is None)
        assert PRIVATE_THOUGHT not in json.dumps(result)
    automatic.initialize(path)
    monkeypatch.setattr(service, "stamp", lambda: "2099-10-10T00:00:00+00:00")
    before = dump(path)
    assert automatic.process_batch(config(api_app)) == []
    assert automatic.process_batch(replace(config(api_app), analysis_stream=False)) == []
    assert len(transport.requests) == len(expected_phases) and dump(path) == before


@pytest.mark.parametrize("stream_value,expected", [(None, False), ("false", False), ("true", True)])
@pytest.mark.parametrize("timeout,expected_timeout", [(None, 45), ("1800", 1800), ("9999", 3600), ("1", 5)])
def test_environment_stream_defaults_and_timeout_bounds(monkeypatch, stream_value, expected, timeout, expected_timeout):
    import app.settings as module
    monkeypatch.setattr(module, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setenv("ADMIN_PASSWORD", "fixture-stream-settings-password")
    if stream_value is None: monkeypatch.delenv("ANALYSIS_STREAM", raising=False)
    else: monkeypatch.setenv("ANALYSIS_STREAM", stream_value)
    if timeout is None: monkeypatch.delenv("ANALYSIS_TIMEOUT_SECONDS", raising=False)
    else: monkeypatch.setenv("ANALYSIS_TIMEOUT_SECONDS", timeout)
    settings = get_settings()
    assert settings.analysis_stream is expected and settings.analysis_timeout_seconds == expected_timeout
