from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.dependencies import require_user
from ..db import connect
from ..papers.repository import get_paper, list_papers

router = APIRouter(prefix="/library", tags=["library"])


class SaveInput(BaseModel):
    saved: bool


class NoteInput(BaseModel):
    note: str = Field(max_length=20_000)


@router.get("")
def library(request: Request, user: dict = Depends(require_user)):
    items = [paper for paper in list_papers(request.app.state.settings.database_path, user["id"]) if paper["saved"]]
    return {"items": items, "total": len(items)}


@router.put("/{paper_id}")
def save(paper_id: str, body: SaveInput, request: Request, user: dict = Depends(require_user)):
    path = request.app.state.settings.database_path
    if not get_paper(path, paper_id):
        raise HTTPException(404, detail={"code": "paper_not_found", "message": "Paper not found."})
    with connect(path) as db:
        db.execute("""
            INSERT INTO library(user_id,paper_id,saved) VALUES(?,?,?)
            ON CONFLICT(user_id,paper_id) DO UPDATE SET saved=excluded.saved,updated_at=unixepoch()
        """, (user["id"], paper_id, int(body.saved)))
    return {"saved": body.saved}


@router.patch("/{paper_id}/note")
def note(paper_id: str, body: NoteInput, request: Request, user: dict = Depends(require_user)):
    path = request.app.state.settings.database_path
    if not get_paper(path, paper_id):
        raise HTTPException(404, detail={"code": "paper_not_found", "message": "Paper not found."})
    with connect(path) as db:
        db.execute("""
            INSERT INTO library(user_id,paper_id,saved,note) VALUES(?,?,1,?)
            ON CONFLICT(user_id,paper_id) DO UPDATE SET saved=1,note=excluded.note,updated_at=unixepoch()
        """, (user["id"], paper_id, body.note))
    return {"note": body.note, "saved": True}
