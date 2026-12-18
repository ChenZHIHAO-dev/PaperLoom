"""按主题和已保存日期返回论文列表。

当前仅提供基础目录顺序和时间排序，尚未计算个性化推荐分数。
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..auth.dependencies import optional_user
from ..papers.repository import list_papers
from .filters import RECOGNITIONS, apply_filters, citation_count, filter_options, recognitions as recorded_recognitions

router = APIRouter(prefix="/feed", tags=["feed"])


# recommended 保留目录顺序；latest 等别名按已保存日期降序排列。
@router.get("")
def feed(request: Request, topic: str = "all", sort: str = "recommended",
         limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
         topics: str = Query("", max_length=500), topics_mode: Literal["any", "all"] = "any",
         venue_kind: Literal["all", "conference", "journal", "unknown"] = "all",
         venue: list[str] = Query(default=[], max_length=30),
         year_from: int | None = Query(None, ge=1800, le=2200),
         year_to: int | None = Query(None, ge=1800, le=2200),
         min_citations: int | None = Query(None, ge=0, le=1000000000),
         recognitions: str = Query("", max_length=100),
         user: dict | None = Depends(optional_user)):
    if year_from is not None and year_to is not None and year_from > year_to:
        raise HTTPException(422, detail={"code": "invalid_year_range", "message": "The start year must not exceed the end year."})
    selected_honors = set(filter(None, (value.strip() for value in recognitions.split(","))))
    if selected_honors - RECOGNITIONS:
        raise HTTPException(422, detail={"code": "invalid_recognition", "message": "Unknown recognition filter."})
    if any(not value.strip() or len(value) > 200 for value in venue):
        raise HTTPException(422, detail={"code": "invalid_venue", "message": "Venue names must contain 1 to 200 characters."})
    papers = list_papers(request.app.state.settings.database_path, user["id"] if user else None)
    selected = set(filter(None, (value.strip() for value in topics.split(","))))
    papers = apply_filters(papers, topic=topic, topics=selected, topics_mode=topics_mode,
                           kind=venue_kind, venues=venue, year_from=year_from, year_to=year_to,
                           min_citations=min_citations, honors=selected_honors)
    if sort in ("latest", "recent", "newest"):
        # 同日条目以稳定ID决胜，避免相邻页在不变数据上重排；精选保留入库顺序。
        papers.sort(key=lambda paper: (paper.get("published_at") or "", paper["id"]), reverse=True)
    total = len(papers)
    items = [{**paper, "filter_metadata": {"citation_count": citation_count(paper),
              "recognitions": sorted(recorded_recognitions(paper)[0])}}
             for paper in papers[offset:offset + limit]]
    has_more = offset + len(items) < total
    return {"items": items, "total": total, "offset": offset, "limit": limit,
            "has_more": has_more, "next_offset": offset + limit if has_more else None,
            "algorithm": "curated_demo"}


@router.get("/filters")
def options(request: Request):
    # 无需会话或外网请求；选项不能泄露私人笔记、分析或收藏状态。
    return filter_options(list_papers(request.app.state.settings.database_path))
