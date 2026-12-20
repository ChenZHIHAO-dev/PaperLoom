"""导出已记录的会议节点；日期型节点保留为全天标记，不补截稿钟点。"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib


def escape(value):
    return str(value or "").replace('\\', '\\\\').replace('\r\n', '\n').replace('\r', '\n').replace('\n', '\\n').replace(';', '\\;').replace(',', '\\,')


def fold(line):
    """RFC 5545 每行最多75个字节，续行空格计入长度；不截断UTF-8字符。"""
    lines, part, size = [], '', 0
    for char in line:
        width = len(char.encode('utf-8'))
        if size + width > 75:
            lines.append(part)
            part, size = ' ', 1
        part += char
        size += width
    return '\r\n'.join([*lines, part])


def calendar_bytes(venue, *, locale='zh', upcoming_only=False, now=None):
    now = now or datetime.now(timezone.utc)
    stamp = now.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//PaperLoom//Conference milestones//EN',
             'CALSCALE:GREGORIAN', 'METHOD:PUBLISH']
    count, identities = 0, defaultdict(int)
    for event in venue.get('events', []):
        year = event.get('edition_year') or venue.get('year')
        identity = (year, str(event.get('track') or 'main'), str(event.get('type') or 'milestone'))
        duplicate = identities[identity]
        identities[identity] += 1
        if upcoming_only and event.get('status') == 'expired':
            continue
        try:
            day = datetime.strptime(str(event.get('date')), '%Y-%m-%d').date()
        except (TypeError, ValueError):
            continue
        key = f"{venue['id']}:{year}:{identity[1]}:{identity[2]}:{duplicate}"
        uid = hashlib.sha256(key.encode()).hexdigest() + '@paperloom'
        label = event.get('label_' + locale) or event.get('label_en') or event.get('type') or 'Milestone'
        details = [f"{event.get('track') or 'main'}", f"{event.get('date')} {event.get('time') or ''} {event.get('timezone') or ''}".strip()]
        source = str(event.get('source_url') or venue.get('website') or '')
        details.append(('来源：' if locale == 'zh' else 'Source: ') + source)
        details.append(('来源类型：' if locale == 'zh' else 'Source type: ') + str(event.get('source_kind') or venue.get('source_kind') or 'unknown'))
        if event.get('type') in {'account', 'account_creation', 'openreview_account'}:
            details.append('账号创建建议日期，不是论文投稿截止。' if locale == 'zh' else 'Suggested account creation date; not a paper deadline.')
        if event.get('requires_existing_abstract'):
            details.append('摘要注册已截止，请核对全文提交资格。' if locale == 'zh' else 'Abstract registration has closed; check full-paper eligibility.')
        instant = None
        if event.get('utc'):
            try:
                instant = datetime.fromisoformat(str(event['utc']).replace('Z', '+00:00'))
                if instant.tzinfo is None:
                    instant = None
            except ValueError:
                pass
        dates = []
        if instant is not None and event.get('precision') == 'minute':
            start = instant.astimezone(timezone.utc)
            dates = ['DTSTART:' + start.strftime('%Y%m%dT%H%M%SZ')]
        else:
            dates = ['DTSTART;VALUE=DATE:' + day.strftime('%Y%m%d'),
                     'DTEND;VALUE=DATE:' + (day + timedelta(days=1)).strftime('%Y%m%d')]
            details.append('全天标记不表示具体截稿时刻，原时区和官网为准。' if locale == 'zh' else 'All-day marker, not an exact deadline time; check the original timezone and official source.')
        summary = f"{venue.get('name') or venue['id']} {year or ''} · {label}"
        lines.extend(['BEGIN:VEVENT', 'UID:' + uid, 'DTSTAMP:' + stamp, *dates,
                      'SUMMARY:' + escape(summary), 'DESCRIPTION:' + escape('\n'.join(details)),
                      'TRANSP:TRANSPARENT'])
        if source.startswith(('https://', 'http://')) and '\n' not in source and '\r' not in source:
            lines.append('URL:' + source)
        lines.append('END:VEVENT')
        count += 1
    # 会期是来源公布的日期区间，全天记录该区间，结束日期按 iCalendar 使用开区间。
    for meeting in venue.get('edition_summaries') or [venue]:
        try:
            first = datetime.strptime(str(meeting.get('start_date')), '%Y-%m-%d').date()
            last = datetime.strptime(str(meeting.get('end_date')), '%Y-%m-%d').date()
        except (TypeError, ValueError):
            continue
        if first > last or (upcoming_only and now.date() > last + timedelta(days=1)):
            continue
        year = meeting.get('year') or venue.get('year')
        uid = hashlib.sha256(f"{venue['id']}:{year}:meeting".encode()).hexdigest() + '@paperloom'
        title = f"{venue.get('name') or venue['id']} {year or ''} · " + ('会议举办日期' if locale == 'zh' else 'Conference dates')
        source = meeting.get('conference_source') or meeting.get('website') or venue.get('website') or ''
        lines.extend(['BEGIN:VEVENT', 'UID:' + uid, 'DTSTAMP:' + stamp,
                      'DTSTART;VALUE=DATE:' + first.strftime('%Y%m%d'),
                      'DTEND;VALUE=DATE:' + (last + timedelta(days=1)).strftime('%Y%m%d'),
                      'SUMMARY:' + escape(title), 'DESCRIPTION:' + escape(source),
                      'LOCATION:' + escape(meeting.get('location')), 'TRANSP:TRANSPARENT', 'END:VEVENT'])
        count += 1
    lines.append('END:VCALENDAR')
    return ('\r\n'.join(fold(line) for line in lines) + '\r\n').encode('utf-8'), count


def calendar_collection_bytes(venues, *, locale='zh', upcoming_only=False, now=None):
    """复用单会议序列化，合并时只保留一个日历容器；同一ID仅导出一次。"""
    now = now or datetime.now(timezone.utc)
    header, bodies, total, seen = None, [], 0, set()
    for venue in venues:
        if venue['id'] in seen:
            continue
        seen.add(venue['id'])
        content, count = calendar_bytes(venue, locale=locale, upcoming_only=upcoming_only, now=now)
        rows = content.split(b'\r\n')
        header = rows[:5]
        bodies.extend(rows[5:-2])
        total += count
    header = header or [b'BEGIN:VCALENDAR',b'VERSION:2.0',b'PRODID:-//PaperLoom//Conference milestones//EN',b'CALSCALE:GREGORIAN',b'METHOD:PUBLISH']
    return b'\r\n'.join([*header,*bodies,b'END:VCALENDAR',b'']), total
