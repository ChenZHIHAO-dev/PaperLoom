from fastapi import APIRouter, Depends, HTTPException, Request

from ..auth.dependencies import optional_user, require_user
from .service import begin_refresh, get_status

router = APIRouter(prefix="/sources", tags=["sources"])


@router.get("/status")
def status(request: Request, user: dict | None = Depends(optional_user)):
    return get_status(request.app.state.settings.database_path, bool(user and user["role"] == "admin"))


@router.post("/refresh", status_code=202)
def refresh(request: Request, force: bool = False, user: dict = Depends(require_user)):
    if user["role"] != "admin":
        raise HTTPException(403, detail={"code": "admin_required", "message": "Only administrators can refresh sources."})
    return begin_refresh(request.app, force)
