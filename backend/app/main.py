"""FastAPI application entrypoint with security headers, CORS, rate limiting & health checks."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import logger
from app.core.rate_limit import limit_api
from app.core.security import decode_access_token
from app.db import session as db_session
from app.services.audit_service import record_security_audit


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    # Create tables & apply safe additive migrations when running against SQLite dev/test; PostgreSQL uses backend/sql/
    if settings.DATABASE_URL.startswith("sqlite"):
        db_session.ensure_sqlite_migrations(db_session.engine)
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

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
        expose_headers=["Content-Disposition", "X-Evidence-SHA256", "X-Evidence-Integrity-Verified", "X-Total-Count"],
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
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.error("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal server error occurred."},
        )

    @app.get("/health")
    def health_check():
        with db_session.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "fabric_mode": settings.FABRIC_MODE,
            "storage_backend": settings.STORAGE_BACKEND,
        }

    app.include_router(api_router, prefix=settings.API_V1_PREFIX, dependencies=[Depends(limit_api)])
    return app


app = create_app()
