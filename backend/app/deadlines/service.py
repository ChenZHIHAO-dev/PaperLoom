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
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .changes import attach_history, update_history

ROOT = Path(__file__).parent
COMMUNITY_URL = "https://raw.githubusercontent.com/ccfddl/ccfddl.github.io/page/conference/initial.json"
COMMUNITY_SOURCE = "https://github.com/ccfddl/ccf-deadlines"
INTERVAL = timedelta(days=1)
MAX_BYTES = 12 * 1024 * 1024
ACTION_TYPES = {"abstract", "full", "submission"}
PROVIDERS = ("community", "official_icml", "official_mlsys", "official_iclr")
ERROR_CLASSES = {"timeout", "http_error", "parse_error", "redirect_blocked"}
RESEARCH_TAGS = {
    'arch': frozenset('isca hpca micro asplos ics pact cgo'.split()),
    'systems': frozenset('osdi sosp eurosys acm-sigops-atc fast nsdi middleware socc ppopp cgo'.split()),
    'ai_infra': frozenset('mlsys asplos eurosys osdi sosp acm-sigops-atc isca hpca micro ppopp sc hpdc socc nsdi sigcomm'.split()),
    'ai': frozenset('icml iclr neurips cvpr iccv eccv acl emnlp aaai ijcai aistats colt'.split()),
    'network': frozenset('sigcomm nsdi infocom conext mobicom imc'.split()),
    'eda_fpga': frozenset('dac iccad date asp-dac fpga fpl'.split()),
    'hpc_storage': frozenset('sc ics ipdps hpdc ppopp fast icpp cluster msst'.split()),
}
AI_SYSTEMS = frozenset().union(*RESEARCH_TAGS.values())
ALIASES = {"neurips": "nips", "acmsigopsatc": "usenixatc", "sigopsatc": "usenixatc", "thewebconf": "www"}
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


def parse_meeting_range(value):
    """只解析明确给出年月的单一区间；复合会期或缺年信息保持原文。"""
    if not isinstance(value, str):
        return {}
    months = {name.lower(): index for index, name in enumerate(
        ['January','February','March','April','May','June','July','August','September','October','November','December'], 1)}
    months.update({name[:3]: index for name, index in list(months.items())})
    raw = value.strip()
    single = re.fullmatch(r'([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})', raw)
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}',raw):
            day = datetime.strptime(raw,'%Y-%m-%d').date().isoformat()
            return {'start_date':day,'end_date':day}
        if single:
            day = datetime(int(single[3]),months[single[1].lower()],int(single[2])).date().isoformat()
            return {'start_date':day,'end_date':day}
    except (ValueError,KeyError):
        return {}
    match = re.fullmatch(r'(\d{4}-\d{2}-\d{2})\s*(?:/|to|–|—)\s*(\d{4}-\d{2}-\d{2})', raw)
    try:
        if match:
            first, last = [datetime.strptime(v, '%Y-%m-%d').date() for v in match.groups()]
        else:
            match = re.fullmatch(r'([A-Za-z]+)\s+(\d{1,2})\s*[-–—]\s*(?:([A-Za-z]+)\s+)?(\d{1,2}),?\s+(\d{4})', raw)
            if not match:
                return {}
            start_month, start_day, end_month, end_day, year = match.groups()
            first = datetime(int(year), months[start_month.lower()], int(start_day)).date()
            last = datetime(int(year), months[(end_month or start_month).lower()], int(end_day)).date()
        return {'start_date': first.isoformat(), 'end_date': last.isoformat()} if first <= last else {}
    except (ValueError, KeyError):
        return {}


def _community_item(row, checked_at, now=None):
    now = now or utcnow()
    confs = [c for c in row.get("confs", []) if isinstance(c, dict) and isinstance(c.get("year"), int)]
    editions = {}
    round_counts = {}
    for edition in confs:
        year = edition['year']
        round_counts[year] = round_counts.get(year, 0) + len(edition.get('timeline') or [])
    labels = {"abstract_deadline": ("abstract", "摘要截止", "Abstract"), "deadline": ("full", "全文截止", "Full paper"), "decision_deadline": ("notification", "录用通知", "Notification"), "rebuttal_deadline": ("rebuttal", "回复截止", "Rebuttal")}
    # 当前公开 feed 只包含以上四种日期字段，保留原始报告值，不猜其他别名。
    for edition in confs:
        year, events = edition['year'], []
        for index, timeline in enumerate(edition.get('timeline') or []):
            if not isinstance(timeline, dict):
                continue
            for key, (event_type, zh, en) in labels.items():
                raw = timeline.get(key)
                if not isinstance(raw, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?', raw):
                    continue
                try:
                    parsed = datetime.fromisoformat(raw)
                except ValueError:
                    continue
                clock = raw[11:19] if len(raw) >= 16 else ''
                precise = bool(clock and clock not in {'23:59:59','23:59:00','23:59','00:00:00','00:00'})
                events.append({'type':event_type, 'label_zh':zh, 'label_en':en, 'date':parsed.date().isoformat(),
                    'time':clock[:5] if precise else None, 'precision':'minute' if precise else 'date',
                    'timezone':edition.get('timezone'), 'utc':None, 'edition_year':year,
                    'track':f"{year} · {timeline.get('comment') or f'round_{index + 1}'}",
                    'unstable_track':not timeline.get('comment') and round_counts[year] > 1,
                    'source_url':safe_url(edition.get('link')) or COMMUNITY_SOURCE,
                    'source_kind':'community', 'verified_at':None,'source_checked_at':checked_at, 'reported_deadline':raw})
        meeting_range = parse_meeting_range(edition.get('date'))
        if not events and not meeting_range:
            continue  # 全 TBD 的新届占位不覆盖已发布的有效届次。
        if year in editions:
            editions[year]['events'].extend(events)
        else:
            editions[year] = {'year':year,'events':events,'website':safe_url(edition.get('link')),
                'location':str(edition.get('place') or ''),'date_note_en':str(edition.get('date') or ''),
                'source_kind':'community', **meeting_range}
    if not editions:
        return None
    latest_year = max(editions)
    retained = [e for year,e in sorted(editions.items(), reverse=True) if year == latest_year or any(
        v.get('type') in ACTION_TYPES and project_event(v, now)['status'] in {'upcoming','date_only'} for v in e['events'])]
    latest = editions[latest_year]
    return {"id": identity(row["title"]), "name": row["title"], "year": latest["year"],
            "url": latest['website'], "website":latest['website'], "location":latest['location'], "date_note_en":latest['date_note_en'],
            **{k:latest[k] for k in ('start_date','end_date') if k in latest},
            "events": [v for e in retained for v in e['events']], 'edition_summaries':[{k:v for k,v in e.items() if k != 'events'} for e in retained],
            "confirmed": False, "date_status": "community_snapshot", "source_kind": "community",
            "date_source": COMMUNITY_SOURCE, "source_checked_at": checked_at,
            "bibliography_url": f"https://dblp.org/db/conf/{row['dblp']}/" if re.fullmatch(r"[a-z0-9_-]+", str(row.get("dblp", ""))) else None}


def _load(name, fallback):
    try:
        return json.loads((ROOT / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def records(database_path=None, now=None):
    now = now or utcnow()
    cache = read_cache(database_path) if database_path else {}
    items = _project_records(cache, now)
    history = cache.get("date_changes")
    for item in items:
        if isinstance(history, dict):
            attach_history(item, history.get(item["id"]), now)
        for event in item["events"]:
            event.pop("unstable_track", None)
    return items


def _project_records(cache, now):
    """按稳定会议身份合并，官方同届节点优先；不同届不混在同一时间轴。"""
    directory = _load("directory.json", [])
    if isinstance(directory, dict):
        directory = directory.get("items", [])
    snapshots = _load("catalog.json", [])
    official = {identity(row.get("name") or row["id"]): deepcopy(row) for row in snapshots}
    for row in cache.get("official_items", []):
        official[identity(row.get("name") or row["id"])] = deepcopy(row)
    community = {}
    community_identities = {}
    community_raw_counts = {}
    directory_identities = {}
    for entry in directory:
        marker = (identity(entry.get('name') or entry['id']), entry.get('kind','conference'))
        directory_identities[marker] = directory_identities.get(marker, 0) + 1
    for raw in cache.get("community", []):
        raw_identity = identity(raw.get('title'))
        community_raw_counts[raw_identity] = community_raw_counts.get(raw_identity, 0) + 1
        item = _community_item(raw, cache.get("provider_status", {}).get("community", {}).get("last_success"), now)
        if item:
            key = identity(raw['title'])
            community.setdefault((key, str(raw.get('sub','')).lower()), []).append(item)
            community_identities.setdefault(key, []).append(item)
    if not directory:
        directory = [{"id": row["id"], "name": row["name"], "kind": "conference"} for row in snapshots]
    output = []
    seen = set()
    for entry in directory:
        item = deepcopy(entry)
        item["ccf_field_id"] = str(item.get("ccf_field_id", "")).lower()
        key = identity(item.get("name") or item["id"])
        kind = item.get("kind", "conference")
        candidate = None
        if kind == 'conference':
            exact = community.get((key, item['ccf_field_id']), [])
            if len(exact) == 1:
                candidate = exact[0]
            elif not exact and directory_identities.get((key, kind)) == 1 and community_raw_counts.get(key) == 1 and len(community_identities.get(key, [])) == 1:
                candidate = community_identities[key][0]
        checked = official.get(key) if kind == "conference" else None
        if checked and checked.get("confirmed") is False and not checked.get("events"):
            # 只有网址的占位记录不构成官网日期核验。
            for link in ("website", "url"):
                if checked.get(link):
                    item.setdefault(link, checked[link])
            checked = None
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
                        alternate = [e for e in candidate.get("events", []) if e.get("type") == event_type and e.get('edition_year') == checked.get('year')]
                        if len(primary) == len(alternate) == 1 and primary[0].get("date") != alternate[0].get("date"):
                            disagreements.append({"type": event_type, "official_date": primary[0].get("date"), "community_date": alternate[0].get("date")})
                    if disagreements:
                        item.update(date_conflict=True, conflicting_events=disagreements, community_checked_at=candidate.get("source_checked_at"))
        # 多届只保留当前有效届次及仍有未来投稿节点的旧届；同届官网完整替换社区节点。
        edition_events, edition_info = {}, {}
        if candidate:
            edition_info.update({v['year']:deepcopy(v) for v in candidate.get('edition_summaries', [])})
            edition_events.update({v['year']:[] for v in candidate.get('edition_summaries', [])})
            for event in candidate.get('events', []):
                edition_events.setdefault(event.get('edition_year', candidate.get('year')), []).append(deepcopy(event))
        if checked:
            edition_events[checked.get('year')] = deepcopy(checked.get('events', []))
            edition_info[checked.get('year')] = {k:deepcopy(v) for k,v in checked.items() if k in {
                'year','website','location','start_date','end_date','main_start_date','main_end_date','date_note_zh','date_note_en'}}
            edition_info[checked.get('year')]['source_kind'] = 'official'
        if edition_events:
            retained = [year for year,events in edition_events.items() if year == item.get('year') or any(
                e.get('type') in ACTION_TYPES and project_event(e, now)['status'] in {'upcoming','date_only'} for e in events)]
            item['events'] = []
            for year in sorted(retained, key=lambda y:y or 0, reverse=True):
                for e in edition_events[year]:
                    e['edition_year'] = year
                    if year and not str(e.get('track') or '').startswith(f'{year} · '):
                        e['track'] = f"{year} · {e.get('track') or 'main'}"
                    e.setdefault('source_kind', edition_info.get(year,{}).get('source_kind','unknown'))
                    item['events'].append(e)
            item['edition_summaries'] = [edition_info.get(year, {'year':year}) for year in sorted(retained,key=lambda y:y or 0,reverse=True)]
        item.setdefault("events", [])
        item.setdefault("confirmed", False)
        item.setdefault("source_kind", "unknown")
        item.setdefault("field_zh", item.get("ccf_field_zh", ""))
        item.setdefault("field_en", item.get("ccf_field_en", ""))
        item["events"] = [project_event(e, now) for e in item["events"]]
        actions = [event for event in item["events"] if event.get("type") in ACTION_TYPES]
        upcoming = [e for e in actions if e["status"] in {"upcoming", "date_only"}]
        closed_abstract_tracks = {e.get("track", "main") for e in actions if e.get("type") == "abstract" and e["status"] == "expired"}
        for event in upcoming:
            if event.get("type") in {"full", "submission"} and event.get("track", "main") in closed_abstract_tracks:
                event["requires_existing_abstract"] = True
                item.setdefault("eligibility_note_zh", "部分投稿轮次的摘要注册已截止，后续全文截止仅适用于已完成摘要注册的作者。请核对对应轮次。")
                item.setdefault("eligibility_note_en", "Some abstract registrations have closed. Their later full-paper deadlines apply to authors who already registered an abstract; check the relevant round.")
        # 会议仍有可首次投稿的轮次时，以该轮次规划日期；较近的补全文保留在详情中。
        upcoming.sort(key=lambda e:(bool(e.get('requires_existing_abstract')), e.get('date',''), e.get('time') or ''))
        item["next_deadline"] = upcoming[0] if upcoming else None
        item["status"] = "upcoming" if upcoming else "expired" if actions and all(e["status"] == "expired" for e in actions) else "unknown"
        item['submission_eligibility'] = ('existing_abstract' if upcoming[0].get('requires_existing_abstract') else 'new_submission') if upcoming else 'closed' if item['status']=='expired' else 'unknown'
        item['research_tags'] = [tag for tag, ids in RESEARCH_TAGS.items() if kind=='conference' and item['id'] in ids]
        if kind == "journal":
            item["date_status"] = "annual_deadline_not_listed"
        marker = (item["id"], kind)
        if marker not in seen:
            output.append(item)
            seen.add(marker)
    return output


def _public_stamp(value):
    """状态接口仅返回可解析的带时区时间，不原样透传旧缓存内容。"""
    try:
        instant = datetime.fromisoformat(value)
        return stamp(instant) if instant.tzinfo is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def _error_class(error):
    """只暴露固定错误类别，异常正文可能包含代理地址或远端返回内容。"""
    if isinstance(error, TimeoutError) or (isinstance(error, URLError) and isinstance(error.reason, TimeoutError)):
        return "timeout"
    if isinstance(error, HTTPError):
        return "redirect_blocked" if 300 <= error.code < 400 else "http_error"
    if isinstance(error, ValueError) and str(error) in {
        "unexpected_redirect", "Official source redirected; review its registered URL",
        "Official date source redirected; review the registered URL",
    }:
        return "redirect_blocked"
    if isinstance(error, (URLError, OSError)):
        return "http_error"
    return "parse_error"


def sync_status(database_path, now=None):
    cache = read_cache(database_path) if database_path else {}
    now = now or utcnow()
    last = _public_stamp(cache.get("last_attempt"))
    try:
        next_check = stamp(datetime.fromisoformat(last) + INTERVAL) if last else stamp(now)
    except (TypeError, ValueError, OverflowError):
        next_check = stamp(now)
    status = cache.get("status", "never")
    if not isinstance(status, str) or status not in {"never", "running", "ok", "degraded", "interrupted"}:
        status = "never"
    message = "Some sources could not be refreshed; previous dates are retained." if status == "degraded" else None
    if status == "running" and database_path and not _lock(database_path).locked():
        status = "interrupted"
        next_check = stamp(now)
        message = "The previous synchronization was interrupted; saved dates are retained."
    # 固定四源并白名单序列化；新部署、旧版缓存与中断任务都有明确状态。
    providers = {}
    cached_providers = cache.get("provider_status")
    cached_providers = cached_providers if isinstance(cached_providers, dict) else {}
    for name in PROVIDERS:
        previous = cached_providers.get(name, {})
        previous = previous if isinstance(previous, dict) else {}
        source_status = previous.get("status", "never")
        if not isinstance(source_status, str) or source_status not in {"never", "ok", "error", "running", "interrupted"}:
            source_status = "never"
        if status == "interrupted" and source_status == "running":
            source_status = "interrupted"
        category = previous.get("error_class")
        providers[name] = {"status": source_status, "last_attempt": _public_stamp(previous.get("last_attempt")),
                           "last_success": _public_stamp(previous.get("last_success")),
                           "error_class": category if source_status == "error" and isinstance(category, str) and category in ERROR_CLASSES else None}
    return {"status": status, "last_attempt": last, "last_success": _public_stamp(cache.get("last_success")),
            "next_check": next_check, "message": message, "provider_status": providers,
            "interval_hours": 24, "community_source": COMMUNITY_SOURCE}


def query_records(database_path=None, *, now=None, rank="A,B", field="ai", kind="conference", status="upcoming", query="", offset=0, limit=12,
                  profile="all", sort="rank", days=0, tags='', ids=None, priority_ids='',
                  new_submission_only=False, official_only=False):
    items = records(database_path, now)
    fields = sorted({(r.get("ccf_field_id"), r.get("ccf_field_zh"), r.get("ccf_field_en")) for r in items if r.get("ccf_field_id")})
    selected = {value.strip().upper() for value in rank.split(",") if value.strip() and value.strip().lower() != "all"}
    selected_tags = {v.strip() for v in tags.split(',') if v.strip()}
    selected_ids = None if ids is None else {v.strip() for v in ids.split(',') if v.strip()}
    priority = {v.strip() for v in priority_ids.split(',') if v.strip()}
    # 覆盖度描述所选目录视角，不随当前页或快捷筛选而变化；空关注集合仍为空。
    scoped = [r for r in items if (profile == "all" or r["id"] in AI_SYSTEMS)
              and (kind == "all" or r.get("kind", "conference") == kind)
              and (selected_ids is None or r['id'] in selected_ids)]
    coverage = {key: 0 for key in ('official', 'community', 'unknown')}
    for row in scoped:
        source = row.get('source_kind')
        coverage[source if source in {'official', 'community'} else 'unknown'] += 1
    coverage['total'] = len(scoped)
    filtered = [r for r in scoped if (not selected or str(r.get("ccf_rank") or "UNRANKED").upper() in selected)
                and (not selected_tags or selected_tags.intersection(r.get('research_tags',[])))
                and (field in {"", "all"} or r.get("ccf_field_id") == field.lower())
                and (not new_submission_only or (r.get('kind', 'conference') == 'conference'
                     and r.get('submission_eligibility') == 'new_submission'))
                and (not official_only or r.get('source_kind') == 'official')
                and (status == "all" or r.get("status") == status)
                and (not days or (r.get("next_deadline") and isinstance(r["next_deadline"].get("days_remaining"), int)
                                  and 0 <= r["next_deadline"]["days_remaining"] <= days))
                and all(term in f"{r.get('name','')} {r.get('full_name','')} {r.get('ccf_field_zh','')} {r.get('ccf_field_en','')}".casefold() for term in query.casefold().split())]
    def order(row):
        rank_order = {"A": 0, "B": 1, "C": 2}.get(row.get("ccf_rank"), 3)
        next_date = (row.get("next_deadline") or {}).get("date", "9999")
        pinned = (0,) if row['id'] in priority else (1,)
        if sort == 'conference_date':
            return (*pinned, row.get('start_date') or '9999', rank_order, str(row.get('name','')))
        if sort == "deadline":
            return (*pinned, (0 if row.get('submission_eligibility') != 'existing_abstract' else 1) if row.get('next_deadline') else 2 if row['status']=='unknown' else 3,
                    next_date, rank_order, str(row.get("name", "")))
        return (*pinned, rank_order, next_date, str(row.get("name", "")))
    filtered.sort(key=order)
    total = len(filtered)
    return {"items": filtered[offset:offset+limit], "total": total, "offset": offset, "limit": limit, "has_more": offset+limit < total,
            "fields": [{"id": f[0], "label_zh": f[1], "label_en": f[2]} for f in fields], "sync": sync_status(database_path, now),
            "coverage": coverage, "demo": False, "classification_version": "CCF 2026", "status": "cached_sources"}


def official_fetchers():
    """固定官网适配器注册表，各会议独立失败和保留快照。"""
    from .icml import fetch_icml
    from .official import fetch_mlsys, fetch_iclr
    return {"official_icml": fetch_icml, "official_mlsys": fetch_mlsys, "official_iclr": fetch_iclr}


def _perform_refresh(database_path, now):
    """调用方已保留刷新锁；部分失败保留该来源旧值和全局成功日期。"""
    data = read_cache(database_path)
    data.update(schema_version=1, last_attempt=stamp(now), status="running")
    _save(database_path, data)
    provider = data.setdefault("provider_status", {})
    failed = []
    fetchers = official_fetchers()
    official_items = {item["id"]: item for item in data.get("official_items", []) if isinstance(item, dict) and item.get("id")}
    data["official_items"] = list(official_items.values())
    try:
        before = _project_records(data, now)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        # 异常旧快照不能作为比较基准；仍允许下次校准修复损坏的来源。
        before = []
    for name in ("community", *fetchers):
        previous = provider.get(name, {})
        provider[name] = {"status": "running", "last_attempt": stamp(now), "last_success": previous.get("last_success")}
        _save(database_path, data)
        try:
            if name == "community":
                candidate = {"community": fetch_community()}
            else:
                official = fetchers[name]()
                if official.get("id") != name.removeprefix("official_"):
                    raise ValueError("official_identity_mismatch")
                candidate = {"official_items": list({**official_items, official["id"]: official}.values())}
            # 前后按同一时刻、同一名录投影。每个来源的日期、记录和成功状态一并落盘。
            after = _project_records({**data, **candidate}, now)
            history = data.get("date_changes")
            data["date_changes"] = update_history(
                history if isinstance(history, dict) else {}, before, after, now, name, official_items,
            )
            data.update(candidate)
            if name != "community":
                official_items[official["id"]] = official
            before = after
            provider[name] = {"status": "ok", "last_attempt": stamp(now), "last_success": stamp(now)}
        except Exception as error:
            provider[name] = {"status": "error", "last_attempt": stamp(now),
                              "last_success": previous.get("last_success"), "error_class": _error_class(error)}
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
