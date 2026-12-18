"""Dashboard aggregation endpoints (Module 1: live metrics, charts, security alerts, storage & ledger status)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import Integer, String, case, cast, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import authorized_evidence_ids_stmt, get_current_user
from app.core.permissions import CAN_READ_ALL_CASES, normalize_role
from app.core.config import get_settings
from app.core.time_utils import format_utc_iso
from app.db.models import (
    AccessAuditLog,
    ApprovalRequest,
    BlockchainTransaction,
    CaseMember,
    CustodyEvent,
    EvidenceItem,
    EvidenceLineage,
    ForensicCase,
    Notification,
    SecurityAuditLog,
    User,
    VerificationLog,
)
from app.db.session import get_db
from app.services.storage import EvidenceStorageService

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary")
def get_dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    is_privileged = normalize_role(current_user.role) in CAN_READ_ALL_CASES

    if is_privileged:
        case_filter = select(ForensicCase.id)
        ev_filter = select(EvidenceItem.id)
    else:
        member_case_ids = select(CaseMember.case_id).where(
            CaseMember.user_id == current_user.id,
            CaseMember.assignment_status != "REJECTED",
        )
        case_filter = select(ForensicCase.id).where(
            or_(ForensicCase.owner_id == current_user.id, ForensicCase.id.in_(member_case_ids))
        )
        ev_filter = authorized_evidence_ids_stmt(current_user)

    case_counts = db.execute(
        select(
            func.count(ForensicCase.id),
            func.coalesce(
                func.sum(case((ForensicCase.status.in_(["OPEN", "IN_PROGRESS", "UNDER_REVIEW"]), 1), else_=0)),
                0,
            ),
            func.coalesce(func.sum(case((ForensicCase.status == "CLOSED", 1), else_=0)), 0),
        ).where(ForensicCase.id.in_(case_filter))
    ).one()
    total_cases = int(case_counts[0] or 0)
    active_cases = int(case_counts[1] or 0)
    closed_cases = int(case_counts[2] or 0)

    ev_counts = db.execute(
        select(
            func.count(EvidenceItem.id),
            func.coalesce(func.sum(case((EvidenceItem.generation == 0, 1), else_=0)), 0),
            func.coalesce(func.sum(case((EvidenceItem.legal_hold.is_(True), 1), else_=0)), 0),
        ).where(EvidenceItem.id.in_(ev_filter))
    ).one()
    total_evidence = int(ev_counts[0] or 0)
    original_evidence = int(ev_counts[1] or 0)
    derivative_evidence = total_evidence - original_evidence
    legal_hold_count = int(ev_counts[2] or 0)

    pending_transfers = db.execute(
        select(func.count(CustodyEvent.id)).where(
            CustodyEvent.status == "PENDING",
            or_(
                CustodyEvent.evidence_id.in_(ev_filter),
                CustodyEvent.receiver_id == current_user.id,
            ),
        )
    ).scalar_one()

    ver_counts = db.execute(
        select(
            func.coalesce(func.sum(case((VerificationLog.result == "VERIFIED_MATCH", 1), else_=0)), 0),
            func.coalesce(func.sum(case((VerificationLog.result == "MISMATCH_MODIFIED", 1), else_=0)), 0),
        ).where(VerificationLog.evidence_id.in_(ev_filter))
    ).one()
    verified_match_count = int(ver_counts[0] or 0)
    verified_mismatch_count = int(ver_counts[1] or 0)

    lineage_links_count = db.execute(
        select(func.count(EvidenceLineage.id)).where(EvidenceLineage.child_evidence_id.in_(ev_filter))
    ).scalar_one()

    type_rows = db.execute(
        select(EvidenceItem.evidence_type, func.count(EvidenceItem.id))
        .where(EvidenceItem.id.in_(ev_filter))
        .group_by(EvidenceItem.evidence_type)
    ).all()
    evidence_by_type = [{"type": t, "count": c} for t, c in type_rows]

    audit_rows = db.execute(
        select(AccessAuditLog.action, func.count(AccessAuditLog.id))
        .where(AccessAuditLog.evidence_id.in_(ev_filter))
        .group_by(AccessAuditLog.action)
    ).all()
    audit_map = {a: c for a, c in audit_rows}
    audit_breakdown = [
        {"action": act, "count": audit_map.get(act, 0)}
        for act in ("VIEW", "DOWNLOAD", "DERIVE", "TRANSFER", "EXPORT")
    ]

    recent_audits = db.execute(
        select(AccessAuditLog)
        .where(AccessAuditLog.evidence_id.in_(ev_filter))
        .order_by(AccessAuditLog.created_at.desc())
        .limit(8)
    ).scalars().all()
    recent_verifies = db.execute(
        select(VerificationLog)
        .where(VerificationLog.evidence_id.in_(ev_filter))
        .order_by(VerificationLog.created_at.desc())
        .limit(5)
    ).scalars().all()

    batch_ev_ids = {log.evidence_id for log in recent_audits} | {v.evidence_id for v in recent_verifies}
    batch_user_ids = {log.user_id for log in recent_audits}
    ev_by_id = (
        {
            ev.id: ev
            for ev in db.execute(select(EvidenceItem).where(EvidenceItem.id.in_(batch_ev_ids))).scalars().all()
        }
        if batch_ev_ids
        else {}
    )
    users_by_id = (
        {
            u.id: u
            for u in db.execute(select(User).where(User.id.in_(batch_user_ids))).scalars().all()
        }
        if batch_user_ids
        else {}
    )

    recent_activity = [
        {
            "id": log.id,
            "action": log.action,
            "evidence_id": log.evidence_id,
            "evidence_code": ev_by_id[log.evidence_id].evidence_code if log.evidence_id in ev_by_id else None,
            "user_name": users_by_id[log.user_id].full_name if log.user_id in users_by_id else None,
            "blockchain_tx_id": log.blockchain_tx_id,
            "blockchain_mode": log.blockchain_mode,
            "created_at": format_utc_iso(log.created_at),
        }
        for log in recent_audits
    ]
    verification_feed = [
        {
            "id": v.id,
            "evidence_id": v.evidence_id,
            "evidence_code": ev_by_id[v.evidence_id].evidence_code if v.evidence_id in ev_by_id else None,
            "result": v.result,
            "computed_sha256": v.computed_sha256,
            "created_at": format_utc_iso(v.created_at),
        }
        for v in recent_verifies
    ]

    if is_privileged:
        total_blockchain_tx = db.execute(select(func.count(BlockchainTransaction.id))).scalar_one()
    else:
        auth_custody_ids = select(CustodyEvent.id).where(CustodyEvent.evidence_id.in_(ev_filter))
        auth_verify_ids = select(VerificationLog.id).where(VerificationLog.evidence_id.in_(ev_filter))
        total_blockchain_tx = db.execute(
            select(func.count(BlockchainTransaction.id)).where(
                or_(
                    BlockchainTransaction.actor_id == current_user.id,
                    BlockchainTransaction.entity_id.in_(ev_filter),
                    BlockchainTransaction.entity_id.in_(auth_custody_ids),
                    BlockchainTransaction.entity_id.in_(auth_verify_ids),
                )
            )
        ).scalar_one()

    # Security alerts (recent failed/denied events or integrity mismatches)
    sec_stmt = select(SecurityAuditLog).where(SecurityAuditLog.outcome.in_(["FAILURE", "DENIED"]))
    if not is_privileged:
        ev_id_strs = select(cast(EvidenceItem.id, String)).where(EvidenceItem.id.in_(ev_filter))
        sec_stmt = sec_stmt.where(
            or_(SecurityAuditLog.user_id == current_user.id, SecurityAuditLog.entity_id.in_(ev_id_strs))
        )
    sec_alerts_rows = db.execute(sec_stmt.order_by(SecurityAuditLog.created_at.desc()).limit(6)).scalars().all()
    security_alerts = [
        {
            "id": s.id,
            "event_type": s.event_type,
            "outcome": s.outcome,
            "actor_email": s.actor_email,
            "entity_type": s.entity_type,
            "created_at": format_utc_iso(s.created_at),
        }
        for s in sec_alerts_rows
    ]

    unread_notifications = db.execute(
        select(func.count(Notification.id)).where(Notification.user_id == current_user.id, Notification.is_read.is_(False))
    ).scalar_one()
    pending_approvals = (
        db.execute(select(func.count(ApprovalRequest.id)).where(ApprovalRequest.status == "PENDING")).scalar_one()
        if is_privileged
        else db.execute(
            select(func.count(ApprovalRequest.id)).where(
                ApprovalRequest.status == "PENDING", ApprovalRequest.requested_by_id == current_user.id
            )
        ).scalar_one()
    )
    storage_health = EvidenceStorageService().check_health(db=db)

    return {
        "metrics": {
            "total_cases": total_cases,
            "active_cases": active_cases,
            "closed_cases": closed_cases,
            "total_evidence": total_evidence,
            "original_evidence": original_evidence,
            "derivative_evidence": derivative_evidence,
            "lineage_links": lineage_links_count,
            "pending_transfers": pending_transfers,
            "verified_match": verified_match_count,
            "verified_mismatch": verified_mismatch_count,
            "legal_hold_count": legal_hold_count,
            "total_blockchain_tx": total_blockchain_tx,
            "unread_notifications": unread_notifications,
            "pending_approvals": pending_approvals,
        },
        "blockchain": {
            "mode": settings.FABRIC_MODE,
            "channel": settings.FABRIC_CHANNEL_NAME,
            "chaincode": settings.FABRIC_CHAINCODE_NAME,
        },
        "storage": storage_health,
        "charts": {
            "evidence_by_type": evidence_by_type,
            "audit_breakdown": audit_breakdown,
        },
        "recent_activity": recent_activity,
        "recent_verifications": verification_feed,
        "security_alerts": security_alerts,
    }
