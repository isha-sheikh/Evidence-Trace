"""Chain of Custody transfer & acknowledgement endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import authorized_evidence_ids_stmt, get_authorized_evidence, get_current_user, require_roles
from app.db.models import CustodyEvent, EvidenceItem, User
from app.db.session import get_db
from app.schemas.schemas import (
    CustodyAcknowledgeRequest,
    CustodyEventResponse,
    CustodyTransferCreateRequest,
)
from app.services.audit_service import record_access_audit
from app.services.blockchain import BlockchainService

router = APIRouter(prefix="/custody", tags=["Chain of Custody"])


def _custody_to_response(db: Session, ev_row: CustodyEvent) -> CustodyEventResponse:
    evidence = db.execute(select(EvidenceItem).where(EvidenceItem.id == ev_row.evidence_id)).scalar_one_or_none()
    sender = db.execute(select(User).where(User.id == ev_row.sender_id)).scalar_one_or_none()
    receiver = db.execute(select(User).where(User.id == ev_row.receiver_id)).scalar_one_or_none()
    return CustodyEventResponse(
        id=ev_row.id,
        evidence_id=ev_row.evidence_id,
        evidence_code=evidence.evidence_code if evidence else None,
        evidence_title=evidence.title if evidence else None,
        sender_id=ev_row.sender_id,
        sender_name=sender.full_name if sender else None,
        receiver_id=ev_row.receiver_id,
        receiver_name=receiver.full_name if receiver else None,
        location=ev_row.location,
        purpose=ev_row.purpose,
        status=ev_row.status,
        acknowledged_at=ev_row.acknowledged_at,
        acknowledgement_note=ev_row.acknowledgement_note,
        blockchain_tx_id=ev_row.blockchain_tx_id,
        blockchain_mode=ev_row.blockchain_mode,
        created_at=ev_row.created_at,
    )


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
    elif current_user.role not in ("Administrator", "Verifier"):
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
    return [_custody_to_response(db, c) for c in events]


@router.post("/transfer", response_model=CustodyEventResponse, status_code=status.HTTP_201_CREATED)
def initiate_custody_transfer(
    payload: CustodyTransferCreateRequest,
    request: Request,
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> CustodyEventResponse:
    ev = get_authorized_evidence(db, payload.evidence_id, current_user, require_modify=False)
    if current_user.role != "Administrator" and ev.current_custodian_id != current_user.id:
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
    db.commit()
    db.refresh(event)
    return _custody_to_response(db, event)


@router.post("/{event_id}/acknowledge", response_model=CustodyEventResponse)
def acknowledge_custody_transfer(
    event_id: str,
    payload: CustodyAcknowledgeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CustodyEventResponse:
    event = db.execute(select(CustodyEvent).where(CustodyEvent.id == event_id)).scalar_one_or_none()
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Custody event not found.")

    if current_user.role != "Administrator" and event.receiver_id != current_user.id:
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
    db.commit()
    db.refresh(event)
    return _custody_to_response(db, event)


@router.patch("/{event_id}")
@router.put("/{event_id}")
@router.delete("/{event_id}")
def forbid_custody_tampering(event_id: str, current_user: User = Depends(get_current_user)) -> None:
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Custody history is append-only and cannot be silently modified or deleted.",
    )
