"""FastAPI application assembly, lifespan management, and SPA static hosting."""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import benchmarks, ingest, items, sources, system
from app.config import ALLOWED_ORIGINS, Settings
from app.connectors import http_client
from app.db import Database
from app.fetch import FetchService
from app.ingest import InboxWatcher, IngestUnavailable, MuseParseError
from app.pipeline.ai import AIClient
from app.scheduler import Scheduler


def _resolve_static(dist: Path, relative: str) -> Path | None:
    if not relative or relative.startswith("api/") or relative == "api":
        return None
    root = dist.resolve()
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def create_app(settings: Settings | None = None, *, enable_scheduler: bool = True) -> FastAPI:
    cfg = settings or Settings.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database(cfg)
        db.initialize()
        async with http_client() as client:
            fetch = FetchService(db, client)
            watcher = InboxWatcher(db)
            scheduler = Scheduler(fetch, watcher)
            app.state.settings = cfg
            app.state.db = db
            app.state.client = client
            app.state.fetch = fetch
            app.state.watcher = watcher
            app.state.ai = AIClient(db, client)
            app.state.scheduler = scheduler
            if enable_scheduler:
                scheduler.start()
            try:
                yield
            finally:
                await scheduler.stop()
                await fetch.close()

    app = FastAPI(
        title="Daily Trend Workbench",
        description="Local daily trend aggregator & research workbench with Muse X ingest.",
        version="0.1.0",
        lifespan=lifespan,
    )

    local_origins = list(
        dict.fromkeys(
            [
                *ALLOWED_ORIGINS,
                f"http://{cfg.host}:{cfg.port}",
                f"http://localhost:{cfg.port}",
                f"http://127.0.0.1:{cfg.port}",
            ]
        )
    )
    allowed_origin_set = set(local_origins)
    mutating_methods = {"POST", "PATCH", "PUT", "DELETE"}

    @app.middleware("http")
    async def origin_csrf_guard(request: Request, call_next):
        if request.method in mutating_methods and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            sec_fetch_site = request.headers.get("sec-fetch-site")
            if origin is not None and origin not in allowed_origin_set:
                return JSONResponse(status_code=403, content={"detail": "Blocked cross-origin request"})
            if (origin is not None or sec_fetch_site is not None) and (
                request.headers.get("x-workbench-client") != "web"
            ):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Missing required X-Workbench-Client header"},
                )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=local_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Never echo raw `input` or `ctx` values back in 422 responses (prevents credential echo).
        sanitized = [
            {
                "loc": err.get("loc", []),
                "msg": err.get("msg", "Invalid value"),
                "type": err.get("type", "value_error"),
            }
            for err in exc.errors()
        ]
        summary = sanitized[0]["msg"] if sanitized else "Validation error"
        return JSONResponse(status_code=422, content={"detail": summary, "errors": sanitized})

    @app.exception_handler(MuseParseError)
    async def handle_muse_parse(_request: Request, exc: MuseParseError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(IngestUnavailable)
    async def handle_ingest_unavailable(_request: Request, exc: IngestUnavailable) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    app.include_router(system.router)
    app.include_router(items.router)
    app.include_router(sources.router)
    app.include_router(ingest.router)
    app.include_router(benchmarks.router)

    dist = cfg.dist
    assets_dir = dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        index_html = dist / "index.html"
        if not index_html.is_file():
            return JSONResponse(
                {
                    "service": "Daily Trend Workbench API",
                    "status": "ok",
                    "frontend_built": False,
                    "hint": "Run `npm run build` in frontend/ or start Vite dev server on :5173",
                }
            )
        static_file = _resolve_static(dist, full_path)
        if static_file is not None:
            return FileResponse(static_file)
        return FileResponse(index_html)

    return app
