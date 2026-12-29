from __future__ import annotations

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select, text

from app.api.v1 import account, admin, auth, insights, planning, practice, pyq, resources, webhooks, admin_pyq
from app.core.config import settings
from app.core.ratelimit import client_ip, hit
from app.db import Base, SessionLocal, engine, utcnow


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        d = {"ts": self.formatTime(record), "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        for k in ("request_id", "path", "status", "ms", "user_ip"):
            if hasattr(record, k):
                d[k] = getattr(record, k)
        if record.exc_info:
            d["exc"] = self.formatException(record.exc_info)
        return json.dumps(d)


def setup_logging() -> None:
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter() if settings.is_production else logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers = [h]
    root.setLevel(logging.INFO)


log = logging.getLogger("zenith.api")


def recover_stuck_jobs() -> None:
    """Recovery procedure: re-queue resources left mid-pipeline by a crash or restart.

    Without Redis, jobs run in this process's thread pool, so anything mid-pipeline at startup was lost with the
    previous process (for example on a --reload restart) and is re-queued at once. With Celery, other workers may
    still be running it, so only jobs untouched for 30 minutes are re-queued.
    """
    from app.models import Resource
    from app.worker import enqueue_processing

    cutoff = utcnow() if not settings.redis_url else utcnow() - timedelta(minutes=30)
    with SessionLocal() as db:
        stuck = list(db.scalars(select(Resource).where(Resource.status.in_(
            ["uploaded", "queued", "preprocessing", "extracting", "ocr_processing", "structuring", "embedding", "indexing"]),
            Resource.updated_at <= cutoff)))
        for r in stuck:
            r.processing_version += 1
            r.status = "queued"
        db.commit()
        for r in stuck:
            enqueue_processing(r.id, r.processing_version)



def reprocess_unread_images() -> None:
    """Re-read OCR resources automatically when they were processed without an OCR engine (never read) or by an
    older revision of the image pipeline. Digital PDFs and text files are not touched, and nothing is re-read if the
    student has corrected one of its pages."""
    from app.models import DocumentPage, Resource
    from app.services import image_ocr
    from app.services.processing import OCR_PIPELINE_REVISION
    from app.worker import enqueue_processing

    if not any(image_ocr.engines_available().values()):
        return
    with SessionLocal() as db:
        rows = list(db.scalars(select(Resource).where(Resource.ocr_status.in_(["unavailable", "done", "partial"]),
                                                       Resource.status.in_(["completed", "needs_review", "failed"]))))
        todo = [r for r in rows
                if (r.ocr_status == "unavailable" or (r.classification or {}).get("pipeline", 0) < OCR_PIPELINE_REVISION)
                and not db.scalar(select(DocumentPage.id).where(DocumentPage.resource_id == r.id, DocumentPage.original_text.is_not(None)))]
        for r in todo:
            r.processing_version += 1
            r.status, r.status_detail = "queued", "Reading again with the improved image pipeline"
        db.commit()
        for r in todo:
            enqueue_processing(r.id, r.processing_version)
        if todo:
            log.info("re-reading %d image/scanned resources with OCR pipeline revision %d", len(todo), OCR_PIPELINE_REVISION)


def add_missing_columns() -> None:
    """Local SQLite only: add new nullable columns to existing tables (create_all never alters a table). Data is kept."""
    from sqlalchemy import inspect

    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have and col.nullable:
                    conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col.type.compile(engine.dialect)}'))
                    log.info("added column %s.%s", table.name, col.name)


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    import app.models  # noqa: F401  (register tables)

    if settings.is_sqlite:
        Base.metadata.create_all(engine)  # PostgreSQL deployments use Alembic migrations
        add_missing_columns()
    from app.services.taxonomy import sync_to_db

    with SessionLocal() as db:
        sync_to_db(db)
    try:
        from app.services.pyq_catalogue import seed as seed_pyq_catalogue

        with SessionLocal() as db:
            seed_pyq_catalogue(db)  # adds missing catalogue rows only; never overwrites corrections
    except Exception:
        log.exception("PYQ catalogue seeding failed")
    try:
        from app.services.varc_bank import seed as seed_varc

        with SessionLocal() as db:
            seed_varc(db)  # adds new and changed library entries; saved sessions keep their own copy
    except Exception:
        log.exception("VARC library loading failed")
    if settings.environment != "test":
        try:
            recover_stuck_jobs()
            reprocess_unread_images()
        except Exception:
            log.exception("job recovery failed")
    yield


app = FastAPI(title="Zenith API", version="1.0.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json",
              description="Zenith — Your Intelligent CAT Preparation Workspace. Versioned REST API.")

app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type", "X-Zenith-Client", "Authorization"])

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def guard(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    start = time.perf_counter()
    path = request.url.path
    if path.startswith("/api/"):
        # CSRF defence for cookie sessions: unsafe requests must carry a custom header, which
        # browsers only send cross-origin after a CORS preflight that our origin allowlist controls.
        # Provider webhooks are server-to-server and authenticated by their own signature instead.
        if (request.method in UNSAFE and request.headers.get("x-zenith-client") != "web" and not request.headers.get("authorization")
                and not path.startswith("/api/v1/webhooks/")):
            return JSONResponse({"detail": "Missing client header"}, status_code=403)
        if settings.environment != "test" and not hit(f"api:{client_ip(request)}", settings.api_rate_limit, settings.api_rate_window_seconds):
            return JSONResponse({"detail": "Too many requests"}, status_code=429, headers={"Retry-After": str(settings.api_rate_window_seconds)})
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled error", extra={"request_id": rid, "path": path})
        response = JSONResponse({"detail": "Something went wrong on our side. Please try again.", "request_id": rid}, status_code=500)
    response.headers["X-Request-ID"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    if settings.cookie_secure:
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    if path.startswith("/api/") and request.method != "GET" or path.startswith("/api/v1/auth"):
        response.headers.setdefault("Cache-Control", "no-store")
    log.info("%s %s %s", request.method, path, response.status_code,
             extra={"request_id": rid, "path": path, "status": response.status_code, "ms": round((time.perf_counter() - start) * 1000, 1)})
    return response


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    errors = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e.get("loc", []) if x not in ("body", "query", "path"))
        msg = str(e.get("msg", "Invalid value")).removeprefix("Value error, ")
        errors.append({"field": loc, "message": msg})
    first = errors[0] if errors else {"field": "", "message": "Invalid request"}
    return JSONResponse({"detail": f"{first['field']}: {first['message']}" if first["field"] else first["message"], "errors": errors}, status_code=422)


API = "/api/v1"
for r in (auth.router, account.router, resources.router, practice.router, pyq.router, planning.router, insights.router,
          webhooks.router, admin.router, admin_pyq.router):
    app.include_router(r, prefix=API)


@app.get("/api/health", tags=["health"])
def health():
    return {"status": "ok"}


@app.get("/api/health/ready", tags=["health"])
def ready():
    checks: dict = {}
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = f"error: {type(e).__name__}"
    try:
        from app.services.vectors import client

        client().get_collections()
        checks["qdrant"] = "ok"
    except Exception as e:
        checks["qdrant"] = f"error: {type(e).__name__}"
    if settings.redis_url:
        try:
            import redis

            redis.Redis.from_url(settings.redis_url, socket_timeout=2).ping()
            checks["redis"] = "ok"
        except Exception as e:
            checks["redis"] = f"error: {type(e).__name__}"
    from app.services.llm import get_provider

    checks["llm"] = "configured" if get_provider() else "not configured (question templates and the VARC library only)"
    try:
        from app.services.image_ocr import engines_available

        eng = engines_available()
        checks["ocr"] = {"engines": eng, "status": "ok" if any(eng.values()) else "no OCR engine installed"}
    except Exception as e:
        checks["ocr"] = {"status": f"error: {type(e).__name__}"}
    ok = all(v == "ok" for k, v in checks.items() if k in {"database", "qdrant", "redis"})
    return JSONResponse({"status": "ready" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503)


@app.get("/api/v1/config/public", tags=["health"])
def public_config():
    from app.services.llm import get_provider

    return {"support_email": settings.support_email or None, "llm_enabled": get_provider() is not None,
            "require_email_verification": settings.require_email_verification, "max_upload_mb": settings.max_upload_file_bytes // 1024**2,
            "quota_gb": settings.default_storage_quota_bytes / 1024**3}
