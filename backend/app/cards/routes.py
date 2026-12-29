"""卡片列表不触发采集或生成。只有本人可以读取草稿、编辑或归档。"""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from ..auth.dependencies import optional_user, require_user
from . import store
from .models import REQUEST_BYTES, CardInput, Preferences, reject

router = APIRouter(prefix="/cards", tags=["cards"])


@router.get("")
def cards(request: Request, scope: Literal["published", "mine", "candidate"] = "published",
          status: Literal["draft", "published", "archived"] | None = None,
          sort: Literal["newest", "oldest"] = "newest",
          paper_id: str | None = Query(None, min_length=1, max_length=512),
          q: str = Query("", max_length=200), tag: str = Query("", max_length=32),
          offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=100),
          user: dict | None = Depends(optional_user)):
    if scope != "published" and not user:
        reject("authentication_required", 401)
    return store.browse(request.app.state.settings.database_path, user["id"] if user else None,
                        scope, status, tag.strip(), q, offset, limit, sort=sort, paper_id=paper_id)


@router.get("/preferences")
def preferences(request: Request, user: dict | None = Depends(optional_user)):
    return store.preferences(request.app.state.settings.database_path, user["id"] if user else None)


@router.put("/preferences")
def update_preferences(request: Request, body: Preferences, user: dict = Depends(require_user)):
    return store.preferences(request.app.state.settings.database_path, user["id"], body.tags)


@router.get("/{card_id}")
def detail(card_id: str, request: Request, user: dict | None = Depends(optional_user)):
    item = store.get_card(request.app.state.settings.database_path, card_id, user["id"] if user else None)
    if not item:
        reject("card_not_found", 404)
    return item


@router.get("/{card_id}/images/{image_id}")
def figure(request: Request, card_id: str, image_id: str, user: dict | None = Depends(optional_user)):
    mime, data = store.image(request.app.state.settings.database_path, user["id"] if user else None, card_id, image_id)
    return Response(data, media_type=mime, headers={"X-Content-Type-Options": "nosniff"})


async def _save(request, user, card_id=None):
    """限制含图片的 JSON 总长，分块传输也不能绕过。避免错误详情回显私有笔记或图像。"""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        reject("invalid_card", 415)
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdigit() and len(declared) <= 12 and int(declared) > REQUEST_BYTES:
        reject("card_too_large", 413)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > REQUEST_BYTES:
            reject("card_too_large", 413)
        data.extend(chunk)
    try:
        value = CardInput.model_validate_json(data)
    except ValidationError:
        reject()
    return await run_in_threadpool(store.write, request.app.state.settings.database_path, user["id"], value, card_id)


@router.post("", status_code=201)
async def create(request: Request, user: dict = Depends(require_user)):
    return await _save(request, user)


@router.put("/{card_id}")
async def edit(request: Request, card_id: str, user: dict = Depends(require_user)):
    return await _save(request, user, card_id)
