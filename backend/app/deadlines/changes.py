"""比较同一来源两次已发布的会期节点。首次获取、缺项、来源替换不算改期。"""

from datetime import date, datetime, time, timedelta

MAX_CHANGES = 12
RECENT = timedelta(days=14)
IDENTITY = ("edition_year", "track", "type")
ORIGIN = ("source_kind", "source_url", "timezone", "precision")


def _unique_events(record):
    """未命名的多轮只有位置序号，顺序变化后无法追踪同一轮。"""
    unique = {}
    for event in record.get("events", []):
        key = tuple(event.get(k) for k in IDENTITY)
        if (not isinstance(key[0], int) or not all(isinstance(v, str) and v for v in key[1:])
                or key[2] == "other" or event.get("unstable_track")):
            continue
        unique[key] = event if key not in unique else None
    return {key: event for key, event in unique.items() if event}


def _value(event):
    day = event.get("date")
    if event.get("precision") == "date":
        return day
    if event.get("precision") == "minute" and event.get("time"):
        return f"{day} {event['time'][:5]}"
    return None


def _valid(value, precision):
    """只接受原时区日历日期或精确到分钟的时刻。"""
    if not isinstance(value, str):
        return False
    try:
        if precision == "minute":
            day, clock = value.split(" ")
            return date.fromisoformat(day).isoformat() == day and time.fromisoformat(clock).isoformat("minutes") == clock
        return precision == "date" and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def update_history(previous, before, after, now, provider_name, prior_official):
    """同一届次、轮次、节点在两次快照里都必须唯一。历史与新快照一并写入。"""
    old = {item["id"]: item for item in before}
    history = {}
    for item in after:
        venue = item["id"]
        prior = previous.get(venue)
        rows = prior[:MAX_CHANGES] if isinstance(prior, list) else []
        previous_events = _unique_events(old.get(venue, {}))
        for key, event in _unique_events(item).items():
            original = previous_events.get(key)
            if not original or any(original.get(k) != event.get(k) for k in ORIGIN):
                continue
            provider = event.get("source_kind")
            if provider == "official":
                # 初次获取官网时，仓库内置日期快照不能当作本地校准记录。
                if venue not in prior_official:
                    continue
                provider = f"official_{venue}"
            if provider != provider_name or not event.get("source_url"):
                continue
            first, last = _value(original), _value(event)
            if first != last and all(_valid(v, event.get("precision")) for v in (first, last)):
                rows.insert(0, {
                    **{k: event.get(k) for k in (*IDENTITY, *ORIGIN)},
                    "before": first, "after": last, "detected_at": now.isoformat(),
                })
        if rows:
            history[venue] = rows[:MAX_CHANGES]
    return history


def attach_history(item, rows, now):
    """只公开仍能核对所属轮次及来源的改期记录，标签与链接取自当前事件。"""
    if not isinstance(rows, list) or not rows:
        return
    events = _unique_events(item)
    changes = []
    for row in rows[:MAX_CHANGES]:
        if not isinstance(row, dict):
            continue
        try:
            event = events.get(tuple(row.get(k) for k in IDENTITY))
            detected = datetime.fromisoformat(row.get("detected_at"))
            age = now - detected
        except (TypeError, ValueError, OverflowError):
            continue
        if (not event or any(row.get(k) != event.get(k) for k in ORIGIN)
                or row.get("before") == row.get("after")
                or not all(_valid(row.get(k), event.get("precision")) for k in ("before", "after"))):
            continue
        changes.append({
            **{k: event.get(k) for k in (*IDENTITY, *ORIGIN, "label_zh", "label_en")},
            "before": row["before"], "after": row["after"], "detected_at": detected.isoformat(),
        })
        if timedelta(0) <= age < RECENT:
            item["recent_date_change"] = True
    if changes:
        item["date_changes"] = changes
