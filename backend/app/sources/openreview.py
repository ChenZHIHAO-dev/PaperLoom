"""公开、已录用 OpenReview 论文的主题检索适配。

2026-12-07 在服务器匿名验证：官方 /notes/search 可用，/notes 返回挑战。
这里只调用文档支持的公开主题检索，不尝试解除挑战或枚举受限接口。
venueid 精确匹配原接受会场，逐条再核对公开权限、顶层论文和删除状态。
搜索端点实测未可靠执行 tmdate 排序，因此按完整主题结果分页，本地按
更新时间筛选；不能遇到一个旧记录就停止，也不声称全会场覆盖。
"""

import json
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlencode, urlsplit

API_ENDPOINT = "https://api2.openreview.net/notes/search"
SEARCH_RESULT_LIMIT = 10_000
MAX_QUERY_RESTARTS = 3
ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}")

OPENREVIEW_SOURCES = {
    "iclr2025": {
        "id": "iclr2025", "name": "ICLR 2025 (OpenReview)",
        "kind": "official_openreview_api", "response_type": "json",
        "url": API_ENDPOINT + "?" + urlencode({"venueid": "ICLR.cc/2025/Conference", "term": "machine learning", "source": "forum", "limit": 12}),
        "venue_id": "ICLR.cc/2025/Conference", "venue": "ICLR 2025",
        "publication_type": "proceedings-article", "year": 2025,
        "scope": "Public accepted ICLR 2025 notes matching registered topic searches; not a full-venue enumeration",
        "coverage": "accepted_topic_search",
    },
    "neurips2025": {
        "id": "neurips2025", "name": "NeurIPS 2025 (OpenReview)",
        "kind": "official_openreview_api", "response_type": "json",
        "url": API_ENDPOINT + "?" + urlencode({"venueid": "NeurIPS.cc/2025/Conference", "term": "machine learning", "source": "forum", "limit": 12}),
        "venue_id": "NeurIPS.cc/2025/Conference", "venue": "NeurIPS 2025",
        "publication_type": "proceedings-article", "year": 2025,
        "scope": "Public accepted NeurIPS 2025 notes matching registered topic searches; not a full-venue enumeration",
        "coverage": "accepted_topic_search",
    },
    "tmlr": {
        "id": "tmlr", "name": "TMLR (OpenReview)",
        "kind": "official_openreview_api", "response_type": "json",
        "url": API_ENDPOINT + "?" + urlencode({"venueid": "TMLR", "term": "machine learning", "source": "forum", "limit": 12}),
        "venue_id": "TMLR", "venue": "Transactions on Machine Learning Research",
        "publication_type": "journal-article",
        "scope": "Public accepted TMLR journal notes matching registered topic searches; local true-modification-date windows",
        "coverage": "accepted_topic_search",
    },
}


def _integer(value, name, *, minimum=0, maximum=None):
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum or (maximum is not None and value > maximum):
        raise ValueError("Invalid OpenReview " + name + ".")
    return value


def _queries(config, checkpoint):
    """使用任务已冻结的查询计划，不覆盖它；兼容直接解析器调用。"""
    values = checkpoint.get("query_plan")
    if values is None:
        from ..topics.catalog import topic_queries
        values = topic_queries(config.research_topics)
    if (not isinstance(values, list) or not 1 <= len(values) <= 64
            or any(not isinstance(value, str) or not value.strip() or len(value) > 500
                   or any(ord(char) < 32 for char in value) for value in values)):
        raise ValueError("Invalid frozen OpenReview topic-query plan.")
    return values


def openreview_request(source, config, checkpoint):
    """构造已登记官方端点的普通主题查询，不接受用户提供的URL。"""
    registered = OPENREVIEW_SOURCES.get(source.get("id"))
    if registered is None:
        raise ValueError("Unregistered OpenReview source.")
    queries = _queries(config, checkpoint)
    index = _integer(checkpoint.get("query_index", 0), "query index", maximum=len(queries) - 1)
    offset = _integer(checkpoint.get("query_offset", 0), "query offset", maximum=SEARCH_RESULT_LIMIT - 1)
    size = _integer(config.page_size, "page size", minimum=1, maximum=100)
    if offset + size > SEARCH_RESULT_LIMIT:
        size = SEARCH_RESULT_LIMIT - offset
    params = {"venueid": registered["venue_id"], "term": queries[index], "content": "all",
              "source": "forum", "sort": "tmdate:desc", "count": "true", "limit": size, "offset": offset}
    # 原始notes可能带作者账户ID/邮箱，只有公开书目白名单字段可持久保存。
    # 共享传输用cursor_request标志禁止原始响应缓存，不代表此API有游标。
    return {**registered, "url": API_ENDPOINT + "?" + urlencode(params), "cursor_request": True}


def _value(content, key):
    value = content.get(key)
    if not isinstance(value, dict):
        return None
    if value.get("readers") is not None:
        readers = value["readers"]
        if not isinstance(readers, list) or "everyone" not in readers:
            return None
    return value.get("value")


def _text(value, limit=100_000):
    if not isinstance(value, str) or len(value) > limit:
        return ""
    return " ".join(value.split())


def _timestamp(value):
    _integer(value, "timestamp", minimum=1, maximum=9_999_999_999_999)
    try:
        return datetime.fromtimestamp(value / 1000, timezone.utc).isoformat(timespec="milliseconds")
    except (ValueError, OverflowError, OSError) as error:
        raise ValueError("Invalid OpenReview timestamp.") from error


def _pdf(value, identifier):
    if not isinstance(value, str) or len(value) > 1024:
        return ""
    if value.startswith("/") and not value.startswith("//"):
        value = "https://openreview.net" + value
    try:
        parsed = urlsplit(value)
        safe_host = parsed.port in {None, 443}
    except ValueError:
        return ""
    if (parsed.scheme != "https" or parsed.hostname != "openreview.net" or parsed.username
            or parsed.password or parsed.fragment or not safe_host):
        return ""
    if re.fullmatch(r"/pdf/[a-fA-F0-9]{40}\.pdf", parsed.path) and not parsed.query:
        return value
    if parsed.path == "/pdf" and parse_qs(parsed.query, keep_blank_values=True) == {"id": [identifier]}:
        return "https://openreview.net/pdf?" + urlencode({"id": identifier})
    return ""


def _parse_note(source_id, note):
    from .adapters import base_paper
    registered = OPENREVIEW_SOURCES[source_id]
    if not isinstance(note, dict):
        return None
    identifier = note.get("id")
    content = note.get("content")
    if (not isinstance(identifier, str) or not ID_PATTERN.fullmatch(identifier)
            or not isinstance(content, dict) or note.get("forum") != identifier
            or note.get("replyto") is not None or note.get("ddate") is not None
            or note.get("tddate") is not None or not isinstance(note.get("readers"), list)
            or "everyone" not in note["readers"]
            or _value(content, "venueid") != registered["venue_id"]):
        return None
    # venueid是录用身份依据，展示标签不能把Rejected/Under_Review伪装成accepted。
    venue_label = _text(_value(content, "venue"), 1000)
    if any(marker in venue_label.casefold() for marker in ("reject", "withdraw", "under review", "under_review", "decision pending")):
        return None
    title = _text(_value(content, "title"), 4000)
    if not title:
        return None
    try:
        updated = _timestamp(note.get("tmdate"))
        accepted = _timestamp(note["pdate"]) if note.get("pdate") is not None else None
    except ValueError:
        return None
    if source_id == "tmlr" and not accepted:
        return None  # 不用投稿/首次公开时间编造期刊发表年。
    published = str(registered["year"]) if "year" in registered else accepted[:10]
    paper = base_paper("openreview-" + identifier, title, published, "OpenReview",
                       "https://openreview.net/forum?" + urlencode({"id": identifier}))
    raw_authors = _value(content, "authors")
    authors = []
    if isinstance(raw_authors, list):
        for raw in raw_authors:
            name = _text(raw, 500)
            if name and "@" not in name and not name.startswith("~") and name.casefold() not in {"anonymous", "anonymous authors"}:
                authors.append(name)
    raw_keywords = _value(content, "keywords")
    keywords = [_text(value, 500) for value in raw_keywords[:100]] if isinstance(raw_keywords, list) else []
    abstract = _text(_value(content, "abstract"))
    pdf_url = _pdf(_value(content, "pdf"), identifier)
    paper.update({"authors": authors, "author_list_complete": bool(authors) and isinstance(raw_authors, list) and len(authors) == len(raw_authors),
                  "abstract": abstract, "venue": registered["venue"], "publication_type": registered["publication_type"],
                  "source_record_id": identifier, "source_version": "openreview-tmdate-" + str(note["tmdate"]),
                  "updated_at": updated, "published_precision": "year" if "year" in registered else "day",
                  "date_kind": "publication_year" if "year" in registered else "acceptance",
                  "tags": list(dict.fromkeys([registered["venue"], *[value for value in keywords if value]])),
                  "pdf_url": pdf_url, "metadata_provider": "OpenReview",
                  "openreview_source_id": source_id, "openreview_venueid": registered["venue_id"],
                  "openreview_venue": venue_label, "acceptance_verified": True,
                  "topic": "unclassified", "topic_label_zh": "待分类", "topic_label_en": "Unclassified",
                  "bibliography_only": not bool(abstract),
                  "material_status": {"metadata": "available", "abstract": "available" if abstract else "missing",
                                      "pdf": "link_only" if pdf_url else "missing", "html": "not_fetched"}})
    if accepted:
        paper["accepted_at"] = accepted
    license_text = _text(note.get("license") or _value(content, "license"), 1000)
    if license_text:
        paper["content_license"] = license_text
    doi = _text(_value(content, "doi"), 500)
    doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi, flags=re.I)
    if re.fullmatch(r"10\.\d{4,9}/[^\s<>\"\x00-\x1f]+", doi):
        paper["doi"] = doi
    return paper


def _instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result.astimezone(timezone.utc)


def openreview_filter_reason(paper, config, checkpoint):
    """共享过滤器调用：时间窗外属于过滤，不计作解析失败。"""
    source_id = paper.get("openreview_source_id")
    if source_id not in OPENREVIEW_SOURCES:
        return None
    if config.mode == "incremental" and checkpoint.get("bootstrap_catalog") and source_id != "tmlr":
        return None
    value = paper.get("updated_at") if config.mode == "incremental" else paper.get("accepted_at")
    if not value:
        return "missing_publication_date"
    if not _instant(checkpoint["window_start"]) <= _instant(value) <= _instant(checkpoint["window_end"]):
        return "outside_window"
    return None


def parse_openreview_page(source_id, body, config, checkpoint):
    """验证原生分页；只有所有主题实际耗尽才完成，不依据时间顺序早停。"""
    from .platforms import PlatformPage
    if source_id not in OPENREVIEW_SOURCES:
        raise ValueError("Unregistered OpenReview source.")
    payload = json.loads(body)
    if not isinstance(payload, dict) or not isinstance(payload.get("notes"), list) or "error" in payload:
        raise ValueError("Expected an OpenReview note-search response.")
    queries = _queries(config, checkpoint)
    index = _integer(checkpoint.get("query_index", 0), "query index", maximum=len(queries) - 1)
    offset = _integer(checkpoint.get("query_offset", 0), "query offset", maximum=SEARCH_RESULT_LIMIT - 1)
    total = _integer(payload.get("count"), "search total", maximum=SEARCH_RESULT_LIMIT)
    previous_total = checkpoint.get("query_total")
    if previous_total is not None:
        _integer(previous_total, "previous search total", maximum=SEARCH_RESULT_LIMIT)
    changed = offset > 0 and previous_total is not None and previous_total != total
    notes = payload["notes"]
    size = _integer(config.page_size, "page size", minimum=1, maximum=100)
    raw_count = len(notes)
    if raw_count > min(size, SEARCH_RESULT_LIMIT - offset) or raw_count > total or (not changed and offset + raw_count > total):
        raise ValueError("Inconsistent OpenReview page length and total.")
    if not changed and raw_count == 0 and offset < total:
        raise ValueError("OpenReview returned an empty page before its advertised total.")
    if "offset" in payload and payload["offset"] != offset:
        raise ValueError("OpenReview returned a different offset.")
    papers, seen = [], set()
    for note in notes:
        paper = _parse_note(source_id, note)
        if paper is not None and paper["id"] not in seen:
            papers.append(paper)
            seen.add(paper["id"])
    if raw_count and not papers:
        raise ValueError("No public accepted paper records could be validated.")
    ids = [paper["source_record_id"] for paper in papers]
    if not changed and offset and ids and ids == checkpoint.get("last_page_ids"):
        raise ValueError("OpenReview repeated the previous page instead of advancing.")
    restarts = _integer(checkpoint.get("query_restarts", 0), "query restarts", maximum=MAX_QUERY_RESTARTS)
    state = {"coverage": "accepted_topic_search", "query_count": len(queries),
             "ordering": "upstream_search_order_unverified", "time_early_stop": False,
             "last_page_ids": ids, "query_total": total, "query_restarts": restarts}
    next_offset = offset + raw_count
    if changed:
        if restarts >= MAX_QUERY_RESTARTS:
            raise ValueError("The OpenReview search index changed repeatedly; retry with a new task.")
        # 动态索引的总数变化可能改变offset含义。保存取得的数据，但从该主题起点重扫。
        state.update({"query_index": index, "query_offset": 0, "query_restarts": restarts + 1,
                      "complete": False, "last_page_ids": []})
    elif next_offset >= SEARCH_RESULT_LIMIT and total >= SEARCH_RESULT_LIMIT:
        # 搜索索引会截断大结果集；不能据截断后的count宣称整个主题已完成。
        state.update({"query_index": index, "query_offset": next_offset, "complete": False,
                      "search_result_cap_reached": True})
    else:
        exhausted = next_offset >= total
        state.update({"query_index": index + 1 if exhausted else index,
                      "query_offset": 0 if exhausted else next_offset,
                      "query_total": None if exhausted else total,
                      "query_restarts": 0 if exhausted else restarts,
                      "last_page_ids": [] if exhausted else ids,
                      "complete": exhausted and index + 1 >= len(queries)})
    # total/start_index为None：外层offset是多个主题的累计数，不能与单主题count相比。
    return PlatformPage(papers, raw_count, raw_count - len(papers), None, None, state)
