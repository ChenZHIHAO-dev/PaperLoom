import json

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ..auth.dependencies import require_user
from ..db import connect

TOPICS = [
    {"id": "inference", "label_zh": "高效推理", "label_en": "Efficient inference"},
    {"id": "moe", "label_zh": "混合专家", "label_en": "Mixture of experts"},
    {"id": "systems", "label_zh": "系统与服务", "label_en": "Systems & serving"},
    {"id": "reasoning", "label_zh": "推理与 RL", "label_en": "Reasoning & RL"},
    {"id": "quantization", "label_zh": "模型量化", "label_en": "Quantization"},
    {"id": "architecture", "label_zh": "模型架构", "label_en": "Architecture"},
]
router = APIRouter(prefix="/topics", tags=["topics"])


class PreferencesInput(BaseModel):
    topics: list[str]


@router.get("")
def topics():
    return TOPICS


@router.get("/preferences")
def preferences(request: Request, user: dict = Depends(require_user)):
    with connect(request.app.state.settings.database_path) as db:
        row = db.execute("SELECT topics FROM preferences WHERE user_id=?", (user["id"],)).fetchone()
    return {"topics": json.loads(row["topics"]) if row else []}


@router.put("/preferences")
def update_preferences(body: PreferencesInput, request: Request, user: dict = Depends(require_user)):
    known = {topic["id"] for topic in TOPICS}
    selected = sorted(set(body.topics) & known)
    with connect(request.app.state.settings.database_path) as db:
        db.execute("INSERT INTO preferences VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET topics=excluded.topics", (user["id"], json.dumps(selected)))
    return {"topics": selected}
