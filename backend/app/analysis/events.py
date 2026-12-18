"""只推送当前账户相关资源版本；SSE 不生成论文、不联网、不写任务表。"""
import asyncio
import hashlib
import json
import sqlite3
import threading
import time

from fastapi import HTTPException

from ..auth.dependencies import COOKIE_NAME
from ..db import connect
from ..security import session_hash
from . import management, overview, service

POLL_SECONDS = 1
HEARTBEAT_SECONDS = 15
MAX_STREAM_SECONDS = 30


def _version(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def versions(base, user_id):
    """版本只依赖本人的安全元数据，不因他人任务或无关论文变更失效。"""
    day = service.stamp()[:10]
    with connect(base.database_path) as db:
        db.execute('BEGIN')
        profile = db.execute('''SELECT u.id,u.username,u.role,c.revision,c.updated_at
            FROM users u LEFT JOIN analysis_user_config c ON c.user_id=u.id WHERE u.id=?''', (user_id,)).fetchone()
        if profile is None:
            raise HTTPException(401, detail={'code': 'login_required', 'message': 'Sign in to save your work.'})
        jobs = overview.owned_jobs(db, user_id)
        tasks = overview.task_rows(db, user_id, jobs=jobs)
        attempts = overview.attempt_rows(db, user_id)
        reservations = overview.reservation_rows(db, user_id)
        chat_usage = overview.chat_usage_rows(db, user_id)
        translation_usage = overview.translation_usage_rows(db, user_id)
    # usage 同时驱动任务详情中的 token 列；正文/私密笔记/原始提供商回答不参与哈希。
    usage_data = [attempts, reservations,
                  [{key: job[key] for key in ('scope', 'id', 'status', 'model', 'recorded_usage')}
                   for job in jobs]]
    # tasks 中的用量不含日历日；午夜只让日额/今日统计与用量视图更新。
    paper_reservations = [row for row in reservations if row['owner_type'] in {'public', 'private'}]
    task_usage = _version([attempts, paper_reservations, usage_data[2]])
    today = [row for row in reservations if row['day'] == day and row['status'] != 'released']
    budget = {'used': len(today), 'reserved': sum(row['status'] == 'reserved' for row in today),
              'in_flight': sum(row['status'] == 'started' for row in today)}
    overview_data = [day, profile['revision'] or 0, budget, management.group_counts(tasks),
                     overview.completed_count(jobs, attempts, reservations, day)]
    return {'overview': _version([user_id, overview_data]), 'config': _version(dict(profile)),
            'tasks': _version([user_id, tasks, task_usage]),
            'usage': _version([user_id, day, usage_data, chat_usage, translation_usage])}


class _ChangeMonitor:
    """只读版本探针：无变更时不重扫账户任务，也不重新解析模型响应。"""
    def __init__(self, path):
        self.path, self.connection = path, None
        self.lock, self.closed = threading.Lock(), False

    def token(self, day):
        with self.lock:
            if self.closed:
                raise sqlite3.OperationalError('event monitor closed')
            if self.connection is None:
                self.connection = sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro',
                    uri=True, timeout=1, isolation_level=None, check_same_thread=False)
            return self.connection.execute('PRAGMA data_version').fetchone()[0], day

    def close(self):
        with self.lock:
            self.closed = True
            if self.connection is not None:
                self.connection.close()
                self.connection = None


def _session_valid(request, user):
    """流始终绑定建立连接时的 cookie；撤销/到期后不再发送账户数据。"""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return False
    with connect(request.app.state.settings.database_path) as db:
        row = db.execute('''SELECT s.user_id FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token_hash=? AND s.expires_at>?''', (session_hash(token), int(time.time()))).fetchone()
    return row is not None and row['user_id'] == user['id']


async def _pause(seconds):
    await asyncio.sleep(seconds)


def _event(name, data):
    return 'event: ' + name + '\ndata: ' + json.dumps(data, separators=(',', ':')) + '\n\n'


async def stream(request, user):
    """每个流只有协程和短时数据库读取；断开由 StreamingResponse 取消。"""
    started = time.monotonic()
    last, last_probe, heartbeat = None, None, started
    monitor = _ChangeMonitor(request.app.state.settings.database_path)
    try:
        while not await request.is_disconnected():
            # Uvicorn --reload 会先等活跃响应结束，再进入 lifespan.shutdown。
            # 有界连接会自动重连；相同资源版本不要求客户端重新 GET 数据。
            if time.monotonic() - started >= MAX_STREAM_SECONDS:
                return
            try:
                if not await asyncio.to_thread(_session_valid, request, user):
                    yield _event('auth_expired', {})
                    return
                probe = await asyncio.to_thread(monitor.token, service.stamp()[:10])
                current = None
                if probe != last_probe:
                    current = await asyncio.to_thread(versions, request.app.state.settings, user['id'])
                    last_probe = probe
            except HTTPException as error:
                if error.status_code in {401, 403}:
                    yield _event('auth_expired', {})
                return
            except sqlite3.Error:
                # 短暂写锁不泄露路径/资料，下次再做只读检查。
                current = None
            if await request.is_disconnected():
                return
            now = time.monotonic()
            if now - started >= MAX_STREAM_SECONDS:
                return
            if current is not None and current != last:
                if not await asyncio.to_thread(_session_valid, request, user):
                    yield _event('auth_expired', {})
                    return
                yield _event('change', current)
                last, heartbeat = current, now
            elif now - heartbeat >= HEARTBEAT_SECONDS:
                yield ': heartbeat\n\n'
                heartbeat = now
            remaining = MAX_STREAM_SECONDS - (time.monotonic() - started)
            if remaining <= 0:
                return
            await _pause(min(POLL_SECONDS, remaining))
    finally:
        # token/close 共用短锁；取消待处理读取时也等待其完成后关闭连接。
        await asyncio.to_thread(monitor.close)
