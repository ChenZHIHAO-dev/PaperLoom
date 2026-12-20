"""Owner-authenticated image upload/preview; no model work is created here."""
import asyncio
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Request, Response

from ..auth.dependencies import require_user
from . import storage

router = APIRouter(prefix='/vision', tags=['vision'])


@router.post('/uploads', status_code=201)
async def upload(request: Request, user=Depends(require_user)):
    length = request.headers.get('content-length', '')
    if length.isdigit() and int(length) > storage.MAX_UPLOAD_BYTES:
        storage.error('image_too_large', 413)
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > storage.MAX_UPLOAD_BYTES:
            storage.error('image_too_large', 413)
        chunks.append(chunk)
    filename = unquote(request.headers.get('x-filename', 'image'))
    return await asyncio.to_thread(storage.upload, request.app.state.settings, user['id'], b''.join(chunks), filename)


@router.get('/assets/{asset_id}')
def asset(asset_id: str, request: Request, user=Depends(require_user)):
    body, mime = storage.content(request.app.state.settings, user['id'], asset_id)
    return Response(body, media_type=mime, headers={'Content-Security-Policy': "default-src 'none'; sandbox",
                                                  'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@router.delete('/uploads/{asset_id}', status_code=204)
def remove(asset_id: str, request: Request, user=Depends(require_user)):
    storage.delete_unused(request.app.state.settings, user['id'], asset_id)
    return Response(status_code=204)
