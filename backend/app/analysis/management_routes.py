"""Authenticated personal model settings, task actions and token accounting."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..auth.dependencies import require_user
from . import automatic, control_settings as controls, events, management, overview as overview_service, usage

router = APIRouter(prefix='/analysis/manage', tags=['analysis-management'])


class Toggle(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = Field(strict=True)
    expected_revision: int | None = Field(None, ge=0, strict=True)


class Preview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    scope: Literal['personal', 'private'] = 'personal'
    action: Literal['generate', 'regenerate', 'cancel']
    job_id: str | None = Field(None, max_length=200)
    paper_id: str | None = Field(None, max_length=200)


class Confirm(BaseModel):
    model_config = ConfigDict(extra='forbid')
    preview_digest: str = Field(min_length=1, max_length=8192)


def settings(request):
    return request.app.state.settings


@router.get('/config')
def config(request: Request, user=Depends(require_user)):
    return controls.get_config(settings(request), user['id'])


@router.get('/overview')
def overview(request: Request, user=Depends(require_user)):
    return overview_service.summary(settings(request), user['id'])


@router.get('/events')
async def event_stream(request: Request, user=Depends(require_user)):
    return StreamingResponse(events.stream(request, user), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache, no-store', 'X-Accel-Buffering': 'no',
                                      'X-Content-Type-Options': 'nosniff'})


@router.put('/config')
async def save_config(request: Request, user=Depends(require_user)):
    # Parsing failures have one fixed response. Pydantic validation errors must
    # never echo an API key or the request body back to the client.
    raw = await request.body()
    if len(raw) > 32000:
        controls.error('invalid_management_request')
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError):
        controls.error('invalid_management_request')
    return controls.save(settings(request), user['id'], value)


@router.post('/automation')
def automation(value: Toggle, request: Request, user=Depends(require_user)):
    result = controls.toggle(settings(request), user['id'], value.enabled, value.expected_revision)
    if value.enabled:
        automatic.tick(request.app)
    return result


@router.get('/tasks')
def tasks(request: Request, scope: Literal['all', 'personal', 'private'] = 'all',
          group: Literal['all', 'active', 'success', 'failed', 'other'] = 'all',
          status: str = Query('all', max_length=30), q: str = Query('', max_length=500),
          date_from: str | None = Query(None, max_length=10), date_to: str | None = Query(None, max_length=10),
          offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100), user=Depends(require_user)):
    return management.list_tasks(settings(request), user['id'], scope=scope, group=group, status=status, q=q,
                                 date_from=date_from, date_to=date_to, offset=offset, limit=limit)


@router.get('/tasks/{scope}/{job_id}')
def task(scope: Literal['personal', 'private'], job_id: str, request: Request, user=Depends(require_user)):
    return management.detail(settings(request), user['id'], scope, job_id)


@router.get('/papers')
def papers(request: Request, q: str = Query('', max_length=500), offset: int = Query(0, ge=0),
           limit: int = Query(10, ge=1, le=100), user=Depends(require_user)):
    return management.papers(settings(request), user['id'], q=q, offset=offset, limit=limit)


@router.post('/actions/preview')
def preview(value: Preview, request: Request, user=Depends(require_user)):
    return management.preview(settings(request), user['id'], value.action, value.scope, value.paper_id, value.job_id)


@router.post('/actions/confirm')
def confirm(value: Confirm, request: Request, user=Depends(require_user)):
    result = management.confirm(settings(request), user['id'], value.preview_digest)
    if result['action'] != 'cancel' and not result['duplicate']:
        automatic.tick(request.app)
    return result


@router.get('/usage')
def token_usage(request: Request, scope: Literal['all', 'personal', 'private', 'chat', 'translation'] = 'all',
                date_from: str | None = Query(None, max_length=10), date_to: str | None = Query(None, max_length=10),
                user=Depends(require_user)):
    management._date_range(date_from, date_to)
    return usage.summary(settings(request), user['id'], scope, date_from, date_to)
