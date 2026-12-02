import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse

from ..auth.dependencies import require_user
from ..papers.repository import list_papers

router = APIRouter(prefix="/export", tags=["export"])


def bibtex_escape(value: str) -> str:
    escapes = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "_": r"\_", "#": r"\#", "$": r"\$"}
    return "".join(escapes.get(char, char) for char in value)


@router.get("")
def export(request: Request, format: Literal["bibtex", "ris"] = "bibtex", ids: str = "", user: dict = Depends(require_user)):
    papers = list_papers(request.app.state.settings.database_path, user["id"])
    if ids:
        requested = set(ids.split(","))
        if len(requested) > 100:
            raise HTTPException(400, detail={"code": "too_many_items", "message": "Export up to 100 items."})
        papers = [paper for paper in papers if paper["id"] in requested]
    else:
        papers = [paper for paper in papers if paper["saved"]]
    if not papers:
        raise HTTPException(400, detail={"code": "nothing_to_export", "message": "Save or select a paper first."})
    records = []
    for paper in papers:
        if format == "bibtex":
            authors = " and ".join(bibtex_escape(author) for author in paper["authors"])
            if authors and not paper.get("author_list_complete", True):
                authors += " and others"
            key = "paper" + re.sub(r"[^a-zA-Z0-9]", "", paper["arxiv_id"] or paper["id"])
            fields = [f"title = {{{bibtex_escape(paper['title'])}}}", f"year = {{{paper['year']}}}", f"url = {{{paper['url']}}}"]
            if authors:
                fields.append(f"author = {{{authors}}}")
            if paper["arxiv_id"]:
                fields.extend([f"eprint = {{{paper['arxiv_id']}}}", "archivePrefix = {arXiv}"])
            if paper["venue"] not in {"arXiv", "USENIX", ""}:
                fields.append(f"note = {{{bibtex_escape(paper['venue'])}}}")
            records.append("@misc{" + key + ",\n  " + ",\n  ".join(fields) + "\n}")
        else:
            fields = ["TY  - GEN", f"TI  - {paper['title']}", *[f"AU  - {author}" for author in paper["authors"]], f"PY  - {paper['year']}", f"UR  - {paper['url']}", f"ID  - {paper['source']}:{paper['arxiv_id'] or paper['id']}"]
            if not paper.get("author_list_complete", True):
                fields.append("N1  - Demo metadata has an abbreviated author list; verify at the source before final citation.")
            records.append("\n".join([*fields, "ER  - "]))
    extension = "bib" if format == "bibtex" else "ris"
    return PlainTextResponse("\n\n".join(records) + "\n", headers={"Content-Disposition": f'attachment; filename="paperloom-library.{extension}"', "Cache-Control": "no-store"})
