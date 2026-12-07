"""收藏和笔记 API；所有者由有效会话确定。

以用户和论文的复合键更新记录，论文来源更新不会重建这些用户记录。
"""
# 本模块提供收藏与笔记相关的 API。

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.dependencies import require_user
from ..db import connect
from ..papers.repository import get_paper, list_papers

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
    items = [paper for paper in list_papers(request.app.state.settings.database_path, user["id"]) if paper["saved"]]
    return {"items": items, "total": len(items)}


# 幂等设置收藏标志；取消收藏保留已有笔记。
@router.put("/{paper_id}")
def save(paper_id: str, body: SaveInput, request: Request, user: dict = Depends(require_user)):
    path = request.app.state.settings.database_path
    paper=get_paper(path,paper_id)
    if not paper:
        raise HTTPException(404, detail={"code": "paper_not_found", "message": "Paper not found."})
    paper_id=paper['id']
    with connect(path) as db:
        db.execute("""
            INSERT INTO library(user_id,paper_id,saved) VALUES(?,?,?)
            ON CONFLICT(user_id,paper_id) DO UPDATE SET saved=excluded.saved,updated_at=unixepoch()
        """, (user["id"], paper_id, int(body.saved)))
    return {"saved": body.saved}


# 保存当前账户笔记时同时收藏论文，便于再次找到记录。
@router.patch("/{paper_id}/note")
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
