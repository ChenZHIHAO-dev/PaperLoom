"""将有效会话解析为用户，供公开接口和需登录接口分别依赖。"""

import time

from fastapi import HTTPException, Request

from ..db import connect
from ..security import session_hash

COOKIE_NAME = "paperloom_session"


def optional_user(request: Request) -> dict | None:
    """从 cookie 查询未过期会话；游客或失效会话返回 None。

    仅返回账户标识、名称与角色，不把密码哈希带入接口结果。
    """
    expected = request.headers.get("X-PaperLoom-Owner")
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    with connect(request.app.state.settings.database_path) as db:
        row = db.execute("""
            SELECT users.id, users.username, users.role FROM sessions
            JOIN users ON users.id=sessions.user_id
            WHERE token_hash=? AND expires_at>?
        """, (session_hash(token), int(time.time()))).fetchone()
    if expected is not None and (row is None or str(row["id"]) != expected):
        raise HTTPException(401, detail={"code": "session_changed", "message": "The signed-in account has changed."})
    return dict(row) if row else None


def require_user(request: Request) -> dict:
    """复用会话解析，未登录时以 401 终止需鉴权的操作。"""
    user = optional_user(request)
    if user is None:
        raise HTTPException(401, detail={"code": "login_required", "message": "Sign in to save your work."})
    return user


def session_is_valid(request: Request, user: dict) -> bool:
    """Recheck an existing event stream's original session without changing it."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return False
    with connect(request.app.state.settings.database_path) as db:
        row = db.execute('''SELECT s.user_id FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token_hash=? AND s.expires_at>?''', (session_hash(token), int(time.time()))).fetchone()
    return row is not None and row['user_id'] == user['id']
