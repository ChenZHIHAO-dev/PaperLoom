"""Owner-authenticated event snapshots; connecting cannot create model work."""
import asyncio
import json
import sqlite3
import time

from fastapi import HTTPException

from ..auth.dependencies import session_is_valid
from . import service

MAX_STREAM_SECONDS = 30
HEARTBEAT_SECONDS = 15
POLL_SECONDS = 0.3


def event(name, data):
    return 'event: ' + name + '\ndata: ' + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n\n'


async def _pause(seconds):
    await asyncio.sleep(seconds)


async def stream(request, user, conversation_id):
    started = heartbeat = time.monotonic()
    last = None
    while not await request.is_disconnected():
        if time.monotonic() - started >= MAX_STREAM_SECONDS:
            return
        try:
            if not await asyncio.to_thread(session_is_valid, request, user):
                yield event('auth_expired', {})
                return
            current = await asyncio.to_thread(service.latest, request.app.state.settings, user['id'], conversation_id)
        except HTTPException as exc:
            if exc.status_code in {401, 403}:
                yield event('auth_expired', {})
            else:
                yield event('done', {})
            return
        except sqlite3.Error:
            await _pause(POLL_SECONDS)
            continue
        if await request.is_disconnected():
            return
        if current is not None and current != last:
            if not await asyncio.to_thread(session_is_valid, request, user):
                yield event('auth_expired', {})
                return
            yield event('turn', current)
            last, heartbeat = current, time.monotonic()
        if current is None or current['status'] not in service.ACTIVE:
            yield event('done', {})
            return
        if time.monotonic() - heartbeat >= HEARTBEAT_SECONDS:
            yield ': heartbeat\n\n'
            heartbeat = time.monotonic()
        remaining = MAX_STREAM_SECONDS - (time.monotonic() - started)
        if remaining <= 0:
            return
        await _pause(min(POLL_SECONDS, remaining))
