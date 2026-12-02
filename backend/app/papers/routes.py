"""公开论文目录和详情 API，可附带当前用户自己的收藏与笔记状态。"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..auth.dependencies import optional_user
from .repository import get_paper, list_papers

router = APIRouter(prefix="/papers", tags=["papers"])


# 返回有数量上限的公开目录，登录时附加当前用户状态。
@router.get("")
def catalogue(request: Request, limit: int = Query(50, ge=1, le=100), user: dict | None = Depends(optional_user)):
    papers = list_papers(request.app.state.settings.database_path, user["id"] if user else None)
    return {"items": papers[:limit], "total": len(papers)}


# 单篇深链接使用稳定 ID；缺失论文以 404 返回。
@router.get("/{paper_id}")
def detail(paper_id: str, request: Request, user: dict | None = Depends(optional_user)):
    paper = get_paper(request.app.state.settings.database_path, paper_id, user["id"] if user else None)
    if paper is None:
        raise HTTPException(404, detail={"code": "paper_not_found", "message": "Paper not found."})
    return paper
