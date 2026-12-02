import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/deadlines", tags=["deadlines"])


@router.get("")
def deadlines():
    items = json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    for venue in items:
        for event in venue["events"]:
            if event.get("utc"):
                instant = datetime.fromisoformat(event["utc"].replace("Z", "+00:00"))
                event["status"] = "expired" if instant < now else "upcoming"
            else:
                local_today = (now - timedelta(hours=12) if "AoE" in (event.get("timezone") or "") else now).date().isoformat()
                event["status"] = "expired" if event["date"] < local_today else "date_only"
    return {"items": items, "demo": False, "status": "official_dates_snapshot", "verified_at": "2026-12-02T13:06:13Z"}
