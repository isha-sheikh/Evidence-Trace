"""FastAPI application entrypoint with security headers, CORS, rate limiting & health checks."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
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


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    # Create tables & apply safe additive migrations when running against SQLite dev/test; PostgreSQL uses backend/sql/
    if settings.DATABASE_URL.startswith("sqlite"):
        db_session.ensure_sqlite_migrations(db_session.engine)
    else:
        try:
            schema_state = _check_database_schema(db_session.engine)
            if schema_state != "ready":
                logger.error(
                    "PostgreSQL database schema is incomplete (status=%s). Run backend/sql/apply_migrations.py against the database.",
                    schema_state,
                )
        except Exception as exc:
            logger.error("Unable to verify database schema readiness at startup: %s", type(exc).__name__)
    logger.info("EvidenceTrace backend initialized (env=%s, fabric_mode=%s)", settings.APP_ENV, settings.FABRIC_MODE)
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

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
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
        with db_session.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        schema_status = _check_database_schema(db_session.engine)
        return {
            "status": "ok",
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "fabric_mode": settings.FABRIC_MODE,
            "storage_backend": settings.STORAGE_BACKEND,
            "database_schema": schema_status,
        }

    app.include_router(api_router, prefix=settings.API_V1_PREFIX, dependencies=[Depends(limit_api)])
    return app


app = create_app()
