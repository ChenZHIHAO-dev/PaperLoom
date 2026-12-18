"""登录、注册、会话与退出接口。

账号权限由服务端赋予。公开注册仅创建普通账户，管理员仍由部署配置初始化。
"""

import re
import secrets
import time
from collections import Counter, defaultdict, deque
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ..db import connect
from ..security import hash_password, session_hash, verify_password
from .dependencies import COOKIE_NAME, optional_user

router = APIRouter(prefix="/auth", tags=["auth"])
# 单进程内按客户端地址进行登录限流。
attempts: dict[str, deque] = defaultdict(deque)
USERNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{2,31}")


class RegistrationLimiter:
    """在单个应用进程中限制一分钟内的注册尝试与散列负载。"""

    def __init__(self):
        self.lock = Lock()
        self.attempts = deque()
        self.per_address = Counter()

    def check(self, peer: str):
        with self.lock:
            now = time.monotonic()
            while self.attempts and self.attempts[0][0] <= now - 60:
                _, expired = self.attempts.popleft()
                self.per_address[expired] -= 1
                if not self.per_address[expired]:
                    del self.per_address[expired]
            # 全局限制也给尝试队列设定了内存上限。
            if self.per_address[peer] >= 5 or len(self.attempts) >= 120:
                raise HTTPException(
                    429,
                    detail={"code": "registration_rate_limited", "message": "Please try again in a minute."},
                    headers={"Retry-After": "60"},
                )
            self.attempts.append((now, peer))
            self.per_address[peer] += 1


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class RegistrationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=80)
    password: str = Field(max_length=256)


def _issue_session(db, user_id: int, max_age: int) -> str:
    """令牌明文只交给客户端 cookie，数据库保留摘要与过期时间。"""
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
    db.execute("INSERT INTO sessions VALUES(?,?,?)", (session_hash(token), user_id, now + max_age))
    return token


def _session_response(response, settings, token, user):
    response.set_cookie(
        COOKIE_NAME, token, max_age=settings.session_days * 86400,
        httponly=True, secure=settings.cookie_secure, samesite="lax", path="/",
    )
    return {"user": user, "registration_open": settings.registration_open}


@router.get("/me")
def me(request: Request, user: dict | None = Depends(optional_user)):
    return {"user": user, "registration_open": request.app.state.settings.registration_open}


@router.post("/login")
def login(body: LoginInput, request: Request, response: Response):
    key = request.client.host if request.client else "unknown"
    now = time.time()
    recent = attempts[key]
    while recent and recent[0] <= now - 60:
        recent.popleft()
    if len(recent) >= 10:
        raise HTTPException(429, detail={"code": "login_rate_limited", "message": "Try again in a minute."}, headers={"Retry-After": "60"})
    recent.append(now)
    settings = request.app.state.settings
    with connect(settings.database_path) as db:
        user = db.execute("SELECT * FROM users WHERE username=?", (body.username,)).fetchone()
        if user is None:
            # 保留历史账户按原名登录，并让公开注册的账户忽略用户名大小写。
            user = db.execute(
                "SELECT * FROM users WHERE username=? COLLATE NOCASE AND role='reader' ORDER BY id LIMIT 1",
                (body.username,),
            ).fetchone()
        if user is None or not verify_password(body.password, user["password_hash"]):
            raise HTTPException(401, detail={"code": "invalid_credentials", "message": "Username or password is incorrect."})
        recent.clear()
        token = _issue_session(db, user["id"], settings.session_days * 86400)
        result = {key: user[key] for key in ("id", "username", "role")}
    return _session_response(response, settings, token, result)


@router.post("/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        with connect(request.app.state.settings.database_path) as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (session_hash(token),))
    response.delete_cookie(COOKIE_NAME, path="/", secure=request.app.state.settings.cookie_secure, httponly=True, samesite="lax")
    return {"ok": True}


@router.post("/register", status_code=201)
def register(body: RegistrationInput, request: Request, response: Response):
    settings = request.app.state.settings
    if not settings.registration_open:
        raise HTTPException(403, detail={"code": "registration_closed", "message": "Registration is closed."})
    username = body.username.strip()
    if not USERNAME.fullmatch(username):
        raise HTTPException(422, detail={"code": "invalid_username", "message": "Use 3–32 letters, numbers, underscores or hyphens, starting with a letter or number."})
    password = body.password
    if (not 8 <= len(password) <= 128 or not password.strip()
            or any(ord(char) < 32 or 127 <= ord(char) < 160 or 0xD800 <= ord(char) <= 0xDFFF for char in password)):
        raise HTTPException(422, detail={"code": "weak_password", "message": "Use 8–128 characters without control characters."})

    peer = request.client.host if request.client else "unknown"
    request.app.state.registration_limiter.check(peer)
    password_hash = hash_password(password)
    with connect(settings.database_path) as db:
        # 串行检查包含管理员在内的现有名称，避免两个并发请求创建大小写变体。
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone():
            raise HTTPException(409, detail={"code": "username_taken", "message": "That username is already in use."})
        user_id = db.execute(
            "INSERT INTO users(username,password_hash,role) VALUES(?,?,'reader')",
            (username, password_hash),
        ).lastrowid
        token = _issue_session(db, user_id, settings.session_days * 86400)
    return _session_response(response, settings, token, {"id": user_id, "username": username, "role": "reader"})
