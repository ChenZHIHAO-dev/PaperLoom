"""登录、退出及当前账户 API。

密码验证、会话存储和 cookie 设置在此完成；请求中的账户字段不代替会话鉴权。
"""

import secrets
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..db import connect
from ..security import session_hash, verify_password
from .dependencies import COOKIE_NAME, optional_user

router = APIRouter(prefix="/auth", tags=["auth"])
# 单进程内按客户端地址进行登录限流；多实例需要单独设计共享限流状态。
attempts: dict[str, deque] = defaultdict(deque)


# 只接收登录字段，长度校验由 Pydantic 在进入处理函数前完成。
class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


# 前端据此恢复登录状态；游客 user 为 None，注册状态始终明确返回。
@router.get("/me")
def me(user: dict | None = Depends(optional_user)):
    return {"user": user, "registration_open": False}


# 验证凭据后创建不透明会话，同时在响应中写入 HttpOnly cookie。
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
        if user is None or not verify_password(body.password, user["password_hash"]):
            raise HTTPException(401, detail={"code": "invalid_credentials", "message": "Username or password is incorrect."})
        recent.clear()
        # 原 token 仅交给客户端 cookie；数据库用摘要作为查询键。
        token = secrets.token_urlsafe(32)
        max_age = settings.session_days * 86400
        db.execute("DELETE FROM sessions WHERE expires_at<=?", (int(now),))
        db.execute("INSERT INTO sessions VALUES(?,?,?)", (session_hash(token), user["id"], int(now) + max_age))
        result = {"id": user["id"], "username": user["username"], "role": user["role"]}
    # Secure 由部署配置决定，本地 HTTP 与生产 HTTPS 分别配置。
    response.set_cookie(COOKIE_NAME, token, max_age=max_age, httponly=True, secure=settings.cookie_secure, samesite="lax", path="/")
    return {"user": result, "registration_open": False}


# 撤销当前 cookie 对应的会话并清除 cookie，重复退出也可安全完成。
@router.post("/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        with connect(request.app.state.settings.database_path) as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (session_hash(token),))
    response.delete_cookie(COOKIE_NAME, path="/", secure=request.app.state.settings.cookie_secure, httponly=True, samesite="lax")
    return {"ok": True}


# 注册入口保留明确的 403 状态，当前不创建新账户。
@router.post("/register")
def register():
    raise HTTPException(403, detail={"code": "registration_closed", "message": "Registration is not open. Use the administrator account."})
