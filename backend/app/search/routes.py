"""本地关键词搜索、命中字段及原文片段；不推断论文使用或引用了某种方法。"""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request

from ..auth.dependencies import optional_user
from ..papers.repository import list_papers
from ..topics.catalog import matches_topic

router = APIRouter(prefix="/search", tags=["search"])

# 保留已有的七类搜索材料，私人笔记和未取得的全文不进入搜索范围。
SEARCH_FIELDS = ("title", "title_zh", "arxiv_id", "abstract", "summary_zh", "authors", "tags")
SNIPPET_FIELDS = ("title", "title_zh", "abstract", "summary_zh", "tags", "authors", "arxiv_id")


def field_text(paper, field):
    value = paper.get(field) or ""
    return " ".join(str(part) for part in value) if isinstance(value, list) else str(value)


def excerpt(text, terms):
    """截取命中点附近的原文；不补写、翻译或解释方法关系。"""
    if len(text) <= 360:
        return text
    folded = text.casefold()
    positions = [folded.find(term) for term in terms if term in folded]
    folded_start = min(positions) if positions else 0
    # casefold可能把一个Unicode字符展开为多个字符，定位时映射回原始文本。
    position, length = 0, 0
    for position, character in enumerate(text):
        next_length = length + len(character.casefold())
        if next_length > folded_start:
            break
        length = next_length
    # 最长查询词也应保留完整（q最多300字符），而不是被固定前文窗口截断。
    leading = min(80, max(0, 360 - max((len(term) for term in terms if term in folded), default=0)))
    start = max(0, position - leading)
    end = min(len(text), start + 360)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def search_match(paper, terms, scope):
    """给出词法命中证据；返回None表示某个查询词未命中所选材料。"""
    fields = ("title", "title_zh") if scope == "title" else SEARCH_FIELDS
    texts = {field: field_text(paper, field) for field in fields}
    folded = {field: value.casefold() for field, value in texts.items()}
    if not all(any(term in value for value in folded.values()) for term in terms):
        return None
    matched = [field for field in fields if any(term in folded[field] for term in terms)]
    primary = next((field for field in SNIPPET_FIELDS if field in matched), "")
    return {"fields": matched, "field": primary,
            "snippet": excerpt(texts[primary], terms) if primary else "", "terms": terms}


# 每个空白分隔词项都须命中已有文本，当前不使用向量或模型重排。
@router.get("")
def search(request: Request, q: str = Query("", max_length=300), topic: str = "all", scope: Literal["all", "title"] = "all", limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0), user: dict | None = Depends(optional_user)):
    papers = list_papers(request.app.state.settings.database_path, user["id"] if user else None)
    terms = q.casefold().split()
    matches = []
    for paper in papers:
        if topic != "all" and not matches_topic(paper, topic):
            continue
        evidence = search_match(paper, terms, scope)
        if evidence is not None:
            matches.append({**paper, "search_match": evidence})
    total = len(matches)
    items = matches[offset:offset + limit]
    has_more = offset + len(items) < total
    return {"items": items, "total": total, "query": q, "scope": scope,
            "offset": offset, "limit": limit, "has_more": has_more,
            "next_offset": offset + limit if has_more else None}
