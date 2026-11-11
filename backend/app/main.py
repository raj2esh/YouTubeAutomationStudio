from __future__ import annotations

import logging
import logging.handlers
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import dependencies, models  # noqa: F401
from .api.routes import activity, approvals, dashboard, health, metadata, oauth, schedule, settings, uploads, videos
from .config import ROOT, get_settings
from .database import SessionLocal
from .errors import AppError
from .security.encryption import KeyMissingError
from .services import recovery_service, settings_service
from .workers.scheduler_worker import SchedulerWorker
from .workers.upload_worker import UploadWorker

log = logging.getLogger("studio")


def setup_logging() -> None:
    s = get_settings()
    h = logging.handlers.RotatingFileHandler(s.logs_dir / "studio.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger(); root.setLevel(logging.INFO)
    if not any(isinstance(x, logging.handlers.RotatingFileHandler) for x in root.handlers): root.addHandler(h)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def create_app(*, start_workers: bool | None = None, gateway_factory=None) -> FastAPI:
    s = get_settings(); setup_logging()
    workers: list = []
    run_workers = s.enable_workers if start_workers is None else start_workers

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with SessionLocal() as db:
            try: settings_service.ensure_key(db)
            except KeyMissingError: log.error("Encryption key missing while encrypted data exists; reconnect YouTube after restoring or replacing the key.")
            n = recovery_service.recover(db)
            if n: log.info("recovered %d interrupted upload(s)", n)
        if run_workers:
            w = UploadWorker(gateway_factory) if gateway_factory else UploadWorker()
            sw = SchedulerWorker(); w.start(); sw.start(); workers.extend([w, sw])
        yield
        for w in workers: w.stop()

    app = FastAPI(title=s.app_name, version="1.0.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=s.frontend_origins, allow_credentials=False, allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type", "X-Studio-Token"])

    allowed_hosts = {"127.0.0.1", "localhost", "testserver"}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").split(":")[0]
        if host not in allowed_hosts:                                           # DNS-rebinding protection
            return JSONResponse({"error": {"message": "Host not allowed.", "category": "auth", "code": "bad_host"}}, status_code=400)
        origin = request.headers.get("origin")
        if origin and request.method not in ("GET", "HEAD", "OPTIONS") and origin not in s.frontend_origins:
            return JSONResponse({"error": {"message": "Origin not allowed.", "category": "auth", "code": "bad_origin"}}, status_code=403)
        cl = request.headers.get("content-length")
        ctype = request.headers.get("content-type", "")
        if cl and cl.isdigit() and int(cl) > s.max_request_bytes and not ctype.startswith("multipart/form-data"):
            return JSONResponse({"error": {"message": "Request body too large.", "category": "validation", "code": "too_large"}}, status_code=413)
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff"); resp.headers.setdefault("Referrer-Policy", "no-referrer")
        return resp

    @app.exception_handler(AppError)
    async def app_error(_: Request, e: AppError):
        return JSONResponse({"error": e.to_dict()}, status_code=e.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, e: RequestValidationError):
        fields = [{"field": ".".join(str(x) for x in err["loc"][1:]), "message": err["msg"]} for err in e.errors()]
        err = AppError("Some fields are invalid.", "validation", "validation_error", 422, False, "Review the highlighted fields.", details={"fields": fields})
        return JSONResponse({"error": err.to_dict()}, status_code=422)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, e: Exception):
        log.exception("unhandled error")                                         # stack trace stays in the local log only
        err = AppError("Something went wrong. Details were written to the local log.", "internal", "internal_error", 500, False, "Check storage/logs/studio.log.")
        return JSONResponse({"error": err.to_dict()}, status_code=500)

    api = APIRouter(prefix="/api/v1")

    @api.get("/session")
    def session() -> dict:
        return {"token": dependencies.SESSION_TOKEN, "app": s.app_name}

    for r in (health.router, videos.router, metadata.router, approvals.router, uploads.router, schedule.router, oauth.router, oauth.yt_router, settings.router, activity.router, dashboard.router):
        api.include_router(r)
    app.include_router(api)

    dist = ROOT / "frontend" / "dist"
    if dist.is_dir():                                                            # production: serve the built UI from the same origin
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            f = (dist / path).resolve()
            if path and f.is_file() and str(f).startswith(str(dist.resolve())): return FileResponse(f)
            return FileResponse(dist / "index.html")
    return app


app = create_app()
