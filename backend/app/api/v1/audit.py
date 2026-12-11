"""Granular Access Audit Logs endpoints (VIEW, DOWNLOAD, DERIVE, TRANSFER, EXPORT)."""

from __future__ import annotations

import csv
import io
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import authorized_evidence_ids_stmt, get_authorized_evidence, get_current_user
from app.db.models import AccessAuditLog, EvidenceItem, SecurityAuditLog, User
from app.db.session import get_db
from app.schemas.schemas import AccessAuditResponse, SecurityAuditResponse
from app.services.audit_service import record_access_audit, record_security_audit

router = APIRouter(prefix="/audit", tags=["Access Audit"])


def _audit_to_response(db: Session, row: AccessAuditLog) -> AccessAuditResponse:
    ev = db.execute(select(EvidenceItem).where(EvidenceItem.id == row.evidence_id)).scalar_one_or_none()
    user = db.execute(select(User).where(User.id == row.user_id)).scalar_one_or_none()
    return AccessAuditResponse(
        id=row.id,
        evidence_id=row.evidence_id,
        evidence_code=ev.evidence_code if ev else None,
        user_id=row.user_id,
        user_name=user.full_name if user else None,
        user_email=user.email if user else None,
        action=row.action,
        ip_address=row.ip_address,
        metadata_json=row.metadata_json,
        blockchain_tx_id=row.blockchain_tx_id,
        blockchain_mode=row.blockchain_mode,
        created_at=row.created_at,
    )


def _filtered_audit_rows(
    db: Session,
    current_user: User,
    evidence_id: str | None,
    action: str | None,
) -> list[AccessAuditLog]:
    stmt = select(AccessAuditLog)
    if evidence_id:
        _ = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
        stmt = stmt.where(AccessAuditLog.evidence_id == evidence_id)
    elif current_user.role not in ("Administrator", "Verifier"):
        auth_ev_ids = authorized_evidence_ids_stmt(current_user)
        stmt = stmt.where(or_(AccessAuditLog.user_id == current_user.id, AccessAuditLog.evidence_id.in_(auth_ev_ids)))

    if action:
        stmt = stmt.where(AccessAuditLog.action == action.upper())
    return db.execute(stmt.order_by(AccessAuditLog.created_at.desc()).limit(500)).scalars().all()


@router.get("", response_model=list[AccessAuditResponse])
def list_audit_logs(
    evidence_id: str | None = Query(default=None),
    action: Literal["VIEW", "DOWNLOAD", "DERIVE", "TRANSFER", "EXPORT"] | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AccessAuditResponse]:
    rows = _filtered_audit_rows(db, current_user, evidence_id, action)
    return [_audit_to_response(db, r) for r in rows]


@router.get("/export")
def export_audit_logs(
    request: Request,
    evidence_id: str | None = Query(default=None),
    action: Literal["VIEW", "DOWNLOAD", "DERIVE", "TRANSFER", "EXPORT"] | None = Query(default=None),
    fmt: Literal["csv", "json"] = Query(default="csv"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    rows = _filtered_audit_rows(db, current_user, evidence_id, action)
    if evidence_id:
        record_access_audit(
            db,
            evidence_id=evidence_id,
            user_id=current_user.id,
            action="EXPORT",
            request=request,
            metadata={"scope": "access_audit_logs", "format": fmt},
        )
        db.commit()

    serialized = [_audit_to_response(db, r) for r in rows]
    if fmt == "json":
        import json

        payload = json.dumps([item.model_dump(mode="json") for item in serialized], indent=2)
        return Response(
            content=payload,
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="evidencetrace-audit-logs.json"'},
        )

    def _csv_safe(val: str) -> str:
        if val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
            return "'" + val
        return val

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["timestamp", "action", "evidence_code", "user_email", "ip_address", "blockchain_tx_id", "mode"])
    for item in serialized:
        writer.writerow([
            _csv_safe(item.created_at.isoformat()),
            _csv_safe(item.action),
            _csv_safe(item.evidence_code or item.evidence_id),
            _csv_safe(item.user_email or item.user_id),
            _csv_safe(item.ip_address or ""),
            _csv_safe(item.blockchain_tx_id or ""),
            _csv_safe(item.blockchain_mode),
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="evidencetrace-audit-logs.csv"'},
    )


@router.get("/security", response_model=list[SecurityAuditResponse])
def list_security_audit_logs(
    event_type: str | None = Query(default=None),
    outcome: Literal["SUCCESS", "FAILURE", "DENIED"] | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SecurityAuditResponse]:
    stmt = select(SecurityAuditLog)
    if current_user.role not in ("Administrator", "Verifier"):
        auth_ev_ids = authorized_evidence_ids_stmt(current_user)
        stmt = stmt.where(
            or_(
                SecurityAuditLog.user_id == current_user.id,
                SecurityAuditLog.entity_id.in_(auth_ev_ids),
            )
        )
    if event_type:
        stmt = stmt.where(SecurityAuditLog.event_type == event_type.strip().upper())
    if outcome:
        stmt = stmt.where(SecurityAuditLog.outcome == outcome)
    rows = db.execute(stmt.order_by(SecurityAuditLog.created_at.desc()).limit(500)).scalars().all()
    return [
        SecurityAuditResponse(
            id=r.id,
            user_id=r.user_id,
            actor_email=r.actor_email,
            event_type=r.event_type,
            entity_type=r.entity_type,
            entity_id=r.entity_id,
            outcome=r.outcome,
            ip_address=r.ip_address,
            details_json=r.details_json,
            blockchain_tx_id=r.blockchain_tx_id,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/security/export")
def export_security_audit_logs(
    request: Request,
    event_type: str | None = Query(default=None),
    outcome: Literal["SUCCESS", "FAILURE", "DENIED"] | None = Query(default=None),
    fmt: Literal["csv", "json"] = Query(default="csv"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    rows = list_security_audit_logs(event_type=event_type, outcome=outcome, current_user=current_user, db=db)
    record_security_audit(
        db,
        event_type="SECURITY_AUDIT_EXPORT",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="audit",
        request=request,
        details={"format": fmt, "count": len(rows)},
    )
    db.commit()
    if fmt == "json":
        import json

        payload = json.dumps([item.model_dump(mode="json") for item in rows], indent=2)
        return Response(
            content=payload,
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="evidencetrace-security-audit.json"'},
        )

    def _csv_safe(val: str) -> str:
        if val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
            return "'" + val
        return val

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["timestamp", "event_type", "outcome", "actor_email", "entity_type", "entity_id", "ip_address", "blockchain_tx_id"])
    for item in rows:
        writer.writerow([
            _csv_safe(item.created_at.isoformat()),
            _csv_safe(item.event_type),
            _csv_safe(item.outcome),
            _csv_safe(item.actor_email),
            _csv_safe(item.entity_type),
            _csv_safe(item.entity_id or ""),
            _csv_safe(item.ip_address or ""),
            _csv_safe(item.blockchain_tx_id or ""),
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="evidencetrace-security-audit.csv"'},
    )


@router.patch("/security/{log_id}")
@router.put("/security/{log_id}")
@router.delete("/security/{log_id}")
@router.patch("/{log_id}")
@router.put("/{log_id}")
@router.delete("/{log_id}")
def forbid_audit_tampering(log_id: str, current_user: User = Depends(get_current_user)) -> None:
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Access audit logs are immutable forensic records and cannot be modified or deleted.",
    )
