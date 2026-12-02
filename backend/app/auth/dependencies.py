import time

from fastapi import HTTPException, Request

from ..db import connect
from ..security import session_hash

COOKIE_NAME = "paperloom_session"


def optional_user(request: Request) -> dict | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    with connect(request.app.state.settings.database_path) as db:
        row = db.execute("""
            SELECT users.id, users.username, users.role FROM sessions
            JOIN users ON users.id=sessions.user_id
            WHERE token_hash=? AND expires_at>?
        """, (session_hash(token), int(time.time()))).fetchone()
    return dict(row) if row else None


def require_user(request: Request) -> dict:
    user = optional_user(request)
    if user is None:
        raise HTTPException(401, detail={"code": "login_required", "message": "Sign in to save your work."})
    return user
