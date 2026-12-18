"""从阅读器当前版本提取翻译所需的原文，不访问论文上游。"""

import hashlib
from io import BytesIO

from fastapi import HTTPException

from ..analysis import materials
from ..library.local_papers import MAX_PDF_PAGES
from ..pdf_support import private_pdf_diagnostics
from . import documents, state

MAX_SELECTION_CHARS = 3000


def page_count(document):
    if document["format"] == "pdf":
        return document["page_count"]
    if document["format"] == "html":
        return len(document["blocks"])
    return 1


def _page_text(document, page):
    if document["format"] == "html":
        return document["blocks"][page - 1]["text"]
    return document["text"]


def checked_quote(document, page, quote):
    """PDF.js 的选择顺序可以与 pypdf 文本顺序不同；HTML 和摘要直接匹配所选原文。"""
    if not quote.strip() or "\x00" in quote or len(quote) > MAX_SELECTION_CHARS:
        state.error("reader_invalid_anchor", 422)
    try:
        quote.encode("utf-8")
    except UnicodeError:
        state.error("reader_invalid_anchor", 422)
    if document["format"] != "pdf":
        if " ".join(quote.split()) not in " ".join(_page_text(document, page).split()):
            state.error("reader_invalid_anchor", 422)


def pdf_content(db, user_id, kind, paper, document):
    """只读当前展示的注册 PDF 缓存，或会话账户有权使用的原件。"""
    version = document["version"]
    if document["pdf_url"].startswith("/api/v1/library/local/"):
        local = paper if kind == "local" else state.linked_pdf(db, user_id, paper["id"])
        if not local or documents.local_document(local) != document:
            state.error("reader_document_changed", 409)
        row = db.execute(
            "SELECT data FROM local_library_papers WHERE user_id=? AND id=? AND sha256=?",
            (user_id, local["id"], local["sha256"]),
        ).fetchone()
        if row is None:
            state.error("reader_document_changed", 409)
        data = row["data"]
    else:
        data = documents.public_pdf(db, paper, version)
    if not isinstance(data, bytes) or "pdf-" + hashlib.sha256(data).hexdigest() != version:
        state.error("reader_document_changed", 409)
    if len(data) > materials.MAX_BYTES["pdf"]:
        state.error("translation_document_too_large", 422)
    return data


def _readable(text):
    if not text.strip() or "\x00" in text:
        return False
    try:
        text.encode("utf-8")
    except UnicodeError:
        return False
    return True


def _pdf_text(document, data, pages):
    from pypdf import PdfReader

    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
        state.error("translation_unavailable", 422)
    with private_pdf_diagnostics() as warnings:
        try:
            pdf = PdfReader(BytesIO(data), strict=True)
            count = len(pdf.pages)
        except Exception:
            state.error("translation_unavailable", 422)
        if pdf.is_encrypted or not 0 < count <= MAX_PDF_PAGES or count != document["page_count"] or warnings[0]:
            state.error("translation_unavailable", 422)
        total_chars = 0
        blocks = {}
        for number in pages:
            warnings[0] = False
            try:
                page = pdf.pages[number - 1]
                contents = page.get_contents()
                if contents is not None and len(contents.get_data()) > materials.MAX_PAGE_STREAM:
                    state.error("translation_document_too_large", 422)
                value = (page.extract_text() or "").strip()
            except HTTPException:
                raise
            except Exception:
                # 无法读取本页文字时仍允许处理其他页，且不会假设扫描图中的内容。
                value = ""
            if not warnings[0] and _readable(value):
                total_chars += len(value)
                if total_chars > materials.MAX_TEXT_CHARS:
                    state.error("translation_document_too_large", 422)
                blocks[number] = value
    return blocks


def extract(document, data, pages):
    """每个可读页保留实际原文，缺少可读文字的页单独记录。"""
    if len(pages) > materials.MAX_PAGES:
        state.error("translation_document_too_large", 422)
    if not pages:
        return {}, []
    if document["format"] == "pdf":
        blocks = _pdf_text(document, data, pages)
    else:
        blocks = {page: _page_text(document, page) for page in pages}
        blocks = {number: value for number, value in blocks.items() if _readable(value)}
    if sum(len(value) for value in blocks.values()) > materials.MAX_TEXT_CHARS:
        state.error("translation_document_too_large", 422)
    return blocks, [page for page in pages if page not in blocks]
