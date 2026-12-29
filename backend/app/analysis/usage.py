"""仅汇总当前用户的实际请求与已记录 token，不返回材料或提供商报文。

新全文任务以逐次 attempt 为准，避免再次叠加最终缓存中的汇总用量。
没有 attempt 的历史任务才读取结果用量；缺失值保留未知，不补算费用。
"""

import json
from datetime import date, datetime, timezone

from fastapi import HTTPException

from ..db import connect
from . import ownership


SCOPES = {"all", "personal", "private", "chat", "translation"}
ACTUAL_STATUSES = {"started", "running", "completed", "failed", "interrupted"}
SAFE_STATUSES = ACTUAL_STATUSES | {"queued", "budget_wait", "preparing", "cancelled", "released", "superseded"}


def _error():
    raise HTTPException(400, detail={"code": "invalid_management_request",
                                     "message": "The analysis management request could not be completed."})


def _json(value):
    if isinstance(value, dict):
        return value
    if not isinstance(value, str):
        return {}
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _number(value):
    # bool is an int subclass but is not a provider token count.
    return value if type(value) is int and value >= 0 else None


def _tokens(value):
    usage = _json(value)
    incoming = _number(usage.get("input_tokens", usage.get("prompt_tokens")))
    outgoing = _number(usage.get("output_tokens", usage.get("completion_tokens")))
    reported_total = _number(usage.get("total_tokens"))
    total = (incoming or 0) + (outgoing or 0) if incoming is not None or outgoing is not None else reported_total
    return {"input_tokens": incoming, "output_tokens": outgoing, "total_tokens": total,
            "usage_known": incoming is not None and outgoing is not None}


def _day(value):
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return moment.replace(tzinfo=moment.tzinfo or timezone.utc).astimezone(timezone.utc).date().isoformat()
    except ValueError:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            return None


def _date(value):
    if value is None or value == "":
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    if not isinstance(value, str):
        _error()
    try:
        parsed = date.fromisoformat(value).isoformat()
        if parsed != value:
            _error()
        return parsed
    except ValueError:
        _error()


def _exists(db, table):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def _ledger(db, scope, job_id):
    if not _exists(db, "analysis_call_reservations"):
        return []
    owner = "private" if scope == "private" else "public"
    return [dict(row) for row in db.execute("""SELECT id,part_id,day,status,created_at
        FROM analysis_call_reservations WHERE owner_type=? AND job_id=?
        ORDER BY created_at,id""", (owner, job_id))]


def _usage_from_job(row):
    if "_usage" in row:
        return _json(row["_usage"])
    return _json(row.get("result")).get("usage") or {}


def _job_calls(db, scope, job_row):
    """Return safe per-call records; an existing attempt table wins over totals."""
    row = dict(job_row)
    if scope != "private" and _exists(db, "paper_analysis_attempts"):
        records = db.execute("""SELECT part_index,attempt_index,request,response,status,created_at,updated_at
            FROM paper_analysis_attempts WHERE job_id=?
            ORDER BY created_at,part_index,attempt_index""", (row["id"],)).fetchall()
        if records:
            calls = []
            for record in records:
                request, response = _json(record["request"]), _json(record["response"])
                if (record["status"] not in ACTUAL_STATUSES or request.get("no_network") is True
                        or response.get("reused_no_network") is True or response.get("usage_origin") == "reused_no_network"):
                    continue
                calls.append({"status": record["status"], "created_at": record["created_at"],
                              "updated_at": record["updated_at"], "day": _day(record["created_at"]),
                              "part_index": record["part_index"], "attempt_index": record["attempt_index"],
                              **_tokens(response.get("usage"))})
            # Even an all-seed/not-sent set must not fall back to the final job
            # cache or a migrated seed ledger and manufacture a new charge.
            return calls
    ledger = [item for item in _ledger(db, scope, row["id"]) if item["status"] in ACTUAL_STATUSES]
    if not ledger:
        return []
    tokens = _tokens(_usage_from_job(row))
    calls = []
    for index, item in enumerate(ledger):
        # A historical aggregate cannot be allocated to individual requests.
        # Keep its total once on the last record and flag other records unknown.
        measured = tokens if index == len(ledger) - 1 else _tokens(None)
        calls.append({"status": item["status"], "created_at": item["created_at"],
                      "updated_at": row.get("updated_at") or item["created_at"],
                      "day": _day(item["created_at"]) or item["day"],
                      "part_index": index, "attempt_index": 0, **measured})
    return calls


def for_job(db, scope, job_row):
    """Nullable row totals distinguish no recorded usage from measured zero."""
    calls = _job_calls(db, scope, job_row)
    result = {}
    for key in ("input_tokens", "output_tokens", "total_tokens"):
        known = [row[key] for row in calls if row[key] is not None]
        result[key] = sum(known) if known else None
    result["usage_known"] = bool(calls) and all(row["usage_known"] for row in calls)
    return result


def attempts(db, scope, job_row):
    """No request text, response, model reasoning, endpoint or user secret exits."""
    return [{"index": index, "status": row["status"] if row["status"] in SAFE_STATUSES else "unknown",
             "created_at": row["created_at"], "updated_at": row["updated_at"],
             "input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"],
             "total_tokens": row["total_tokens"], "usage_known": row["usage_known"]}
            for index, row in enumerate(_job_calls(db, scope, job_row))]


def _jobs(db, user_id, scope):
    """Select safe model/usage fields instead of loading stored full documents."""
    result = []
    if scope in {"all", "personal"} and _exists(db, "analysis_job_owners"):
        rows = db.execute("""SELECT j.id,j.status,j.created_at,j.updated_at,
            CASE WHEN json_valid(j.data) THEN json_extract(j.data,'$.model') END AS _model,
            CASE WHEN json_valid(j.result) THEN json_extract(j.result,'$.usage') END AS _usage
            FROM paper_analysis_jobs j JOIN analysis_job_owners o ON o.job_id=j.id
            WHERE o.user_id=? ORDER BY j.created_at,j.id""", (user_id,)).fetchall()
        result.extend(("personal", dict(row)) for row in rows)
    if scope in {"all", "private"} and _exists(db, "analysis_jobs"):
        rows = db.execute("""SELECT id,status,created_at,updated_at,
            CASE WHEN json_valid(data) THEN json_extract(data,'$.model') END AS _model,
            CASE WHEN json_valid(result) THEN json_extract(result,'$.usage') END AS _usage
            FROM analysis_jobs WHERE user_id=? ORDER BY created_at,id""", (user_id,)).fetchall()
        result.extend(("private", dict(row)) for row in rows)
    return result


def _empty():
    return {"requests": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
            "usage_known_requests": 0, "usage_unknown_requests": 0}


def _add(target, call):
    target["requests"] += 1
    target["usage_known_requests" if call["usage_known"] else "usage_unknown_requests"] += 1
    for key in ("input_tokens", "output_tokens", "total_tokens"):
        if call[key] is not None:
            target[key] += call[key]


def _model(row):
    value = row.get("_model")
    return value if isinstance(value, str) and value and len(value) <= 256 and not any(ord(c) < 32 for c in value) else "unknown"


def _included(day, start, end):
    if day is None:
        return start is None and end is None
    return (start is None or day >= start) and (end is None or day <= end)


def _non_network_slots(db, job_id):
    if not _exists(db, "paper_analysis_attempts"):
        return set()
    slots = set()
    for row in db.execute("SELECT attempt_index,request,response FROM paper_analysis_attempts WHERE job_id=?", (job_id,)):
        request, response = _json(row["request"]), _json(row["response"])
        if (request.get("no_network") is True or response.get("reused_no_network") is True
                or response.get("usage_origin") == "reused_no_network"):
            slots.add(str(row["attempt_index"]))
    return slots


def summary(base, user_id, scope="all", date_from=None, date_to=None):
    """Aggregate this owner's actual records, with explicit incomplete coverage."""
    if type(user_id) is not int or user_id < 1 or scope not in SCOPES:
        _error()
    start, end = _date(date_from), _date(date_to)
    if start and end and start > end:
        _error()
    total, daily, models = _empty(), {}, {}
    with connect(base.database_path) as db:
        jobs = _jobs(db, user_id, scope)
        allowed = {("private" if kind == "private" else "public", row["id"]) for kind, row in jobs}
        if _exists(db, "analysis_managed_tasks"):
            for control in db.execute("SELECT id,scope FROM analysis_managed_tasks WHERE user_id=? AND action<>'cancel'", (user_id,)):
                if scope == "all" or control["scope"] == scope:
                    allowed.add(("private" if control["scope"] == "private" else "public", control["id"]))
        for kind, job in jobs:
            model = _model(job)
            for call in _job_calls(db, kind, job):
                if not _included(call["day"], start, end):
                    continue
                _add(total, call)
                _add(daily.setdefault(call["day"] or "unknown", _empty()), call)
                _add(models.setdefault(model, _empty()), call)
        for owner_type, table in (('chat', 'chat_turns'), ('translation', 'reader_translation_jobs'), ('card', 'card_draft_calls')):
            if scope not in {'all', owner_type} or not _exists(db, table):
                continue
            calls = db.execute(f"""SELECT t.id,t.model,t.usage,c.day,c.status,c.id AS call_id
                FROM {table} t JOIN analysis_call_reservations c ON c.owner_type=? AND c.job_id=t.id
                WHERE t.user_id=? ORDER BY c.created_at,c.id""", (owner_type, user_id)).fetchall()
            # Keep stored aggregate usage once even if a historical job has more
            # than one real ledger entry; released/unsent entries never get it.
            last_actual = {row['id']: row['call_id'] for row in calls if row['status'] in ACTUAL_STATUSES}
            for row in calls:
                allowed.add((owner_type, row['id']))
                if row['status'] not in ACTUAL_STATUSES or not _included(row['day'], start, end):
                    continue
                call = _tokens(row['usage'] if last_actual[row['id']] == row['call_id'] else None)
                _add(total, call)
                _add(daily.setdefault(row['day'], _empty()), call)
                _add(models.setdefault(row['model'], _empty()), call)
        reserved = 0
        for row in ownership.reservations(db, user_id):
            if ((row["owner_type"], row["job_id"]) in allowed and row["status"] == "reserved"
                    and _included(row["day"], start, end)):
                if row["owner_type"] == "public" and row["part_id"] in _non_network_slots(db, row["job_id"]):
                    continue
                reserved += 1
    return {"scope": scope, "date_from": start, "date_to": end, "timezone": "UTC",
            **total, "reserved_requests": reserved,
            "daily": [{"day": day, **counts} for day, counts in sorted(daily.items(), reverse=True)],
            "models": [{"model": model, **counts} for model, counts in sorted(models.items(), key=lambda item: (-item[1]["requests"], item[0]))]}
