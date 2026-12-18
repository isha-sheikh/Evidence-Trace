"""Chain of Custody transfer & acknowledgement endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import authorized_evidence_ids_stmt, get_authorized_evidence, get_current_user, require_roles
from app.core.permissions import CAN_INITIATE_CUSTODY, CAN_READ_ALL_CASES, ROLE_ADMIN, normalize_role
from app.core.time_utils import format_utc_iso
from app.db.models import CustodyEvent, EvidenceItem, User
from app.db.session import get_db
from app.schemas.schemas import (
    CustodyAcknowledgeRequest,
    CustodyEventResponse,
    CustodyTransferCreateRequest,
)
from app.services.audit_service import create_notification, record_access_audit, record_security_audit, resolve_workflow_notifications
from app.services.blockchain import BlockchainService

router = APIRouter(prefix="/custody", tags=["Chain of Custody"])


def _custody_events_to_responses(db: Session, events: list[CustodyEvent]) -> list[CustodyEventResponse]:
    if not events:
        return []
    ev_ids = {row.evidence_id for row in events}
    user_ids = {row.sender_id for row in events} | {row.receiver_id for row in events}
    ev_by_id = {
        e.id: e
        for e in db.execute(select(EvidenceItem).where(EvidenceItem.id.in_(ev_ids))).scalars().all()
    }
    users_by_id = {
        u.id: u
        for u in db.execute(select(User).where(User.id.in_(user_ids))).scalars().all()
    }
    return [
        CustodyEventResponse(
            id=ev_row.id,
            evidence_id=ev_row.evidence_id,
            evidence_code=ev_by_id[ev_row.evidence_id].evidence_code if ev_row.evidence_id in ev_by_id else None,
            evidence_title=ev_by_id[ev_row.evidence_id].title if ev_row.evidence_id in ev_by_id else None,
            sender_id=ev_row.sender_id,
            sender_name=users_by_id[ev_row.sender_id].full_name if ev_row.sender_id in users_by_id else None,
            receiver_id=ev_row.receiver_id,
            receiver_name=users_by_id[ev_row.receiver_id].full_name if ev_row.receiver_id in users_by_id else None,
            location=ev_row.location,
            purpose=ev_row.purpose,
            status=ev_row.status,
            acknowledged_at=ev_row.acknowledged_at,
            acknowledgement_note=ev_row.acknowledgement_note,
            blockchain_tx_id=ev_row.blockchain_tx_id,
            blockchain_mode=ev_row.blockchain_mode,
            created_at=ev_row.created_at,
        )
        for ev_row in events
    ]


def _custody_to_response(db: Session, ev_row: CustodyEvent) -> CustodyEventResponse:
    return _custody_events_to_responses(db, [ev_row])[0]


@router.get("", response_model=list[CustodyEventResponse])
def list_custody_events(
    evidence_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CustodyEventResponse]:
    stmt = select(CustodyEvent)
    if evidence_id:
        _ = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
        stmt = stmt.where(CustodyEvent.evidence_id == evidence_id)
    elif normalize_role(current_user.role) not in CAN_READ_ALL_CASES:
        auth_ev_ids = authorized_evidence_ids_stmt(current_user)
        stmt = stmt.where(
            or_(
                CustodyEvent.sender_id == current_user.id,
                CustodyEvent.receiver_id == current_user.id,
                CustodyEvent.evidence_id.in_(auth_ev_ids),
            )
        )
    if status_filter:
        stmt = stmt.where(CustodyEvent.status == status_filter)
    events = db.execute(stmt.order_by(CustodyEvent.created_at.desc())).scalars().all()
    return _custody_events_to_responses(db, events)


@router.post("/transfer", response_model=CustodyEventResponse, status_code=status.HTTP_201_CREATED)
def initiate_custody_transfer(
    payload: CustodyTransferCreateRequest,
    request: Request,
    current_user: User = Depends(require_roles(*CAN_INITIATE_CUSTODY)),
    db: Session = Depends(get_db),
) -> CustodyEventResponse:
    ev = get_authorized_evidence(db, payload.evidence_id, current_user, require_modify=False)
    if normalize_role(current_user.role) != ROLE_ADMIN and ev.current_custodian_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the current custodian or Administrator may initiate a custody transfer.",
        )

    if payload.receiver_id == ev.current_custodian_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot transfer custody to the current custodian.")

    receiver = db.execute(
        select(User).where(
            User.id == payload.receiver_id,
            User.is_active.is_(True),
            User.is_deleted.is_(False),
            User.is_verified.is_(True),
        )
    ).scalar_one_or_none()
    if receiver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target receiver account not found or inactive.")

    if ev.disposition_status in ("ARCHIVED", "DISPOSED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot transfer custody of {ev.disposition_status.lower()} evidence.",
        )

    pending = db.execute(
        select(CustodyEvent).where(CustodyEvent.evidence_id == ev.id, CustodyEvent.status == "PENDING")
    ).scalar_one_or_none()
    if pending is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending custody transfer already exists for this evidence item.",
        )

    event_id = str(uuid.uuid4())
    tx = BlockchainService().record_transaction(
        db,
        event_type="CUSTODY_INITIATED",
        entity_type="custody",
        entity_id=event_id,
        actor_id=current_user.id,
        payload={
            "custody_event_id": event_id,
            "evidence_id": ev.id,
            "evidence_code": ev.evidence_code,
            "sender_id": current_user.id,
            "receiver_id": receiver.id,
            "location": payload.location.strip(),
            "purpose": payload.purpose.strip(),
        },
    )

    event = CustodyEvent(
        id=event_id,
        evidence_id=ev.id,
        sender_id=current_user.id,
        receiver_id=receiver.id,
        location=payload.location.strip(),
        purpose=payload.purpose.strip(),
        status="PENDING",
        blockchain_tx_id=tx.tx_id,
        blockchain_mode=tx.mode,
    )
    ev.custody_status = "PENDING_TRANSFER"
    db.add(event)

    record_access_audit(
        db,
        evidence_id=ev.id,
        user_id=current_user.id,
        action="TRANSFER",
        request=request,
        metadata={"receiver_id": receiver.id, "location": payload.location.strip(), "status": "PENDING"},
    )
    record_security_audit(
        db,
        event_type="CUSTODY_TRANSFER_INITIATED",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="custody",
        entity_id=event_id,
        request=request,
        details={"evidence_code": ev.evidence_code, "receiver_id": receiver.id, "location": payload.location.strip()},
        blockchain_tx_id=tx.tx_id,
    )
    create_notification(
        db,
        user_id=receiver.id,
        title=f"Incoming Custody Transfer: {ev.evidence_code}",
        message=f"{current_user.full_name} initiated transfer of {ev.title} to {payload.location.strip()}. Acknowledgement required.",
        category="CUSTODY",
        link_path="/notifications",
        dedupe_key=f"custody:pending:{event.id}",
        source_entity_type="custody",
        source_entity_id=event.id,
    )
    db.commit()
    db.refresh(event)
    return _custody_to_response(db, event)


@router.post("/{event_id}/acknowledge", response_model=CustodyEventResponse)
def acknowledge_custody_transfer(
    event_id: str,
    payload: CustodyAcknowledgeRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CustodyEventResponse:
    event = db.execute(select(CustodyEvent).where(CustodyEvent.id == event_id)).scalar_one_or_none()
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Custody event not found.")

    if normalize_role(current_user.role) != ROLE_ADMIN and event.receiver_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the designated receiver or Administrator can acknowledge this transfer.",
        )

    if event.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Custody event is already finalized and cannot be modified.",
        )

    ev = db.execute(select(EvidenceItem).where(EvidenceItem.id == event.evidence_id)).scalar_one()
    now = datetime.now(timezone.utc)
    event.status = payload.decision
    event.acknowledged_at = now
    event.acknowledgement_note = payload.acknowledgement_note.strip()

    if payload.decision == "ACKNOWLEDGED":
        ev.current_custodian_id = event.receiver_id
        ev.custody_status = "IN_CUSTODY"
        tx_event_type = "CUSTODY_ACKNOWLEDGED"
    else:
        ev.custody_status = "IN_CUSTODY"
        tx_event_type = "CUSTODY_REJECTED"

    tx = BlockchainService().record_transaction(
        db,
        event_type=tx_event_type,
        entity_type="custody",
        entity_id=event.id,
        actor_id=current_user.id,
        payload={
            "custody_event_id": event.id,
            "evidence_id": ev.id,
            "decision": payload.decision,
            "receiver_id": event.receiver_id,
            "note": event.acknowledgement_note,
        },
    )
    event.blockchain_tx_id = tx.tx_id
    event.blockchain_mode = tx.mode
    record_security_audit(
        db,
        event_type=tx_event_type,
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="custody",
        entity_id=event.id,
        request=request,
        details={"evidence_code": ev.evidence_code, "decision": payload.decision},
        blockchain_tx_id=tx.tx_id,
    )
    resolve_workflow_notifications(db, user_id=None, source_entity_type="custody", source_entity_id=event.id)
    create_notification(
        db,
        user_id=event.sender_id,
        title=f"Custody Transfer {payload.decision}: {ev.evidence_code}",
        message=(
            f"{current_user.full_name} {payload.decision.lower()} transfer of {ev.title}."
            + (f" Note: {event.acknowledgement_note}" if event.acknowledgement_note else "")
        ),
        category="CUSTODY",
        link_path="/custody",
        dedupe_key=f"custody:decided:{event.id}:{payload.decision}",
        source_entity_type="custody",
        source_entity_id=event.id,
    )
    db.commit()
    db.refresh(event)
    return _custody_to_response(db, event)


@router.get("/report")
def export_custody_report(
    evidence_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    events = list_custody_events(evidence_id=evidence_id, status_filter=None, current_user=current_user, db=db)
    return {
        "generated_at": format_utc_iso(datetime.now(timezone.utc)),
        "generated_by": current_user.email,
        "total_events": len(events),
        "events": [e.model_dump(mode="json") for e in events],
    }


@router.patch("/{event_id}")
@router.put("/{event_id}")
@router.delete("/{event_id}")
def forbid_custody_tampering(event_id: str, current_user: User = Depends(get_current_user)) -> None:
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Custody history is append-only and cannot be silently modified or deleted.",
    )
