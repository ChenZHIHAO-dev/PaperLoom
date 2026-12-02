import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from ..db import connect
from .adapters import SOURCES, parse_arxiv, parse_usenix

MAX_BYTES = 4 * 1024 * 1024
MIN_INTERVAL = 3.2


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def initialize(path):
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
        db.execute("UPDATE source_jobs SET status='interrupted',finished_at=? WHERE status IN ('queued','running')", (now(),))
        db.execute("UPDATE source_states SET status='error',error='The previous import was interrupted. Refresh to retry.' WHERE status='running'")


def reserve_request(path):
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        scheduled = max(time.time(), db.execute("SELECT next_request FROM source_gate WHERE id=1").fetchone()[0])
        db.execute("UPDATE source_gate SET next_request=? WHERE id=1", (scheduled + MIN_INTERVAL,))
    time.sleep(max(0, scheduled - time.time()))


class OfficialRedirects(HTTPRedirectHandler):
    max_redirections = 3

    def __init__(self, path):
        super().__init__()
        self.path = path

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        if parsed.scheme != "https" or parsed.hostname not in {"export.arxiv.org", "arxiv.org", "rss.arxiv.org", "www.usenix.org", "usenix.org"}:
            raise ValueError("The official source redirected outside the allowed source hosts.")
        reserve_request(self.path)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(path, source):
    with connect(path) as db:
        cache = db.execute("SELECT * FROM source_cache WHERE source_id=?", (source["id"],)).fetchone()
    if cache and cache["request_url"] != source["url"]:
        cache = None
    headers = {"User-Agent": os.getenv("SOURCE_USER_AGENT", "Paperloom/0.1 (research paper metadata reader)"), "Accept-Encoding": "identity"}
    if cache:
        if cache["etag"]:
            headers["If-None-Match"] = cache["etag"]
        if cache["last_modified"]:
            headers["If-Modified-Since"] = cache["last_modified"]
    reserve_request(path)
    proxy = os.getenv("SOURCE_PROXY_URL", "")
    opener = build_opener(ProxyHandler({"http": proxy, "https": proxy} if proxy else {}), OfficialRedirects(path))
    try:
        with opener.open(Request(source["url"], headers=headers), timeout=20) as response:
            content_type = response.headers.get("Content-Type", "").lower()
            if source["id"] == "arxiv" and "xml" not in content_type:
                raise ValueError("Expected an Atom/XML response from arXiv.")
            if source["id"] != "arxiv" and "html" not in content_type:
                raise ValueError("Expected an HTML proceedings page.")
            body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise ValueError("The source response exceeded the 4 MB limit.")
            return body, response.headers.get("ETag"), response.headers.get("Last-Modified")
    except HTTPError as error:
        if error.code == 304 and cache:
            return cache["body"], cache["etag"], cache["last_modified"]
        raise RuntimeError(f"Official source returned HTTP {error.code}.") from error


def import_source(path, source):
    actual, warning = source, None
    try:
        body, etag, modified = fetch(path, source)
    except Exception as primary_error:
        if source["id"] != "arxiv":
            raise
        actual = {**source, "url": source["fallback_url"], "kind": "official_atom_feed"}
        body, etag, modified = fetch(path, actual)
        reason = str(primary_error) if isinstance(primary_error, RuntimeError) and str(primary_error).startswith("Official source returned HTTP ") else "The query API was unavailable."
        warning = reason + " Imported the official cs.DC Atom feed; dates are announcement dates."
    papers = parse_arxiv(body) if source["id"] == "arxiv" else parse_usenix(body)
    stamp = now()
    imported = 0
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        for paper in papers:
            previous = db.execute("SELECT data FROM papers WHERE id=?", (paper["id"],)).fetchone()
            if paper["arxiv_id"] and previous:
                stored = json.loads(previous["data"])
                pattern = re.escape(paper["arxiv_id"]) + r"v(\d+)"
                incoming_version = re.fullmatch(pattern, paper.get("source_version", ""))
                stored_version = re.fullmatch(pattern, stored.get("source_version") or "")
                if incoming_version and stored_version and int(incoming_version[1]) < int(stored_version[1]):
                    continue
            paper.update({"last_synced_at": stamp, "import_source": source["id"], "fetch_url": actual["url"], "fetch_channel": actual["kind"]})
            db.execute("INSERT INTO papers VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data", (paper["id"], json.dumps(paper, ensure_ascii=False)))
            db.execute("INSERT OR IGNORE INTO source_items VALUES(?,?)", (source["id"], paper["id"]))
            imported += 1
        db.execute("INSERT INTO source_cache(source_id,body,etag,last_modified,fetched_at,request_url) VALUES(?,?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET body=excluded.body,etag=excluded.etag,last_modified=excluded.last_modified,fetched_at=excluded.fetched_at,request_url=excluded.request_url", (source["id"], body, etag, modified, stamp, actual["url"]))
        db.execute("UPDATE source_states SET status='ok',last_sync=?,error=NULL,fetch_url=?,channel=?,warning=? WHERE id=?", (stamp, actual["url"], actual["kind"], warning, source["id"]))
    return imported


def run_refresh(path, job_id):
    imported, errors = 0, []
    with connect(path) as db:
        db.execute("UPDATE source_jobs SET status='running' WHERE id=?", (job_id,))
    for source_id, source in SOURCES.items():
        with connect(path) as db:
            db.execute("UPDATE source_states SET status='running',last_attempt=?,error=NULL WHERE id=?", (now(), source_id))
        try:
            imported += import_source(path, source)
        except Exception as error:
            # Do not log proxy URLs, credentials or fetched page bodies.
            message = "The official response could not be validated; the source may have changed." if isinstance(error, ValueError) else f"{type(error).__name__}: Source unavailable; check network and retry."
            if isinstance(error, RuntimeError) and str(error).startswith("Official source returned HTTP "):
                message = str(error)
            errors.append(f"{source['name']}: {message}")
            with connect(path) as db:
                db.execute("UPDATE source_states SET status='error',error=? WHERE id=?", (message, source_id))
    status = "completed" if not errors else "partial" if imported else "failed"
    with connect(path) as db:
        db.execute("UPDATE source_jobs SET status=?,finished_at=?,imported=?,errors=? WHERE id=?", (status, now(), imported, json.dumps(errors), job_id))


def begin_refresh(app, force=False):
    path = app.state.settings.database_path
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        active = db.execute("SELECT id,status FROM source_jobs WHERE status IN ('queued','running') ORDER BY started_at DESC LIMIT 1").fetchone()
        if active:
            return {"job_id": active["id"], "status": active["status"]}
        recent = db.execute("SELECT id,status,finished_at FROM source_jobs WHERE finished_at IS NOT NULL ORDER BY started_at DESC LIMIT 1").fetchone()
        cooldown = 900 if recent and recent["status"] == "completed" else 60
        if recent and not force and (datetime.now(timezone.utc) - datetime.fromisoformat(recent["finished_at"])).total_seconds() < cooldown:
            return {"job_id": recent["id"], "status": recent["status"], "cached": True}
        job_id = uuid.uuid4().hex
        db.execute("INSERT INTO source_jobs(id,status,started_at) VALUES(?,?,?)", (job_id, "queued", now()))
    app.state.source_executor.submit(run_refresh, path, job_id)
    return {"job_id": job_id, "status": "queued"}


def get_status(path, admin=False):
    with connect(path) as db:
        states = {row["id"]: dict(row) for row in db.execute("SELECT * FROM source_states")}
        counts = {row["source_id"]: row["n"] for row in db.execute("SELECT source_id,COUNT(*) AS n FROM source_items GROUP BY source_id")}
        total = db.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        live = db.execute("SELECT COUNT(DISTINCT paper_id) FROM source_items").fetchone()[0]
        row = db.execute("SELECT * FROM source_jobs ORDER BY started_at DESC LIMIT 1").fetchone()
    job = dict(row) if row else None
    if job:
        job["errors"] = json.loads(job["errors"])
    source_status = []
    for source_id, source in SOURCES.items():
        state = states[source_id]
        source_status.append({**source, **state, "url": state.get("fetch_url") or source["url"], "kind": state.get("channel") or source["kind"], "primary_url": source["url"], "records": counts.get(source_id, 0), "enabled": True})
    return {"sources": source_status,
            "job": job, "total_records": total, "seed_records": total-live, "live_records": live, "refresh_available": admin}
