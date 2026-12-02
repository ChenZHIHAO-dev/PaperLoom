"""按主题和已保存日期返回论文列表。

当前仅提供基础目录顺序和时间排序，尚未计算个性化推荐分数。
"""

from fastapi import APIRouter, Depends, Query, Request

from ..auth.dependencies import optional_user
from ..papers.repository import list_papers

router = APIRouter(prefix="/feed", tags=["feed"])


# recommended 保留目录顺序；latest 等别名按已保存日期降序排列。
@router.get("")
def feed(request: Request, topic: str = "all", sort: str = "recommended", limit: int = Query(50, ge=1, le=100), user: dict | None = Depends(optional_user)):
    papers = list_papers(request.app.state.settings.database_path, user["id"] if user else None)
    if topic != "all":
        papers = [paper for paper in papers if paper["topic"] == topic]
    if sort in ("latest", "recent", "newest"):
        papers.sort(key=lambda paper: paper["published_at"], reverse=True)
    return {"items": papers[:limit], "total": len(papers), "algorithm": "curated_demo"}
