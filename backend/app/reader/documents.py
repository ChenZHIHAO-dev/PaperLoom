"""用本地原件与公开来源组装阅读文档。只有 prepare 会访问上游。"""

import hashlib
import json
import time
from io import BytesIO
from threading import Lock
from urllib.parse import quote, urlsplit

from fastapi import HTTPException

from ..analysis import materials, usenix_fulltext
from ..db import connect
from ..library.local_papers import MAX_PDF_PAGES
from ..pdf_support import private_pdf_diagnostics
from . import state

MAX_CACHE_BYTES = 256 * 1024 * 1024
MAX_CACHE_ROWS = 1200
MAX_PREPARATIONS = 2
_preparations = set()
_preparation_lock = Lock()


def initialize(path):
    with connect(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS reader_public_documents (
                paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                format TEXT NOT NULL,
                input_key TEXT NOT NULL,
                descriptor TEXT,
                content BLOB,
                byte_size INTEGER NOT NULL,
                reason TEXT,
                retry_after REAL NOT NULL,
                stored_at REAL NOT NULL,
                PRIMARY KEY(paper_id, format)
            );
        """)


def source_href(url):
    """外部来源只作为 HTTP(S) 链接呈现。上游获取另经已登记端点校验。"""
    if not isinstance(url, str) or len(url) > 2048 or any(ord(char) <= 32 for char in url):
        return ""
    try:
        parsed = urlsplit(url)
        if (parsed.scheme in {"https", "http"} and parsed.hostname and not parsed.username
                and not parsed.password and parsed.port in (None, 80, 443)):
            return url
    except ValueError:
        pass
    return ""


def _key(paper):
    """来源版本或取件字段变化时，旧缓存不代替新正文。"""
    evidence = [
        paper.get(key) for key in ("arxiv_id", "pdf_url", "source_url", "url", "title", "source_version", "updated_at")
    ]
    return hashlib.sha256(materials.encoded(evidence).encode()).hexdigest()


def local_document(local):
    return {
        "format": "pdf", "version": "pdf-" + local["sha256"], "page_count": local["pages"],
        "pdf_url": "/api/v1/library/local/" + quote(local["id"], safe="") + "/pdf",
        "download_name": local["filename"],
    }


def _targets(paper):
    found = {}
    for kind, url in materials._targets(paper):
        try:
            found[kind] = materials.safe_url(url, kind)
        except materials.MaterialError:
            continue
    if "pdf" not in found and usenix_fulltext.landing_url(paper):
        found["pdf"] = None
    return found


def _cached(db, paper):
    return {row["format"]: row for row in db.execute("""
        SELECT format,descriptor,reason,retry_after FROM reader_public_documents
        WHERE paper_id=? AND input_key=?
    """, (paper["id"], _key(paper)))}


def _due(cache_entry):
    return not cache_entry or (not cache_entry["descriptor"] and cache_entry["retry_after"] <= time.time())


def _html_document(blocks, source_url):
    projected = []
    for block in blocks:
        heading = block.get("label") or ""
        if heading.startswith("Article text · "):
            heading = ""
        projected.append({
            "id": block["id"], "heading": heading, "text": block["text"],
            "url": source_href(block.get("url")),
        })
    version = hashlib.sha256(materials.encoded(projected).encode()).hexdigest()
    return {"format": "html", "version": "html-" + version, "blocks": projected, "source_url": source_href(source_url)}


def _shared_html(settings, paper):
    """兼容同版本已核验的正文缓存，不触发模型或额外的上游请求。"""
    try:
        material = materials.select(settings, paper)
    except HTTPException as exc:
        if exc.status_code == 422:
            return None
        raise
    metadata = material.get("metadata") or {}
    if material["scope"] == "full_text" and metadata.get("format") == "html":
        return _html_document(material["blocks"], metadata.get("source_url"))
    return None


def _fallback(paper, reason):
    text = str(paper.get("abstract") or "")
    source_url = source_href(paper.get("source_url")) or source_href(paper.get("url"))
    if not text.strip():
        return {"format": "unavailable", "version": None, "source_url": source_url, "reason": reason}
    format_name = "excerpt" if paper.get("abstract_is_excerpt") else "abstract"
    version = hashlib.sha256(text.encode()).hexdigest()
    return {
        "format": format_name, "version": format_name + "-" + version, "text": text,
        "source_url": source_url, "reason": reason,
    }


def choose(db, settings, paper, skip_pdf=False):
    """PDF 缓存优先。没有可用的 PDF 时，选择 HTML 正文或如实标示摘要范围。"""
    cache = _cached(db, paper)
    pdf = cache.get("pdf")
    if not skip_pdf and pdf and pdf["descriptor"]:
        return json.loads(pdf["descriptor"]), False
    targets = _targets(paper)
    pdf_due = not skip_pdf and "pdf" in targets and _due(pdf)
    html = cache.get("html")
    html_doc = json.loads(html["descriptor"]) if html and html["descriptor"] else _shared_html(settings, paper)
    if html_doc:
        return html_doc, pdf_due
    due = pdf_due or ("html" in targets and _due(html))
    reason = "full_text_not_prepared" if due else (
        next((entry["reason"] for entry in (pdf, html) if entry and entry["reason"]), None)
        or ("pdf_unreadable" if skip_pdf and pdf and pdf["descriptor"] else "no_full_text_link")
    )
    return _fallback(paper, reason), due


def _pdf(response, url, paper_id):
    """阅读原件只校验 PDF 容器和页数，扫描版也可在浏览器显示。"""
    from pypdf import PdfReader

    if not isinstance(response, dict) or not isinstance(response.get("body"), bytes):
        raise materials.MaterialError("invalid_content_type")
    if response.get("url", url) != url:
        raise materials.MaterialError("redirect_blocked")
    mime = str(response.get("content_type", "")).split(";", 1)[0].strip().lower()
    body = response["body"]
    if len(body) > materials.MAX_BYTES["pdf"]:
        raise materials.MaterialError("response_too_large")
    if mime not in {"application/pdf", "application/octet-stream"} or not body.startswith(b"%PDF-"):
        raise materials.MaterialError("invalid_content_type")
    with private_pdf_diagnostics():
        try:
            pdf = PdfReader(BytesIO(body), strict=True)
            if pdf.is_encrypted:
                raise materials.MaterialError("pdf_unreadable")
            pages = len(pdf.pages)
        except materials.MaterialError:
            raise
        except Exception:
            raise materials.MaterialError("pdf_unreadable") from None
    if pages > MAX_PDF_PAGES:
        raise materials.MaterialError("too_many_pages")
    if pages < 1:
        raise materials.MaterialError("pdf_unreadable")
    version = "pdf-" + hashlib.sha256(body).hexdigest()
    return {
        "format": "pdf", "version": version, "source_url": url, "page_count": pages,
        "pdf_url": f"/api/v1/reader/cloud/{quote(paper_id, safe='')}/pdf?version={version}",
    }, body


def _store(settings, paper, format_name, descriptor, content, reason):
    now = time.time()
    encoded = materials.encoded(descriptor) if descriptor else None
    size = len(content or b"") + (len(encoded.encode()) if encoded else 0)
    retry_after = now + materials.COOLDOWN_SECONDS if reason else 0
    with connect(settings.database_path) as db:
        db.execute("BEGIN IMMEDIATE")
        current = state.paper(db, None, "cloud", paper["id"])
        if current["id"] != paper["id"] or _key(current) != _key(paper):
            return
        db.execute("""
            INSERT INTO reader_public_documents VALUES(?,?,?,?,?,?,?,?,?)
            ON CONFLICT(paper_id,format) DO UPDATE SET
                input_key=excluded.input_key, descriptor=excluded.descriptor, content=excluded.content,
                byte_size=excluded.byte_size, reason=excluded.reason,
                retry_after=excluded.retry_after, stored_at=excluded.stored_at
        """, (paper["id"], format_name, _key(paper), encoded, content, size, reason, retry_after, now))
        # 只淘汰公开缓存。用户标注和阅读位置仍可随相同字节的原件恢复。
        db.execute("""
            DELETE FROM reader_public_documents WHERE rowid IN (
                SELECT rowid FROM (
                    SELECT rowid, SUM(byte_size) OVER (ORDER BY stored_at DESC, rowid DESC) AS total,
                           ROW_NUMBER() OVER (ORDER BY stored_at DESC, rowid DESC) AS number
                    FROM reader_public_documents
                ) WHERE total>? OR number>?
            )
        """, (MAX_CACHE_BYTES, MAX_CACHE_ROWS))


def prepare(settings, paper, skip_pdf=False):
    """显式打开时尝试已登记来源。相同论文的并发请求共用一次取件。"""
    identity = (settings.database_path, paper["id"])
    with _preparation_lock:
        if identity in _preparations or len(_preparations) >= MAX_PREPARATIONS:
            state.error("reader_busy", 503)
        _preparations.add(identity)
    try:
        with connect(settings.database_path) as db:
            cache = _cached(db, paper)
        targets = _targets(paper)
        for format_name in ("pdf", "html"):
            if format_name not in targets or (format_name == "pdf" and skip_pdf):
                continue
            url = targets[format_name]
            cached = cache.get(format_name)
            if cached and cached["descriptor"]:
                return
            if not _due(cached) or (format_name == "html" and _shared_html(settings, paper)):
                continue
            descriptor, content, reason = None, None, None
            try:
                if url is None:
                    url = usenix_fulltext.resolve(settings, paper, materials.fetch_transport)
                response = materials.fetch_transport(settings, url, format_name)
                if format_name == "pdf":
                    descriptor, content = _pdf(response, url, paper["id"])
                else:
                    blocks = materials._extract(response, "html", url, paper)
                    descriptor = _html_document(blocks, url)
            except materials.MaterialError as exc:
                reason = exc.code
            except (OSError, TimeoutError):
                reason = "network_error"
            except (UnicodeError, ValueError):
                reason = "extraction_failed"
            _store(settings, paper, format_name, descriptor, content, reason)
            if descriptor:
                return
    finally:
        with _preparation_lock:
            _preparations.discard(identity)


def public_pdf(db, paper, version):
    row = db.execute("""
        SELECT descriptor,content FROM reader_public_documents
        WHERE paper_id=? AND format='pdf' AND input_key=? AND descriptor IS NOT NULL
    """, (paper["id"], _key(paper))).fetchone()
    if row is None or json.loads(row["descriptor"])["version"] != version:
        state.error("reader_document_not_found", 404)
    return row["content"]
