"""组装 API、应用生命周期与生产静态页面。

业务查询保留在各功能模块；应用实例持有配置和来源任务执行器。
"""

from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler

from . import db
from .auth.routes import RegistrationLimiter, router as auth
from .cards.ai import router as card_ai, initialize as initialize_card_ai
from .cards.routes import router as cards
from .deadlines.routes import router as deadlines
from .deadlines.service import DeadlineScheduler
from .export.routes import router as exports
from .feed.routes import router as feed
from .library.routes import router as library
from .library.local_papers import initialize as initialize_local_papers
from .papers.routes import router as papers
from .reader import initialize as initialize_reader
from .reader.routes import router as reader
from .reader.translation_routes import router as reader_translations
from .reader import translation_service
from .search.routes import router as search
from .settings import PROJECT_ROOT, Settings, get_settings
from .topics.routes import router as topics
from .sources.routes import router as sources
from .sources.service import initialize as initialize_sources
from .sources.scheduler import Scheduler, initialize as initialize_schedule
from .papers.enrichment import initialize as initialize_enrichment
from .papers.identity import initialize as initialize_identity
from .analysis.routes import router as analysis
from .analysis.service import initialize as initialize_analysis
from .analysis.materials import initialize as initialize_analysis_materials
from .analysis.automatic import initialize as initialize_automatic_analysis, Scheduler as AnalysisScheduler
from .analysis.management import initialize as initialize_analysis_management
from .analysis.management_routes import router as analysis_management
from .chat.routes import router as chat
from .chat.service import initialize as initialize_chat
from .vision.routes import router as vision
from .vision.storage import initialize as initialize_vision


def create_app(settings: Settings | None = None) -> FastAPI:
    """创建应用实例；测试可传入独立 Settings，运行时则读取环境配置。"""
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """启动时初始化数据库与来源状态，关闭时回收来源任务线程。"""
        app.state.settings = settings or get_settings()
        app.state.registration_limiter = RegistrationLimiter()
        db.initialize(app.state.settings)
        initialize_local_papers(app.state.settings.database_path)
        initialize_sources(app.state.settings.database_path)
        initialize_schedule(app.state.settings.database_path)
        initialize_enrichment(app.state.settings.database_path)
        initialize_identity(app.state.settings.database_path)
        initialize_analysis(app.state.settings.database_path)
        initialize_card_ai(app.state.settings.database_path)
        initialize_analysis_materials(app.state.settings.database_path)
        initialize_automatic_analysis(app.state.settings.database_path)
        initialize_analysis_management(app.state.settings)
        initialize_chat(app.state.settings.database_path)
        initialize_vision(app.state.settings.database_path)
        initialize_reader(app.state.settings.database_path)
        translation_service.initialize(app.state.settings.database_path)
        app.state.chat_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='paperloom-chat')
        app.state.translation_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='paperloom-translation')
        app.state.analysis_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='paperloom-analysis')
        app.state.analysis_scheduler = AnalysisScheduler(app)
        app.state.analysis_scheduler.start()
        # 当前部署按单应用进程运行；执行器只负责本进程内的来源任务。
        app.state.source_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="paperloom-sources")
        app.state.source_scheduler = Scheduler(app)
        app.state.source_scheduler.start()
        # 会期独立按日校准，列表请求只读本地快照；与论文采集开关互不影响。
        app.state.deadline_scheduler = DeadlineScheduler(app.state.settings.database_path)
        app.state.deadline_scheduler.start()
        try:
            yield
        finally:
            app.state.deadline_scheduler.stop()
            app.state.analysis_scheduler.stop()
            app.state.source_scheduler.stop()
            app.state.source_executor.shutdown(wait=True, cancel_futures=True)
            app.state.analysis_executor.shutdown(wait=True, cancel_futures=True)
            app.state.chat_executor.shutdown(wait=True, cancel_futures=True)
            app.state.translation_executor.shutdown(wait=True, cancel_futures=True)
            translation_service.interrupt(app.state.settings.database_path)

    app = FastAPI(title="Paperloom API", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def safe_management_validation(request: Request, exc: RequestValidationError):
        if request.url.path in {"/api/v1/auth/login", "/api/v1/auth/register"}:
            code = "invalid_registration_request" if request.url.path.endswith("/register") else "invalid_credentials"
            return JSONResponse({"detail": {"code": code, "message": "Invalid account request."}}, status_code=422)
        if request.url.path.startswith("/api/v1/cards"):
            if request.url.path.endswith("/assist"):
                return JSONResponse({"detail": {"code": "invalid_card_request", "message": "Invalid request."}}, status_code=422)
            code = "invalid_card_tags" if request.url.path.endswith("/preferences") else "invalid_card"
            return JSONResponse({"detail": {"code": code, "message": "Invalid card request."}}, status_code=422)
        if request.url.path.startswith("/api/v1/library/local"):
            return JSONResponse({"detail": {"code": "invalid_local_upload", "message": "Invalid local paper request."}}, status_code=422)
        if request.url.path.startswith(("/api/v1/reader/", "/api/v1/reader-translations/")):
            return JSONResponse({"detail": {"code": "invalid_reader_request", "message": "Invalid reader request."}}, status_code=422)
        if request.url.path.startswith(('/api/v1/chat', '/api/v1/vision')):
            return JSONResponse({'detail': {'code': 'invalid_chat_request',
                                           'message': 'Invalid chat request.'}}, status_code=422)
        if request.url.path.startswith('/api/v1/analysis/manage'):
            return JSONResponse({'detail': {'code': 'invalid_management_request',
                                           'message': 'Invalid analysis management request.'}}, status_code=422)
        return await request_validation_exception_handler(request, exc)

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):
        """校验携带 Origin 的写请求，并给 API 响应设置禁止缓存等头部。"""
        # 没有 Origin 的非浏览器客户端仍可调用；需登录接口继续独立验证会话。
        origin = request.headers.get("origin")
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and origin:
            own_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
            if origin.rstrip("/") != own_origin and origin.rstrip("/") not in request.app.state.settings.allowed_origins:
                return JSONResponse({"detail": {"code": "origin_not_allowed", "message": "Cross-origin writes are not enabled."}}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    for router in (auth, card_ai, cards, papers, feed, search, library, reader, reader_translations, topics, deadlines, exports, sources, analysis_management, analysis, chat, vision):
        app.include_router(router, prefix="/api/v1")

    # 供容器和运维检查进程响应；来源服务状态由独立接口提供。
    @app.get("/api/v1/health", tags=["health"])
    def health(request: Request):
        return {"status": "ok", "version": "0.1.0", "mode": "demo",
                "registration_open": request.app.state.settings.registration_open}

    frontend = PROJECT_ROOT / "frontend" / "dist"
    if (frontend / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

    # 提供生产静态文件及前端深链接回退；未知 API 保持真正的 404。
    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": {"code": "not_found", "message": "API route not found."}}, status_code=404)
        # 先解析规范路径再检查所属目录，URL 无法借路径穿越读取应用配置。
        candidate = (frontend / path).resolve()
        if candidate.is_relative_to(frontend.resolve()) and candidate.is_file():
            return FileResponse(candidate)
        if (frontend / "index.html").is_file():
            return FileResponse(frontend / "index.html")
        return JSONResponse({"name": "Paperloom", "api": "/docs", "message": "Build the frontend or run the frontend development server."})

    return app


app = create_app()
