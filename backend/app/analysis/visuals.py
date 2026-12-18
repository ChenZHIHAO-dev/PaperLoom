"""Prepare registered public or owned PDF page images without changing obtained text.

Image preparation is explicit background work. Reads project only saved scope;
an existing text result is never upgraded to visual coverage or regenerated here.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit
from typing import TypedDict

from fastapi import HTTPException

from ..library.local_papers import is_local_id
from ..vision import images
from . import materials

PARSER_VERSION = images.PARSER_VERSION


class VisualManifest(TypedDict):
    status: str
    images: list[dict]
    total_pages: int | None
    candidate_pages: list[int]
    selected_pages: list[int]
    omitted_pages: list[int]
    failed_pages: list[int]
    reason: str | None
    source_url: str
    parser_version: str


def empty(status='disabled', reason=None, source_url='') -> VisualManifest:
    return {'status': status, 'images': [], 'total_pages': None, 'candidate_pages': [],
            'selected_pages': [], 'omitted_pages': [], 'failed_pages': [],
            'reason': reason, 'source_url': source_url, 'parser_version': PARSER_VERSION}


def public_manifest(value):
    """Only normalized asset references and truthful coverage enter a reading."""
    if not isinstance(value, dict) or value.get('status') not in {'disabled', 'ready', 'partial', 'unavailable'}:
        return empty()
    result = {key: value.get(key, default) for key, default in empty().items()}
    result['images'] = [{key: item[key] for key in
        ('id', 'url', 'kind', 'page', 'label', 'source_url', 'mime', 'width', 'height', 'filename', 'byte_size') if key in item}
        for item in value.get('images', []) if isinstance(item, dict)]
    return result


def _target(paper, material):
    metadata = material.get('metadata') or {}
    if metadata.get('format') == 'pdf' and metadata.get('source_url'):
        return materials.safe_url(metadata['source_url'], 'pdf')
    if metadata.get('format') == 'html' and metadata.get('source_url'):
        source = metadata['source_url']
        materials.safe_url(source, 'html')
        parsed = urlsplit(source)
        if parsed.hostname == 'arxiv.org' and parsed.path.startswith('/html/'):
            identifier = parsed.path[len('/html/'):].removesuffix('.pdf')
            frozen_version = str(material.get('paper_version') or '')
            explicit = re.fullmatch(r'(.+)v([1-9]\d*)', identifier)
            if explicit is None:
                if not re.fullmatch(re.escape(identifier) + r'v[1-9]\d*', frozen_version):
                    raise materials.MaterialError('identity_mismatch')
                identifier = frozen_version
            elif re.fullmatch(re.escape(explicit[1]) + r'v[1-9]\d*', frozen_version) and frozen_version != identifier:
                raise materials.MaterialError('identity_mismatch')
            return materials.safe_url('https://arxiv.org/pdf/' + identifier, 'pdf')
    for format_name, url in materials._targets(paper):
        if format_name == 'pdf':
            return materials.safe_url(url, 'pdf')
    return ''


def _pending_failure(material):
    metadata = material.get('metadata') or {}
    reason = metadata.get('fallback_reason')
    if material.get('scope') != 'abstract' or reason in {None, 'no_full_text_link', 'full_text_not_prepared'}:
        return None
    try:
        retry = datetime.fromisoformat(metadata.get('retry_after', '').replace('Z', '+00:00'))
        return reason if retry.astimezone(timezone.utc) > datetime.now(timezone.utc) else None
    except (ValueError, TypeError, AttributeError):
        return None


def _key(paper, material, url):
    identity = [PARSER_VERSION, paper['id'], material.get('paper_version'), material.get('source_hash'),
                url, images.MAX_PAPER_IMAGES, images.MAX_EDGE, images.MAX_IMAGE_BYTES]
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def _prepare_upload(settings, paper, material, storage):
    """只读取已确认的本人原件，缓存及可见范围由资产所有者约束。"""
    from . import local_materials

    owner_id = settings.analysis_owner_id
    url = material['metadata']['source_url']
    if owner_id is None:
        return empty('unavailable', 'image_storage_unavailable', url)
    identity = [PARSER_VERSION, 'personal_pdf', owner_id, paper['id'], paper['source_version']]
    cache_key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    try:
        cached = storage.paper_cache(settings, cache_key, owner_id=owner_id)
    except Exception:
        return empty('unavailable', 'image_storage_unavailable', url)
    if cached is not None:
        return public_manifest(cached)
    try:
        raw = local_materials.pdf_bytes(settings, paper)
        rendered = images.render_pdf(raw)
    except (materials.MaterialError, images.ImageError) as error:
        rendered = empty('unavailable', error.code, url)
    except HTTPException:
        rendered = empty('unavailable', 'no_full_text_link', url)
    except Exception:
        rendered = empty('unavailable', 'pdf_render_failed', url)
    try:
        saved = storage.save_paper_cache(settings, None, cache_key, rendered, url, paper['source_version'],
                                         owner_id=owner_id)
        return public_manifest(saved)
    except Exception:
        return empty('unavailable', 'image_storage_unavailable', url)


def prepare(settings, paper, material, *, fetch_transport=None) -> VisualManifest:
    """Freeze a bounded page-image manifest; never mutate the text or its cache."""
    if not getattr(settings, 'analysis_read_paper_figures', False):
        return empty('disabled', 'disabled')
    try:
        from ..vision import storage
    except ImportError:
        return empty('unavailable', 'image_storage_unavailable')
    if is_local_id(paper['id']):
        return _prepare_upload(settings, paper, material, storage)
    target_error = None
    try:
        url = _target(paper, material)
    except materials.MaterialError as error:
        url, target_error = '', error.code
    landing = materials.usenix_fulltext.landing_url(paper)
    frozen_source = (material.get('metadata') or {}).get('source_url')
    if not landing and materials.usenix_fulltext.registered_landing(frozen_source):
        landing = frozen_source
    cache_key = _key(paper, material, url or landing)
    try:
        cached = storage.paper_cache(settings, cache_key)
    except Exception:
        return empty('unavailable', 'image_storage_unavailable', url)
    if cached is not None:
        return public_manifest(cached)
    rendered, source_hash = None, ''
    if target_error or _pending_failure(material):
        rendered = empty('unavailable', target_error or _pending_failure(material), url or landing)
    elif not url and not landing:
        rendered = empty('unavailable', 'no_full_text_link')
    elif not images.renderer_available():
        rendered = empty('unavailable', 'renderer_unavailable', url or landing)
    else:
        try:
            if not url:
                targets = materials.background_targets(settings, paper, material=material, fetch_transport=fetch_transport)
                url = next((target for format_name, target in targets if format_name == 'pdf'), '')
                if not url:
                    raise materials.MaterialError('no_full_text_link')
            response = (fetch_transport or materials.fetch_transport)(settings, url, 'pdf')
            # The same registered-URL, format, page/byte, text and bibliography
            # identity checks apply to this PDF as to ordinary full-text input.
            # A scanned/unverified document is not silently accepted as figures.
            blocks = materials._extract(response, 'pdf', url, paper)
            metadata = material.get('metadata') or {}
            if (material.get('scope') == 'full_text' and metadata.get('format') == 'pdf'
                    and metadata.get('parser_version') == materials.PARSER_VERSION):
                digest = hashlib.sha256(materials.encoded(['full_text', blocks]).encode()).hexdigest()
                if digest != material.get('source_hash'):
                    raise materials.MaterialError('identity_mismatch')
            raw = response['body']
            source_hash = hashlib.sha256(raw).hexdigest()
            rendered = images.render_pdf(raw)
        except materials.MaterialError as error:
            rendered = empty('unavailable', error.code, url)
        except images.ImageError as error:
            rendered = empty('unavailable', error.code, url)
        except (OSError, TimeoutError):
            rendered = empty('unavailable', 'network_error', url)
        except Exception:
            rendered = empty('unavailable', 'pdf_render_failed', url)
    try:
        saved = storage.save_paper_cache(settings, paper['id'], cache_key, rendered, url or landing, source_hash)
        return public_manifest(saved)
    except Exception:
        # Storage failure cannot turn complete text into an abstract, manufacture
        # visual coverage, or expose an upstream exception to the browser/model.
        return empty('unavailable', 'image_storage_unavailable', url)
