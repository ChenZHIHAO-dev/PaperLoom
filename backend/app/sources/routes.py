"""来源状态和管理员刷新入口，实际获取与持久任务交给 service。"""

from fastapi import APIRouter, Depends, HTTPException, Request

from ..auth.dependencies import optional_user, require_user
from .service import begin_refresh, get_status

router = APIRouter(prefix="/sources", tags=["sources"])


# 访客可查看来源结果，登录后的角色决定是否提供刷新权限标志。
@router.get("/status")
def status(request: Request, user: dict | None = Depends(optional_user)):
    return get_status(request.app.state.settings.database_path, bool(user and user["role"] == "admin"))


# 管理员才可启动刷新；返回任务信息后由后台线程执行网络请求。
@router.post("/refresh", status_code=202)
def refresh(request: Request, force: bool = False, user: dict = Depends(require_user)):
    if user["role"] != "admin":
        raise HTTPException(403, detail={"code": "admin_required", "message": "Only administrators can refresh sources."})
    return begin_refresh(request.app, force)
