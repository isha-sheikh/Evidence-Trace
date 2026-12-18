"""Notifications, Approval Workflows, System Health Monitoring & Admin Configuration endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.api.deps import get_authorized_case, get_authorized_evidence, get_current_user, require_roles
from app.core.config import get_settings
from app.core.time_utils import format_utc_iso
from app.core.permissions import (
    CAN_CREATE_APPROVAL_REQUEST,
    CAN_READ_ALL_CASES,
    CAN_REVIEW_APPROVALS,
    ROLE_ADMIN,
    ROLE_SUPERVISOR,
    normalize_role,
)
from app.db.models import (
    ApprovalRequest,
    CaseNote,
    CustodyEvent,
    EvidenceItem,
    ForensicCase,
    Notification,
    User,
)
from app.db import session as db_session
from app.db.session import get_db
from app.schemas.schemas import (
    ApprovalCreateRequest,
    ApprovalDecisionRequest,
    ApprovalResponse,
    NotificationResponse,
)
from app.services.audit_service import create_notification, record_security_audit, resolve_workflow_notifications
from app.services.blockchain import BlockchainService
from app.services.storage import EvidenceStorageService

router = APIRouter(tags=["Notifications, Approvals & System"])


# --- Notifications ---
@router.get("/notifications", response_model=list[NotificationResponse])
def list_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[NotificationResponse]:
    rows = db.execute(
        select(Notification)
        .where(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(100)
    ).scalars().all()
    return [
        NotificationResponse(
            id=n.id,
            title=n.title,
            message=n.message,
            category=n.category,
            link_path=n.link_path,
            source_entity_type=n.source_entity_type,
            source_entity_id=n.source_entity_id,
            is_read=n.is_read,
            created_at=n.created_at,
        )
        for n in rows
    ]


@router.get("/notifications/unread-count")
def get_unread_notification_count(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    unread = db.execute(
        select(func.count(Notification.id)).where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False),
        )
    ).scalar_one()
    return {"unread_count": int(unread)}


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    n = db.execute(
        select(Notification).where(Notification.id == notification_id, Notification.user_id == current_user.id)
    ).scalar_one_or_none()
    if n is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    n.is_read = True
    db.commit()
    return {"message": "Notification marked as read."}


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    db.execute(
        update(Notification)
        .where(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()
    return {"message": "All notifications marked as read."}


# --- Approval Workflows ---
def _approvals_to_responses(db: Session, rows: list[ApprovalRequest]) -> list[ApprovalResponse]:
    if not rows:
        return []
    user_ids = {a.requested_by_id for a in rows} | {a.reviewed_by_id for a in rows if a.reviewed_by_id}
    case_ids = {a.entity_id for a in rows if a.entity_type == "case"}
    ev_ids = {a.entity_id for a in rows if a.entity_type == "evidence"}
    users_by_id = (
        {u.id: u for u in db.execute(select(User).where(User.id.in_(user_ids))).scalars().all()}
        if user_ids
        else {}
    )
    cases_by_id = (
        {c.id: c for c in db.execute(select(ForensicCase).where(ForensicCase.id.in_(case_ids))).scalars().all()}
        if case_ids
        else {}
    )
    ev_by_id = (
        {ev.id: ev for ev in db.execute(select(EvidenceItem).where(EvidenceItem.id.in_(ev_ids))).scalars().all()}
        if ev_ids
        else {}
    )
    out: list[ApprovalResponse] = []
    for a in rows:
        req_u = users_by_id.get(a.requested_by_id)
        rev_u = users_by_id.get(a.reviewed_by_id) if a.reviewed_by_id else None
        entity_label: str | None = None
        if a.entity_type == "case":
            c = cases_by_id.get(a.entity_id)
            if c:
                entity_label = f"{c.case_number} — {c.title}"
        elif a.entity_type == "evidence":
            ev = ev_by_id.get(a.entity_id)
            if ev:
                entity_label = f"{ev.evidence_code} — {ev.title}"
        canonical_status = "ACCEPTED" if a.status == "APPROVED" else a.status
        out.append(
            ApprovalResponse(
                id=a.id,
                request_type=a.request_type,
                entity_type=a.entity_type,
                entity_id=a.entity_id,
                entity_label=entity_label,
                requested_by_id=a.requested_by_id,
                requested_by_name=req_u.full_name if req_u else None,
                reason=a.reason,
                status=canonical_status,
                reviewed_by_id=a.reviewed_by_id,
                reviewed_by_name=rev_u.full_name if rev_u else None,
                review_note=a.review_note,
                reviewed_at=a.reviewed_at,
                created_at=a.created_at,
            )
        )
    return out


def _approval_to_response(db: Session, a: ApprovalRequest) -> ApprovalResponse:
    return _approvals_to_responses(db, [a])[0]


@router.get("/approvals", response_model=list[ApprovalResponse])
def list_approvals(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ApprovalResponse]:
    stmt = select(ApprovalRequest)
    if normalize_role(current_user.role) not in CAN_READ_ALL_CASES:
        stmt = stmt.where(ApprovalRequest.requested_by_id == current_user.id)
    rows = db.execute(stmt.order_by(ApprovalRequest.created_at.desc()).limit(100)).scalars().all()
    return _approvals_to_responses(db, rows)


@router.post("/approvals", response_model=ApprovalResponse, status_code=status.HTTP_201_CREATED)
def create_approval_request(
    payload: ApprovalCreateRequest,
    request: Request,
    current_user: User = Depends(require_roles(*CAN_CREATE_APPROVAL_REQUEST)),
    db: Session = Depends(get_db),
) -> ApprovalResponse:
    if payload.entity_type == "case":
        _ = get_authorized_case(db, payload.entity_id, current_user, require_write=True)
    else:
        _ = get_authorized_evidence(db, payload.entity_id, current_user, require_modify=True)

    duplicate_pending = db.execute(
        select(ApprovalRequest).where(
            ApprovalRequest.request_type == payload.request_type,
            ApprovalRequest.entity_type == payload.entity_type,
            ApprovalRequest.entity_id == payload.entity_id,
            ApprovalRequest.status == "PENDING",
        )
    ).scalar_one_or_none()
    if duplicate_pending is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending approval request for this item and action already exists.",
        )

    req = ApprovalRequest(
        request_type=payload.request_type,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        requested_by_id=current_user.id,
        reason=payload.reason.strip(),
        status="PENDING",
    )
    db.add(req)
    db.flush()

    reviewer_roles = (ROLE_ADMIN,) if payload.request_type in ("LEGAL_HOLD_RELEASE", "EVIDENCE_DISPOSITION") else (ROLE_ADMIN, ROLE_SUPERVISOR)
    reviewers = db.execute(
        select(User).where(User.role.in_(reviewer_roles), User.is_active.is_(True), User.is_verified.is_(True), User.is_deleted.is_(False))
    ).scalars().all()
    for rev in reviewers:
        if rev.id != current_user.id:
            create_notification(
                db,
                user_id=rev.id,
                title=f"Approval Requested: {payload.request_type}",
                message=f"{current_user.full_name} requested {payload.request_type} ({payload.entity_type} {payload.entity_id[:8]}).",
                category="APPROVAL",
                link_path="/notifications",
                dedupe_key=f"approval:pending:{req.id}",
                source_entity_type="approval",
                source_entity_id=req.id,
            )
    record_security_audit(
        db,
        event_type="APPROVAL_REQUESTED",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        request=request,
        details={"request_type": payload.request_type, "approval_id": req.id},
    )
    db.commit()
    db.refresh(req)
    return _approval_to_response(db, req)


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalResponse)
def decide_approval_request(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    request: Request,
    reviewer: User = Depends(require_roles(*CAN_REVIEW_APPROVALS)),
    db: Session = Depends(get_db),
) -> ApprovalResponse:
    req = db.execute(select(ApprovalRequest).where(ApprovalRequest.id == approval_id)).scalar_one_or_none()
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found.")
    if req.status != "PENDING":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Approval request is already finalized.")
    if req.requested_by_id == reviewer.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Requesters cannot approve or reject their own approval requests.",
        )
    if req.request_type in ("LEGAL_HOLD_RELEASE", "EVIDENCE_DISPOSITION") and normalize_role(reviewer.role) != ROLE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an Administrator may approve legal hold releases or evidence disposition.",
        )

    canonical_decision = "ACCEPTED" if payload.decision in ("ACCEPTED", "APPROVED") else "REJECTED"
    now = datetime.now(timezone.utc)
    req.status = canonical_decision
    req.reviewed_by_id = reviewer.id
    req.review_note = payload.review_note.strip()
    req.reviewed_at = now

    closure_tx_id: str | None = None
    if canonical_decision == "ACCEPTED":
        if req.entity_type == "evidence":
            ev = db.execute(select(EvidenceItem).where(EvidenceItem.id == req.entity_id)).scalar_one_or_none()
            if ev is not None:
                if req.request_type == "LEGAL_HOLD_RELEASE":
                    ev.legal_hold = False
                    ev.legal_hold_reason = None
                    if ev.disposition_status == "LEGAL_HOLD":
                        ev.disposition_status = "ACTIVE"
                elif req.request_type == "EVIDENCE_ARCHIVE":
                    if ev.legal_hold:
                        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Release legal hold before archiving.")
                    ev.disposition_status = "ARCHIVED"
                    ev.disposition_notes = req.review_note or req.reason
                    ev.archived_at = now
                    ev.archived_by_id = reviewer.id
                    ev.custody_status = "ARCHIVED"
                elif req.request_type == "EVIDENCE_DISPOSITION":
                    if ev.legal_hold:
                        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Release legal hold before disposition.")
                    ev.disposition_status = "DISPOSED"
                    ev.disposition_notes = req.review_note or req.reason
                    ev.archived_at = now
                    ev.archived_by_id = reviewer.id
        elif req.entity_type == "case" and req.request_type == "CASE_CLOSURE":
            c = db.execute(select(ForensicCase).where(ForensicCase.id == req.entity_id)).scalar_one_or_none()
            if c is not None and c.status != "CLOSED":
                pending_custody = db.execute(
                    select(func.count(CustodyEvent.id))
                    .join(EvidenceItem, EvidenceItem.id == CustodyEvent.evidence_id)
                    .where(EvidenceItem.case_id == c.id, CustodyEvent.status == "PENDING")
                ).scalar_one()
                if pending_custody > 0:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Resolve all pending custody transfers in this case before closing it.",
                    )
                tx = BlockchainService().record_transaction(
                    db,
                    event_type="CASE_CLOSED",
                    entity_type="case",
                    entity_id=c.id,
                    actor_id=reviewer.id,
                    payload={"case_id": c.id, "case_number": c.case_number, "closed_reason": req.reason},
                )
                closure_tx_id = tx.tx_id
                c.status = "CLOSED"
                c.closed_reason = req.reason
                c.closed_at = now
                c.closed_by_id = reviewer.id
                c.updated_at = now
                db.add(
                    CaseNote(
                        case_id=c.id,
                        author_id=reviewer.id,
                        note_type="CLOSURE",
                        content=f"Case closed via approval workflow: {req.reason}",
                    )
                )

    resolve_workflow_notifications(db, user_id=None, source_entity_type="approval", source_entity_id=req.id)
    create_notification(
        db,
        user_id=req.requested_by_id,
        title=f"Approval {canonical_decision}: {req.request_type}",
        message=f"{reviewer.full_name} {canonical_decision.lower()} your request. {req.review_note}".strip(),
        category="APPROVAL",
        link_path="/notifications",
        dedupe_key=f"approval:decided:{req.id}:{canonical_decision}",
        source_entity_type="approval",
        source_entity_id=req.id,
    )
    record_security_audit(
        db,
        event_type="APPROVAL_DECISION",
        actor_email=reviewer.email,
        user_id=reviewer.id,
        entity_type=req.entity_type,
        entity_id=req.entity_id,
        request=request,
        details={"approval_id": req.id, "request_type": req.request_type, "decision": canonical_decision},
        blockchain_tx_id=closure_tx_id,
    )
    db.commit()
    db.refresh(req)
    return _approval_to_response(db, req)


# --- System Health & Redacted Admin Config ---
@router.get("/system/health")
def get_system_health(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    storage_health = EvidenceStorageService().check_health(db=db if db_ok else None)
    ledger_check = BlockchainService.verify_ledger_chain(db)
    fabric_probe = BlockchainService().probe_fabric_gateway()
    user_count = db.execute(select(func.count(User.id)).where(User.is_deleted.is_(False))).scalar_one()

    return {
        "status": "healthy" if (db_ok and storage_health.get("healthy") and ledger_check.get("chain_intact")) else "degraded",
        "checked_at": format_utc_iso(datetime.now(timezone.utc)),
        "environment": settings.APP_ENV,
        "database": {
            "dialect": db_session.engine.dialect.name,
            "connected": db_ok,
            "active_users": user_count,
        },
        "storage": storage_health,
        "blockchain": {
            "configured_mode": settings.FABRIC_MODE,
            "channel_name": settings.FABRIC_CHANNEL_NAME,
            "chaincode_name": settings.FABRIC_CHAINCODE_NAME,
            "msp_id": settings.FABRIC_MSP_ID,
            "chain_intact": ledger_check["chain_intact"],
            "total_transactions": ledger_check["total_transactions"],
            "fabric_gateway": fabric_probe,
        },
        "cryptography": {
            "file_encryption": "AES-256-GCM",
            "hashing": "SHA-256",
            "password_hashing": "Argon2id",
            "jwt_algorithm": settings.JWT_ALGORITHM,
        },
        "email": {
            "mode": settings.EMAIL_MODE,
            "provider": (
                "brevo_https"
                if settings.EMAIL_MODE == "brevo"
                else (settings.SMTP_HOST if settings.EMAIL_MODE == "smtp" else "local_outbox")
            ),
            "configured": settings.email_configuration_issue() is None,
        },
    }


@router.get("/system/config")
def get_admin_system_config(
    _admin: User = Depends(require_roles("Administrator")),
) -> dict:
    """Administrator-only redacted configuration view (never exposes keys, passwords, or tokens)."""
    settings = get_settings()
    return {
        "app_env": settings.APP_ENV,
        "storage_backend": settings.STORAGE_BACKEND,
        "minio_endpoint": (
            "postgresql:encrypted_objects" if settings.STORAGE_BACKEND == "postgres" else settings.MINIO_ENDPOINT
        ),
        "minio_bucket": settings.MINIO_BUCKET_NAME,
        "minio_secure": settings.MINIO_SECURE,
        "max_upload_size_bytes": settings.MAX_UPLOAD_SIZE_BYTES,
        "fabric_mode": settings.FABRIC_MODE,
        "fabric_gateway_url": settings.FABRIC_GATEWAY_URL,
        "fabric_channel_name": settings.FABRIC_CHANNEL_NAME,
        "fabric_chaincode_name": settings.FABRIC_CHAINCODE_NAME,
        "fabric_msp_id": settings.FABRIC_MSP_ID,
        "email_mode": settings.EMAIL_MODE,
        "rate_limits": {
            "api_per_min": settings.RATE_LIMIT_REQUESTS_PER_MINUTE,
            "auth_per_min": settings.AUTH_RATE_LIMIT_PER_MINUTE,
            "upload_per_min": settings.UPLOAD_RATE_LIMIT_PER_MINUTE,
        },
        "secrets_configured": {
            "jwt_secret": len(settings.JWT_SECRET_KEY) >= 32 and "CHANGE_ME" not in settings.JWT_SECRET_KEY,
            "aes_256_key": "CHANGE_ME" not in settings.AES_256_MASTER_KEY_B64,
            "fabric_hmac_key": "CHANGE_ME" not in settings.FABRIC_LEDGER_SIGNING_KEY,
            "initial_admin_email": bool(settings.INITIAL_ADMIN_EMAIL.strip()),
        },
    }
