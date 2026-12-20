"""固定官网适配器：MLSys 公共页面 API 与 ICLR 双页核对。

网络校准由会期后台调度调用；解析失败交给调用方保留上次来源快照。
"""
from datetime import date, datetime, timezone
import json
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .icml import MONTHS, _Rows

MLSYS_DATES = 'https://mlsys.org/api/q/list_important_dates?slug=mlsys&calendar_year=2027'
MLSYS_YEAR = 'https://mlsys.org/api/q/get_year?slug=mlsys&calendar_year=2027'
MLSYS_PAGE = 'https://mlsys.org/2027/dates'
ICLR_DATES = 'https://iclr.cc/Conferences/2027/Dates'
ICLR_CFP = 'https://iclr.cc/Conferences/2027/CallForPapers'
REGISTERED = {MLSYS_DATES: 'application/json', MLSYS_YEAR: 'application/json',
              ICLR_DATES: 'text/html', ICLR_CFP: 'text/html'}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('Official source redirected; review its registered URL')


def _download(url):
    if url not in REGISTERED:
        raise ValueError('Unregistered official source URL')
    request = Request(url, headers={'User-Agent': 'PaperLoom/0.1 conference-sync',
                                   'Accept': REGISTERED[url], 'X-Conference-Host': 'mlsys.org'} if url.startswith('https://mlsys.org/')
                      else {'User-Agent': 'PaperLoom/0.1 conference-sync', 'Accept': REGISTERED[url]})
    with build_opener(_NoRedirect()).open(request, timeout=12) as response:
        if REGISTERED[url] not in response.headers.get('Content-Type', ''):
            raise ValueError('Unexpected official source content type')
        content = response.read(2_000_001)
    if len(content) > 2_000_000:
        raise ValueError('Official source exceeds response limit')
    text = content.decode('utf-8')
    return json.loads(text) if REGISTERED[url] == 'application/json' else text


def _day(raw):
    if not isinstance(raw, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw):
        raise ValueError('Invalid official calendar date')
    result = date.fromisoformat(raw)
    if result.year not in {2026, 2027}:
        raise ValueError('Date outside registered edition')
    return result.isoformat()


def _event(kind, zh, en, day, zone, source, stamp, **extra):
    return {'type': kind, 'label_zh': zh, 'label_en': en, 'date': _day(day), 'time': None,
            'utc': None, 'timezone': zone, 'precision': 'date', 'track': 'main',
            'source_url': source, 'source_kind': 'official', 'confirmed': True,
            'is_deadline': kind in {'abstract', 'full', 'rebuttal', 'camera_ready', 'meta_review_end'},
            'verified_at': stamp, **extra}


MLSYS_NODES = {
    'paper submissions open': ('submission_open', '投稿系统开放'),
    'abstract submission deadline': ('abstract', '摘要提交截止'),
    'paper submission deadline': ('full', '完整论文提交截止'),
    'author reviews available': ('reviews_released', '审稿意见公布'),
    'author responses due': ('rebuttal', '作者回复截止'),
    'author notifications': ('notification', '录用通知'),
    'camera ready deadline': ('camera_ready', '终稿提交截止'),
}


def parse_mlsys(dates, edition, *, checked_at=None):
    """读取官网自身的匿名 API；不采用已过期搜索索引中的日期。"""
    if not isinstance(dates, dict) or not isinstance(dates.get('dates'), list) or not isinstance(edition, dict) or edition.get('calendar_year') != 2027:
        raise ValueError('MLSys official response structure changed')
    stamp = checked_at or datetime.now(timezone.utc).isoformat()
    zone = edition.get('timezone')
    try:
        ZoneInfo(zone)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        zone = None
    events, seen = [], set()
    for row in dates['dates']:
        if not isinstance(row, dict):
            raise ValueError('Invalid MLSys date row')
        if row.get('group') != 'Authors':
            continue
        label = row.get('label')
        if not isinstance(label, str) or not label.strip():
            raise ValueError('MLSys author date label missing')
        normalized = ' '.join(label.lower().split())
        if normalized in seen:
            raise ValueError('Duplicate MLSys author milestone')
        seen.add(normalized)
        kind, zh = MLSYS_NODES.get(normalized, ('other', label))
        item = _event(kind, zh, label, row.get('on'), zone, MLSYS_PAGE, stamp,
                      source_data_url=MLSYS_DATES)
        # 仅 note 明确提供 HH:MM UTC 时记录钟点，其他注释原样保留。
        note = row.get('note')
        if note:
            if not isinstance(note, str):
                raise ValueError('Invalid MLSys date note')
            item['source_note'] = note
            match = re.fullmatch(r'\s*([0-2]\d):([0-5]\d) UTC\s*', note)
            if match:
                if int(match[1]) > 23:
                    raise ValueError('Invalid official UTC clock')
                clock = f'{match[1]}:{match[2]}'
                item.update(time=clock, precision='minute', timezone='UTC',
                            utc=datetime.fromisoformat(item['date'] + 'T' + clock).replace(tzinfo=timezone.utc).isoformat())
        events.append(item)
    required = {'submission_open', 'full', 'reviews_released', 'rebuttal', 'notification'}
    if not required <= {event['type'] for event in events}:
        raise ValueError('MLSys required author milestones missing')
    start, end = _day(edition.get('start_date')), _day(edition.get('end_date'))
    if start > end or not start.startswith('2027-'):
        raise ValueError('Invalid MLSys meeting range')
    main = [entry for entry in edition.get('date_breakdown', []) if isinstance(entry, dict) and str(entry.get('label', '')).lower() == 'main conference']
    result = {'id': 'mlsys', 'name': 'MLSys', 'year': 2027,
              'website': 'https://mlsys.org/2027', 'url': 'https://mlsys.org/2027',
              'start_date': start, 'end_date': end, 'events': events,
              'location': edition.get('venue_name') or None, 'venue': edition.get('venue_name') or None,
              'source_checked_at': stamp, 'conference_source': MLSYS_PAGE, 'confirmed': True,
              'date_status': 'officially_checked', 'source_kind': 'official',
              'official_data_sources': [MLSYS_DATES, MLSYS_YEAR]}
    if len(main) == 1:
        first, last = _day(main[0].get('start_date')), _day(main[0].get('end_date'))
        if not start <= first <= last <= end:
            raise ValueError('MLSys main dates outside meeting range')
        result.update(main_start_date=first, main_end_date=last)
    return result


ICLR_NODES = (
    ('Abstract Deadline', 'abstract', '摘要提交截止'),
    ('Paper Deadline', 'full', '完整论文提交截止'),
    ('Reviews Released', 'reviews_released', '审稿意见公布'),
    ('Author- Reviewer Discussion Begins', 'discussion_start', '作者与审稿人讨论开始'),
    ('Author- Reviewer Discussion Ends', 'rebuttal', '作者与审稿人讨论截止'),
    ('Reviewer- A C Discussion and Meta-reviewing Begins', 'meta_review_start', '审稿人与领域主席讨论开始'),
    ('Reviewer- A C Discussion and Meta-reviewing Ends', 'meta_review_end', '审稿人与领域主席讨论结束'),
    ('Final Decisions', 'notification', '最终录用通知'),
)


def _html_rows(html):
    parser = _Rows()
    parser.feed(html)
    return parser, ' '.join(' '.join(parser.text).split())


def _short_day(value):
    match = re.search(r"\b([A-Z][a-z]{2})\s+(\d{1,2})\s+'(\d{2})\b", value)
    if not match or match[1] not in MONTHS:
        raise ValueError('Invalid ICLR date cell')
    return _day(date(2000 + int(match[3]), MONTHS[match[1]], int(match[2])).isoformat())


def _cfp_days(text, prefix, count):
    match = re.search(re.escape(prefix) + r'\s*:?\s*((?:[A-Z][a-z]{2}\s+\d{1,2},\s*\d{4})(?:\s*[–—-]\s*[A-Z][a-z]{2}\s+\d{1,2},\s*\d{4})?)', text, re.I)
    if not match:
        raise ValueError('ICLR CFP milestone missing')
    values = re.findall(r'([A-Z][a-z]{2})\s+(\d{1,2}),\s*(\d{4})', match[1], re.I)
    if len(values) != count:
        raise ValueError('ICLR CFP date range changed')
    return [_day(date(int(year), MONTHS[month.title()], int(day)).isoformat()) for month, day, year in values]


def parse_iclr(dates_html, cfp_html, *, checked_at=None):
    """日期页和 CFP 逐项一致；CFP 的 AoE 说明不等于发布具体钟点。"""
    dates, text = _html_rows(dates_html)
    _, cfp = _html_rows(cfp_html)
    if 'ICLR 2027' not in text or 'ICLR 2027' not in cfp:
        raise ValueError('ICLR official edition changed')
    if not re.search(r'all times are UTC-12h', cfp, re.I):
        raise ValueError('ICLR CFP timezone declaration missing')
    stamp = checked_at or datetime.now(timezone.utc).isoformat()
    events = []
    for label, kind, zh in ICLR_NODES:
        matches = [row for row in dates.rows if label in row]
        if len(matches) != 1 or matches[0].index(label) + 1 >= len(matches[0]):
            raise ValueError('ICLR milestone missing or ambiguous')
        row = matches[0]
        events.append(_event(kind, zh, label, _short_day(row[row.index(label)+1]), 'AoE (UTC-12:00)', ICLR_DATES, stamp))
    comparisons = [('Abstract deadline', 1, [0]), ('Paper deadline', 1, [1]), ('Reviews released', 1, [2]),
                   ('Author-reviewer discussion', 2, [3, 4]), ('Reviewer-AC discussion', 2, [5, 6]), ('Final decisions', 1, [7])]
    for prefix, count, indices in comparisons:
        if _cfp_days(cfp, prefix, count) != [events[index]['date'] for index in indices]:
            raise ValueError('ICLR official date pages disagree')
    meeting = {}
    for label in ('Main Conference', 'Workshops'):
        rows = [row for row in dates.rows if row and row[0] == label]
        if len(rows) != 1:
            raise ValueError('ICLR meeting date rows missing')
        match = re.fullmatch(r'([A-Za-z]+)\s+(\d{1,2})\s*[-–]\s*(\d{1,2})', rows[0][1])
        if not match or match[1][:3].title() not in MONTHS:
            raise ValueError('ICLR meeting date format changed')
        month = MONTHS[match[1][:3].title()]
        meeting[label] = (_day(date(2027, month, int(match[2])).isoformat()), _day(date(2027, month, int(match[3])).isoformat()))
        if meeting[label][0] > meeting[label][1]:
            raise ValueError('Invalid ICLR meeting range')
    return {'id': 'iclr', 'name': 'ICLR', 'year': 2027, 'website': 'https://iclr.cc/Conferences/2027',
            'url': 'https://iclr.cc/Conferences/2027', 'events': events,
            'start_date': min(v[0] for v in meeting.values()), 'end_date': max(v[1] for v in meeting.values()),
            'main_start_date': meeting['Main Conference'][0], 'main_end_date': meeting['Main Conference'][1],
            'location': None, 'source_checked_at': stamp, 'conference_source': ICLR_DATES,
            'confirmed': True, 'date_status': 'officially_checked', 'source_kind': 'official',
            'official_data_sources': [ICLR_DATES, ICLR_CFP]}


def fetch_mlsys():
    return parse_mlsys(_download(MLSYS_DATES), _download(MLSYS_YEAR))


def fetch_iclr():
    return parse_iclr(_download(ICLR_DATES), _download(ICLR_CFP))
