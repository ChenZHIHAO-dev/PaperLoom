"""Bounded raster normalization and isolated PDF page-image rendering.

Only bytes enter this module. It never opens URLs, persists original files, or
invokes a model. The native PDF renderer runs outside the application process.
"""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import warnings
from functools import lru_cache

MAX_INPUT_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_SOURCE_SIDE = 8192
MAX_EDGE = 2048
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_PDF_BYTES = 32 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_PAPER_IMAGES = 8
MAX_OUTPUT_BYTES = 16 * 1024 * 1024
MAX_RENDER_SECONDS = 60
PARSER_VERSION = 'paper-page-images-v1'
ERROR_CODES = frozenset({'image_invalid', 'image_unsupported', 'image_animated',
    'image_too_large', 'renderer_unavailable', 'pdf_unreadable', 'too_many_pages',
    'pdf_render_timeout', 'pdf_render_failed', 'pdf_output_too_large'})
_SIGNATURE = b'PAPERLOOM-RASTER-1\n'
_PDF_SLOT = threading.BoundedSemaphore(1)
_IMAGE_SLOT = threading.Lock()
_CAPTION = re.compile(r'^\s*((?:fig(?:ure)?\.?|table)\s*(?:\d+[A-Za-z]?|[IVX]+|[A-Z]))(?:\b|[:.])', re.I | re.M)


class ImageError(ValueError):
    def __init__(self, code):
        self.code = code if code in ERROR_CODES else 'image_invalid'
        super().__init__(self.code)


def _dimensions(width, height):
    if (type(width) is not int or type(height) is not int or width < 1 or height < 1
            or max(width, height) > MAX_SOURCE_SIDE or width * height > MAX_PIXELS):
        raise ImageError('image_too_large')


def _encode(image):
    """Discard source metadata, preserve the whole frame, and bound its output."""
    from PIL import Image
    original_width, original_height = image.size
    _dimensions(original_width, original_height)
    if image.mode in {'RGBA', 'LA'} or 'transparency' in image.info:
        rgba = image.convert('RGBA')
        clean = Image.new('RGB', rgba.size, 'white')
        clean.paste(rgba, mask=rgba.getchannel('A'))
    else:
        clean = image.convert('RGB')
    clean.info.clear()
    clean.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    clean.save(output, format='PNG', compress_level=6, exif=b'', icc_profile=None)
    data, mime = output.getvalue(), 'image/png'
    if len(data) > MAX_IMAGE_BYTES:
        output = io.BytesIO()
        clean.save(output, format='JPEG', quality=90, optimize=True, exif=b'', icc_profile=None)
        data, mime = output.getvalue(), 'image/jpeg'
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageError('image_too_large')
    return {'data': data, 'mime': mime, 'width': clean.width, 'height': clean.height,
            'sha256': hashlib.sha256(data).hexdigest(),
            'original_width': original_width, 'original_height': original_height}


def normalize_image(raw, *, content_type=None, filename=None):
    """Accept static PNG/JPEG/WebP by magic, not a filename or claimed MIME."""
    if not isinstance(raw, bytes) or not raw:
        raise ImageError('image_invalid')
    if len(raw) > MAX_INPUT_BYTES:
        raise ImageError('image_too_large')
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
    except ImportError:
        raise ImageError('renderer_unavailable') from None
    try:
        with _IMAGE_SLOT, warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in {'PNG', 'JPEG', 'WEBP'}:
                    raise ImageError('image_unsupported')
                _dimensions(*source.size)
                if getattr(source, 'n_frames', 1) != 1:
                    raise ImageError('image_animated')
                source.verify()
            with Image.open(io.BytesIO(raw), formats=['PNG', 'JPEG', 'WEBP']) as source:
                source.load()
                return _encode(ImageOps.exif_transpose(source))
    except ImageError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageError('image_too_large') from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, EOFError, MemoryError):
        raise ImageError('image_invalid') from None


normalize = normalize_image


def _environment():
    # The renderer needs installed libraries, not the application's credentials.
    return {key: value for key in ('PATH', 'SystemRoot', 'WINDIR', 'TEMP', 'TMP', 'LANG', 'LC_ALL')
            if (value := os.environ.get(key)) is not None}


def _invoke(mode, raw=b'', timeout=MAX_RENDER_SECONDS, *, worker_path=None, max_images=MAX_PAPER_IMAGES):
    try:
        script = Path(worker_path).resolve() if worker_path is not None else Path(__file__).resolve()
        process = subprocess.Popen([sys.executable, '-I', str(script), mode],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=_environment())
    except OSError:
        raise ImageError('renderer_unavailable') from None
    output, failure, finished = bytearray(), [], threading.Event()

    def kill():
        try:
            process.kill()
        except OSError:
            pass

    def write():
        try:
            process.stdin.write(raw)
            process.stdin.close()
        except (OSError, ValueError):
            pass

    def read():
        try:
            while chunk := process.stdout.read(65536):
                if len(output) + len(chunk) > MAX_OUTPUT_BYTES:
                    failure.append('pdf_output_too_large')
                    kill()
                    break
                output.extend(chunk)
        except (OSError, ValueError):
            failure.append('pdf_render_failed')
        finally:
            finished.set()

    writer = threading.Thread(target=write, daemon=True, name='paperloom-image-input')
    reader = threading.Thread(target=read, daemon=True, name='paperloom-image-output')
    started = time.monotonic()
    writer.start()
    reader.start()
    try:
        if not finished.wait(timeout):
            raise ImageError('pdf_render_timeout')
        try:
            returncode = process.wait(timeout=max(0.01, timeout - (time.monotonic() - started)))
        except subprocess.TimeoutExpired:
            raise ImageError('pdf_render_timeout') from None
        if failure:
            raise ImageError(failure[0])
        if returncode != 0 or not output.startswith(_SIGNATURE):
            raise ImageError('pdf_render_failed')
        return _unpack(bytes(output), max_images=max_images)
    finally:
        if process.poll() is None:
            kill()
        process.wait()
        writer.join(timeout=1)
        reader.join(timeout=1)
        for stream in (process.stdin, process.stdout):
            try:
                stream.close()
            except (OSError, ValueError):
                pass


@lru_cache(maxsize=1)
def renderer_available():
    """Probe native imports before any public PDF download is attempted."""
    if importlib.util.find_spec('PIL') is None or importlib.util.find_spec('pypdfium2') is None:
        return False
    try:
        return _invoke('--probe', timeout=5).get('available') is True
    except ImageError:
        return False


def render_pdf(raw, *, max_pages=MAX_PDF_PAGES, max_images=MAX_PAPER_IMAGES, timeout=MAX_RENDER_SECONDS):
    if not isinstance(raw, bytes) or not raw.startswith(b'%PDF-'):
        raise ImageError('pdf_unreadable')
    if len(raw) > MAX_PDF_BYTES:
        raise ImageError('image_too_large')
    if (type(max_pages) is not int or not 1 <= max_pages <= MAX_PDF_PAGES
            or type(max_images) is not int or not 1 <= max_images <= MAX_PAPER_IMAGES
            or type(timeout) not in (int, float) or not 0 < timeout <= MAX_RENDER_SECONDS):
        raise ImageError('pdf_render_failed')
    if not renderer_available():
        raise ImageError('renderer_unavailable')
    deadline = time.monotonic() + timeout
    if not _PDF_SLOT.acquire(timeout=timeout):
        raise ImageError('pdf_render_timeout')
    try:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ImageError('pdf_render_timeout')
        options = json.dumps({'max_pages': max_pages, 'max_images': max_images}).encode()
        return _invoke('--pdf-worker', len(options).to_bytes(4, 'big') + options + raw, remaining)
    finally:
        _PDF_SLOT.release()


def _pack(value):
    bodies, metadata = [], dict(value)
    metadata['images'] = []
    for image in value.get('images', []):
        body = image['data']
        metadata['images'].append({key: item for key, item in image.items() if key != 'data'} | {'byte_length': len(body)})
        bodies.append(body)
    header = json.dumps(metadata, ensure_ascii=True, separators=(',', ':')).encode()
    result = _SIGNATURE + len(header).to_bytes(4, 'big') + header + b''.join(bodies)
    if len(result) > MAX_OUTPUT_BYTES:
        raise ImageError('pdf_output_too_large')
    return result


def _unpack(raw, *, max_images=MAX_PAPER_IMAGES):
    try:
        cursor = len(_SIGNATURE)
        size = int.from_bytes(raw[cursor:cursor + 4], 'big')
        cursor += 4
        if not 0 < size <= 64 * 1024:
            raise ValueError
        value = json.loads(raw[cursor:cursor + size])
        cursor += size
        if not isinstance(value, dict) or not isinstance(value.get('images'), list) or len(value['images']) > max_images:
            raise ValueError
        if 'error' in value:
            raise ImageError(value['error'])
        for image in value['images']:
            size = image.pop('byte_length')
            if type(size) is not int or not 0 < size <= MAX_IMAGE_BYTES:
                raise ValueError
            image['data'] = raw[cursor:cursor + size]
            cursor += size
            if len(image['data']) != size or image.get('mime') not in {'image/png', 'image/jpeg'}:
                raise ValueError
            if not image['data'].startswith(b'\x89PNG\r\n\x1a\n' if image['mime'] == 'image/png' else b'\xff\xd8'):
                raise ValueError
            _dimensions(image.get('width'), image.get('height'))
            if max(image['width'], image['height']) > MAX_EDGE or type(image.get('page')) is not int:
                raise ValueError
        if cursor != len(raw):
            raise ValueError
        return value
    except ImageError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, UnicodeError):
        raise ImageError('pdf_render_failed') from None


def _limits():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024, 768 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_CPU, (45, 50))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except ImportError:
        pass  # Windows still has the supervising timeout and strict size limits.


def _page_candidate(page):
    textpage = page.get_textpage()
    try:
        text = textpage.get_text_range()
    finally:
        textpage.close()
    captions = list(dict.fromkeys(match.group(1).strip() for match in _CAPTION.finditer(text[:250000])))[:8]
    if captions:
        return 0, captions
    import pypdfium2.raw as raw
    paths = 0
    for index, item in enumerate(page.get_objects()):
        if index >= 4096:
            break
        if item.type == raw.FPDF_PAGEOBJ_IMAGE:
            return 1, []
        if item.type in {raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_SHADING}:
            paths += 1
    return (2, []) if paths >= 6 else (None, [])


def _render_core(raw, max_pages, max_images):
    import pypdfium2 as pdfium
    candidates, labels, images, failed = [], {}, [], []
    with pdfium.PdfDocument(raw) as document:
        total = len(document)
        if total < 1:
            raise ImageError('pdf_unreadable')
        if total > max_pages:
            raise ImageError('too_many_pages')
        for index in range(total):
            page = document[index]
            try:
                priority, captions = _page_candidate(page)
                if priority is not None:
                    candidates.append((priority, index + 1))
                    labels[index + 1] = 'PDF page ' + str(index + 1) + (' · ' + ', '.join(captions) if captions else '')
            finally:
                page.close()
        selected = sorted(page for _, page in sorted(candidates)[:max_images])
        all_candidates = sorted(page for _, page in candidates)
        omitted = [page for page in all_candidates if page not in selected]
        byte_count = 0
        for number in selected:
            page, bitmap = document[number - 1], None
            try:
                width, height = page.get_size()
                if width <= 0 or height <= 0:
                    raise ImageError('pdf_render_failed')
                bitmap = page.render(scale=min(2.8, MAX_EDGE / max(width, height)), draw_annots=False)
                pil_image = bitmap.to_pil()
                try:
                    normalized = _encode(pil_image)
                finally:
                    pil_image.close()
                if byte_count + len(normalized['data']) > MAX_OUTPUT_BYTES - 65536:
                    raise ImageError('pdf_output_too_large')
                byte_count += len(normalized['data'])
                images.append({key: normalized[key] for key in ('data', 'mime', 'width', 'height')} |
                              {'page': number, 'label': labels[number]})
            except Exception:
                failed.append(number)
            finally:
                if bitmap is not None:
                    bitmap.close()
                page.close()
    status = 'partial' if omitted or failed else 'ready'
    if failed and not images:
        status = 'unavailable'
    reason = 'page_render_failed' if failed else 'page_limit' if omitted else 'no_figure_candidates' if not selected else None
    return {'status': status, 'images': images, 'total_pages': total,
            'candidate_pages': all_candidates, 'selected_pages': selected, 'omitted_pages': omitted,
            'failed_pages': failed, 'reason': reason, 'parser_version': PARSER_VERSION}


def _worker_main():
    try:
        _limits()
        import pypdfium2  # noqa: F401 - all native imports remain in this child.
        from PIL import Image  # noqa: F401
    except Exception:
        sys.stdout.buffer.write(_pack({'images': [], 'error': 'renderer_unavailable'}))
        return 0
    try:
        if sys.argv[-1] == '--probe':
            value = {'images': [], 'available': True}
        elif sys.argv[-1] == '--pdf-worker':
            incoming = sys.stdin.buffer.read(MAX_PDF_BYTES + 4097)
            size = int.from_bytes(incoming[:4], 'big')
            if not 1 <= size <= 4096:
                raise ImageError('pdf_unreadable')
            options = json.loads(incoming[4:4 + size])
            raw = incoming[4 + size:]
            if len(raw) > MAX_PDF_BYTES or not raw.startswith(b'%PDF-'):
                raise ImageError('pdf_unreadable')
            value = _render_core(raw, options['max_pages'], options['max_images'])
        else:
            return 1
    except ImageError as error:
        value = {'images': [], 'error': error.code}
    except Exception:
        value = {'images': [], 'error': 'pdf_unreadable'}
    try:
        sys.stdout.buffer.write(_pack(value))
        return 0
    except Exception:
        return 1


if __name__ == '__main__':
    raise SystemExit(_worker_main())
