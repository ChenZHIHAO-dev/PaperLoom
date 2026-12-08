"""从已注册 ICML 官方页面校准节点；页面变化或互相矛盾时保留旧快照。"""

import copy
import json
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

DATES_URL = "https://icml.cc/Conferences/2027/Dates"
CFP_URL = "https://icml.cc/Conferences/2027/CallForPapers"
MONTHS = {name: index for index, name in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)}
NODES = (
    ("Suggested OpenReview Account Creation Deadline", "account_creation", "建议注册 OpenReview 账户", "Suggested OpenReview account creation"),
    ("Paper Submission Opens for Main Conference", "submission_open", "投稿系统开放", "Submission opens"),
    ("Abstract Submission Deadline", "abstract", "摘要提交截止", "Abstract deadline"),
    ("Full Paper Submission Deadline", "full", "完整论文提交截止", "Full-paper deadline"),
    ("First-Stage Rejection Notification", "first_stage_notification", "第一阶段拒稿通知", "First-stage rejection notification"),
    ("Author Notification (Final Decisions)", "notification", "最终录用通知", "Final decisions"),
)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Official date source redirected; review the registered URL")


def _download(url: str) -> str:
    """只访问固定官网URL，拒绝重定向，限制响应体和连接时长。"""
    if url not in {DATES_URL, CFP_URL}:
        raise ValueError("Unregistered official date URL")
    request = Request(url, headers={"User-Agent": "PaperLoom/0.1 (+https://github.com/ChenZHIHAO-dev/PaperLoom)", "Accept": "text/html"})
    with build_opener(_NoRedirect()).open(request, timeout=12) as response:
        if "text/html" not in response.headers.get("Content-Type", ""):
            raise ValueError("Official source is not HTML")
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("Official source exceeds response limit")
    return data.decode("utf-8")


class _Rows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = None
        self.cell = None
        self.text = []
        self.ignored = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.ignored += 1
        if tag == "tr":
            self.row = []
        if tag in {"td", "th"} and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.ignored = max(0, self.ignored - 1)
        if tag in {"td", "th"} and self.cell is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.ignored:
            return
        self.text.append(data)
        if self.cell is not None:
            self.cell.append(data)


def parse_icml(dates_html: str, cfp_html: str, *, checked_at: str | None = None) -> dict:
    """六项日期逐一识别，摘要/全文钟点用 CFP 二次核对，不用往年推算。"""
    dates = _Rows()
    dates.feed(dates_html)
    cfp = _Rows()
    cfp.feed(cfp_html)
    cfp_text = " ".join(" ".join(cfp.text).split())
    if "ICML 2027" not in " ".join(dates.text):
        raise ValueError("Official source edition changed")
    stamp = checked_at or datetime.now(timezone.utc).isoformat()
    base = next(item for item in json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf-8")) if item["id"] == "icml")
    result = copy.deepcopy(base)
    events = []
    for label, kind, zh, en in NODES:
        matches = [row for row in dates.rows if label in row]
        if len(matches) != 1:
            raise ValueError(f"Missing or ambiguous official milestone: {kind}")
        row = matches[0]
        value = row[row.index(label) + 1]
        match = re.search(r"\b([A-Z][a-z]{2})\s+(\d{1,2})\s+'(\d{2})\b", value)
        if not match or match[1] not in MONTHS:
            raise ValueError(f"Unrecognized official date: {kind}")
        day = datetime(2000 + int(match[3]), MONTHS[match[1]], int(match[2])).date()
        if day.year not in {2026, 2027}:
            raise ValueError("Milestone outside registered edition")
        zone = "AoE (UTC-12:00)" if "Anywhere on Earth" in value else None
        event = {"type": kind, "track": "main", "date": day.isoformat(), "time": None, "utc": None,
                 "timezone": zone, "precision": "date", "source_url": DATES_URL, "source_kind": "official",
                 "confirmed": True, "label_zh": zh, "label_en": en, "verified_at": stamp}
        if kind in {"abstract", "full"}:
            prefix = "Abstract submission deadline" if kind == "abstract" else "Full paper submission deadline"
            check = re.search(re.escape(prefix) + r"\s*:\s*([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})\s+11:59\s*PM\s*AOE", cfp_text, re.I)
            if not check:
                raise ValueError(f"Official CFP clock time missing: {kind}")
            cfp_day = datetime(int(check[3]), MONTHS[check[1][:3].title()], int(check[2])).date()
            if cfp_day != day or zone is None:
                raise ValueError(f"Official date pages disagree: {kind}")
            event.update(time="23:59", precision="minute", utc=(datetime.combine(day, datetime.min.time(), tzinfo=timezone(timedelta(hours=-12))) + timedelta(hours=23, minutes=59)).astimezone(timezone.utc).isoformat(), source_url=CFP_URL)
        events.append(event)
    # Meeting date rows omit the year; the page's explicit ICML 2027 heading fixes it.
    meeting = {}
    for row in dates.rows:
        if row and row[0] in {"Expo Day", "Tutorials", "Main Conference", "Workshops"}:
            value = " ".join(row[1:])
            m = re.search(r"\b([A-Z][a-z]{2})\s+(\d{1,2})(?:st|nd|rd|th)?\b", value)
            if m and m[1] in MONTHS:
                first = datetime(2027, MONTHS[m[1]], int(m[2])).date()
                tail = re.search(r"through.*?\b(\d{1,2})(?:st|nd|rd|th)?\b", value)
                last = first.replace(day=int(tail[1])) if tail else first
                meeting[row[0]] = (first.isoformat(), last.isoformat())
    if len(meeting) != 4:
        raise ValueError("Official meeting date rows missing")
    result.update(events=events, start_date=min(v[0] for v in meeting.values()), end_date=max(v[1] for v in meeting.values()),
                  main_start_date=meeting["Main Conference"][0], main_end_date=meeting["Main Conference"][1],
                  source_checked_at=stamp, conference_source=DATES_URL, source_kind="official")
    return result


def fetch_icml() -> dict:
    """供后台每日校准器调用，普通列表请求不访问外网。"""
    return parse_icml(_download(DATES_URL), _download(CFP_URL))
