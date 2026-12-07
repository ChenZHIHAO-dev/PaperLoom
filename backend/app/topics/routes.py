"""提供主题标签及账户级主题偏好。

当前网页兴趣选择仍保存在浏览器；本模块的账户偏好 API 尚未被该页面接入。
"""

import json

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ..auth.dependencies import require_user
from ..db import connect

from .catalog import TOPICS, public_topic_ids

router = APIRouter(prefix="/topics", tags=["topics"])


# 输入为主题 ID 列表，写入前会去重并移除未知 ID。
class PreferencesInput(BaseModel):
    topics: list[str]


# 返回前后端约定的稳定主题 ID 和双语标签。
@router.get("")
def topics():
    return TOPICS


# 读取当前账户在数据库中的主题设置。
@router.get("/preferences")
def preferences(request: Request, user: dict = Depends(require_user)):
    with connect(request.app.state.settings.database_path) as db:
        row = db.execute("SELECT topics FROM preferences WHERE user_id=?", (user["id"],)).fetchone()
    return {"topics": public_topic_ids(json.loads(row["topics"])) if row else []}


# 按当前账户覆盖主题集合，返回规范化后的 ID 列表。
@router.put("/preferences")
def update_preferences(body: PreferencesInput, request: Request, user: dict = Depends(require_user)):
    selected = public_topic_ids(body.topics)
    with connect(request.app.state.settings.database_path) as db:
        db.execute("INSERT INTO preferences VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET topics=excluded.topics", (user["id"], json.dumps(selected)))
    return {"topics": selected}
