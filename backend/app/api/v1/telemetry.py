"""Privacy-respecting Analytics & Client Error Tracking endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import bearer_scheme, get_current_user, require_roles
from app.core.logging import logger, redact_sensitive
from app.core.security import decode_access_token
from app.db.models import TelemetryEvent, User
from app.db.session import get_db
from app.schemas.schemas import TelemetryCreateRequest

router = APIRouter(prefix="/telemetry", tags=["Telemetry & Error Tracking"])


@router.post("", status_code=202)
def ingest_telemetry(
    payload: TelemetryCreateRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> dict:
    user_id: str | None = None
    if credentials:
        try:
            claims = decode_access_token(credentials.credentials)
            uid = claims.get("sub")
            user = db.execute(select(User).where(User.id == uid)).scalar_one_or_none()
            if user:
                if payload.category == "analytics" and not user.analytics_opt_in:
                    return {"accepted": False, "reason": "analytics_opted_out"}
                user_id = user.id
        except Exception:
            pass

    sanitized_meta = {
        k: redact_sensitive(str(v))[:500]
        for k, v in payload.metadata.items()
        if k.lower() not in {"password", "token", "secret", "authorization"}
    }

    event = TelemetryEvent(
        user_id=user_id,
        category=payload.category,
        event_name=payload.event_name[:128],
        route=payload.route[:255] if payload.route else None,
        metadata_json=sanitized_meta,
    )
    db.add(event)
    db.commit()
    if payload.category == "error":
        logger.warning("Client error tracked: event=%s route=%s", payload.event_name, payload.route)
    return {"accepted": True}


@router.get("/summary")
def telemetry_summary(
    _admin: User = Depends(require_roles("Administrator")),
    db: Session = Depends(get_db),
) -> dict:
    analytics_count = db.execute(
        select(func.count(TelemetryEvent.id)).where(TelemetryEvent.category == "analytics")
    ).scalar_one()
    error_count = db.execute(
        select(func.count(TelemetryEvent.id)).where(TelemetryEvent.category == "error")
    ).scalar_one()
    return {"analytics_events": analytics_count, "error_events": error_count}
