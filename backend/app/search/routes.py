"""在本地已有书目、摘要和标签中执行基础关键词搜索。"""

from fastapi import APIRouter, Depends, Query, Request

from ..auth.dependencies import optional_user
from ..papers.repository import list_papers

router = APIRouter(prefix="/search", tags=["search"])


# 每个空白分隔词项都须命中已有文本，当前不使用向量或模型重排。
@router.get("")
def search(request: Request, q: str = Query("", max_length=300), topic: str = "all", user: dict | None = Depends(optional_user)):
    papers = list_papers(request.app.state.settings.database_path, user["id"] if user else None)
    terms = q.casefold().split()
    matches = []
    for paper in papers:
        if topic != "all" and paper["topic"] != topic:
            continue
        searchable = " ".join([paper["title"], paper["title_zh"], paper["arxiv_id"], paper["abstract"], paper["summary_zh"], *paper["authors"], *paper["tags"]]).casefold()
        if all(term in searchable for term in terms):
            matches.append(paper)
    return {"items": matches, "total": len(matches), "query": q}
