"""阅读翻译的只读查询与显式任务入口。"""

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import Field

from . import state, translation_material, translation_service as service
from .routes import Kind, PaperID, ReaderInput, User, Version

router = APIRouter(prefix="/reader-translations", tags=["reader-translations"])

Language = Literal["zh", "en"]


class TranslationInput(ReaderInput):
    version: Version
    language: Language
    mode: Literal["page", "all", "selection"]
    page: int | None = Field(None, ge=1, strict=True)
    quote: str | None = Field(None, max_length=translation_material.MAX_SELECTION_CHARS)
    request_id: str = Field(min_length=36, max_length=36)


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request, user: User):
    return service.job(request.app.state.settings, user["id"], job_id)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, request: Request, user: User):
    return service.cancel(request.app.state.settings, user["id"], job_id)


@router.get("/equations/{kind}/{paper_id:path}")
def equations(kind: Kind, paper_id: PaperID, request: Request, user: User,
              version: Annotated[Version, Query()], language: Language = "zh", page: int = Query(1, ge=1)):
    return service.equations(request.app.state.settings, user["id"], kind, paper_id, version, language, page)


@router.get("/{kind}/{paper_id:path}")
def overview(kind: Kind, paper_id: PaperID, request: Request, user: User,
             version: Annotated[Version, Query()], language: Language = "zh", page: int = Query(1, ge=1)):
    return service.overview(request.app.state.settings, user["id"], kind, paper_id, version, language, page)


@router.post("/{kind}/{paper_id:path}", status_code=202)
def translate(kind: Kind, paper_id: PaperID, value: TranslationInput, request: Request, user: User):
    base = request.app.state.settings
    result, created = service.submit(base, user["id"], kind, paper_id, value)
    if created:
        try:
            request.app.state.translation_executor.submit(service.run, base, result["id"])
        except RuntimeError:
            service.finish(base, result["id"], "interrupted", error_code="interrupted")
            state.error("translation_unavailable", 503)
    return result
