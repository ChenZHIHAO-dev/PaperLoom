"""执行来源获取、缓存、版本保护及任务状态管理。

管理员刷新由应用内单工作线程处理；SQLite 保存任务和节流状态，
网络失败后保留已有论文。持久计划由独立调度模块派发，当前没有跨机器任务队列。
"""

import json
import os
import time
import uuid
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from ..db import connect
from .adapters import SOURCES, parse_arxiv, parse_usenix
from .config import IngestionConfig
from .platforms import PLATFORM_SOURCES, parse_platform, request_source, source_availability

MAX_BYTES = 4 * 1024 * 1024
MIN_INTERVAL = 3.2
# 初始请求与重定向都通过同一个数据库节流门。


def now() -> str:
    """用带时区的 UTC 字符串记录来源任务时间。"""
    return datetime.now(timezone.utc).isoformat()


def initialize(path):
    """初始化来源表并补充旧库字段，将上次未完成任务标记为中断。"""
    with connect(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS source_states (
                id TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'never_synced',
                last_sync TEXT, last_attempt TEXT, error TEXT
            );
            CREATE TABLE IF NOT EXISTS source_items (
                source_id TEXT NOT NULL, paper_id TEXT NOT NULL REFERENCES papers(id),
                PRIMARY KEY(source_id,paper_id)
            );
            CREATE TABLE IF NOT EXISTS source_cache (
                source_id TEXT PRIMARY KEY, body BLOB NOT NULL, etag TEXT,
                last_modified TEXT, fetched_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS source_jobs (
                id TEXT PRIMARY KEY, status TEXT NOT NULL, started_at TEXT NOT NULL,
                finished_at TEXT, imported INTEGER NOT NULL DEFAULT 0,
                errors TEXT NOT NULL DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS source_gate (
                id INTEGER PRIMARY KEY CHECK(id=1), next_request REAL NOT NULL
            );
            INSERT OR IGNORE INTO source_gate VALUES(1,0);
        """)
        for source_id in SOURCES:
            db.execute("INSERT OR IGNORE INTO source_states(id) VALUES(?)", (source_id,))
        state_columns = {row["name"] for row in db.execute("PRAGMA table_info(source_states)")}
        for column in ("fetch_url", "channel", "warning"):
            if column not in state_columns:
                db.execute(f"ALTER TABLE source_states ADD COLUMN {column} TEXT")
        if "request_url" not in {row["name"] for row in db.execute("PRAGMA table_info(source_cache)")}:
            db.execute("ALTER TABLE source_cache ADD COLUMN request_url TEXT")
        from .ingestion import initialize as initialize_ingestion
        initialize_ingestion(db)
        # 任务状态持久保存，但线程本身不会跨进程重启恢复；下次需重新触发。
        db.execute("UPDATE source_jobs SET status='interrupted',finished_at=? WHERE status IN ('queued','running')", (now(),))
        db.execute("UPDATE source_states SET status='error',error='The previous import was interrupted. Refresh to retry.' WHERE status='running'")


def reserve_request(path):
    """在数据库中预留下一次请求时刻，使线程共享同一节流间隔。"""
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        scheduled = max(time.time(), db.execute("SELECT next_request FROM source_gate WHERE id=1").fetchone()[0])
        db.execute("UPDATE source_gate SET next_request=? WHERE id=1", (scheduled + MIN_INTERVAL,))
    # 先提交预留时间、释放写锁，再等待，避免让其他业务写入一同睡眠。
    time.sleep(max(0, scheduled - time.time()))


class OfficialRedirects(HTTPRedirectHandler):
    """把 HTTP 重定向限制在指定官方域名内，并继续遵守请求节流。"""
    max_redirections = 3

    def __init__(self, path, private=False):
        super().__init__()
        self.path = path
        self.private = private

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if self.private:
            raise ValueError("Redirects are disabled for credentialed metadata requests.")
        parsed = urlparse(newurl)
        if parsed.scheme != "https" or parsed.hostname not in {"export.arxiv.org", "arxiv.org", "rss.arxiv.org", "www.usenix.org", "usenix.org", "api.crossref.org", "proceedings.mlr.press", "openaccess.thecvf.com", "api2.openreview.net"}:
            raise ValueError("The official source redirected outside the allowed source hosts.")
        reserve_request(self.path)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(path, source):
    """获取已登记来源，返回原始响应和 HTTP 缓存校验字段。

    缓存只复用于同一实际 URL；校验响应类型、大小与超时，304 时读取已存响应。
    """
    transport = request_source(source)
    with connect(path) as db:
        cache = db.execute("SELECT * FROM source_response_cache WHERE request_url=? AND source_id=?", (source["url"], source["id"])).fetchone()
    if "private_request_url" in transport:
        cache = None
    headers = {"User-Agent": os.getenv("SOURCE_USER_AGENT", "Paperloom/0.1 (research paper metadata reader)"), "Accept-Encoding": "identity"}
    if cache:
        if cache["etag"]:
            headers["If-None-Match"] = cache["etag"]
        if cache["last_modified"]:
            headers["If-Modified-Since"] = cache["last_modified"]
    # 代理由本服务显式配置，默认不继承宿主机不相关的全局代理。
    proxy = os.getenv("SOURCE_PROXY_URL", "")
    opener = build_opener(ProxyHandler({"http": proxy, "https": proxy} if proxy else {}), OfficialRedirects(path, private="private_request_url" in transport))
    for attempt in range(3):
        reserve_request(path)
        try:
            with opener.open(Request(transport.get("private_request_url", source["url"]), headers=headers), timeout=20) as response:
                content_type = response.headers.get("Content-Type", "").lower()
                if source["id"] == "arxiv" and "xml" not in content_type:
                    raise ValueError("Expected an Atom/XML response from arXiv.")
                json_source = source["id"] in {"aaai2025", "ieee_xplore", "crossref"} or source.get("response_type") == "json"
                if json_source and "json" not in content_type:
                    raise ValueError("Expected a JSON metadata response.")
                if source["id"] != "arxiv" and not json_source and "html" not in content_type:
                    raise ValueError("Expected an HTML proceedings page.")
                # 固定CVPR目录约8MiB，单独登记12MiB上限；请求字典不能自行放宽。
                max_bytes = SOURCES.get(source["id"], {}).get("max_bytes", MAX_BYTES)
                body = response.read(max_bytes + 1)
                if len(body) > max_bytes:
                    raise ValueError(f"The source response exceeded its {max_bytes // (1024 * 1024)} MiB limit.")
                return body, response.headers.get("ETag"), response.headers.get("Last-Modified")
        except HTTPError as error:
            if error.code == 304 and cache:
                return cache["body"], cache["etag"], cache["last_modified"]
            if attempt < 2 and error.code in {408, 429, 500, 502, 503, 504}:
                retry_after = error.headers.get("Retry-After", "") if error.headers else ""
                try:
                    delay = int(retry_after) if retry_after.isdigit() else max(0, (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds()) if retry_after else 0
                except (ValueError, TypeError, OverflowError):
                    delay = 0
                if delay > 30:
                    raise RuntimeError(f"Official source returned HTTP {error.code}.") from error
                time.sleep(max(2 ** attempt, delay))
                continue
            raise RuntimeError(f"Official source returned HTTP {error.code}.") from error
        except (URLError, TimeoutError, OSError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)



def import_source(path, source):
    """兼容单批来源调用；与分页任务共用版本保护和分类统计。"""
    from .ingestion import COUNTERS, cache_response, write_papers
    actual = source
    warning = None
    try:
        body, etag, modified = fetch(path, source)
    except Exception:
        if source["id"] != "arxiv":
            raise
        actual = {**source, "url": source["fallback_url"], "kind": "official_atom_feed"}
        body, etag, modified = fetch(path, actual)
        warning = "Official cs.DC feed only; this does not complete the original query."
    papers = parse_arxiv(body) if source["id"] == "arxiv" else parse_platform(source["id"], body) if source["id"] in PLATFORM_SOURCES else parse_usenix(body)
    stats = dict.fromkeys(COUNTERS, 0)
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        write_papers(db, papers, actual, stats)
        cache_response(db, actual, body, etag, modified)
        db.execute("UPDATE source_states SET status=?,last_sync=?,error=NULL,fetch_url=?,channel=?,warning=? WHERE id=?",
            ("degraded" if warning else "ok", now(), actual["url"], actual["kind"], warning, source["id"]))
    return stats["inserted"] + stats["updated"] + stats["unchanged"]


def run_refresh(path, job_id):
    """保留执行器入口，分页流程由独立模块负责。"""
    from .ingestion import run
    run(path, job_id)


def begin_refresh(app, force=False, config=None):
    """按规范化配置复用任务，冻结时间范围并建立分页检查点。"""
    from .ingestion import COUNTERS, decode, window
    if config is None:
        # 页头的更新入口和定时任务共用已保存范围，避免悄悄恢复arXiv/OSDI默认值。
        from .scheduler import get_schedule
        config = IngestionConfig.model_validate(get_schedule(app.state.settings.database_path)["config"])
    for source_id in config.sources:
        if source_id in PLATFORM_SOURCES and not source_availability(source_id)["enabled"]:
            from fastapi import HTTPException
            raise HTTPException(422, detail={"code": "source_not_configured", "message": source_availability(source_id)["warning"]})
    path = app.state.settings.database_path
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        active = db.execute("SELECT * FROM source_jobs WHERE status IN ('queued','running') ORDER BY started_at DESC LIMIT 1").fetchone()
        if active:
            if active["config_key"] != config.key():
                from fastapi import HTTPException
                raise HTTPException(409, detail={"code": "source_job_active", "message": "Another source configuration is already running."})
            return {"job_id": active["id"], "status": active["status"]}
        recent = db.execute("SELECT * FROM source_jobs WHERE config_key=? ORDER BY started_at DESC LIMIT 1", (config.key(),)).fetchone()
        if recent and not force:
            job = decode(recent)
            if job["resumable"]:
                return {"job_id": recent["id"], "status": recent["status"], "cached": True, "resumable": True}
            cooldown = 900 if recent["status"] == "completed" else 60
            if recent["finished_at"] and (datetime.now(timezone.utc) - datetime.fromisoformat(recent["finished_at"])).total_seconds() < cooldown:
                return {"job_id": recent["id"], "status": recent["status"], "cached": True}
        start, end = window(db, config)
        job_id = uuid.uuid4().hex
        checkpoints = {source_id: {"offset": 0, "pages": 0, "complete": False, "reason": "queued"} for source_id in config.sources}
        continued = recent if recent and recent['status'] == 'limited' else None
        if continued:
            # 新的定时轮次获得新名额，但沿用尚未扫描完的冻结范围，避免永远重复第一页。
            start, end = continued['window_start'], continued['window_end']
            checkpoints = json.loads(continued['checkpoints'])
        db.execute("INSERT INTO source_jobs(id,status,started_at,config,config_key,stats,checkpoints,window_start,window_end,topic_rules_version,continuation_from_job_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (job_id, "queued", now(), config.model_dump_json(), config.key(), json.dumps(dict.fromkeys(COUNTERS, 0)), json.dumps(checkpoints), start, end,config._rules_version,continued['id'] if continued else None))
        if continued:
            db.execute('INSERT INTO source_catalog_snapshots SELECT ?,source_id,body FROM source_catalog_snapshots WHERE job_id=?', (job_id,continued['id']))
    app.state.source_executor.submit(run_refresh, path, job_id)
    return {"job_id": job_id, "status": "queued"}


def get_status(path, admin=False):
    """汇总公开来源计数和最近任务；只提供受控来源的配置，不包含凭据。"""
    from .ingestion import decode
    with connect(path) as db:
        states = {row["id"]: dict(row) for row in db.execute("SELECT * FROM source_states")}
        counts = {row["source_id"]: row["n"] for row in db.execute("SELECT source_id,COUNT(*) AS n FROM source_items GROUP BY source_id")}
        total = db.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        live = db.execute("SELECT COUNT(DISTINCT paper_id) FROM source_items").fetchone()[0]
        row = db.execute("SELECT * FROM source_jobs ORDER BY started_at DESC LIMIT 1").fetchone()
    job = decode(row) if row else None
    sources = []
    for source_id, source in SOURCES.items():
        state = states[source_id]
        availability = source_availability(source_id) if source_id in PLATFORM_SOURCES else {"enabled": True, "configuration_required": False, "warning": None}
        sources.append({**source, **state, "url": state.get("fetch_url") or source["url"], "kind": state.get("channel") or source["kind"],
                        "primary_url": source["url"], "records": counts.get(source_id, 0), "enabled": availability["enabled"],
                        "configuration_required": availability["configuration_required"], "warning": availability["warning"] or state.get("warning")})
    return {"sources": sources, "job": job, "total_records": total, "seed_records": total-live,
            "live_records": live, "refresh_available": bool(admin and (not job or job["status"] not in {"queued", "running"}))}
