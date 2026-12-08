"""会议名录、分页筛选、日期状态与本地发表论文关联。"""

from datetime import datetime, timezone
from typing import Annotated, Literal
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..auth.dependencies import optional_user, require_user
from ..papers.repository import list_papers
from . import service

router = APIRouter(prefix="/deadlines", tags=["deadlines"])


@router.get("")
def deadlines(request: Request = None, rank: str = "A,B", field: str = "ai",
              kind: Literal["conference", "journal", "all"] = "conference",
              status: Literal["upcoming", "expired", "unknown", "rolling", "all"] = "upcoming",
              query: Annotated[str, Query(max_length=200)] = "",
              offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 12):
    """日期状态每次读取时计算；默认展示 AI A/B 待截止会议。"""
    now = datetime.now(timezone.utc)
    if request is None:
        # 离线单元检查仍可读取完整名录及每个已保存节点。
        return {"items": service.records(now=now)}
    return service.query_records(request.app.state.settings.database_path, now=now, rank=rank, field=field,
                                 kind=kind, status=status, query=query, offset=offset, limit=limit)


@router.post("/refresh", status_code=202)
def refresh_dates(request: Request, user: dict = Depends(require_user)):
    if user["role"] != "admin":
        raise HTTPException(403, detail={"code": "admin_required", "message": "Administrator access is required."})
    path = request.app.state.settings.database_path
    result = service.begin_refresh(path)
    if result == "running":
        raise HTTPException(409, detail={"code": "refresh_running", "message": "Conference synchronization is running."})
    if result == "cooldown":
        raise HTTPException(429, detail={"code": "refresh_cooldown", "message": "Retry after one minute."})
    return {"status": "queued"}


def _venue_matches(paper, venue, ambiguous=False):
    """只使用可靠发表字段，题名/摘要提到会议不构成发表证据。"""
    publication = paper.get("publication") or {}
    if publication.get("status") not in {"verified", "source_record"}:
        return False
    if publication.get("kind") and publication["kind"] != venue.get("kind", "conference"):
        return False
    label = str(publication.get("venue") or publication.get("label") or "")
    normalized = service.normalize(label)
    full = service.normalize(venue.get("full_name", ""))
    if full and normalized in {full, full + str(publication.get("year") or "")}:
        return True
    if ambiguous:
        return False
    name = str(venue.get("name") or "")
    return bool(name and re.fullmatch(rf"\s*{re.escape(name)}(?:\s+\d{{4}})?\s*", label, re.IGNORECASE))


@router.get("/{venue_id}/papers")
def venue_papers(venue_id: str, request: Request,
                 offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 12,
                 user: dict | None = Depends(optional_user)):
    catalog = service.records(request.app.state.settings.database_path)
    venue = next((item for item in catalog if item["id"] == venue_id), None)
    if venue is None:
        raise HTTPException(404, detail={"code": "venue_not_found", "message": "Venue not found."})
    ambiguous = sum(service.identity(v.get("name")) == service.identity(venue.get("name")) for v in catalog) > 1
    rows = [paper for paper in list_papers(request.app.state.settings.database_path, user["id"] if user else None)
            if _venue_matches(paper, venue, ambiguous)]
    rows.sort(key=lambda paper: (paper.get("publication", {}).get("year") or paper.get("year") or 0, paper["id"]), reverse=True)
    return {"items": rows[offset:offset+limit], "total": len(rows), "offset": offset, "limit": limit,
            "has_more": offset+limit < len(rows), "scope": "local_verified_publications"}
