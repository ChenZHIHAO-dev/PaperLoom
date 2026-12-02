import secrets
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..db import connect
from ..security import session_hash, verify_password
from .dependencies import COOKIE_NAME, optional_user

router = APIRouter(prefix="/auth", tags=["auth"])
attempts: dict[str, deque] = defaultdict(deque)


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


@router.get("/me")
def me(user: dict | None = Depends(optional_user)):
    return {"user": user, "registration_open": False}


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
        token = secrets.token_urlsafe(32)
        max_age = settings.session_days * 86400
        db.execute("DELETE FROM sessions WHERE expires_at<=?", (int(now),))
        db.execute("INSERT INTO sessions VALUES(?,?,?)", (session_hash(token), user["id"], int(now) + max_age))
        result = {"id": user["id"], "username": user["username"], "role": user["role"]}
    response.set_cookie(COOKIE_NAME, token, max_age=max_age, httponly=True, secure=settings.cookie_secure, samesite="lax", path="/")
    return {"user": result, "registration_open": False}


@router.post("/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        with connect(request.app.state.settings.database_path) as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (session_hash(token),))
    response.delete_cookie(COOKIE_NAME, path="/", secure=request.app.state.settings.cookie_secure, httponly=True, samesite="lax")
    return {"ok": True}


@router.post("/register")
def register():
    raise HTTPException(403, detail={"code": "registration_closed", "message": "Registration is not open. Use the administrator account."})
