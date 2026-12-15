"""只读论文解读和历史私人任务；新任务操作统一由个人管理接口提供。"""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Request
from ..auth.dependencies import require_user, optional_user
from . import service, automatic, management

router = APIRouter(prefix='/analysis', tags=['analysis'])


@router.get('/reading/{paper_id}')
def reading(paper_id: str, request: Request, language: Literal['zh', 'en'] = 'zh', user: Annotated[dict | None, Depends(optional_user)] = None):
    if user:
        personal = management.personal_reading(request.app.state.settings, user['id'], paper_id, language)
        if personal is not None:
            return personal
    return automatic.reading_status(request.app.state.settings, paper_id, language)


@router.get('/jobs/{job_id}')
def job(job_id: str, request: Request, user=Depends(require_user)):
    return service.read_job(request.app.state.settings.database_path, user['id'], job_id)
