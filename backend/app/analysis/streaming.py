"""有界SSE接收；只拼接可见回答，思考字段不进入任何返回或错误审计。

本模块没有请求/重试入口。必须完整收到stop与[DONE]后才交给结构解析器。
"""
import errno
import json
import math
import time
from urllib.error import URLError

from .provider import ProviderError

MAX_CONTENT_BYTES = 1024 * 1024
MAX_LINE_BYTES = 256 * 1024
MAX_EVENT_BYTES = 256 * 1024
MAX_WIRE_BYTES = 64 * 1024 * 1024
READ_CHUNK_BYTES = 16 * 1024
READ_TIMEOUT_SECONDS = 60


def _timeout(error):
    cause = error.reason if isinstance(error, URLError) else error
    return isinstance(cause, TimeoutError) or getattr(cause, 'errno', None) == errno.ETIMEDOUT


def consume(response, *, deadline, clock=None, on_delta=None):
    """接收SSE或服务器同次返回的JSON，返回安全content/finish/usage审计。

    deadline使用monotonic绝对时间；clock可供离线测试注入。流式传输只按
    choice index0聚合delta.content，不保留reasoning_content/thinking等字段。
    """
    clock = time.monotonic if clock is None else clock
    chunks, content_bytes, finish, wire_bytes = [], 0, None, 0
    usage = {'input_tokens': None, 'output_tokens': None}

    def audit():
        return {'content': ''.join(chunks), 'finish_reason': finish, 'usage': dict(usage)}

    def fail(code):
        raise ProviderError(code)

    def check():
        remaining = deadline - clock()
        if remaining <= 0:
            fail('provider_timeout')
        return remaining

    def read():
        nonlocal wire_bytes
        remaining = check()
        # urllib.HTTPResponse没有公开的逐次读取timeout参数，实际socket在此路径；
        # 离线file-like response可无socket，仍受每次读前/读后的总截止检查。
        candidates = [response, getattr(response, '_sock', None), getattr(response, 'socket', None)]
        fp = getattr(response, 'fp', None)
        raw = getattr(fp, 'raw', None)
        candidates.extend((fp, raw, getattr(raw, '_sock', None)))
        for candidate in candidates:
            setter = getattr(candidate, 'settimeout', None)
            if callable(setter):
                setter(min(READ_TIMEOUT_SECONDS, remaining))
                break
        reader = getattr(response, 'read1', None)
        if not callable(reader):
            reader = response.read
        data = reader(READ_CHUNK_BYTES)
        check()
        if not isinstance(data, bytes):
            fail('invalid_model_response')
        wire_bytes += len(data)
        if wire_bytes > MAX_WIRE_BYTES:
            fail('invalid_model_response')
        return data

    def use_usage(value):
        if isinstance(value, dict):
            for key, name in (('prompt_tokens', 'input_tokens'), ('completion_tokens', 'output_tokens')):
                if key in value:
                    number = value[key]
                    if type(number) is int and number >= 0:
                        usage[name] = number  # 后续null/缺报不擦掉此前已知的累计用量。

    def append(value):
        nonlocal content_bytes
        if value is None:
            return
        if not isinstance(value, str):
            fail('invalid_model_response')
        size = len(value.encode('utf-8'))
        if content_bytes + size > MAX_CONTENT_BYTES:
            fail('invalid_model_response')
        if value:
            chunks.append(value)
            content_bytes += size
            if on_delta is not None:
                on_delta(value)

    def event(data):
        nonlocal finish
        if data.strip() == b'[DONE]':
            if finish != 'stop':
                fail('incomplete_model_output')
            return True
        value = json.loads(data)
        if not isinstance(value, dict):
            fail('invalid_model_response')
        if 'error' in value:
            fail('provider_unavailable')
        use_usage(value.get('usage'))
        choices = value.get('choices', [])
        if not isinstance(choices, list):
            fail('invalid_model_response')
        selected = [item for item in choices if isinstance(item, dict) and type(item.get('index')) is int and item['index'] == 0]
        if len(selected) > 1:
            fail('invalid_model_response')
        if selected:
            choice = selected[0]
            delta = choice.get('delta') or {}
            if not isinstance(delta, dict):
                fail('invalid_model_response')
            text = delta.get('content')
            if finish is not None and text:
                fail('invalid_model_response')
            append(text)
            reason = choice.get('finish_reason')
            if reason is not None:
                if not isinstance(reason, str) or (finish is not None and reason != finish):
                    fail('incomplete_model_output')
                finish = reason
        return False

    try:
        if type(deadline) not in (int, float) or not math.isfinite(deadline):
            fail('invalid_configuration')
        check()
        content_type = response.headers.get('Content-Type', '').lower()
        if 'json' in content_type:
            # 一些兼容端点忽略stream选项。接受这一次JSON响应，不重新发送请求。
            body = bytearray()
            while True:
                data = read()
                if not data:
                    break
                body.extend(data)
            value = json.loads(body)
            if not isinstance(value, dict):
                fail('invalid_model_response')
            use_usage(value.get('usage'))
            choices = value['choices']
            if not isinstance(choices, list) or not choices:
                fail('invalid_model_response')
            selected = [item for index, item in enumerate(choices) if isinstance(item, dict) and item.get('index', index) == 0]
            if len(selected) != 1 or not isinstance(selected[0].get('message'), dict):
                fail('invalid_model_response')
            finish = selected[0].get('finish_reason')
            append(selected[0]['message']['content'])
            if finish not in (None, 'stop'):
                fail('incomplete_model_output')
            return audit()
        if 'text/event-stream' not in content_type:
            fail('invalid_model_response')
        buffer, data_lines, event_bytes = bytearray(), [], 0

        def line(value):
            nonlocal event_bytes
            if len(value) > MAX_LINE_BYTES:
                fail('invalid_model_response')
            if not value:
                if data_lines:
                    data = b'\n'.join(data_lines)
                    data_lines.clear()
                    event_bytes = 0
                    return event(data)
                event_bytes = 0
                return False
            event_bytes += len(value) + 1
            if event_bytes > MAX_EVENT_BYTES:
                fail('invalid_model_response')
            if value.startswith(b':'):
                return False
            field, delimiter, payload = value.partition(b':')
            if field == b'data':
                if payload.startswith(b' '):
                    payload = payload[1:]
                data_lines.append(payload if delimiter else b'')
            return False

        while True:
            incoming = read()
            if incoming:
                buffer.extend(incoming)
            eof = not incoming
            while buffer:
                endings = [position for position in (buffer.find(b'\n'), buffer.find(b'\r')) if position >= 0]
                position = min(endings) if endings else None
                if position is None:
                    if len(buffer) > MAX_LINE_BYTES:
                        fail('invalid_model_response')
                    if not eof:
                        break
                    value = bytes(buffer)
                    buffer.clear()
                    if line(value):
                        return audit()
                    break
                if buffer[position] == 13 and position + 1 == len(buffer) and not eof:
                    break  # CRLF可以正好跨两个原始读取块。
                width = 2 if buffer[position] == 13 and position + 1 < len(buffer) and buffer[position + 1] == 10 else 1
                value = bytes(buffer[:position])
                del buffer[:position + width]
                if line(value):
                    return audit()
            if eof:
                # 完整的最后data行可在EOF dispatch，但没有[DONE]绝不发布答案。
                if data_lines and event(b'\n'.join(data_lines)):
                    return audit()
                fail('incomplete_model_output')
    except ProviderError as error:
        error.raw_response = audit()
        raise
    except (TimeoutError, URLError, OSError) as error:
        failure = ProviderError('provider_timeout' if _timeout(error) else 'provider_connection')
        failure.raw_response = audit()
        raise failure from None
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError, UnicodeError):
        failure = ProviderError('invalid_model_response')
        failure.raw_response = audit()
        raise failure from None
