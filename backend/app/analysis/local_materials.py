"""使用本人上传的原件准备完整材料，保持公共目录和私有数据隔离。"""

import hashlib
from io import BytesIO

from fastapi import HTTPException

from ..library import local_papers
from ..pdf_support import private_pdf_diagnostics
from . import materials

PARSER_VERSION = "personal-pdf-text-v1"


def raw_paper(db, paper_id, user_id):
    """经过会话归属校验的私有上传条目，或已有的公共目录条目。"""
    if local_papers.is_local_id(paper_id):
        return local_papers.source_record(db, user_id, paper_id)
    from .automatic import raw_paper as public_paper
    return public_paper(db, paper_id)


def pdf_bytes(settings, paper):
    """按执行身份读取不可变 PDF，并核对预览时确认的文件版本。"""
    _, data = local_papers.pdf(settings.database_path, settings.analysis_owner_id, paper["id"])
    if hashlib.sha256(data).hexdigest() != paper["source_version"]:
        raise materials.MaterialError("identity_mismatch")
    return data


def _blocks(data, url):
    from pypdf import PdfReader

    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
        raise materials.MaterialError("pdf_unreadable")
    with private_pdf_diagnostics() as warnings:
        try:
            reader = PdfReader(BytesIO(data), strict=True)
            if reader.is_encrypted:
                raise materials.MaterialError("pdf_unreadable")
            if len(reader.pages) > materials.MAX_PAGES:
                raise materials.MaterialError("too_many_pages")
            blocks = []
            total_chars = 0
            for index, page in enumerate(reader.pages, 1):
                # 空白页无需提取。非空页缺少可读文字时整份文本范围不完整。
                contents = page.get_contents()
                data_size = len(contents.get_data()) if contents is not None else 0
                if data_size > materials.MAX_PAGE_STREAM:
                    raise materials.MaterialError("document_too_large")
                value = (page.extract_text() or "").strip()
                if data_size and not value:
                    raise materials.MaterialError("partial_extraction")
                if value:
                    total_chars += len(value)
                    if total_chars > materials.MAX_TEXT_CHARS:
                        raise materials.MaterialError("document_too_large")
                    blocks.append({"id": f"pdf-page-{index}", "text": value, "label": f"PDF page {index}",
                                   "page": index, "url": f"{url}#page={index}"})
        except materials.MaterialError:
            raise
        except Exception:
            raise materials.MaterialError("pdf_unreadable") from None
        if warnings[0]:
            raise materials.MaterialError("partial_extraction")
    if not blocks:
        raise materials.MaterialError("scanned_pdf")
    return blocks


def prepare(settings, paper):
    """只在用户授权的后台工作中解析 PDF，保持真实页码和原始页文本。"""
    url = paper["pdf_url"]
    try:
        blocks = _blocks(pdf_bytes(settings, paper), url)
    except materials.MaterialError as error:
        raise HTTPException(
            422, detail={"code": "material_unavailable",
                         "message": "Complete readable text could not be obtained from the uploaded PDF.",
                         "fallback_reason": error.code},
        ) from None
    return {
        "title": paper["title"], "authors": paper["authors"], "scope": "full_text",
        "paper_version": paper["source_version"], "abstract_is_excerpt": False,
        "blocks": blocks,
        "source_hash": hashlib.sha256(materials.encoded(["full_text", blocks]).encode()).hexdigest(),
        "metadata": {"format": "pdf", "source_url": url, "coverage": "full_text",
                     "parser_version": PARSER_VERSION, "fallback_reason": None},
    }


def matches(paper, material):
    """读取已保存结果时仅核对上传文件版本，无需再次解析或缓存原件。"""
    return (material.get("scope") == "full_text"
            and material.get("paper_version") == paper["source_version"]
            and (material.get("metadata") or {}).get("parser_version") == PARSER_VERSION
            and (material.get("metadata") or {}).get("source_url") == paper["pdf_url"])
