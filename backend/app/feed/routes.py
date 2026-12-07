"""按主题和已保存日期返回论文列表。

当前仅提供基础目录顺序和时间排序，尚未计算个性化推荐分数。
"""

from fastapi import APIRouter, Depends, Query, Request

from ..auth.dependencies import optional_user
from ..papers.repository import list_papers
from ..topics.catalog import matches_topic

router = APIRouter(prefix="/feed", tags=["feed"])


# recommended 保留目录顺序；latest 等别名按已保存日期降序排列。
@router.get("")
def feed(request: Request, topic: str = "all", sort: str = "recommended", limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0), topics: str = Query("", max_length=500), user: dict | None = Depends(optional_user)):
    papers = list_papers(request.app.state.settings.database_path, user["id"] if user else None)
    if topic != "all":
        papers = [paper for paper in papers if matches_topic(paper, topic)]
    selected = set(filter(None, (value.strip() for value in topics.split(","))))
    if selected:
        # 兴趣筛选先于分页上限，避免相关论文在前50条之后时被误报为空。
        papers = [paper for paper in papers if any(matches_topic(paper, value) for value in selected)]
    if sort in ("latest", "recent", "newest"):
        # 同日条目以稳定ID决胜，避免相邻页在不变数据上重排；精选保留入库顺序。
        papers.sort(key=lambda paper: (paper.get("published_at") or "", paper["id"]), reverse=True)
    total = len(papers)
    items = papers[offset:offset + limit]
    has_more = offset + len(items) < total
    return {"items": items, "total": total, "offset": offset, "limit": limit,
            "has_more": has_more, "next_offset": offset + limit if has_more else None,
            "algorithm": "curated_demo"}
