"""收藏和笔记 API；所有者由有效会话确定。

以用户和论文的复合键更新记录，论文来源更新不会重建这些用户记录。
"""
# 本模块提供收藏与笔记相关的 API。

import asyncio
from typing import Literal
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ..auth.dependencies import require_user
from ..cards import bookmarks
from ..db import connect
from ..papers.repository import get_paper, list_saved_papers
from . import collection, folders, local_papers

router = APIRouter(prefix="/library", tags=["library"])


# 客户端只提交收藏状态，不能指定记录所有者。
class SaveInput(BaseModel):
    saved: bool



# 控制笔记字符数，避免单次写入无界增长。
class NoteInput(BaseModel):
    note: str = Field(max_length=20_000)


# 从当前账户的关联结果筛出已收藏论文。
@router.get("")
def library(request: Request, user: dict = Depends(require_user)):
    items = list_saved_papers(request.app.state.settings.database_path, user["id"])
    items.extend(bookmarks.records(request.app.state.settings.database_path, user["id"]))
    return {"items": items, "total": len(items)}


class LocalPaperUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(None, max_length=300)
    note: str | None = Field(None, max_length=20_000)


@router.get("/collection")
def personal_collection(request: Request, source: Literal["all", "local", "cloud"] = "all",
                        filter: Literal["all", "notes"] = "all",
                        q: str = Query("", max_length=300),
                        folder: str | None = Query(None, max_length=32),
                        offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=100),
                        user: dict = Depends(require_user)):
    return collection.browse(request.app.state.settings.database_path, user["id"], source, filter, q,
                             offset, limit, folder)


class FolderName(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=64)


class NewFolder(FolderName):
    parent_id: str | None = Field(None, max_length=32)


class FolderMove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["cloud", "local"]
    paper_id: str = Field(min_length=1, max_length=512)
    folder_id: str | None = Field(max_length=32)


@router.post("/folders", status_code=201)
def create_folder(value: NewFolder, request: Request, user: dict = Depends(require_user)):
    return folders.write_folder(request.app.state.settings.database_path, user["id"], value.name, value.parent_id)


@router.patch("/folders/{folder_id}")
def rename_folder(folder_id: str, value: FolderName, request: Request, user: dict = Depends(require_user)):
    return folders.write_folder(request.app.state.settings.database_path, user["id"], value.name, folder_id=folder_id)


@router.delete("/folders/{folder_id}", status_code=204)
def delete_folder(folder_id: str, request: Request, user: dict = Depends(require_user)):
    folders.remove(request.app.state.settings.database_path, user["id"], folder_id)
    return Response(status_code=204)


@router.put("/folders/assignment", status_code=204)
def move_paper(value: FolderMove, request: Request, user: dict = Depends(require_user)):
    folders.move(request.app.state.settings.database_path, user["id"], value.kind, value.paper_id, value.folder_id)
    return Response(status_code=204)


@router.post("/local", status_code=201)
async def upload_local_pdf(request: Request, response: Response, user: dict = Depends(require_user)):
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdigit() and len(declared) <= 12 and int(declared) > local_papers.MAX_PDF_BYTES:
        local_papers.error("local_pdf_too_large", 413)
    try:
        filename = unquote(request.headers.get("x-filename", ""), errors="strict")
    except UnicodeError:
        local_papers.error("invalid_local_upload")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > local_papers.MAX_PDF_BYTES:
            local_papers.error("local_pdf_too_large", 413)
        body.extend(chunk)
    result = await asyncio.to_thread(
        local_papers.save_pdf, request.app.state.settings.database_path, user["id"], bytes(body),
        filename, request.headers.get("content-type", ""),
    )
    if result["duplicate"]:
        response.status_code = 200
    return result


@router.patch("/local/{paper_id}")
def update_local_paper(paper_id: str, value: LocalPaperUpdate, request: Request, user: dict = Depends(require_user)):
    return local_papers.update(request.app.state.settings.database_path, user["id"], paper_id,
                               value.title, value.note)


@router.delete("/local/{paper_id}", status_code=204)
def delete_local_paper(paper_id: str, request: Request, user: dict = Depends(require_user)):
    local_papers.remove(request.app.state.settings.database_path, user["id"], paper_id)
    return Response(status_code=204)


@router.get("/local/{paper_id}/pdf")
def download_local_paper(paper_id: str, request: Request, user: dict = Depends(require_user)):
    name, contents = local_papers.pdf(request.app.state.settings.database_path, user["id"], paper_id)
    return Response(
        contents, media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=paper.pdf; filename*=UTF-8''" + quote(name, safe=""),
                 "Cache-Control": "private, no-store", "Content-Security-Policy": "sandbox",
                 "X-Content-Type-Options": "nosniff"},
    )


# 幂等设置收藏标志；取消收藏保留已有笔记。
@router.put("/{paper_id}")
def save(paper_id: str, body: SaveInput, request: Request, user: dict = Depends(require_user)):
    path = request.app.state.settings.database_path
    if bookmarks.standalone_id(paper_id):
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            bookmarks.bookmark(db, user["id"], paper_id, body.saved)
            if not body.saved:
                folders.unfile(db, user["id"], "cloud", paper_id)
        return {"saved": body.saved}
    paper=get_paper(path,paper_id)
    if not paper:
        raise HTTPException(404, detail={"code": "paper_not_found", "message": "Paper not found."})
    paper_id=paper['id']
    with connect(path) as db:
        db.execute("""
            INSERT INTO library(user_id,paper_id,saved) VALUES(?,?,?)
            ON CONFLICT(user_id,paper_id) DO UPDATE SET saved=excluded.saved,updated_at=unixepoch()
        """, (user["id"], paper_id, int(body.saved)))
        if not body.saved:
            folders.unfile(db, user["id"], "cloud", paper_id)
    return {"saved": body.saved}


# 保存当前账户笔记时同时收藏论文，便于再次找到记录。
@router.patch("/{paper_id:path}/note")
def note(paper_id: str, body: NoteInput, request: Request, user: dict = Depends(require_user)):
    path = request.app.state.settings.database_path
    paper=get_paper(path,paper_id)
    if not paper:
        raise HTTPException(404, detail={"code": "paper_not_found", "message": "Paper not found."})
    paper_id=paper['id']
    with connect(path) as db:
        db.execute("""
            INSERT INTO library(user_id,paper_id,saved,note) VALUES(?,?,1,?)
            ON CONFLICT(user_id,paper_id) DO UPDATE SET saved=1,note=excluded.note,updated_at=unixepoch()
        """, (user["id"], paper_id, body.note))
    return {"note": body.note, "saved": True}
