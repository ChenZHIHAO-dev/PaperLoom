"""按需分析接口：管理员发起，任务和节选仅所属用户可读。"""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ..auth.dependencies import require_user
from . import service, automatic

router = APIRouter(prefix='/analysis', tags=['analysis'])


@router.get('/reading/{paper_id}')
def reading(paper_id: str, request: Request, language: Literal['zh', 'en'] = 'zh'):
    return automatic.reading_status(request.app.state.settings, paper_id, language)


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    language: Literal['zh', 'en'] = 'zh'
    material_scope: Literal['abstract', 'excerpt'] = 'abstract'
    excerpt: str | None = Field(None, max_length=50000)
    retry: bool = Field(False, strict=True)

    @model_validator(mode='after')
    def explicit_excerpt(self):
        if self.material_scope == 'excerpt' and not (self.excerpt or '').strip():
            raise ValueError('A supplied excerpt is required.')
        if self.material_scope == 'abstract' and self.excerpt is not None:
            raise ValueError('Do not send an excerpt for abstract analysis.')
        return self


@router.get('/papers/{paper_id}')
def status(paper_id: str, request: Request, language: Literal['zh', 'en'] = 'zh', user=Depends(require_user)):
    return service.paper_status(request.app.state.settings, user, paper_id, language)


@router.post('/papers/{paper_id}', status_code=202)
def create(paper_id: str, value: AnalysisRequest, request: Request, user=Depends(require_user)):
    if user['role'] != 'admin':
        raise HTTPException(403, detail={'code': 'admin_required', 'message': 'Only administrators can start model analysis.'})
    return service.start(request.app, user, paper_id, value)


@router.get('/jobs/{job_id}')
def job(job_id: str, request: Request, user=Depends(require_user)):
    return service.read_job(request.app.state.settings.database_path, user['id'], job_id)
