"""FastAPI application entrypoint with security headers, CORS, rate limiting & health checks."""

from __future__ import annotations

import os
import re
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import logger, redact_sensitive
from app.core.rate_limit import limit_api
from app.core.security import decode_access_token
from app.db import session as db_session
from app.services.audit_service import record_security_audit
from app.services.storage import EvidenceStorageService


_URI_CRED_RE = re.compile(r"[a-zA-Z0-9+.-]+://[^\s'\"]+")


def _log_unhandled_exception(request: Request, exc: Exception) -> None:
    """Log safe error diagnostics (plus SQLSTATE/pgcode for DB errors) without secrets or SQL params."""
    if isinstance(exc, DBAPIError):
        orig = exc.orig
        sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
        raw_diag = str(orig).splitlines()[0] if orig is not None else type(exc).__name__
        clean_diag = redact_sensitive(_URI_CRED_RE.sub("[REDACTED_URI]", raw_diag))[:300]
        logger.error(
            "Unhandled DB exception on %s %s: %s sqlstate=%s diag=%s",
            request.method,
            request.url.path,
            type(exc).__name__,
            sqlstate or "unknown",
            clean_diag,
        )
        return
    logger.error("Unhandled server exception on %s %s: %s", request.method, request.url.path, type(exc).__name__)


def _check_database_schema(engine) -> str:
    """Inspect whether core EvidenceTrace tables exist without altering existing database state."""
    dialect = engine.dialect.name
    if dialect == "postgresql":
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT to_regclass('public.users') IS NOT NULL, "
                    "to_regclass('public.auth_tokens') IS NOT NULL, "
                    "to_regclass('public.encrypted_objects') IS NOT NULL"
                )
            ).fetchone()
        return "ready" if (row and all(row)) else "migrations_pending"
    return "ready"


def _log_postgres_schema_async(engine) -> None:
    try:
        schema_state = _check_database_schema(engine)
        if schema_state != "ready":
            logger.error(
                "PostgreSQL database schema is incomplete (status=%s). Run backend/sql/apply_migrations.py against the database.",
                schema_state,
            )
    except Exception as exc:
        logger.error("Unable to verify database schema readiness at startup: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    # Create tables & apply safe additive migrations when running against SQLite dev/test; PostgreSQL uses backend/sql/
    if settings.DATABASE_URL.startswith("sqlite"):
        db_session.ensure_sqlite_migrations(db_session.engine)
    else:
        # Never block Uvicorn socket binding on remote PostgreSQL cold wake during startup
        threading.Thread(target=_log_postgres_schema_async, args=(db_session.engine,), daemon=True).start()
    email_issue = settings.email_configuration_issue()
    if email_issue is not None:
        logger.warning("Email configuration incomplete: %s (startup continues; email sending disabled until fixed)", email_issue)
    if os.environ.get("RAILWAY_ENVIRONMENT_NAME") == "production" and settings.APP_ENV != "production":
        logger.warning(
            "RAILWAY_ENVIRONMENT_NAME=production is active while APP_ENV=%s; set APP_ENV=production, ALLOWED_ORIGINS, COOKIE_SAMESITE=none, and EMAIL_MODE in Railway Variables.",
            settings.APP_ENV,
        )
    if settings.APP_ENV == "production" and all(
        o.startswith(("http://localhost", "http://127.0.0.1")) for o in settings.cors_origins
    ) and not settings.cors_origin_regex:
        logger.warning(
            "Production CORS contains localhost origins only; set FRONTEND_URL / ALLOWED_ORIGINS (e.g. https://evidencetrace.vercel.app)."
        )
    logger.info("EvidenceTrace backend initialized (env=%s, fabric_mode=%s, email_mode=%s)", settings.APP_ENV, settings.FABRIC_MODE, settings.EMAIL_MODE)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        docs_url="/docs" if settings.APP_ENV != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    # Starlette executes middlewares in reverse registration order (last registered = outermost inside ServerErrorMiddleware).
    # Register exception guard first (innermost), then security headers, then CORSMiddleware (outermost) so 500s keep CORS & security headers.
    @app.middleware("http")
    async def unhandled_exception_guard(request: Request, call_next):
        try:
            return await call_next(request)
        except Exception as exc:
            _log_unhandled_exception(request, exc)
            return JSONResponse(
                status_code=500,
                content={"detail": "An internal server error occurred."},
            )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        if settings.APP_ENV == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Requested-With", "Accept", "Origin"],
        expose_headers=["Content-Disposition", "X-Evidence-SHA256", "X-Evidence-Integrity-Verified", "X-Total-Count"],
    )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_audit_handler(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 403 and request.url.path.startswith(settings.API_V1_PREFIX):
            actor_email = "anonymous"
            user_id = None
            auth_header = request.headers.get("authorization") or ""
            if auth_header.lower().startswith("bearer "):
                try:
                    claims = decode_access_token(auth_header.split(" ", 1)[1].strip())
                    user_id = claims.get("sub")
                    actor_email = claims.get("email") or actor_email
                except Exception:
                    pass
            db = db_session.SessionLocal()
            try:
                record_security_audit(
                    db,
                    event_type="ACCESS_DENIED",
                    actor_email=actor_email,
                    user_id=user_id,
                    entity_type="http_endpoint",
                    entity_id=request.url.path[:64],
                    outcome="DENIED",
                    request=request,
                    details={"method": request.method, "path": request.url.path, "detail": str(exc.detail)[:300]},
                )
                db.commit()
            except Exception:
                db.rollback()
            finally:
                db.close()
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        _log_unhandled_exception(request, exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal server error occurred."},
        )

    @app.get("/health")
    def health_check():
        db_connected = False
        schema_status = "unavailable"
        storage_connected = False
        storage_status = "unavailable"
        try:
            dialect = db_session.engine.dialect.name
            with db_session.engine.connect() as conn:
                if dialect == "postgresql":
                    row = conn.execute(
                        text(
                            "SELECT to_regclass('public.users') IS NOT NULL, "
                            "to_regclass('public.auth_tokens') IS NOT NULL, "
                            "to_regclass('public.encrypted_objects') IS NOT NULL"
                        )
                    ).fetchone()
                    db_connected = True
                    schema_status = "ready" if (row and all(row)) else "migrations_pending"
                    if settings.STORAGE_BACKEND == "postgres":
                        storage_connected = bool(row and row[2])
                        storage_status = "ready" if storage_connected else "unavailable"
                else:
                    conn.execute(text("SELECT 1"))
                    db_connected = True
                    schema_status = "ready"
        except Exception as exc:
            logger.warning("Health DB probe deferred (%s)", type(exc).__name__)
        if settings.STORAGE_BACKEND == "postgres" and db_session.engine.dialect.name == "postgresql":
            pass
        elif settings.STORAGE_BACKEND == "postgres" and not db_connected:
            storage_connected = False
            storage_status = "unavailable"
        else:
            storage_box: dict[str, object] = {}

            def _probe_storage() -> None:
                try:
                    storage_box["res"] = EvidenceStorageService().check_health()
                except Exception as exc:
                    storage_box["err"] = type(exc).__name__

            t = threading.Thread(target=_probe_storage, daemon=True)
            t.start()
            t.join(timeout=2.0)
            if t.is_alive():
                logger.warning("Health storage probe timed out after 2.0s (backend=%s)", settings.STORAGE_BACKEND)
            elif "err" in storage_box:
                logger.warning("Health storage probe deferred (%s)", storage_box["err"])
            elif isinstance(storage_box.get("res"), dict):
                storage_connected = bool(storage_box["res"].get("healthy"))
                storage_status = "ready" if storage_connected else "unavailable"
        return {
            "status": "ok",
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "fabric_mode": settings.FABRIC_MODE,
            "storage_backend": settings.STORAGE_BACKEND,
            "storage_connected": storage_connected,
            "storage_status": storage_status,
            "database_connected": db_connected,
            "database_schema": schema_status,
            "email_mode": settings.EMAIL_MODE,
            "email_configured": settings.email_configuration_issue() is None,
        }

    app.include_router(api_router, prefix=settings.API_V1_PREFIX, dependencies=[Depends(limit_api)])
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000") or "8000")
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, workers=1)
