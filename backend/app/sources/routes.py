"""来源状态和管理员刷新入口，实际获取与持久任务交给 service。"""

from fastapi import APIRouter, Depends, HTTPException, Request

from ..auth.dependencies import optional_user, require_user
from .service import begin_refresh, get_status
from .config import IngestionConfig
from .ingestion import get_job, resume
from .scheduler import ScheduleConfig, ScheduleToggle, get_schedule, save_schedule, toggle_schedule, dispatch
from ..papers.publication_schedule import RetryInterval, VerificationToggle

router = APIRouter(prefix="/sources", tags=["sources"])


def require_admin(user: dict = Depends(require_user)):
    if user["role"] != "admin":
        raise HTTPException(403, detail={"code": "admin_required", "message": "Only administrators can configure collection."})
    return user


@router.get("/schedule")
def schedule(request: Request, user: dict = Depends(require_admin)):
    return get_schedule(request.app.state.settings.database_path)


@router.put("/schedule")
def update_schedule(value: ScheduleConfig, request: Request, user: dict = Depends(require_admin)):
    return save_schedule(request.app.state.settings.database_path, value)


@router.patch("/schedule")
def set_schedule_enabled(value: ScheduleToggle, request: Request, user: dict = Depends(require_admin)):
    return toggle_schedule(request.app.state.settings.database_path, value.enabled)


@router.post("/schedule/run", status_code=202)
def run_schedule(request: Request, user: dict = Depends(require_admin)):
    result = dispatch(request.app, force=True)
    if result is None:
        raise HTTPException(409, detail={"code": "schedule_running", "message": "The scheduled cycle is already running."})
    return result


@router.get("/publications/status")
def publication_status(request: Request, user: dict = Depends(require_admin)):
    from ..papers.enrichment import get_enrichment_status
    return get_enrichment_status(request.app.state.settings.database_path)


@router.get("/publications/schedule")
def publication_schedule(request: Request, user: dict = Depends(require_admin)):
    from ..papers.enrichment import get_enrichment_status
    return get_enrichment_status(request.app.state.settings.database_path)['schedule']


@router.put("/publications/schedule")
def update_publication_interval(value: RetryInterval, request: Request, user: dict = Depends(require_admin)):
    from ..papers.publication_schedule import save_interval
    save_interval(request.app.state.settings.database_path, value.retry_interval_days)
    return publication_schedule(request, user)


@router.patch("/publications/schedule")
def set_publication_enabled(value: VerificationToggle, request: Request, user: dict = Depends(require_admin)):
    from ..papers.publication_schedule import toggle
    toggle(request.app.state.settings.database_path, value.enabled)
    return publication_schedule(request, user)


@router.post("/publications/refresh", status_code=202)
def publication_refresh(request: Request, user: dict = Depends(require_admin)):
    from ..papers.enrichment import enrich_catalog, get_enrichment_status
    path = request.app.state.settings.database_path
    if get_enrichment_status(path).get("running"):
        return {"status": "running"}
    future = getattr(request.app.state, "publication_future", None)
    if future is not None and not future.done():
        return {"status": "queued"}
    request.app.state.publication_future = request.app.state.source_executor.submit(enrich_catalog, path, limit=25)
    return {"status": "queued"}


# 访客可查看来源结果，登录后的角色决定是否提供刷新权限标志。
@router.get("/status")
def status(request: Request, user: dict | None = Depends(optional_user)):
    return get_status(request.app.state.settings.database_path, bool(user and user["role"] == "admin"))


# 管理员才可启动刷新；返回任务信息后由后台线程执行网络请求。
@router.post("/refresh", status_code=202)
def refresh(request: Request, config: IngestionConfig | None = None, force: bool = False, user: dict = Depends(require_user)):
    if user["role"] != "admin":
        raise HTTPException(403, detail={"code": "admin_required", "message": "Only administrators can refresh sources."})
    return begin_refresh(request.app, force, config)


@router.get("/jobs/{job_id}")
def job_detail(job_id: str, request: Request, user: dict = Depends(require_user)):
    """管理员可读取完整任务配置、累计统计和已提交断点。"""
    if user["role"] != "admin":
        raise HTTPException(403, detail={"code": "admin_required", "message": "Only administrators can inspect source jobs."})
    return get_job(request.app.state.settings.database_path, job_id)


@router.post("/jobs/{job_id}/resume", status_code=202)
def resume_job(job_id: str, request: Request, user: dict = Depends(require_user)):
    """续跑原任务及冻结范围，每次仍受原配置的候选／旧分页预算限制。"""
    if user["role"] != "admin":
        raise HTTPException(403, detail={"code": "admin_required", "message": "Only administrators can resume source jobs."})
    return resume(request.app, job_id)
