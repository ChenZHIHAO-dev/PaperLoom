"""读取会期快照，并在请求时计算事件的过期状态。

目录文件保留投稿轨道、时区和日期精度；此接口不会在线更新会议官网数据。
"""

import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/deadlines", tags=["deadlines"])


# 每次读取快照并计算状态，保留原来的时间精度和官方来源字段。
@router.get("")
def deadlines():
    items = json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    for venue in items:
        for event in venue["events"]:
            # 已公布具体时刻的事件按 UTC 瞬时比较，日期精度事件走下面分支。
            if event.get("utc"):
                instant = datetime.fromisoformat(event["utc"].replace("Z", "+00:00"))
                event["status"] = "expired" if instant < now else "upcoming"
            else:
                # AoE 是 UTC-12；未提供时刻时只判断日期，不补造截止钟点。
                # 其他日期型记录以 UTC 当日比较，原时区缺失状态仍保留。
                local_today = (now - timedelta(hours=12) if "AoE" in (event.get("timezone") or "") else now).date().isoformat()
                event["status"] = "expired" if event["date"] < local_today else "date_only"
    return {"items": items, "demo": False, "status": "official_dates_snapshot", "verified_at": "2026-12-02T13:06:13Z"}
