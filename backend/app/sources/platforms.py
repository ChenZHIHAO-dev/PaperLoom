"""选定会场与出版平台的元数据适配。

会议目录只读取登记年份的官方快照；AAAI 只读取出版方登记到 Crossref 的
2025 年元数据，实际取得通道始终标明。IEEE Xplore 必须由维护者提供 API
密钥；密钥只加入内存请求地址，不能进入来源状态、持久缓存或公开错误。
各平台使用统一页数预算及独立断点，不代表全会场、全文或所有期刊覆盖。
"""

import json
import hashlib
import os
import re
from datetime import date
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit

from .catalogs import EXTRA_CATALOG_SOURCES, parse_catalog, parse_catalog_page
from .openreview import OPENREVIEW_SOURCES, openreview_request, parse_openreview_page

PLATFORM_SOURCES = {
    "crossref": {
        "id": "crossref", "name": "Crossref journals & proceedings",
        "kind": "crossref_publisher_metadata", "url": "https://api.crossref.org/works?rows=12&query=machine+learning",
        "scope": "Publisher-deposited journal/proceedings metadata; topic queries and update-date cursor increments",
        "coverage": "incremental_metadata",
    },
    "icml2025": {
        "id": "icml2025", "name": "ICML 2025 (PMLR)",
        "kind": "official_proceedings", "url": "https://proceedings.mlr.press/v267/",
        "scope": "PMLR volume 267 (ICML 2025); pageable finite catalog snapshot", "coverage": "catalog_snapshot",
    },
    "aaai2025": {
        "id": "aaai2025", "name": "AAAI 2025 (Crossref)",
        "kind": "crossref_publisher_metadata",
        "url": "https://api.crossref.org/journals/2374-3468/works?" + urlencode({
            "filter": "from-pub-date:2025-01-01,until-pub-date:2025-12-31",
            "rows": 12, "sort": "published", "order": "desc",
        }),
        "scope": "AAAI proceedings ISSN 2374-3468; 2025 bootstrap and update-date cursor increments", "coverage": "incremental_metadata",
    },
    "ieee_xplore": {
        "id": "ieee_xplore", "name": "IEEE Xplore",
        "kind": "official_metadata_api",
        "url": "https://ieeexploreapi.ieee.org/api/v1/search/articles?" + urlencode({
            "querytext": "machine learning", "format": "json", "max_records": 12,
            "start_record": 1, "sort_field": "publication_year", "sort_order": "desc",
        }),
        "scope": "Topic-mapped journal/conference metadata; insertion-date increments",
        "requires_env": "IEEE_XPLORE_API_KEY", "coverage": "insert_date_incremental",
    },
}
PLATFORM_SOURCES.update(EXTRA_CATALOG_SOURCES)
PLATFORM_SOURCES.update(OPENREVIEW_SOURCES)


class SourceNotConfigured(RuntimeError):
    """来源存在，但维护者尚未配置它要求的凭据。"""


def source_availability(source_id):
    source = PLATFORM_SOURCES[source_id]
    required = source.get("requires_env")
    missing = bool(required and not os.getenv(required, "").strip())
    return {"enabled": not missing, "configuration_required": missing,
            "warning": "Configure IEEE_XPLORE_API_KEY to enable IEEE Xplore metadata." if missing else None}


def request_source(source):
    """只在 HTTP 请求前调用；调用者仍须以 source.url 记录缓存和来源。"""
    if source["id"] != "ieee_xplore":
        return source
    key = os.getenv("IEEE_XPLORE_API_KEY", "").strip()
    if not key:
        raise SourceNotConfigured("IEEE_XPLORE_API_KEY is required for IEEE Xplore.")
    parsed = urlsplit(source["url"])
    if (parsed.scheme != "https" or parsed.hostname != "ieeexploreapi.ieee.org"
            or parsed.path != "/api/v1/search/articles" or parsed.username or parsed.password
            or any(name.casefold() == "apikey" for name, _ in parse_qsl(parsed.query))):
        raise ValueError("IEEE credentials may only be sent to the registered API endpoint.")
    return {**source, "private_request_url": source["url"] + "&apikey=" + quote(key, safe="")}


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignored = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.ignored += 1
        elif tag in {"p", "br", "jats:p"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.ignored:
            self.ignored -= 1
        elif tag in {"p", "jats:p"}:
            self.parts.append(" ")

    def handle_data(self, value):
        if not self.ignored:
            self.parts.append(value)


def clean_text(value):
    if not isinstance(value, str):
        return ""
    parser = PlainText()
    parser.feed(value)
    return " ".join("".join(parser.parts).split())


def safe_url(value, hosts):
    if not isinstance(value, str):
        return ""
    parsed = urlsplit(value)
    if parsed.scheme != "https" or parsed.hostname not in hosts or parsed.username or parsed.password:
        return ""
    return value


def material_status(paper):
    paper["bibliography_only"] = not bool(paper["abstract"])
    paper["material_status"] = {"metadata": "available",
                                "abstract": "available" if paper["abstract"] else "missing",
                                "pdf": "link_only" if paper["pdf_url"] else "missing",
                                "html": "not_fetched"}
    return paper


class PMLRIndex(HTMLParser):
    """按官方目录的 paper/title/authors 结构配对，避免把 abs 当成题名。"""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.records = []
        self.current = None
        self.div_depth = 0
        self.capture = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "div":
            if self.current is not None:
                self.div_depth += 1
            elif "paper" in classes:
                self.current = {"title": [], "authors": [], "url": "", "pdf": ""}
                self.div_depth = 1
        if self.current is None:
            return
        if tag == "p" and "title" in classes:
            self.capture = "title"
        elif tag == "span" and "authors" in classes:
            self.capture = "authors"
        elif tag == "a":
            href = urljoin(PLATFORM_SOURCES["icml2025"]["url"], attrs.get("href", ""))
            if re.fullmatch(r"https://proceedings\.mlr\.press/v267/[a-zA-Z0-9-]+\.html", href):
                self.current["url"] = href
            elif re.fullmatch(r"https://raw\.githubusercontent\.com/mlresearch/v267/(?:main|gh-pages)/assets/[a-zA-Z0-9-]+/[a-zA-Z0-9-]+\.pdf", href):
                self.current["pdf"] = href

    def handle_data(self, value):
        if self.current is not None and self.capture:
            self.current[self.capture].append(value)

    def handle_endtag(self, tag):
        if tag in {"p", "span"}:
            self.capture = None
        if tag == "div" and self.current is not None:
            self.div_depth -= 1
            if self.div_depth == 0:
                self.records.append(self.current)
                self.current = None


def parse_icml(body, max_records=12):
    from .adapters import base_paper
    parser = PMLRIndex()
    parser.feed(body.decode("utf-8", errors="replace"))
    papers = []
    seen = set()
    for record in parser.records:
        title = " ".join("".join(record["title"]).split())
        url = record["url"]
        if not title or not url or url in seen:
            continue
        seen.add(url)
        slug = url.rsplit("/", 1)[-1].removesuffix(".html")
        paper = base_paper("pmlr-v267-" + slug, title, "2025", "PMLR", url)
        authors = [" ".join(author.split()) for author in "".join(record["authors"]).split(",") if author.strip()]
        paper.update({"authors": authors, "author_list_complete": bool(authors), "venue": "ICML 2025",
                      "source_version": "pmlr-v267", "source_record_id": slug, "published_precision": "year", "publication_type": "proceedings-article",
                      "date_kind": "publication_year", "tags": ["ICML 2025", "PMLR"],
                      "topic": "unclassified", "topic_label_zh": "待分类", "topic_label_en": "Unclassified",
                      "pdf_url": record["pdf"]})
        papers.append(material_status(paper))
        if max_records and len(papers) >= max_records:
            break
    if not papers:
        raise ValueError("No valid ICML 2025 PMLR records were found.")
    return papers


def crossref_date(item):
    for field in ("published-online", "published", "issued"):
        block = item.get(field)
        parts = block.get("date-parts") if isinstance(block, dict) else None
        if not isinstance(parts, list) or not parts or not isinstance(parts[0], list):
            continue
        value = parts[0]
        if not 1 <= len(value) <= 3 or any(not isinstance(v, int) or isinstance(v, bool) for v in value):
            continue
        try:
            date(value[0], value[1] if len(value) > 1 else 1, value[2] if len(value) > 2 else 1)
        except ValueError:
            continue
        return "-".join([str(value[0]), *[f"{v:02d}" for v in value[1:]]]), {1: "year", 2: "month", 3: "day"}[len(value)]
    return "", ""


def parse_aaai(body, max_records=12):
    from .adapters import base_paper
    payload = json.loads(body)
    message = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(payload, dict) or payload.get("status") != "ok" or not isinstance(message, dict) or not isinstance(message.get("items"), list):
        raise ValueError("Expected a Crossref work-list response.")
    papers = []
    seen = set()
    for item in message["items"]:
        if not isinstance(item, dict):
            continue
        doi = item.get("DOI", "").casefold() if isinstance(item.get("DOI"), str) else ""
        titles = item.get("title")
        title = clean_text(titles[0]) if isinstance(titles, list) and titles else ""
        published, precision = crossref_date(item)
        # 除固定ISSN查询外再逐条检查会场/年份/DOI，拒收其他出版物。
        if (not re.fullmatch(r"10\.1609/aaai\.v39i\d+\.\d+", doi) or not title
                or not published.startswith("2025") or "2374-3468" not in item.get("ISSN", [])
                or "Proceedings of the AAAI Conference on Artificial Intelligence" not in item.get("container-title", [])
                or doi in seen):
            continue
        seen.add(doi)
        resource = item.get("resource") or {}
        primary_block = resource.get("primary") if isinstance(resource, dict) else {}
        primary = primary_block.get("URL", "") if isinstance(primary_block, dict) else ""
        url = safe_url(primary, {"ojs.aaai.org"}) or "https://doi.org/" + doi
        paper = base_paper("aaai2025-" + doi.rsplit(".", 1)[-1], title, published, "AAAI", url)
        raw_authors = item.get("author", [])
        authors = [clean_text(" ".join(str(author.get(key, "")) for key in ("given", "family")))
                   for author in raw_authors if isinstance(author, dict)] if isinstance(raw_authors, list) else []
        links = item.get("link") if isinstance(item.get("link"), list) else []
        pdf = next((safe_url(link.get("URL"), {"ojs.aaai.org"}) for link in links
                    if isinstance(link, dict) and link.get("content-type") == "application/pdf"), "")
        paper.update({"authors": [name for name in authors if name], "author_list_complete": bool(authors) and all(authors),
                      "abstract": clean_text(item.get("abstract", "")), "doi": doi, "venue": "AAAI 2025",
                      "source_version": "crossref-aaai2025", "source_record_id": doi, "publication_type": "proceedings-article",
                      "published_precision": precision, "date_kind": "publication", "tags": ["AAAI 2025", "Crossref"],
                      "pdf_url": pdf, "metadata_provider": "Crossref", "publisher": item.get("publisher", ""),
                      "topic": "unclassified", "topic_label_zh": "待分类", "topic_label_en": "Unclassified"})
        papers.append(material_status(paper))
        if max_records and len(papers) >= max_records:
            break
    if not papers and message["items"]:
        raise ValueError("The Crossref response contained no verified AAAI 2025 records.")
    return papers


def parse_ieee(body, max_records=12):
    from .adapters import base_paper
    payload = json.loads(body)
    if not isinstance(payload, dict) or not isinstance(payload.get("articles"), list):
        if isinstance(payload, dict) and payload.get("total_records") in (0, "0"):
            return []
        raise ValueError("Expected an IEEE Xplore metadata response.")
    papers = []
    seen = set()
    for item in payload["articles"]:
        if not isinstance(item, dict):
            continue
        identifier = str(item.get("article_number", ""))
        title = clean_text(item.get("title", ""))
        year = str(item.get("publication_year", ""))
        if not identifier.isdigit() or not title or not re.fullmatch(r"(?:19|20)\d{2}", year) or identifier in seen:
            continue
        seen.add(identifier)
        url = safe_url(item.get("abstract_url"), {"ieeexplore.ieee.org"}) or "https://ieeexplore.ieee.org/document/" + identifier
        paper = base_paper("ieee-" + identifier, title, year, "IEEE Xplore", url)
        block = item.get("authors", {})
        entries = block.get("authors", []) if isinstance(block, dict) else []
        authors = [clean_text(author.get("full_name", "")) for author in entries if isinstance(author, dict)] if isinstance(entries, list) else []
        doi = clean_text(item.get("doi", ""))
        paper.update({"authors": [name for name in authors if name], "author_list_complete": bool(authors) and all(authors),
                      "abstract": clean_text(item.get("abstract", "")), "venue": clean_text(item.get("publication_title", "")) or "IEEE Xplore",
                      "source_version": "ieee-metadata", "source_record_id": identifier, "published_precision": "year",
                      "date_kind": "publication_year", "tags": ["IEEE Xplore"],
                      "pdf_url": safe_url(item.get("pdf_url"), {"ieeexplore.ieee.org"}),
                      "publication_type": clean_text(item.get("content_type", "")),
                      "topic": "unclassified", "topic_label_zh": "待分类", "topic_label_en": "Unclassified"})
        if doi:
            paper["doi"] = doi.removeprefix("https://doi.org/")
        papers.append(material_status(paper))
        if max_records and len(papers) >= max_records:
            break
    if not papers and payload["articles"]:
        raise ValueError("The IEEE response contained no valid metadata records.")
    return papers


def parse_crossref(body, max_records=12):
    """Only publisher-deposited journal/proceedings records become publications."""
    from .adapters import base_paper
    payload = json.loads(body)
    message = payload.get("message") if isinstance(payload, dict) else None
    if payload.get("status") != "ok" or not isinstance(message, dict) or not isinstance(message.get("items"), list):
        raise ValueError("Expected a Crossref work-list response.")
    papers, seen = [], set()
    for item in message["items"]:
        if not isinstance(item, dict) or item.get("type") not in {"journal-article", "proceedings-article"}:
            continue
        doi = clean_text(item.get("DOI", "")).casefold()
        title = clean_text((item.get("title") or [""])[0])
        venue = clean_text((item.get("container-title") or [""])[0])
        published, precision = crossref_date(item)
        if not re.fullmatch(r"10\.\d{4,9}/\S+", doi) or not title or not venue or not published or doi in seen:
            continue
        seen.add(doi)
        record_id = hashlib.sha256(doi.encode()).hexdigest()[:24]
        paper = base_paper("crossref-" + record_id, title, published, "Crossref", "https://doi.org/" + doi)
        authors = [clean_text(" ".join(str(author.get(key, "")) for key in ("given", "family")))
                   for author in item.get("author", []) if isinstance(author, dict)]
        paper.update({"authors": [name for name in authors if name], "author_list_complete": bool(authors) and all(authors),
                      "doi": doi, "venue": venue, "publication_type": item["type"], "published_precision": precision,
                      "date_kind": "publication", "source_version": "crossref-metadata", "source_record_id": doi,
                      "abstract": clean_text(item.get("abstract", "")), "publisher": clean_text(item.get("publisher", "")),
                      "metadata_provider": "Crossref", "tags": [venue, "Crossref"],
                      "topic": "unclassified", "topic_label_zh": "待分类", "topic_label_en": "Unclassified"})
        papers.append(material_status(paper))
        if max_records and len(papers) >= max_records:
            break
    return papers


def parse_platform(source_id, body, max_records=12):
    if source_id in OPENREVIEW_SOURCES:
        # 兼容旧单批入口；正常持续采集使用已冻结的主题查询计划。
        from types import SimpleNamespace
        payload = json.loads(body)
        size = max(1, min(100, len(payload.get("notes", []))))
        page = parse_openreview_page(source_id, body,
            SimpleNamespace(page_size=size, research_topics=[]), {"query_plan": ["machine learning"]})
        return page.papers if max_records is None else page.papers[:max_records]
    if source_id in EXTRA_CATALOG_SOURCES:
        return parse_catalog(source_id, body, max_records=max_records)
    return {"icml2025": parse_icml, "aaai2025": parse_aaai, "ieee_xplore": parse_ieee,
            "crossref": parse_crossref}[source_id](body, max_records=max_records)


CATALOG_SOURCES = {"icml2025", "usenix_osdi25", *EXTRA_CATALOG_SOURCES}
CROSSREF_SOURCES = {"aaai2025", "crossref"}


@dataclass
class PlatformPage:
    papers: list[dict]
    raw_count: int
    invalid: int
    total: int | None
    start_index: int | None
    checkpoint: dict = field(default_factory=dict)


def platform_request(source, config, checkpoint):
    """Create queries exclusively against registered metadata endpoints."""
    from ..topics.catalog import topic_queries, ieee_query
    identifier = source["id"]
    if identifier in OPENREVIEW_SOURCES:
        return openreview_request(source, config, checkpoint)
    if identifier in CATALOG_SOURCES:
        return source
    start, end = checkpoint["window_start"], checkpoint["window_end"]
    if identifier in CROSSREF_SOURCES:
        queries = checkpoint.get("query_plan") or (topic_queries(config.research_topics) if config.research_topics or identifier == "crossref" else [""])
        query = queries[checkpoint.get("query_index", 0)]
        filters = []
        if identifier == "aaai2025":
            filters += ["from-pub-date:2025-01-01", "until-pub-date:2025-12-31"]
        else:
            filters += ["type:journal-article", "type:proceedings-article"]
        # The named 2025 proceedings get a full bootstrap once. Thereafter
        # update dates capture late deposits/corrections rather than publication dates.
        if not checkpoint.get("bootstrap_catalog"):
            field = "update-date" if config.mode == "incremental" else "pub-date"
            filters += ["from-" + field + ":" + start[:19], "until-" + field + ":" + end[:19]]
        params = {"filter": ",".join(filters), "rows": config.page_size,
                  "cursor": checkpoint.get("cursor", "*"), "sort": "updated" if config.mode == "incremental" else "published", "order": "asc"}
        if query:
            params["query"] = query
        endpoint = "https://api.crossref.org/journals/2374-3468/works" if identifier == "aaai2025" else "https://api.crossref.org/works"
        return {**source, "url": endpoint + "?" + urlencode(params), "cursor_request": True}
    params = {"querytext": ieee_query(config.research_topics), "format": "json", "max_records": config.page_size,
              "start_record": checkpoint["offset"] + 1, "sort_field": "article_number", "sort_order": "asc"}
    if config.mode == "incremental":
        params.update({"start_date": start[:10].replace("-", ""), "end_date": end[:10].replace("-", "")})
    else:
        params.update({"start_year": start[:4], "end_year": end[:4]})
    return {**source, "url": "https://ieeexploreapi.ieee.org/api/v1/search/articles?" + urlencode(params)}


def parse_platform_page(source_id, body, config, checkpoint):
    """Count upstream records before local filters and commit the actual cursor."""
    from ..topics.catalog import topic_queries
    if source_id in OPENREVIEW_SOURCES:
        return parse_openreview_page(source_id, body, config, checkpoint)
    if source_id in EXTRA_CATALOG_SOURCES:
        return parse_catalog_page(source_id, body, config, checkpoint)
    if source_id in CATALOG_SOURCES:
        if source_id == "usenix_osdi25":
            from .adapters import parse_usenix
            records = parse_usenix(body, max_records=None)
        else:
            records = parse_platform(source_id, body, max_records=None)
        start = checkpoint["offset"]
        papers = records[start:start + config.page_size]
        return PlatformPage(papers, len(papers), 0, len(records), start,
                            {"coverage": "catalog_snapshot", "complete": start + len(papers) >= len(records)})
    payload = json.loads(body)
    papers = parse_platform(source_id, body, max_records=None)
    if source_id in CROSSREF_SOURCES:
        message = payload["message"]
        raw = len(message["items"])
        if raw > config.page_size:
            raise ValueError("The Crossref response exceeded the page size.")
        queries = checkpoint.get("query_plan") or (topic_queries(config.research_topics) if config.research_topics or source_id == "crossref" else [""])
        index, offset = checkpoint.get("query_index", 0), checkpoint.get("query_offset", 0) + raw
        total = message.get("total-results")
        if total is not None and (not isinstance(total, int) or isinstance(total, bool) or total < 0):
            raise ValueError("Invalid Crossref pagination total.")
        exhausted = raw < config.page_size or (total is not None and offset >= total)
        cursor = message.get("next-cursor")
        if not exhausted and (not isinstance(cursor, str) or not cursor or len(cursor) > 65536):
            raise ValueError("The Crossref response omitted a usable next cursor.")
        if exhausted:
            index, offset, cursor = index + 1, 0, "*"
        state = {"coverage": "incremental_metadata", "query_index": index, "query_offset": offset,
                 "cursor": cursor, "query_count": len(queries), "query_total": total,
                 "complete": index >= len(queries)}
        return PlatformPage(papers, raw, raw - len(papers), None, None, state)
    raw = len(payload.get("articles", []))
    if raw > config.page_size:
        raise ValueError("The IEEE response exceeded the page size.")
    total = payload.get("total_records")
    if total is not None:
        if isinstance(total, bool) or not str(total).isdigit():
            raise ValueError("Invalid IEEE pagination total.")
        total = int(total)
    return PlatformPage(papers, raw, raw - len(papers), total, checkpoint["offset"],
                        {"coverage": "insert_date_incremental", "complete": raw < config.page_size or (total is not None and checkpoint["offset"] + raw >= total)})
