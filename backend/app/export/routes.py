"""根据已有书目字段生成 BibTeX 或 RIS 下载。

导出需要登录，缺失信息保持缺失；部分作者列表保留明确说明。
"""

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse

from ..auth.dependencies import require_user
from ..papers.repository import list_papers
from ..papers.identity import resolve_id
from ..cards import bookmarks
from ..db import connect

router = APIRouter(prefix="/export", tags=["export"])


def bibtex_escape(value: str) -> str:
    """转义 BibTeX 特殊字符，避免题名或作者破坏字段结构。"""
    escapes = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "_": r"\_", "#": r"\#", "$": r"\$"}
    return "".join(escapes.get(char, char) for char in value)


# 传 ids 时导出选中的公共论文；未传 ids 时导出当前账户已收藏项。
@router.get("")
def export(request: Request, format: Literal["bibtex", "ris"] = "bibtex", ids: str = "", user: dict = Depends(require_user)):
    papers = list_papers(request.app.state.settings.database_path, user["id"])
    if ids:
        requested = set(ids.split(","))
        if len(requested) > 100:
            raise HTTPException(400, detail={"code": "too_many_items", "message": "Export up to 100 items."})
        with connect(request.app.state.settings.database_path) as db:
            requested={resolve_id(db,identifier) for identifier in requested}
        papers = [paper for paper in papers if paper["id"] in requested]
    else:
        papers = [paper for paper in papers if paper["saved"]]
    papers.extend(bookmarks.records(request.app.state.settings.database_path, user["id"], requested if ids else None))
    if not papers:
        raise HTTPException(400, detail={"code": "nothing_to_export", "message": "Save or select a paper first."})
    records = []
    for paper in papers:
        if format == "bibtex":
            authors = " and ".join(bibtex_escape(author) for author in paper["authors"])
            # 节略的作者列表不能被导出为完整列表；BibTeX 用 others 保留提示。
            if authors and not paper.get("author_list_complete", True):
                authors += " and others"
            key = "paper" + re.sub(r"[^a-zA-Z0-9]", "", paper["arxiv_id"] or paper["id"])
            # 使用已知年份和 URL；不把 feed 公告日期补成论文首投日期。
            fields = [f"title = {{{bibtex_escape(paper['title'])}}}"]
            if paper.get("year"):
                fields.append(f"year = {{{paper['year']}}}")
            if paper.get("url"):
                fields.append(f"url = {{{paper['url']}}}")
            if authors:
                fields.append(f"author = {{{authors}}}")
            if paper["arxiv_id"]:
                fields.extend([f"eprint = {{{paper['arxiv_id']}}}", "archivePrefix = {arXiv}"])
            if paper["venue"] not in {"arXiv", "USENIX", ""}:
                fields.append(f"note = {{{bibtex_escape(paper['venue'])}}}")
            records.append("@misc{" + key + ",\n  " + ",\n  ".join(fields) + "\n}")
        else:
            fields = ["TY  - GEN", f"TI  - {paper['title']}", *[f"AU  - {author}" for author in paper["authors"]]]
            if paper.get("year"):
                fields.append(f"PY  - {paper['year']}")
            if paper.get("url"):
                fields.append(f"UR  - {paper['url']}")
            fields.append(f"ID  - {paper['source']}:{paper['arxiv_id'] or paper['id']}")
            if paper.get("authors") and not paper.get("author_list_complete", True):
                fields.append("N1  - Demo metadata has an abbreviated author list; verify at the source before final citation.")
            records.append("\n".join([*fields, "ER  - "]))
    extension = "bib" if format == "bibtex" else "ris"
    return PlainTextResponse("\n\n".join(records) + "\n", headers={"Content-Disposition": f'attachment; filename="paperloom-library.{extension}"', "Cache-Control": "no-store"})
