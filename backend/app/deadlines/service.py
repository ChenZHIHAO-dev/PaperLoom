"""合并 CCF 名录、官方节点与社区会期，按日校准并保留可用快照。

浏览请求只读取本地快照；网络读取在独立线程执行。社区数据的默认
23:59:59 不被当作主办方公布的精确钟点，分类始终使用独立 CCF 名录。
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import math
import os
import re
import threading
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).parent
COMMUNITY_URL = "https://raw.githubusercontent.com/ccfddl/ccfddl.github.io/page/conference/initial.json"
COMMUNITY_SOURCE = "https://github.com/ccfddl/ccf-deadlines"
INTERVAL = timedelta(days=1)
MAX_BYTES = 12 * 1024 * 1024
ACTION_TYPES = {"account", "account_creation", "openreview_account", "registration", "abstract", "full", "submission"}
ALIASES = {"neurips": "nips", "acmsigopsatc": "usenixatc", "thewebconf": "www"}
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def utcnow():
    return datetime.now(timezone.utc)


def stamp(now):
    return now.astimezone(timezone.utc).isoformat()


def normalize(value):
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def identity(value):
    key = normalize(value)
    return ALIASES.get(key, key)


def safe_url(value):
    """公开来源只能作为链接展示；禁止 javascript/file/userinfo URL。"""
    value = str(value or "")
    parsed = urlparse(value)
    return value if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password else ""


def _lock(path):
    with _locks_guard:
        return _locks.setdefault(str(Path(path).resolve()), threading.Lock())


def cache_path(database_path):
    return Path(database_path).with_name("deadlines-cache.json")


def read_cache(database_path):
    try:
        data = json.loads(cache_path(database_path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("schema_version") == 1 else {}
    except (OSError, ValueError):
        return {}


def _save(database_path, data):
    """同目录原子替换，失败不会留下半份日期文件。"""
    path = cache_path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("unexpected_redirect")


def fetch_community():
    """固定发布地址，一次下载；不递归遍历官网或访问任意输入地址。"""
    request = Request(COMMUNITY_URL, headers={"User-Agent": "PaperLoom/0.1 conference-sync", "Accept": "application/json"})
    with build_opener(_NoRedirect()).open(request, timeout=15) as response:
        content = response.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("response_too_large")
    data = json.loads(content)
    rows = data.get("conferences") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not 20 <= len(rows) <= 2000:
        raise ValueError("invalid_conference_feed")
    valid = [row for row in rows if isinstance(row, dict) and isinstance(row.get("confs"), list) and isinstance(row.get("title"), str)]
    if len(valid) < len(rows) * .9:
        raise ValueError("incomplete_conference_feed")
    return valid


def parse_zone(value):
    text = str(value or "").strip()
    if "AoE" in text or text == "Anywhere on Earth":
        return timezone(timedelta(hours=-12))
    match = re.search(r"UTC\s*([+-])\s*(\d{1,2})(?::(\d{2}))?", text)
    if match:
        minutes = int(match[2]) * 60 + int(match[3] or 0)
        if minutes > 14 * 60:
            return None
        return timezone(timedelta(minutes=minutes if match[1] == "+" else -minutes))
    named = {"PT": "America/Los_Angeles", "PST": "Etc/GMT+8", "PDT": "Etc/GMT+7", "EST": "Etc/GMT+5", "EDT": "Etc/GMT+4", "UTC": "UTC"}
    try:
        return ZoneInfo(named.get(text, text)) if text else None
    except (ZoneInfoNotFoundError, ValueError):
        return None


def project_event(event, now):
    value = deepcopy(event)
    instant = None
    try:
        if value.get("utc"):
            instant = datetime.fromisoformat(value["utc"].replace("Z", "+00:00"))
            if instant.tzinfo is None:
                instant = None
        day = datetime.fromisoformat(str(value.get("date", ""))[:10]).date()
    except (ValueError, TypeError):
        value.update(status="unknown", days_remaining=None)
        return value
    zone = parse_zone(value.get("timezone"))
    if instant is None and value.get("precision") == "minute" and value.get("time") and zone:
        try:
            instant = datetime.fromisoformat(f"{day.isoformat()}T{value['time']}").replace(tzinfo=zone)
        except ValueError:
            pass
    if instant is not None:
        seconds = (instant - now).total_seconds()
        value.update(status="expired" if seconds < 0 else "upcoming", days_remaining=math.ceil(seconds / 86400), utc=stamp(instant))
    elif zone:
        remaining = (day - now.astimezone(zone).date()).days
        value.update(status="expired" if remaining < 0 else "date_only", days_remaining=remaining)
    else:
        # 未公布时区时只在全球可能日期区间之外判断，边界区间保持未知。
        latest = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=12)
        value.update(status="expired" if now >= latest else "unknown", days_remaining=None)
    return value


def _community_item(row, checked_at):
    confs = [c for c in row.get("confs", []) if isinstance(c, dict) and isinstance(c.get("year"), int)]
    if not confs:
        return None
    latest = max(confs, key=lambda c: c["year"])
    events = []
    labels = {"abstract_deadline": ("abstract", "摘要截止", "Abstract"), "deadline": ("full", "全文截止", "Full paper"), "decision_deadline": ("notification", "录用通知", "Notification"), "rebuttal_deadline": ("rebuttal", "回复截止", "Rebuttal")}
    for index, timeline in enumerate(latest.get("timeline", [])):
        if not isinstance(timeline, dict):
            continue
        for key, (event_type, zh, en) in labels.items():
            raw = timeline.get(key)
            if not isinstance(raw, str) or not re.match(r"^\d{4}-\d{2}-\d{2}", raw):
                continue
            # 上游约定会补默认时间/时区，因此日期型默认不向用户伪装为官方精确时刻。
            clock = raw[11:19] if len(raw) >= 16 else ""
            precise = bool(clock and clock not in {"23:59:59", "23:59:00", "00:00:00"})
            events.append({"type": event_type, "label_zh": zh, "label_en": en, "date": raw[:10], "time": clock[:5] if precise else None,
                           "precision": "minute" if precise else "date", "timezone": latest.get("timezone"), "utc": None,
                           "track": str(timeline.get("comment") or f"round_{index + 1}"), "source_url": safe_url(latest.get("link")) or COMMUNITY_SOURCE,
                           "source_kind": "community", "verified_at": None, "source_checked_at": checked_at,
                           "reported_deadline": raw})
    return {"id": identity(row["title"]), "name": row["title"], "year": latest["year"], "website": safe_url(latest.get("link")),
            "url": safe_url(latest.get("link")), "location": str(latest.get("place") or ""), "date_note_en": str(latest.get("date") or ""),
            "events": events, "confirmed": False, "date_status": "community_snapshot", "source_kind": "community",
            "date_source": COMMUNITY_SOURCE, "source_checked_at": checked_at,
            "bibliography_url": f"https://dblp.org/db/conf/{row['dblp']}/" if re.fullmatch(r"[a-z0-9_-]+", str(row.get("dblp", ""))) else None}


def _load(name, fallback):
    try:
        return json.loads((ROOT / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def records(database_path=None, now=None):
    """按稳定会议身份合并，官方同届节点优先；不同届不混在同一时间轴。"""
    now = now or utcnow()
    cache = read_cache(database_path) if database_path else {}
    directory = _load("directory.json", [])
    if isinstance(directory, dict):
        directory = directory.get("items", [])
    snapshots = _load("catalog.json", [])
    official = {identity(row.get("name") or row["id"]): deepcopy(row) for row in snapshots}
    for row in cache.get("official_items", []):
        official[identity(row.get("name") or row["id"])] = deepcopy(row)
    community = {}
    for raw in cache.get("community", []):
        item = _community_item(raw, cache.get("provider_status", {}).get("community", {}).get("last_success"))
        if item:
            community[(identity(raw["title"]), str(raw.get("sub", "")).lower())] = item
    if not directory:
        directory = [{"id": row["id"], "name": row["name"], "kind": "conference"} for row in snapshots]
    output = []
    seen = set()
    for entry in directory:
        item = deepcopy(entry)
        item["ccf_field_id"] = str(item.get("ccf_field_id", "")).lower()
        key = identity(item.get("name") or item["id"])
        kind = item.get("kind", "conference")
        candidate = community.get((key, item["ccf_field_id"])) if kind == "conference" else None
        checked = official.get(key) if kind == "conference" else None
        chosen = checked if checked and (not candidate or (checked.get("year") or 0) >= (candidate.get("year") or 0)) else candidate
        if chosen:
            # 分类字段来自目录，防止旧社区等级覆盖2026分类。
            date_data = {k: v for k, v in chosen.items() if not k.startswith("ccf_") and k not in {"id", "kind", "full_name", "name"}}
            item.update(date_data)
            if chosen is checked:
                item["source_kind"] = "official"
                item["events"] = [{**event, "source_kind": "official"} for event in item.get("events", [])]
                if candidate and candidate.get("year") == checked.get("year"):
                    disagreements = []
                    for event_type in ("abstract", "full"):
                        primary = [e for e in checked.get("events", []) if e.get("type") == event_type]
                        alternate = [e for e in candidate.get("events", []) if e.get("type") == event_type]
                        if len(primary) == len(alternate) == 1 and primary[0].get("date") != alternate[0].get("date"):
                            disagreements.append({"type": event_type, "official_date": primary[0].get("date"), "community_date": alternate[0].get("date")})
                    if disagreements:
                        item.update(date_conflict=True, conflicting_events=disagreements, community_checked_at=candidate.get("source_checked_at"))
        item.setdefault("events", [])
        item.setdefault("confirmed", False)
        item.setdefault("source_kind", "unknown")
        item.setdefault("field_zh", item.get("ccf_field_zh", ""))
        item.setdefault("field_en", item.get("ccf_field_en", ""))
        item["events"] = [project_event(e, now) for e in item["events"]]
        actions = [event for event in item["events"] if event.get("type") in ACTION_TYPES]
        upcoming = [e for e in actions if e["status"] in {"upcoming", "date_only"}]
        upcoming.sort(key=lambda e: (e.get("date", ""), e.get("time") or ""))
        closed_abstract_tracks = {e.get("track", "main") for e in actions if e.get("type") == "abstract" and e["status"] == "expired"}
        for event in upcoming:
            if event.get("type") in {"full", "submission"} and event.get("track", "main") in closed_abstract_tracks:
                event["requires_existing_abstract"] = True
                item.setdefault("eligibility_note_zh", "部分投稿轮次的摘要注册已截止，后续全文截止仅适用于已完成摘要注册的作者。请核对对应轮次。")
                item.setdefault("eligibility_note_en", "Some abstract registrations have closed. Their later full-paper deadlines apply to authors who already registered an abstract; check the relevant round.")
        item["next_deadline"] = upcoming[0] if upcoming else None
        item["status"] = "upcoming" if upcoming else "expired" if actions and all(e["status"] == "expired" for e in actions) else "unknown"
        if kind == "journal":
            item["date_status"] = "annual_deadline_not_listed"
        marker = (item["id"], kind)
        if marker not in seen:
            output.append(item)
            seen.add(marker)
    return output


def sync_status(database_path, now=None):
    cache = read_cache(database_path) if database_path else {}
    now = now or utcnow()
    last = cache.get("last_attempt")
    try:
        next_check = stamp(datetime.fromisoformat(last) + INTERVAL) if last else stamp(now)
    except ValueError:
        next_check = stamp(now)
    status = cache.get("status", "never")
    message = cache.get("message")
    if status == "running" and database_path and not _lock(database_path).locked():
        status = "interrupted"
        next_check = stamp(now)
        message = "The previous synchronization was interrupted; saved dates are retained."
    return {"status": status, "last_attempt": last, "last_success": cache.get("last_success"),
            "next_check": next_check, "message": message, "provider_status": cache.get("provider_status", {}),
            "interval_hours": 24, "community_source": COMMUNITY_SOURCE}


def query_records(database_path=None, *, now=None, rank="A,B", field="ai", kind="conference", status="upcoming", query="", offset=0, limit=12):
    items = records(database_path, now)
    fields = sorted({(r.get("ccf_field_id"), r.get("ccf_field_zh"), r.get("ccf_field_en")) for r in items if r.get("ccf_field_id")})
    selected = {value.strip().upper() for value in rank.split(",") if value.strip() and value.strip().lower() != "all"}
    filtered = [r for r in items if (not selected or str(r.get("ccf_rank", "")).upper() in selected)
                and (field in {"", "all"} or r.get("ccf_field_id") == field.lower()) and (kind == "all" or r.get("kind", "conference") == kind)
                and (status == "all" or r.get("status") == status)
                and all(term in f"{r.get('name','')} {r.get('full_name','')} {r.get('ccf_field_zh','')}".casefold() for term in query.casefold().split())]
    filtered.sort(key=lambda r: ({"A": 0, "B": 1, "C": 2}.get(r.get("ccf_rank"), 3), r.get("next_deadline", {}).get("date", "9999") if r.get("next_deadline") else "9999", str(r.get("name", ""))))
    total = len(filtered)
    return {"items": filtered[offset:offset+limit], "total": total, "offset": offset, "limit": limit, "has_more": offset+limit < total,
            "fields": [{"id": f[0], "label_zh": f[1], "label_en": f[2]} for f in fields], "sync": sync_status(database_path, now),
            "demo": False, "classification_version": "CCF 2026", "status": "cached_sources"}


def _perform_refresh(database_path, now):
    """调用方已保留刷新锁；部分失败保留该来源旧值和全局成功日期。"""
    data = read_cache(database_path)
    data.update(schema_version=1, last_attempt=stamp(now), status="running")
    _save(database_path, data)
    provider = data.setdefault("provider_status", {})
    failed = []
    for name in ("community", "official_icml"):
        try:
            if name == "community":
                data["community"] = fetch_community()
            else:
                from .icml import fetch_icml
                official = fetch_icml()
                data["official_items"] = [official]
            provider[name] = {"status": "ok", "last_attempt": stamp(now), "last_success": stamp(now)}
        except Exception:
            previous = provider.get(name, {})
            provider[name] = {**previous, "status": "error", "last_attempt": stamp(now), "error": "source_unavailable_or_invalid"}
            failed.append(name)
    data["status"] = "degraded" if failed else "ok"
    data["message"] = "Some sources could not be refreshed; previous dates are retained." if failed else None
    if not failed:
        data["last_success"] = stamp(now)
    _save(database_path, data)
    return sync_status(database_path, now)


def refresh(database_path, now=None):
    lock = _lock(database_path)
    if not lock.acquire(blocking=False):
        return sync_status(database_path, now)
    try:
        return _perform_refresh(database_path, now or utcnow())
    finally:
        lock.release()


def begin_refresh(database_path, now=None):
    """返回202前原子保留任务；并发点击不排队产生额外网络批次。"""
    now = now or utcnow()
    lock = _lock(database_path)
    if not lock.acquire(blocking=False):
        return "running"
    try:
        data = read_cache(database_path)
        if data.get("last_attempt") and (now - datetime.fromisoformat(data["last_attempt"])).total_seconds() < 60:
            lock.release()
            return "cooldown"
        data.update(schema_version=1, last_attempt=stamp(now), status="running")
        _save(database_path, data)
        def work():
            try:
                _perform_refresh(database_path, now)
            finally:
                lock.release()
        threading.Thread(target=work, name="paperloom-deadlines-manual", daemon=True).start()
        return "queued"
    except Exception:
        if lock.locked():
            lock.release()
        raise


class DeadlineScheduler:
    """单进程部署中的24小时校准器；关闭最多等待1秒，HTTP调用有独立超时。"""
    def __init__(self, database_path):
        self.path = database_path
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        if os.getenv("DEADLINES_AUTO_REFRESH", "true").lower() not in {"1", "true", "yes"}:
            return
        self.thread = threading.Thread(target=self._run, name="paperloom-deadlines", daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stop_event.is_set():
            state = sync_status(self.path)
            try:
                due = not state["last_attempt"] or utcnow() >= datetime.fromisoformat(state["next_check"])
                if due:
                    refresh(self.path)
            except (OSError, ValueError):
                pass
            self.stop_event.wait(60)

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=1)
