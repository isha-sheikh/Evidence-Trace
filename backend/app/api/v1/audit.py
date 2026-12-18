"""Granular Access Audit Logs endpoints (VIEW, DOWNLOAD, DERIVE, TRANSFER, EXPORT)."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session

from app.api.deps import authorized_evidence_ids_stmt, get_authorized_case, get_authorized_evidence, get_current_user
from app.core.permissions import CAN_READ_ALL_CASES, normalize_role
from app.core.time_utils import describe_timezone_label, format_report_timestamp, format_utc_iso
from app.db.models import (
    AccessAuditLog,
    CaseMember,
    CustodyEvent,
    EvidenceItem,
    EvidenceLineage,
    ForensicCase,
    SecurityAuditLog,
    User,
)
from app.db.session import get_db
from app.schemas.schemas import AccessAuditResponse, SecurityAuditResponse
from app.services.audit_service import record_access_audit, record_security_audit
from app.services.pdf_report import DISCLAIMER_TEXT, ForensicPdfBuilder, PdfSection

router = APIRouter(prefix="/audit", tags=["Access Audit"])


def _audits_to_responses(db: Session, rows: list[AccessAuditLog]) -> list[AccessAuditResponse]:
    if not rows:
        return []
    ev_ids = {r.evidence_id for r in rows}
    user_ids = {r.user_id for r in rows}
    ev_by_id = {
        ev.id: ev
        for ev in db.execute(select(EvidenceItem).where(EvidenceItem.id.in_(ev_ids))).scalars().all()
    }
    users_by_id = {
        u.id: u
        for u in db.execute(select(User).where(User.id.in_(user_ids))).scalars().all()
    }
    return [
        AccessAuditResponse(
            id=row.id,
            evidence_id=row.evidence_id,
            evidence_code=ev_by_id[row.evidence_id].evidence_code if row.evidence_id in ev_by_id else None,
            user_id=row.user_id,
            user_name=users_by_id[row.user_id].full_name if row.user_id in users_by_id else None,
            user_email=users_by_id[row.user_id].email if row.user_id in users_by_id else None,
            action=row.action,
            ip_address=row.ip_address,
            metadata_json=row.metadata_json,
            blockchain_tx_id=row.blockchain_tx_id,
            blockchain_mode=row.blockchain_mode,
            created_at=row.created_at,
        )
        for row in rows
    ]


def _audit_to_response(db: Session, row: AccessAuditLog) -> AccessAuditResponse:
    return _audits_to_responses(db, [row])[0]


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
    elif normalize_role(current_user.role) not in CAN_READ_ALL_CASES:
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
    return _audits_to_responses(db, rows)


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

    serialized = _audits_to_responses(db, rows)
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
            _csv_safe(format_utc_iso(item.created_at) or ""),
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
    if normalize_role(current_user.role) not in CAN_READ_ALL_CASES:
        auth_ev_ids = authorized_evidence_ids_stmt(current_user)
        member_case_ids = select(CaseMember.case_id).where(
            CaseMember.user_id == current_user.id,
            CaseMember.assignment_status != "REJECTED",
        )
        auth_case_id_strs = select(cast(ForensicCase.id, String)).where(
            or_(ForensicCase.owner_id == current_user.id, ForensicCase.id.in_(member_case_ids))
        )
        auth_ev_id_strs = select(cast(EvidenceItem.id, String)).where(EvidenceItem.id.in_(auth_ev_ids))
        auth_custody_id_strs = select(cast(CustodyEvent.id, String)).where(CustodyEvent.evidence_id.in_(auth_ev_ids))
        stmt = stmt.where(
            or_(
                SecurityAuditLog.user_id == current_user.id,
                (SecurityAuditLog.entity_type == "case") & SecurityAuditLog.entity_id.in_(auth_case_id_strs),
                (SecurityAuditLog.entity_type == "evidence") & SecurityAuditLog.entity_id.in_(auth_ev_id_strs),
                (SecurityAuditLog.entity_type == "custody") & SecurityAuditLog.entity_id.in_(auth_custody_id_strs),
                SecurityAuditLog.entity_id.in_(auth_ev_id_strs),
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
            _csv_safe(format_utc_iso(item.created_at) or ""),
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


@router.get("/certificate")
def download_forensic_audit_certificate(
    request: Request,
    case_id: str | None = Query(default=None),
    evidence_id: str | None = Query(default=None),
    action: Literal["VIEW", "DOWNLOAD", "DERIVE", "TRANSFER", "EXPORT"] | None = Query(default=None),
    outcome: Literal["SUCCESS", "FAILURE", "DENIED"] | None = Query(default=None),
    tz: str | None = Query(default=None),
    utc_offset_minutes: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Generate a downloadable & printable PDF Forensic Audit Certificate with mandatory evidentiary disclaimer."""
    scoped_cases: list[ForensicCase] = []
    scoped_evidence: list[EvidenceItem] = []

    if case_id:
        case_row = get_authorized_case(db, case_id, current_user, require_write=False)
        scoped_cases = [case_row]
        scoped_evidence = (
            db.execute(
                select(EvidenceItem)
                .where(EvidenceItem.case_id == case_row.id)
                .order_by(EvidenceItem.generation.asc(), EvidenceItem.created_at.asc())
            )
            .scalars()
            .all()
        )
    if evidence_id:
        ev_row = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
        if not scoped_cases:
            c_row = db.execute(select(ForensicCase).where(ForensicCase.id == ev_row.case_id)).scalar_one_or_none()
            if c_row:
                scoped_cases = [c_row]
        if not scoped_evidence:
            root_id = ev_row.root_evidence_id or ev_row.id
            scoped_evidence = (
                db.execute(
                    select(EvidenceItem)
                    .where(
                        or_(
                            EvidenceItem.root_evidence_id == root_id,
                            EvidenceItem.id == root_id,
                            EvidenceItem.id == ev_row.id,
                        )
                    )
                    .order_by(EvidenceItem.generation.asc(), EvidenceItem.created_at.asc())
                )
                .scalars()
                .all()
            )
    if not case_id and not evidence_id:
        if normalize_role(current_user.role) in CAN_READ_ALL_CASES:
            scoped_cases = db.execute(select(ForensicCase).order_by(ForensicCase.created_at.desc()).limit(25)).scalars().all()
            scoped_evidence = db.execute(select(EvidenceItem).order_by(EvidenceItem.created_at.desc()).limit(50)).scalars().all()
        else:
            member_case_ids = select(CaseMember.case_id).where(
            CaseMember.user_id == current_user.id,
            CaseMember.assignment_status != "REJECTED",
        )
            scoped_cases = (
                db.execute(
                    select(ForensicCase)
                    .where(or_(ForensicCase.owner_id == current_user.id, ForensicCase.id.in_(member_case_ids)))
                    .order_by(ForensicCase.created_at.desc())
                    .limit(25)
                )
                .scalars()
                .all()
            )
            auth_ev_ids = authorized_evidence_ids_stmt(current_user)
            scoped_evidence = (
                db.execute(
                    select(EvidenceItem)
                    .where(EvidenceItem.id.in_(auth_ev_ids))
                    .order_by(EvidenceItem.created_at.desc())
                    .limit(50)
                )
                .scalars()
                .all()
            )

    report_id = f"CERT-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
    if evidence_id:
        record_access_audit(
            db,
            evidence_id=evidence_id,
            user_id=current_user.id,
            action="EXPORT",
            request=request,
            metadata={"scope": "pdf_forensic_audit_certificate", "report_id": report_id},
        )
    record_security_audit(
        db,
        event_type="AUDIT_CERTIFICATE_EXPORT",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case" if case_id else ("evidence" if evidence_id else "audit"),
        entity_id=case_id or evidence_id,
        request=request,
        details={"report_id": report_id, "format": "pdf"},
    )
    db.commit()

    ev_ids = [e.id for e in scoped_evidence]
    access_rows = _filtered_audit_rows(db, current_user, evidence_id, action)
    if case_id and not evidence_id and ev_ids:
        access_rows = [r for r in access_rows if r.evidence_id in set(ev_ids)]

    security_rows = list_security_audit_logs(event_type=None, outcome=outcome, current_user=current_user, db=db)
    if case_id:
        allowed_entities = {case_id, *ev_ids}
        security_rows = [s for s in security_rows if s.entity_id in allowed_entities]
    elif evidence_id:
        allowed_entities = set(ev_ids)
        security_rows = [s for s in security_rows if s.entity_id in allowed_entities]

    edges = (
        db.execute(
            select(EvidenceLineage)
            .where(or_(EvidenceLineage.child_evidence_id.in_(ev_ids), EvidenceLineage.parent_evidence_id.in_(ev_ids)))
            .order_by(EvidenceLineage.created_at.asc())
        )
        .scalars()
        .all()
        if ev_ids
        else []
    )
    custody_rows = (
        db.execute(
            select(CustodyEvent)
            .where(CustodyEvent.evidence_id.in_(ev_ids))
            .order_by(CustodyEvent.created_at.asc())
        )
        .scalars()
        .all()
        if ev_ids
        else []
    )

    user_cache: dict[str, User] = {}

    def _u_label(uid: str | None) -> str:
        if not uid:
            return "System"
        if uid not in user_cache:
            row = db.execute(select(User).where(User.id == uid)).scalar_one_or_none()
            if row:
                user_cache[uid] = row
        u = user_cache.get(uid)
        return f"{u.full_name} ({u.email})" if u else uid

    ev_map = {e.id: e for e in scoped_evidence}
    now_utc = datetime.now(timezone.utc)
    tz_label = describe_timezone_label(tz, utc_offset_minutes, at_instant=now_utc)
    generated_at = format_report_timestamp(now_utc, tz, utc_offset_minutes)
    scope_desc = (
        f"Case {scoped_cases[0].case_number}"
        if case_id and scoped_cases
        else (f"Evidence {ev_map[evidence_id].evidence_code}" if evidence_id and evidence_id in ev_map else "Authorized Workspace Scope")
    )

    builder = ForensicPdfBuilder(
        report_id=report_id,
        title="FORENSIC AUDIT CERTIFICATE",
        subtitle=f"Scope: {scope_desc}",
        generated_at=generated_at,
        generated_by=f"{current_user.full_name} ({current_user.email}) [{normalize_role(current_user.role)}]",
        timezone_label=tz_label,
    )

    case_items = [
        [
            f"{c.case_number} - {c.title} | Status: {c.status} | Priority: {c.priority}",
            f"Incident: {c.incident_type} ({c.incident_location or 'Unspecified'}) | Owner: {_u_label(c.owner_id)}",
            f"Created: {format_report_timestamp(c.created_at, tz, utc_offset_minutes)}"
            + (f" | Closed: {c.closed_reason}" if c.closed_reason else ""),
        ]
        for c in scoped_cases[:15]
    ]
    builder.add_section(PdfSection(heading=f"1. Case Context ({len(scoped_cases)} Case(s))", items=case_items))

    ev_items = [
        [
            f"{e.evidence_code} (Gen {e.generation}) - {e.title} [{e.evidence_type}]",
            f"SHA-256: {e.sha256_hash}",
            f"File: {e.original_filename} | Custody: {e.custody_status} | Location: {e.storage_location}",
            f"Registered: {format_report_timestamp(e.created_at, tz, utc_offset_minutes)} | TX: {e.blockchain_tx_id or 'N/A'} ({e.blockchain_mode})",
        ]
        for e in scoped_evidence[:35]
    ]
    builder.add_section(PdfSection(heading=f"2. Evidence Artifacts & Baseline Hashes ({len(scoped_evidence)})", items=ev_items))

    prov_items = [
        [
            f"{ev_map[ed.parent_evidence_id].evidence_code if ed.parent_evidence_id in ev_map else ed.parent_evidence_id} -> "
            f"{ev_map[ed.child_evidence_id].evidence_code if ed.child_evidence_id in ev_map else ed.child_evidence_id} | "
            f"Op: {ed.operation} | Tool: {ed.tool_name} v{ed.tool_version}",
            f"Parent Hash: {ed.parent_hash}",
            f"Child Hash:  {ed.child_hash}",
            f"Analyst: {_u_label(ed.performed_by_id)} | Time: {format_report_timestamp(ed.created_at, tz, utc_offset_minutes)} | TX: {ed.blockchain_tx_id or 'N/A'}",
        ]
        for ed in edges[:40]
    ]
    builder.add_section(PdfSection(heading=f"3. Provenance & Derivative Lineage ({len(edges)})", items=prov_items))

    cust_items = [
        [
            f"{ev_map[cu.evidence_id].evidence_code if cu.evidence_id in ev_map else cu.evidence_id} | {cu.status} | Location: {cu.location}",
            f"Transfer: {_u_label(cu.sender_id)} -> {_u_label(cu.receiver_id)} | Purpose: {cu.purpose}",
            f"Time: {format_report_timestamp(cu.created_at, tz, utc_offset_minutes)} | TX: {cu.blockchain_tx_id or 'N/A'} ({cu.blockchain_mode})",
        ]
        for cu in custody_rows[:40]
    ]
    builder.add_section(PdfSection(heading=f"4. Chain of Custody Records ({len(custody_rows)})", items=cust_items))

    acc_items = [
        [
            f"[{a.action}] {ev_map[a.evidence_id].evidence_code if a.evidence_id in ev_map else a.evidence_id} | Actor: {_u_label(a.user_id)}",
            f"Time: {format_report_timestamp(a.created_at, tz, utc_offset_minutes)} | IP: {a.ip_address or 'N/A'} | TX: {a.blockchain_tx_id or 'N/A'} ({a.blockchain_mode})",
        ]
        for a in access_rows[:60]
    ]
    builder.add_section(PdfSection(heading=f"5. Access Audit Trail ({len(access_rows)} Events)", items=acc_items))

    sec_items = [
        [
            f"[{s.outcome}] {s.event_type} | Actor: {s.actor_email} | Entity: {s.entity_type}:{s.entity_id or '-'}",
            f"Time: {format_report_timestamp(s.created_at, tz, utc_offset_minutes)} | IP: {s.ip_address or 'N/A'} | TX: {s.blockchain_tx_id or 'N/A'}",
        ]
        for s in security_rows[:60]
    ]
    builder.add_section(PdfSection(heading=f"6. System & Security Audit Events ({len(security_rows)} Events)", items=sec_items))

    builder.add_disclaimer_box(DISCLAIMER_TEXT)
    pdf_bytes = builder.build_bytes()
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="evidencetrace-audit-certificate-{report_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "X-Report-Id": report_id,
        },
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
