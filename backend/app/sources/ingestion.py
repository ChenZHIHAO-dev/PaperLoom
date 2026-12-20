"""按冻结的查询范围分页采集；数据、统计和断点在同一事务提交。

此模块负责有界手动任务，不启动定时调度，也不执行模型分析。
"""

import json
import re
from datetime import datetime, time as daytime, timedelta, timezone
from urllib.parse import urlencode

from fastapi import HTTPException

from ..db import connect
from .adapters import SOURCES, parse_arxiv_page, parse_usenix
from .config import IngestionConfig
from .platforms import (PLATFORM_SOURCES, parse_platform, source_availability, CATALOG_SOURCES,
                        CROSSREF_SOURCES, platform_request, parse_platform_page)
from .openreview import OPENREVIEW_SOURCES, openreview_filter_reason
from ..papers.identity import route_ingest, record_ingest
from ..topics.catalog import arxiv_query, arxiv_topic_scopes, topic_queries, matches_research_topics

COUNTERS = ("fetched", "inserted", "updated", "unchanged", "older_skipped", "filtered", "invalid", "missing_abstract", "pages", "failed", "deferred")
ACTIVE = {"queued", "running"}
RESUMABLE = {"paused", "degraded", "partial", "failed", "interrupted"}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result.astimezone(timezone.utc)


def initialize(db):
    """只做加法迁移，旧任务仍可查看，既有论文/收藏/笔记不重建。"""
    columns = {row["name"] for row in db.execute("PRAGMA table_info(source_jobs)")}
    for name, declaration in {
        "config": "TEXT", "config_key": "TEXT", "stats": "TEXT NOT NULL DEFAULT '{}'",
        "checkpoints": "TEXT NOT NULL DEFAULT '{}'", "window_start": "TEXT", "window_end": "TEXT",
        "topic_rules_version": "TEXT NOT NULL DEFAULT 'unified-partitioned-2026-12-06-v2'",
        "continuation_from_job_id": "TEXT",
    }.items():
        if name not in columns:
            db.execute(f"ALTER TABLE source_jobs ADD COLUMN {name} {declaration}")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS source_watermarks (
            source_id TEXT NOT NULL, scope_key TEXT NOT NULL, value TEXT NOT NULL,
            PRIMARY KEY(source_id,scope_key)
        );
        CREATE TABLE IF NOT EXISTS source_response_cache (
            request_url TEXT PRIMARY KEY, source_id TEXT NOT NULL, body BLOB NOT NULL,
            etag TEXT, last_modified TEXT, fetched_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS source_versions (
            paper_id TEXT NOT NULL REFERENCES papers(id), source_version TEXT NOT NULL,
            data TEXT NOT NULL, seen_at TEXT NOT NULL, PRIMARY KEY(paper_id,source_version)
        );
        CREATE TABLE IF NOT EXISTS source_catalog_snapshots (
            job_id TEXT NOT NULL, source_id TEXT NOT NULL, body BLOB NOT NULL,
            PRIMARY KEY(job_id,source_id)
        );
    """)


def decode(row):
    job = dict(row)
    for key, fallback in (("config", None), ("stats", {}), ("checkpoints", {}), ("errors", [])):
        job[key] = json.loads(job.get(key) or json.dumps(fallback))
    # 旧任务没有分类计数；返回缺失，不能把历史接收量伪装成零新增。
    job["stats"] = {**dict.fromkeys(COUNTERS, 0), **job["stats"]} if job["config"] else None
    job["resumable"] = bool(job["config"] and job["status"] in RESUMABLE and any(not cp.get("complete") for cp in job["checkpoints"].values()))
    limit = (job['config'] or {}).get('max_new_papers')
    job['new_paper_limit_reached'] = bool(limit is not None and (job['stats'] or {}).get('inserted', 0) >= limit)
    return job


def get_job(path, job_id):
    with connect(path) as db:
        row = db.execute("SELECT * FROM source_jobs WHERE id=?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "job_not_found", "message": "Source job not found."})
    return decode(row)


def window(db, config):
    """增量按更新时间回扫两天；历史补采按首投日期，二者分别处理。"""
    end = datetime.now(timezone.utc)
    if config.date_to:
        end = min(end, datetime.combine(config.date_to, daytime.max, timezone.utc))
    start = datetime.combine(end.date() - timedelta(days=30), daytime.min, timezone.utc)
    if config.mode == "incremental" and not config.date_from:
        row = db.execute("SELECT value FROM source_watermarks WHERE source_id='arxiv' AND scope_key=?", (config.key(scope=True),)).fetchone()
        if row:
            start = instant(row[0]) - timedelta(days=2)
    if config.date_from:
        start = datetime.combine(config.date_from, daytime.min, timezone.utc)
    if start > end:
        raise HTTPException(422, detail={"code": "invalid_window", "message": "The requested date window is empty or in the future."})
    return start.isoformat(), end.isoformat()


def cache_response(db, source, body, etag, modified):
    # 带凭据的响应不跨密钥复用，也不保存可能回显密钥的原始响应。
    if source["id"] == "ieee_xplore" or source.get("cursor_request"):
        return
    db.execute("""INSERT INTO source_response_cache VALUES(?,?,?,?,?,?)
        ON CONFLICT(request_url) DO UPDATE SET body=excluded.body,etag=excluded.etag,
        last_modified=excluded.last_modified,fetched_at=excluded.fetched_at""",
        (source["url"], source["id"], body, etag, modified, stamp()))
    # 页面URL随日期和游标改变，限制响应缓存条数，避免长期无限增长。
    db.execute("DELETE FROM source_response_cache WHERE request_url IN (SELECT request_url FROM source_response_cache ORDER BY fetched_at DESC LIMIT -1 OFFSET 128)")


def write_papers(db, papers, source, stats, max_new_papers=None):
    """原位合并，区分新增/更新/未变化；旧版本留档，私人记录不参与覆盖。"""
    acquired = stamp()
    for index, paper in enumerate(papers):
        if max_new_papers is not None and stats['inserted'] >= max_new_papers:
            return len(papers) - index
        native={**paper,'import_source':source['id'],'fetch_channel':source['kind'],'fetch_url':source['url']}
        paper=route_ingest(db,paper,source)
        cross_source=paper['id']!=native['id']
        row = db.execute("SELECT data FROM papers WHERE id=?", (paper["id"],)).fetchone()
        old = json.loads(row[0]) if row else None
        same_version = old and old.get("source_version") == paper.get("source_version")
        if old and paper.get("arxiv_id"):
            pattern = re.escape(paper["arxiv_id"]) + r"v(\d+)"
            previous = re.fullmatch(pattern, old.get("source_version") or "")
            incoming = re.fullmatch(pattern, paper.get("source_version") or "")
            if previous and (not incoming or int(incoming[1]) < int(previous[1])):
                stats["older_skipped"] += 1
                continue
        if (old and paper.get("openreview_source_id") in OPENREVIEW_SOURCES
                and str(old.get("source_version", "")).startswith("openreview-tmdate-")
                and old.get("updated_at") and instant(paper["updated_at"]) < instant(old["updated_at"])):
            stats["older_skipped"] += 1
            continue
        incoming_fields = {key for key, value in paper.items() if value not in (None, "", [], {})}
        provenance = dict(old.get("field_provenance", {})) if old else {}
        if same_version:
            for key in ("abstract", "authors", "doi", "author_reported_publication", "content_license"):
                if not paper.get(key) and old.get(key):
                    paper[key] = old[key]
                    if key == "abstract":
                        paper["abstract_is_excerpt"] = old.get("abstract_is_excerpt", False)
                    if key == "authors":
                        paper["author_list_complete"] = old.get("author_list_complete", False)
        elif old and old.get("source_version") and not cross_source:
            db.execute("INSERT OR IGNORE INTO source_versions VALUES(?,?,?,?)", (paper["id"], old["source_version"], json.dumps(old, ensure_ascii=False), acquired))
            provenance = {}
        for field in ("title", "authors", "abstract", "doi", "published_at", "updated_at", "tags", "author_reported_publication"):
            if field in incoming_fields and (not old or paper.get(field) != old.get(field) or not same_version):
                if cross_source and old.get(field) not in (None,'',[],{}) and paper.get(field)==old.get(field):
                    continue
                provenance[field] = {"source_id": source["id"], "url": source["url"], "version": paper.get("source_version"), "acquired_at": acquired}
        paper.update({"first_ingested_at": old.get("first_ingested_at", acquired) if old else acquired,
                      "last_synced_at": acquired,
                      "import_source": old.get('import_source') if cross_source else source['id'],
                      "fetch_url": old.get('fetch_url','') if cross_source else source['url'],
                      "fetch_channel": old.get('fetch_channel','') if cross_source else source['kind'],
                      "field_provenance": provenance})
        paper["bibliography_only"] = not bool(paper.get("abstract"))
        paper["material_status"] = {"metadata": "available", "abstract": "available" if paper.get("abstract") else "missing", "pdf": "link_only" if paper.get("pdf_url") else "missing", "html": "not_fetched"}
        ignored = {"last_synced_at", "field_provenance", "fetch_url", "fetch_channel"}
        comparable = lambda item: {key: value for key, value in item.items() if key not in ignored}
        category = "inserted" if old is None else "unchanged" if comparable(old) == comparable(paper) else "updated"
        stats[category] += 1
        db.execute("INSERT INTO papers VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data", (paper["id"], json.dumps(paper, ensure_ascii=False)))
        db.execute("INSERT OR IGNORE INTO source_items VALUES(?,?)", (source["id"], paper["id"]))
        record_ingest(db,native,source,canonical_id=paper['id'])
    return 0


def filter_reason(paper, config, job, degraded=False):
    if paper.get("openreview_source_id") in OPENREVIEW_SOURCES:
        reason = openreview_filter_reason(paper, config, job["checkpoints"][paper["openreview_source_id"]])
        if reason:
            return reason
    if paper.get("arxiv_id"):
        if not set(paper.get("tags", [])) & set(config.categories):
            return "outside_categories"
        if not degraded:
            value = paper.get("updated_at") if config.mode == "incremental" else paper.get("published_at")
            if not value or not instant(job["window_start"]) <= instant(value) <= instant(job["window_end"]):
                return "outside_window"
    if not matches_research_topics(paper, config.research_topics):
        return "research_topic_not_matched"
    text = " ".join([paper["title"], paper.get("abstract", ""), *paper.get("tags", [])]).casefold()
    if config.exclude_keywords and any(term in text for term in config.exclude_keywords):
        return "excluded_keyword"
    if config.keywords and not any(term in text for term in config.keywords):
        return "keyword_not_matched"
    return None


def save_progress(db, job):
    stats = job["stats"]
    # imported保留旧客户端的“接受记录”语义，新增数以stats.inserted为准。
    imported = stats["inserted"] + stats["updated"] + stats["unchanged"]
    db.execute("UPDATE source_jobs SET imported=?,stats=?,checkpoints=? WHERE id=?", (imported, json.dumps(stats), json.dumps(job["checkpoints"]), job["id"]))


def commit_page(path, job, config, source, page, body, etag, modified, degraded=False):
    cp = job["checkpoints"][source["id"]]
    stats = job["stats"]
    stats["fetched"] += page.raw_count
    stats["invalid"] += page.invalid
    stats["pages"] += 1
    accepted = []
    for paper in page.papers:
        if not paper.get("abstract"):
            stats["missing_abstract"] += 1
        reason = filter_reason(paper, config, job, degraded)
        if reason:
            stats["filtered"] += 1
            counts = cp.setdefault("filter_reasons", {})
            counts[reason] = counts.get(reason, 0) + 1
        else:
            accepted.append(paper)
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        deferred = write_papers(db, accepted, source, stats, max_new_papers=config.max_new_papers)
        stats['deferred'] = stats.get('deferred', 0) + deferred
        cache_response(db, source, body, etag, modified)
        cp["channel"] = source["kind"]
        if not degraded and not deferred:
            cp["offset"] += page.raw_count
            cp["pages"] += 1
            cp["total"] = page.total
            # submittedDate过滤在上游；增量只支持更新时间排序，在本地判断水位。
            crossed = source["id"] == "arxiv" and config.mode == "incremental" and any(instant(p["updated_at"]) < instant(job["window_start"]) for p in page.papers)
            cp["complete"] = bool(crossed or (page.total is not None and cp["offset"] >= page.total) or (page.total is None and page.raw_count < config.page_size))
            cp.update(getattr(page, "checkpoint", {}))
            cp["reason"] = "completed" if cp["complete"] else "page_budget"
            if source["id"] in CATALOG_SOURCES:
                if cp["complete"]:
                    db.execute("DELETE FROM source_catalog_snapshots WHERE job_id=? AND source_id=?", (job["id"], source["id"]))
                else:
                    db.execute("INSERT OR IGNORE INTO source_catalog_snapshots VALUES(?,?,?)", (job["id"], source["id"], body))
        elif degraded:
            cp["reason"] = "fallback_does_not_cover_query"
        else:
            # 不能越过未入库的页尾；下一轮复读本页，已入库记录会去重且不占新增名额。
            cp['reason'] = 'new_paper_limit'
            if source['id'] in CATALOG_SOURCES:
                db.execute('INSERT OR IGNORE INTO source_catalog_snapshots VALUES(?,?,?)', (job['id'],source['id'],body))
        db.execute("UPDATE source_states SET status=?,last_sync=?,fetch_url=?,channel=?,warning=? WHERE id=?",
            ("degraded" if degraded else "ok", stamp(), source["url"], source["kind"],
             "Official cs.DC feed only; the requested query remains incomplete." if degraded else None, source["id"]))
        if cp["complete"] and config.mode == "incremental":
            db.execute("""INSERT INTO source_watermarks VALUES(?,?,?) ON CONFLICT(source_id,scope_key)
                DO UPDATE SET value=MAX(source_watermarks.value,excluded.value)""", (source["id"], config.key(scope=True), job["window_end"]))
        save_progress(db, job)


def arxiv_url(config, job, offset, topic_scope=None, query_fragment=None):
    query = "(" + " OR ".join("cat:" + category for category in config.categories) + ")"
    preset_query = query_fragment if query_fragment is not None else arxiv_query(arxiv_topic_scopes(config.research_topics)[0] if topic_scope is None else topic_scope)
    if preset_query:
        query += " AND " + preset_query
    if config.mode == "backfill":
        query += " AND submittedDate:[" + instant(job["window_start"]).strftime("%Y%m%d%H%M") + " TO " + instant(job["window_end"]).strftime("%Y%m%d%H%M") + "]"
    return "https://export.arxiv.org/api/query?" + urlencode({"search_query": query, "start": offset,
        "max_results": config.page_size, "sortBy": "lastUpdatedDate" if config.mode == "incremental" else "submittedDate", "sortOrder": "descending"})


def public_error(error):
    value = str(error)
    if isinstance(error, RuntimeError) and re.fullmatch(r"Official source returned HTTP \d{3}\.", value):
        return value
    if isinstance(error, ValueError):
        return "The official response could not be validated; check the source and retry."
    return "Source unavailable; check the network and retry."


def arxiv_page_checkpoint(config, job, checkpoint, page):
    """Per-query exhaustion never completes another selected topic's scan."""
    if checkpoint.get("query_count", 1) <= 1:
        return {}
    index = checkpoint["query_index"]
    offset = checkpoint["query_offset"] + page.raw_count
    crossed = config.mode == "incremental" and any(instant(paper["updated_at"]) < instant(job["window_start"]) for paper in page.papers)
    exhausted = crossed or (page.total is not None and offset >= page.total) or (page.total is None and page.raw_count < config.page_size)
    if exhausted:
        index, offset = index + 1, 0
    return {"query_index": index, "query_offset": offset, "query_total": page.total,
            "total": None, "complete": index >= checkpoint["query_count"]}


def candidate_page_size(config, source_id, checkpoint, remaining):
    """Offset pages may shrink; a live Crossref cursor keeps its native size.

    A cursor response cannot safely be truncated or reinterpreted as a shorter
    page. Leave an insufficient remainder unused and continue it next dispatch.
    """
    if config.max_candidates is None:
        return config.page_size
    if source_id in CROSSREF_SOURCES and checkpoint.get("cursor", "*") != "*":
        size = checkpoint.get("native_page_size")
        if not isinstance(size, int) or isinstance(size, bool) or not 1 <= size <= 50:
            raise ValueError("The cursor has no valid frozen native page size.")
        return size if size <= remaining else 0
    return min(50, remaining)


def run(path, job_id):
    from . import service
    job = get_job(path, job_id)
    config = IngestionConfig.model_validate(job["config"], context={"frozen_scope": True,
        'topic_rules_version':job.get('topic_rules_version')})
    errors = []
    degraded = False
    initial_fetched = job["stats"]["fetched"]
    blocked = set()
    legacy_sources = iter(config.sources)
    with connect(path) as db:
        db.execute("UPDATE source_jobs SET status='running',finished_at=NULL,errors='[]' WHERE id=?", (job_id,))
    while True:
        if config.max_new_papers is not None and job['stats']['inserted'] >= config.max_new_papers:
            break
        remaining = None if config.max_candidates is None else config.max_candidates - (job["stats"]["fetched"] - initial_fetched)
        if remaining is not None:
            if remaining <= 0:
                break
            pending = [identifier for identifier in config.sources
                       if identifier not in blocked and not job["checkpoints"][identifier]["complete"]]
            if not pending:
                break
            # Persist the last service turn per source. Resume and limited-cycle
            # continuations keep it, so a small global budget cannot always go
            # to the first alphabetically selected source (including failures).
            source_id = min(pending, key=lambda identifier: job["checkpoints"][identifier].get("candidate_turn", 0))
        else:
            source_id = next(legacy_sources, None)
            if source_id is None:
                break
        cp = job["checkpoints"][source_id]
        if cp["complete"]:
            continue
        source = SOURCES[source_id]
        with connect(path) as db:
            if source_id == "arxiv" and "query_plan" not in cp:
                # Legacy offsets belonged to one large combined OR query, so they
                # cannot be reused in a smaller partition. Retain counters and
                # safely replay from the start rather than skip unseen records.
                scopes = arxiv_topic_scopes(config.research_topics)
                cp.update({"query_plan": [arxiv_query(scope) for scope in scopes], "query_topics": scopes,
                           "query_count": len(scopes), "query_partition_version": 1})
                if len(scopes) > 1:
                    cp.update({"query_index": 0, "query_offset": 0})
                save_progress(db, job)
            if source_id in {*CROSSREF_SOURCES, *OPENREVIEW_SOURCES} and "query_plan" not in cp:
                # Native topic queries evolve independently of a saved job. Freeze
                # the actual plan; legacy unbound indices safely restart/deduplicate.
                queries = topic_queries(config.research_topics) if config.research_topics or source_id == "crossref" or source_id in OPENREVIEW_SOURCES else [""]
                cp.update({"query_plan": queries, "query_count": len(queries),
                           "query_index": 0, "query_offset": 0, "cursor": "*"})
                save_progress(db, job)
            if source_id != "arxiv" and "window_start" not in cp:
                end = instant(job["window_end"])
                start = datetime.combine(end.date() - timedelta(days=30), daytime.min, timezone.utc)
                previous = db.execute("SELECT value FROM source_watermarks WHERE source_id=? AND scope_key=?", (source_id, config.key(scope=True))).fetchone()
                if previous and config.mode == "incremental" and not config.date_from:
                    start = instant(previous[0]) - timedelta(days=2)
                if config.date_from:
                    start = datetime.combine(config.date_from, daytime.min, timezone.utc)
                cp.update({"window_start": start.isoformat(), "window_end": job["window_end"],
                           "bootstrap_catalog": source_id in {"aaai2025", "iclr2025", "neurips2025"} and not previous and config.mode == "incremental" and not config.date_from})
                save_progress(db, job)
        try:
            for _ in range(config.max_pages if remaining is None else 1):
                size = candidate_page_size(config, source_id, cp, remaining)
                if not size:
                    cp["reason"] = "candidate_budget"
                    blocked.add(source_id)
                    with connect(path) as db:
                        save_progress(db, job)
                    break
                # The frozen user scope stays untouched. Only the current native
                # request size changes, and every validator sees that same size.
                page_config = config if remaining is None else config.model_copy(update={"page_size": size})
                with connect(path) as db:
                    if remaining is not None:
                        cp["candidate_turn"] = 1 + max(checkpoint.get("candidate_turn", 0) for checkpoint in job["checkpoints"].values())
                        if source_id in CROSSREF_SOURCES:
                            cp["native_page_size"] = size
                        save_progress(db, job)
                    db.execute("UPDATE source_states SET status='running',last_attempt=?,error=NULL WHERE id=?", (stamp(), source_id))
                arxiv_offset = cp.get("query_offset", cp["offset"]) if source_id == "arxiv" else None
                actual = {**source, "url": arxiv_url(page_config, job, arxiv_offset, query_fragment=cp["query_plan"][cp.get("query_index", 0)])} if source_id == "arxiv" else platform_request(source, page_config, cp)
                try:
                    with connect(path) as db:
                        snapshot = db.execute("SELECT body FROM source_catalog_snapshots WHERE job_id=? AND source_id=?", (job_id, source_id)).fetchone() if source_id in CATALOG_SOURCES else None
                    if snapshot:
                        body, etag, modified = snapshot[0], None, None
                    else:
                        try:
                            body, etag, modified = service.fetch(path, actual)
                        except RuntimeError as error:
                            # Crossref cursors expire after five idle minutes. Restart the
                            # same frozen query and deduplicate; never advance its watermark.
                            if source_id not in CROSSREF_SOURCES or cp.get("cursor", "*") == "*" or str(error) not in {"Official source returned HTTP 400.", "Official source returned HTTP 404.", "Official source returned HTTP 410."}:
                                raise
                            cp.update({"cursor": "*", "query_offset": 0, "cursor_restarts": cp.get("cursor_restarts", 0) + 1})
                            actual = platform_request(source, page_config, cp)
                            body, etag, modified = service.fetch(path, actual)
                except Exception as primary_error:
                    if source_id != "arxiv":
                        raise
                    fallback = {**source, "url": source["fallback_url"], "kind": "official_atom_feed"}
                    body, etag, modified = service.fetch(path, fallback)
                    page = parse_arxiv_page(body)
                    if remaining is not None and page.raw_count > remaining:
                        # The feed cannot express our query/offset/limit. Reject
                        # an oversized fallback without pretending it was read.
                        cp["reason"] = "fallback_exceeds_candidate_budget"
                        with connect(path) as db:
                            db.execute("UPDATE source_states SET status='degraded',warning=? WHERE id=?",
                                       ("The fallback feed exceeded the remaining candidate allowance; no fallback records were imported.", source_id))
                            save_progress(db, job)
                    else:
                        commit_page(path, job, page_config, fallback, page, body, etag, modified, degraded=True)
                    with connect(path) as db:
                        warning = " The fallback feed exceeded the remaining candidate allowance; no fallback records were imported." if remaining is not None and page.raw_count > remaining else " Imported only the cs.DC feed; the requested query remains incomplete."
                        db.execute("UPDATE source_states SET warning=? WHERE id=?", (public_error(primary_error) + warning, source_id))
                    degraded = True
                    errors.append(source["name"] + ": " + public_error(primary_error) + warning + " Query checkpoint was not advanced.")
                    blocked.add(source_id)
                    break
                if source_id == "arxiv":
                    page = parse_arxiv_page(body)
                    if page.start_index is not None and page.start_index != arxiv_offset:
                        raise ValueError("Upstream page offset does not match the requested offset.")
                    if page.raw_count > page_config.page_size or (page.raw_count == 0 and page.total is not None and page.total > arxiv_offset):
                        raise ValueError("Upstream returned an inconsistent page.")
                    page.checkpoint = arxiv_page_checkpoint(page_config, job, cp, page)
                else:
                    page = parse_platform_page(source_id, body, page_config, cp)
                if remaining is not None and page.raw_count > remaining:
                    raise ValueError("The response exceeded the remaining candidate allowance.")
                commit_page(path, job, page_config, actual, page, body, etag, modified)
                if cp["complete"] or (config.max_new_papers is not None and job['stats']['inserted'] >= config.max_new_papers):
                    break
        except Exception as error:
            # 回滚页内存状态，统计只反映已提交批次；随后保留一次失败事件。
            job = get_job(path, job_id)
            blocked.add(source_id)
            cp = job["checkpoints"][source_id]
            cp["reason"] = "source_error"
            job["stats"]["failed"] += 1
            message = public_error(error)
            errors.append(source["name"] + ": " + message)
            with connect(path) as db:
                db.execute("UPDATE source_states SET status='error',error=? WHERE id=?", (message, source_id))
                save_progress(db, job)
    if config.max_candidates is not None:
        # This is a per-dispatch budget, not exhaustion of the frozen query.
        # Only completed native pages may advance their checkpoint/watermark.
        for cp in job["checkpoints"].values():
            if not cp["complete"] and cp.get("reason") == "page_budget":
                cp["reason"] = "candidate_budget"
        with connect(path) as db:
            save_progress(db, job)
    complete = all(cp["complete"] for cp in job["checkpoints"].values())
    limited = config.max_new_papers is not None and job['stats']['inserted'] >= config.max_new_papers
    status = "completed" if complete else "limited" if limited else "degraded" if degraded else "partial" if errors and job["stats"]["pages"] else "failed" if errors else "paused"
    with connect(path) as db:
        db.execute("UPDATE source_jobs SET status=?,finished_at=?,errors=? WHERE id=?", (status, stamp(), json.dumps(errors), job_id))


def resume(app, job_id):
    path = app.state.settings.database_path
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        active = db.execute("SELECT id,status FROM source_jobs WHERE status IN ('queued','running') LIMIT 1").fetchone()
        if active:
            if active["id"] == job_id:
                return {"job_id": active["id"], "status": active["status"]}
            raise HTTPException(409, detail={"code": "source_job_active", "message": "Another source job is active."})
        row = db.execute("SELECT * FROM source_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "job_not_found", "message": "Source job not found."})
        if not decode(row)["resumable"]:
            raise HTTPException(409, detail={"code": "job_not_resumable", "message": "This source job cannot be resumed."})
        for source_id in decode(row)["config"]["sources"]:
            if source_id in PLATFORM_SOURCES and not source_availability(source_id)["enabled"]:
                raise HTTPException(422, detail={"code": "source_not_configured", "message": source_availability(source_id)["warning"]})
        db.execute("UPDATE source_jobs SET status='queued',finished_at=NULL WHERE id=?", (job_id,))
    app.state.source_executor.submit(run, path, job_id)
    return {"job_id": job_id, "status": "queued"}
