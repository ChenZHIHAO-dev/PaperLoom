from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .auth.routes import router as auth
from .deadlines.routes import router as deadlines
from .export.routes import router as exports
from .feed.routes import router as feed
from .library.routes import router as library
from .papers.routes import router as papers
from .search.routes import router as search
from .settings import PROJECT_ROOT, Settings, get_settings
from .topics.routes import router as topics
from .sources.routes import router as sources
from .sources.service import initialize as initialize_sources


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings or get_settings()
        db.initialize(app.state.settings)
        initialize_sources(app.state.settings.database_path)
        app.state.source_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="paperloom-sources")
        try:
            yield
        finally:
            app.state.source_executor.shutdown(wait=True, cancel_futures=True)

    app = FastAPI(title="Paperloom API", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):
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

    for router in (auth, papers, feed, search, library, topics, deadlines, exports, sources):
        app.include_router(router, prefix="/api/v1")

    @app.get("/api/v1/health", tags=["health"])
    def health():
        return {"status": "ok", "version": "0.1.0", "mode": "demo", "registration_open": False}

    frontend = PROJECT_ROOT / "frontend" / "dist"
    if (frontend / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": {"code": "not_found", "message": "API route not found."}}, status_code=404)
        candidate = (frontend / path).resolve()
        if candidate.is_relative_to(frontend.resolve()) and candidate.is_file():
            return FileResponse(candidate)
        if (frontend / "index.html").is_file():
            return FileResponse(frontend / "index.html")
        return JSONResponse({"name": "Paperloom", "api": "/docs", "message": "Build the frontend or run the frontend development server."})

    return app


app = create_app()
