"""Authenticated AI text-conversation operations."""
import asyncio
from typing import Literal
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..auth.dependencies import require_user
from ..analysis import management
from . import documents, events, service

router = APIRouter(prefix='/chat', tags=['chat'])


class NewConversation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    paper_id: str | None = Field(None, min_length=1, max_length=200)
    language: Literal['zh', 'en'] = 'zh'


class RenameConversation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=120)
    expected_title_revision: int | None = Field(None, ge=0, strict=True)


class NewTurn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    content: str = Field('', max_length=service.MAX_QUESTION_CHARS)
    language: Literal['zh', 'en'] = 'zh'
    request_id: str = Field(min_length=36, max_length=36)
    expected_revision: int = Field(ge=0, strict=True)
    image_ids: list[str] = Field(default_factory=list, max_length=4)
    document_ids: list[str] = Field(default_factory=list, max_length=documents.MAX_DOCUMENTS_PER_TURN)


@router.get('/status')
def status(request: Request, user=Depends(require_user)):
    return service.status(request.app.state.settings, user['id'])


@router.post('/documents', status_code=201)
async def upload_document(request: Request, user=Depends(require_user)):
    length = request.headers.get('content-length', '')
    if length.isdigit() and int(length) > documents.MAX_UPLOAD_BYTES:
        documents.error('document_too_large', 413)
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > documents.MAX_UPLOAD_BYTES:
            documents.error('document_too_large', 413)
        chunks.append(chunk)
    try:
        filename = unquote(request.headers.get('x-filename', 'document'), errors='strict')
    except UnicodeError:
        documents.error('invalid_document_upload')
    return await asyncio.to_thread(documents.upload, request.app.state.settings, user['id'], b''.join(chunks),
                                   filename, request.headers.get('content-type', ''))


@router.get('/documents/{document_id}')
def document(document_id: str, request: Request, user=Depends(require_user)):
    value = documents.detail(request.app.state.settings, user['id'], document_id)
    return Response(content=service.encoded(value), media_type='application/json',
                    headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@router.delete('/documents/{document_id}', status_code=204)
def remove_document(document_id: str, request: Request, user=Depends(require_user)):
    documents.delete_unused(request.app.state.settings, user['id'], document_id)
    return Response(status_code=204)


@router.get('/papers')
def papers(request: Request, q: str = Query('', max_length=500), offset: int = Query(0, ge=0),
           limit: int = Query(10, ge=1, le=100), user=Depends(require_user)):
    return management.papers(request.app.state.settings, user['id'], q=q, offset=offset, limit=limit)


@router.get('/conversations')
def conversations(request: Request, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
                  paper_id: str | None = Query(None, min_length=1, max_length=200), user=Depends(require_user)):
    return service.list_conversations(request.app.state.settings, user['id'], offset=offset, limit=limit, paper_id=paper_id)


@router.post('/conversations', status_code=201)
def create(value: NewConversation, request: Request, user=Depends(require_user)):
    return service.create(request.app.state.settings, user['id'], value.paper_id, value.language)


@router.get('/conversations/{conversation_id}')
def conversation(conversation_id: str, request: Request, user=Depends(require_user)):
    return service.detail(request.app.state.settings, user['id'], conversation_id)


@router.patch('/conversations/{conversation_id}')
def rename(conversation_id: str, value: RenameConversation, request: Request, user=Depends(require_user)):
    return service.rename(request.app.state.settings, user['id'], conversation_id, value.title, value.expected_title_revision)


@router.post('/conversations/{conversation_id}/turns', status_code=202)
def send(conversation_id: str, value: NewTurn, request: Request, user=Depends(require_user)):
    base = request.app.state.settings
    result = service.submit(base, user['id'], conversation_id, value.content, value.language, value.request_id,
                            value.expected_revision, value.image_ids, value.document_ids)
    if not result['duplicate']:
        try:
            request.app.state.chat_executor.submit(service.run, base, result['turn']['id'])
        except RuntimeError:
            service._finish(base, result['turn']['id'], 'interrupted', error_code='interrupted')
            service.error('chat_unavailable', 503)
    return result


@router.post('/conversations/{conversation_id}/turns/{turn_id}/cancel')
def cancel(conversation_id: str, turn_id: str, request: Request, user=Depends(require_user)):
    return service.cancel(request.app.state.settings, user['id'], conversation_id, turn_id)


@router.delete('/conversations/{conversation_id}', status_code=204)
def remove(conversation_id: str, request: Request, user=Depends(require_user)):
    service.remove(request.app.state.settings, user['id'], conversation_id)
    return Response(status_code=204)


@router.get('/conversations/{conversation_id}/events')
async def stream(conversation_id: str, request: Request, user=Depends(require_user)):
    await asyncio.to_thread(service.latest, request.app.state.settings, user['id'], conversation_id)
    return StreamingResponse(events.stream(request, user, conversation_id), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache, no-store', 'X-Accel-Buffering': 'no'})
