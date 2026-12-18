"""组装阅读文档、会话所有权和版本化写入。"""

from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ..auth.dependencies import optional_user, require_user
from ..db import connect
from . import documents, state

router = APIRouter(prefix="/reader", tags=["reader"])

Kind = Literal["cloud", "local"]
PaperID = Annotated[str, Path(min_length=1, max_length=500)]
Version = Annotated[str, Field(pattern=r"^(pdf|html|abstract|excerpt)-[0-9a-f]{64}$")]
User = Annotated[dict, Depends(require_user)]
OptionalUser = Annotated[dict | None, Depends(optional_user)]


class ReaderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Anchor(ReaderInput):
    version: Version
    page: int = Field(ge=1, strict=True)


class Position(Anchor):
    offset: float = Field(ge=0, le=1, allow_inf_nan=False, strict=True)


class ReadStatus(ReaderInput):
    read: bool = Field(strict=True)


class Rect(ReaderInput):
    x: float = Field(ge=0, lt=1, allow_inf_nan=False, strict=True)
    y: float = Field(ge=0, lt=1, allow_inf_nan=False, strict=True)
    width: float = Field(gt=0, le=1, allow_inf_nan=False, strict=True)
    height: float = Field(gt=0, le=1, allow_inf_nan=False, strict=True)


class AnnotationInput(Anchor):
    quote: str = Field(min_length=1, max_length=3000)
    note: str = Field("", max_length=2000)
    rects: list[Rect] = Field(default_factory=list, max_length=100)
    start: int | None = Field(None, ge=0, strict=True)
    end: int | None = Field(None, gt=0, strict=True)


class LinkInput(ReaderInput):
    local_id: str | None = Field(max_length=100)


def _user_id(user):
    return user["id"] if user else None


def _select(db, settings, kind, paper, user_id, skip_pdf):
    if kind == "local":
        return documents.local_document(paper), False, None
    linked = state.linked_pdf(db, user_id, paper["id"])
    if linked and not skip_pdf:
        return documents.local_document(linked), False, linked
    document, can_prepare = documents.choose(db, settings, paper, skip_pdf)
    return document, can_prepare, linked


def _snapshot(db, settings, kind, paper, user_id, skip_pdf=False):
    document, can_prepare, linked = _select(db, settings, kind, paper, user_id, skip_pdf)
    return {
        "id": paper["id"], "kind": kind, "title": paper["title"], "title_zh": paper.get("title_zh") or "",
        "source_url": documents.source_href(paper.get("source_url")) or documents.source_href(paper.get("url")),
        "note": paper["note"], "saved": paper.get("saved", False),
        "linked_pdf": {"id": linked["id"], "title": linked["title"]} if linked else None,
        "can_prepare": can_prepare, "document": document,
        **state.reading_state(db, user_id, kind, paper["id"], document["version"]),
    }


def _version(db, settings, kind, paper, user_id, version):
    document, _, _ = _select(db, settings, kind, paper, user_id, False)
    if kind == "cloud" and document["version"] != version:
        document, _, _ = _select(db, settings, kind, paper, user_id, True)
    if document["version"] != version:
        state.error("reader_document_changed", 409)
    return document


def _checked_page(document, page):
    if document["format"] == "pdf":
        length = document["page_count"]
    elif document["format"] == "html":
        length = len(document["blocks"])
    else:
        length = 1
    if page > length:
        state.error("reader_invalid_anchor", 422)


def _checked_annotation(document, value):
    try:
        value.quote.encode()
        value.note.encode()
    except UnicodeError:
        state.error("reader_invalid_anchor", 422)
    if not value.quote.strip():
        state.error("reader_invalid_anchor", 422)
    if document["format"] == "pdf":
        if not value.rects or value.start is not None or value.end is not None or any(
            rect.x + rect.width > 1.000001 or rect.y + rect.height > 1.000001 for rect in value.rects
        ):
            state.error("reader_invalid_anchor", 422)
        return
    text = document["blocks"][value.page - 1]["text"] if document["format"] == "html" else document["text"]
    if (value.rects or value.start is None or value.end is None or value.end > len(text)
            or not value.start < value.end or text[value.start:value.end] != value.quote):
        state.error("reader_invalid_anchor", 422)


@router.post("/{kind}/{paper_id:path}/prepare")
def prepare(kind: Kind, paper_id: PaperID, request: Request, user: OptionalUser, skip_pdf: bool = False):
    settings = request.app.state.settings
    user_id = _user_id(user)
    with connect(settings.database_path) as db:
        db.execute("BEGIN")
        paper = state.paper(db, user_id, kind, paper_id)
        snapshot = _snapshot(db, settings, kind, paper, user_id, skip_pdf)
    if not snapshot["can_prepare"]:
        return snapshot
    documents.prepare(settings, paper, skip_pdf)
    return _read(settings, kind, paper_id, user_id, skip_pdf)


@router.get("/cloud/{paper_id:path}/pdf")
def public_pdf(paper_id: PaperID, request: Request, version: Annotated[Version, Query()]):
    with connect(request.app.state.settings.database_path) as db:
        db.execute("BEGIN")
        paper = state.paper(db, None, "cloud", paper_id)
        content = documents.public_pdf(db, paper, version)
    filename = quote(paper["title"][:160] + ".pdf", safe="")
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": "attachment; filename=paper.pdf; filename*=UTF-8''" + filename,
        "Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff",
    })


@router.put("/cloud/{paper_id:path}/link")
def link(paper_id: PaperID, value: LinkInput, request: Request, user: User):
    settings = request.app.state.settings
    user_id = user["id"]
    with connect(settings.database_path) as db:
        db.execute("BEGIN IMMEDIATE")
        paper = state.paper(db, user_id, "cloud", paper_id)
        state.set_link(db, user_id, paper["id"], value.local_id)
        return _snapshot(db, settings, "cloud", paper, user_id)


@router.put("/{kind}/{paper_id:path}/progress")
def progress(kind: Kind, paper_id: PaperID, value: Position, request: Request, user: User):
    settings = request.app.state.settings
    user_id = user["id"]
    with connect(settings.database_path) as db:
        db.execute("BEGIN IMMEDIATE")
        paper = state.paper(db, user_id, kind, paper_id)
        document = _version(db, settings, kind, paper, user_id, value.version)
        _checked_page(document, value.page)
        return state.save_progress(db, user_id, kind, paper["id"], value.version, value.page, value.offset)


@router.put("/{kind}/{paper_id:path}/read")
def mark_read(kind: Kind, paper_id: PaperID, value: ReadStatus, request: Request, user: User):
    settings = request.app.state.settings
    user_id = user["id"]
    with connect(settings.database_path) as db:
        db.execute("BEGIN IMMEDIATE")
        paper = state.paper(db, user_id, kind, paper_id)
        return state.set_read(db, user_id, kind, paper["id"], value.read)


@router.post("/{kind}/{paper_id:path}/annotations", status_code=201)
def annotate(kind: Kind, paper_id: PaperID, value: AnnotationInput, request: Request, user: User):
    settings = request.app.state.settings
    user_id = user["id"]
    with connect(settings.database_path) as db:
        db.execute("BEGIN IMMEDIATE")
        paper = state.paper(db, user_id, kind, paper_id)
        document = _version(db, settings, kind, paper, user_id, value.version)
        _checked_page(document, value.page)
        _checked_annotation(document, value)
        return state.add_annotation(db, user_id, kind, paper["id"], value)


@router.delete("/{kind}/{paper_id:path}/annotations/{annotation_id}", status_code=204)
def delete_annotation(kind: Kind, paper_id: PaperID, annotation_id: str, request: Request, user: User):
    settings = request.app.state.settings
    user_id = user["id"]
    with connect(settings.database_path) as db:
        db.execute("BEGIN IMMEDIATE")
        paper = state.paper(db, user_id, kind, paper_id)
        state.remove_annotation(db, user_id, kind, paper["id"], annotation_id)
    return Response(status_code=204)


def _read(settings, kind, paper_id, user_id, skip_pdf):
    with connect(settings.database_path) as db:
        db.execute("BEGIN")
        paper = state.paper(db, user_id, kind, paper_id)
        return _snapshot(db, settings, kind, paper, user_id, skip_pdf)


@router.get("/{kind}/{paper_id:path}")
def read(kind: Kind, paper_id: PaperID, request: Request, user: OptionalUser, skip_pdf: bool = False):
    return _read(request.app.state.settings, kind, paper_id, _user_id(user), skip_pdf)
