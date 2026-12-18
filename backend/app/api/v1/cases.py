"""Forensic Case Management, Notes, Authorization Documents, Timeline & Report endpoints."""

from __future__ import annotations

import html
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_authorized_case, get_current_user, require_roles
from app.core.permissions import (
    CAN_CLOSE_CASE,
    CAN_CREATE_CASE,
    CAN_DELETE_EMPTY_CASE,
    CAN_EDIT_CASE,
    CAN_READ_ALL_CASES,
    ROLE_ADMIN,
    normalize_role,
)
from app.core.rate_limit import limit_upload
from app.core.time_utils import describe_timezone_label, format_report_timestamp, format_utc_iso
from app.db.models import (
    AccessAuditLog,
    CaseDocument,
    CaseMember,
    CaseNote,
    CustodyEvent,
    EvidenceItem,
    EvidenceLineage,
    ForensicCase,
    SecurityAuditLog,
    User,
    VerificationLog,
)
from app.db.session import get_db
from app.schemas.schemas import (
    CaseAssignmentDecisionRequest,
    CaseAssignmentResponse,
    CaseCloseRequest,
    CaseCreateRequest,
    CaseDocumentResponse,
    CaseMemberAssignRequest,
    CaseNoteCreateRequest,
    CaseNoteResponse,
    CaseResponse,
    CaseUpdateRequest,
)
from app.services.audit_service import create_notification, record_security_audit, resolve_workflow_notifications
from app.services.blockchain import BlockchainService
from app.services.pdf_report import DISCLAIMER_TEXT, ForensicPdfBuilder, PdfSection
from app.services.storage import EvidenceStorageService, read_validated_upload

router = APIRouter(prefix="/cases", tags=["Cases"])

VALID_DOC_TYPES = {"WARRANT", "AUTHORIZATION", "SUBPOENA", "CONSENT", "OTHER"}


def _cases_to_responses(db: Session, cases: list[ForensicCase]) -> list[CaseResponse]:
    if not cases:
        return []
    owner_ids = {c.owner_id for c in cases}
    case_ids = [c.id for c in cases]
    owners_by_id = {
        u.id: u
        for u in db.execute(select(User).where(User.id.in_(owner_ids))).scalars().all()
    }
    ev_counts_by_case = {
        cid: int(cnt)
        for cid, cnt in db.execute(
            select(EvidenceItem.case_id, func.count(EvidenceItem.id))
            .where(EvidenceItem.case_id.in_(case_ids))
            .group_by(EvidenceItem.case_id)
        ).all()
    }
    return [
        CaseResponse(
            id=case.id,
            case_number=case.case_number,
            title=case.title,
            description=case.description,
            status=case.status,
            priority=case.priority,
            incident_type=case.incident_type,
            incident_location=case.incident_location,
            incident_date=case.incident_date,
            closed_reason=case.closed_reason,
            closed_at=case.closed_at,
            closed_by_id=case.closed_by_id,
            owner_id=case.owner_id,
            owner_name=owners_by_id[case.owner_id].full_name if case.owner_id in owners_by_id else None,
            evidence_count=ev_counts_by_case.get(case.id, 0),
            created_at=case.created_at,
            updated_at=case.updated_at,
        )
        for case in cases
    ]


def _case_to_response(db: Session, case: ForensicCase) -> CaseResponse:
    return _cases_to_responses(db, [case])[0]


@router.get("/assignments/pending", response_model=list[CaseAssignmentResponse])
def list_my_case_assignments(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CaseAssignmentResponse]:
    """List case assignments assigned to the current investigator for acknowledgement or history review."""
    rows = db.execute(
        select(CaseMember)
        .where(CaseMember.user_id == current_user.id, CaseMember.case_role != "Lead Investigator")
        .order_by(CaseMember.assigned_at.desc())
    ).scalars().all()
    if not rows:
        return []
    case_ids = {row.case_id for row in rows}
    cases_by_id = {
        c.id: c
        for c in db.execute(select(ForensicCase).where(ForensicCase.id.in_(case_ids))).scalars().all()
    }
    assigner_ids = {
        (row.assigned_by or cases_by_id[row.case_id].owner_id)
        for row in rows
        if row.case_id in cases_by_id
    }
    assigners_by_id = (
        {
            u.id: u
            for u in db.execute(select(User).where(User.id.in_(assigner_ids))).scalars().all()
        }
        if assigner_ids
        else {}
    )
    out: list[CaseAssignmentResponse] = []
    for row in rows:
        case = cases_by_id.get(row.case_id)
        if case is None:
            continue
        assigner_id = row.assigned_by or case.owner_id
        assigner = assigners_by_id.get(assigner_id)
        out.append(
            CaseAssignmentResponse(
                case_id=case.id,
                case_number=case.case_number,
                case_title=case.title,
                case_priority=case.priority,
                case_status=case.status,
                case_role=row.case_role,
                assignment_status=row.assignment_status,
                assigned_by_id=assigner_id,
                assigned_by_name=assigner.full_name if assigner else None,
                assigned_at=row.assigned_at,
                responded_at=row.responded_at,
                response_note=row.response_note,
            )
        )
    return out


@router.get("", response_model=list[CaseResponse])
def list_cases(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CaseResponse]:
    if normalize_role(current_user.role) in CAN_READ_ALL_CASES:
        cases = db.execute(select(ForensicCase).order_by(ForensicCase.created_at.desc())).scalars().all()
    else:
        member_case_ids = select(CaseMember.case_id).where(
            CaseMember.user_id == current_user.id,
            CaseMember.assignment_status != "REJECTED",
        )
        cases = (
            db.execute(
                select(ForensicCase)
                .where(or_(ForensicCase.owner_id == current_user.id, ForensicCase.id.in_(member_case_ids)))
                .order_by(ForensicCase.created_at.desc())
            )
            .scalars()
            .all()
        )
    return _cases_to_responses(db, cases)


@router.post("", response_model=CaseResponse, status_code=status.HTTP_201_CREATED)
def create_case(
    payload: CaseCreateRequest,
    request: Request,
    current_user: User = Depends(require_roles(*CAN_CREATE_CASE)),
    db: Session = Depends(get_db),
) -> CaseResponse:
    existing = db.execute(select(ForensicCase).where(ForensicCase.case_number == payload.case_number.strip())).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Case number already exists.")

    case = ForensicCase(
        case_number=payload.case_number.strip(),
        title=payload.title.strip(),
        description=payload.description.strip(),
        priority=payload.priority,
        incident_type=payload.incident_type.strip(),
        incident_location=payload.incident_location.strip(),
        incident_date=payload.incident_date,
        owner_id=current_user.id,
    )
    db.add(case)
    db.flush()
    db.add(
        CaseMember(
            case_id=case.id,
            user_id=current_user.id,
            case_role="Lead Investigator",
            assignment_status="ACCEPTED",
            assigned_by=current_user.id,
        )
    )
    record_security_audit(
        db,
        event_type="CASE_CREATE",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case",
        entity_id=case.id,
        request=request,
        details={"case_number": case.case_number, "priority": case.priority},
    )
    db.commit()
    db.refresh(case)
    return _case_to_response(db, case)


@router.get("/{case_id}", response_model=CaseResponse)
def get_case(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseResponse:
    case = get_authorized_case(db, case_id, current_user, require_write=False)
    return _case_to_response(db, case)


@router.patch("/{case_id}", response_model=CaseResponse)
def update_case(
    case_id: str,
    payload: CaseUpdateRequest,
    request: Request,
    current_user: User = Depends(require_roles(*CAN_EDIT_CASE)),
    db: Session = Depends(get_db),
) -> CaseResponse:
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    role = normalize_role(current_user.role)
    closing_now = payload.status == "CLOSED" and case.status != "CLOSED"
    if closing_now and role not in CAN_CLOSE_CASE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a Forensic Investigator, Senior Investigator / Supervisor, or Administrator may close a case.",
        )
    if payload.title is not None:
        case.title = payload.title.strip()
    if payload.description is not None:
        case.description = payload.description.strip()
    if payload.incident_type is not None:
        case.incident_type = payload.incident_type.strip()
    if payload.incident_location is not None:
        case.incident_location = payload.incident_location.strip()
    if payload.incident_date is not None:
        case.incident_date = payload.incident_date
    if payload.priority is not None:
        case.priority = payload.priority

    closure_tx_id: str | None = None
    if payload.status is not None:
        if payload.status == "CLOSED":
            reason = (payload.closed_reason or case.closed_reason or "").strip()
            if len(reason) < 5:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Closing a case requires a closure reason (at least 5 characters).",
                )
            if closing_now:
                pending_custody = db.execute(
                    select(func.count(CustodyEvent.id))
                    .join(EvidenceItem, EvidenceItem.id == CustodyEvent.evidence_id)
                    .where(EvidenceItem.case_id == case.id, CustodyEvent.status == "PENDING")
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
                    entity_id=case.id,
                    actor_id=current_user.id,
                    payload={"case_id": case.id, "case_number": case.case_number, "closed_reason": reason},
                )
                closure_tx_id = tx.tx_id
                case.closed_at = datetime.now(timezone.utc)
                case.closed_by_id = current_user.id
                db.add(
                    CaseNote(
                        case_id=case.id,
                        author_id=current_user.id,
                        note_type="CLOSURE",
                        content=f"Case closed: {reason}",
                    )
                )
            case.closed_reason = reason
        case.status = payload.status
    case.updated_at = datetime.now(timezone.utc)
    record_security_audit(
        db,
        event_type="CASE_CLOSE" if closing_now else "CASE_UPDATE",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case",
        entity_id=case.id,
        request=request,
        details={"status": case.status, "priority": case.priority, "closed_reason": case.closed_reason},
        blockchain_tx_id=closure_tx_id,
    )
    db.commit()
    db.refresh(case)
    return _case_to_response(db, case)


@router.post("/{case_id}/close", response_model=CaseResponse)
def close_case(
    case_id: str,
    payload: CaseCloseRequest,
    request: Request,
    current_user: User = Depends(require_roles(*CAN_CLOSE_CASE)),
    db: Session = Depends(get_db),
) -> CaseResponse:
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    if case.status == "CLOSED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Case is already closed.")

    pending_custody = db.execute(
        select(func.count(CustodyEvent.id))
        .join(EvidenceItem, EvidenceItem.id == CustodyEvent.evidence_id)
        .where(EvidenceItem.case_id == case.id, CustodyEvent.status == "PENDING")
    ).scalar_one()
    if pending_custody > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Resolve all pending custody transfers in this case before closing it.",
        )

    now = datetime.now(timezone.utc)
    reason = payload.closed_reason.strip()
    tx = BlockchainService().record_transaction(
        db,
        event_type="CASE_CLOSED",
        entity_type="case",
        entity_id=case.id,
        actor_id=current_user.id,
        payload={"case_id": case.id, "case_number": case.case_number, "closed_reason": reason},
    )
    case.status = "CLOSED"
    case.closed_reason = reason
    case.closed_at = now
    case.closed_by_id = current_user.id
    case.updated_at = now
    db.add(
        CaseNote(
            case_id=case.id,
            author_id=current_user.id,
            note_type="CLOSURE",
            content=f"Case closed: {reason}",
        )
    )
    record_security_audit(
        db,
        event_type="CASE_CLOSE",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case",
        entity_id=case.id,
        request=request,
        details={"case_number": case.case_number, "closed_reason": reason},
        blockchain_tx_id=tx.tx_id,
    )
    db.commit()
    db.refresh(case)
    return _case_to_response(db, case)


@router.delete("/{case_id}")
def delete_case(
    case_id: str,
    request: Request,
    current_user: User = Depends(require_roles(*CAN_DELETE_EMPTY_CASE)),
    db: Session = Depends(get_db),
) -> dict:
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    if normalize_role(current_user.role) != ROLE_ADMIN and case.owner_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the case owner or Administrator can delete a case.")
    ev_count = db.execute(select(func.count(EvidenceItem.id)).where(EvidenceItem.case_id == case.id)).scalar_one()
    if ev_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete case with registered digital evidence; close or archive the case instead.",
        )
    record_security_audit(
        db,
        event_type="CASE_DELETE",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case",
        entity_id=case.id,
        request=request,
        details={"case_number": case.case_number},
    )
    db.delete(case)
    db.commit()
    return {"message": "Case deleted."}


@router.get("/{case_id}/members")
def list_case_members(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    case = get_authorized_case(db, case_id, current_user, require_write=False)
    rows = db.execute(select(CaseMember).where(CaseMember.case_id == case.id)).scalars().all()
    user_ids = {row.user_id for row in rows}
    users_by_id = (
        {u.id: u for u in db.execute(select(User).where(User.id.in_(user_ids))).scalars().all()}
        if user_ids
        else {}
    )
    result = []
    for row in rows:
        u = users_by_id.get(row.user_id)
        if u:
            result.append(
                {
                    "user_id": u.id,
                    "full_name": u.full_name,
                    "email": u.email,
                    "role": u.role,
                    "case_role": row.case_role,
                    "assignment_status": row.assignment_status,
                    "responded_at": row.responded_at,
                    "response_note": row.response_note,
                    "assigned_at": row.assigned_at,
                }
            )
    return result


@router.post("/{case_id}/members", status_code=status.HTTP_201_CREATED)
def assign_case_member(
    case_id: str,
    payload: CaseMemberAssignRequest,
    request: Request,
    current_user: User = Depends(require_roles(*CAN_EDIT_CASE)),
    db: Session = Depends(get_db),
) -> dict:
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    if normalize_role(current_user.role) != ROLE_ADMIN and case.owner_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only case owner or Administrator can assign members.")

    target = db.execute(
        select(User).where(
            User.id == payload.user_id,
            User.is_active.is_(True),
            User.is_verified.is_(True),
            User.is_deleted.is_(False),
        )
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found.")

    existing = db.execute(
        select(CaseMember).where(CaseMember.case_id == case.id, CaseMember.user_id == target.id)
    ).scalar_one_or_none()
    if existing is not None and existing.assignment_status != "REJECTED":
        return {"message": "Member already assigned to case.", "assignment_status": existing.assignment_status}

    if existing is None:
        db.add(
            CaseMember(
                case_id=case.id,
                user_id=target.id,
                case_role=payload.case_role,
                assignment_status="PENDING",
                assigned_by=current_user.id,
            )
        )
    else:
        existing.case_role = payload.case_role
        existing.assignment_status = "PENDING"
        existing.responded_at = None
        existing.response_note = ""
        existing.assigned_by = current_user.id
        existing.assigned_at = datetime.now(timezone.utc)

    source_ref = f"{case.id}:{target.id}"
    create_notification(
        db,
        user_id=target.id,
        title=f"Case Assignment: {case.case_number}",
        message=f"{current_user.full_name} assigned you as {payload.case_role} on {case.title}. Accept or reject in Notifications & Workflows.",
        category="CASE",
        link_path="/notifications",
        dedupe_key=f"case:assign:{case.id}:{target.id}",
        source_entity_type="case_member",
        source_entity_id=source_ref,
    )
    record_security_audit(
        db,
        event_type="CASE_MEMBER_ASSIGN",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case",
        entity_id=case.id,
        request=request,
        details={"member_id": target.id, "case_role": payload.case_role, "assignment_status": "PENDING"},
    )
    db.commit()
    return {"message": "Member assigned to case (awaiting acceptance).", "assignment_status": "PENDING"}


@router.post("/{case_id}/members/respond", response_model=CaseAssignmentResponse)
def respond_to_case_assignment(
    case_id: str,
    payload: CaseAssignmentDecisionRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseAssignmentResponse:
    case = db.execute(select(ForensicCase).where(ForensicCase.id == case_id)).scalar_one_or_none()
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")

    member = db.execute(
        select(CaseMember).where(CaseMember.case_id == case.id, CaseMember.user_id == current_user.id)
    ).scalar_one_or_none()
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the assigned investigator can accept or reject this case assignment.",
        )
    if member.assignment_status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Case assignment is already finalized ({member.assignment_status}).",
        )

    now = datetime.now(timezone.utc)
    member.assignment_status = payload.decision
    member.responded_at = now
    member.response_note = payload.note.strip()

    source_ref = f"{case.id}:{current_user.id}"
    resolve_workflow_notifications(db, user_id=current_user.id, source_entity_type="case_member", source_entity_id=source_ref)

    notify_target_id = member.assigned_by or case.owner_id
    if notify_target_id and notify_target_id != current_user.id:
        create_notification(
            db,
            user_id=notify_target_id,
            title=f"Case Assignment {payload.decision}: {case.case_number}",
            message=(
                f"{current_user.full_name} {payload.decision.lower()} assignment ({member.case_role}) on {case.title}."
                + (f" Reason: {member.response_note}" if member.response_note else "")
            ),
            category="CASE",
            link_path="/cases",
            dedupe_key=f"case:assign:resp:{case.id}:{current_user.id}:{payload.decision}",
            source_entity_type="case",
            source_entity_id=case.id,
        )

    record_security_audit(
        db,
        event_type=f"CASE_ASSIGNMENT_{payload.decision}",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case",
        entity_id=case.id,
        request=request,
        details={"case_number": case.case_number, "case_role": member.case_role, "note": member.response_note},
    )
    db.commit()
    db.refresh(member)
    assigner = db.execute(select(User).where(User.id == (member.assigned_by or case.owner_id))).scalar_one_or_none()
    return CaseAssignmentResponse(
        case_id=case.id,
        case_number=case.case_number,
        case_title=case.title,
        case_priority=case.priority,
        case_status=case.status,
        case_role=member.case_role,
        assignment_status=member.assignment_status,
        assigned_by_id=member.assigned_by or case.owner_id,
        assigned_by_name=assigner.full_name if assigner else None,
        assigned_at=member.assigned_at,
        responded_at=member.responded_at,
        response_note=member.response_note,
    )


@router.delete("/{case_id}/members/{user_id}")
def remove_case_member(
    case_id: str,
    user_id: str,
    request: Request,
    current_user: User = Depends(require_roles(*CAN_EDIT_CASE)),
    db: Session = Depends(get_db),
) -> dict:
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    if normalize_role(current_user.role) != ROLE_ADMIN and case.owner_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only case owner or Administrator can remove members.")
    if user_id == case.owner_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot remove the case owner from the case.")

    member = db.execute(
        select(CaseMember).where(CaseMember.case_id == case.id, CaseMember.user_id == user_id)
    ).scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case member not found.")
    db.delete(member)
    record_security_audit(
        db,
        event_type="CASE_MEMBER_REMOVE",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case",
        entity_id=case.id,
        request=request,
        details={"removed_user_id": user_id},
    )
    db.commit()
    return {"message": "Member removed from case."}


@router.get("/{case_id}/notes", response_model=list[CaseNoteResponse])
def list_case_notes(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CaseNoteResponse]:
    case = get_authorized_case(db, case_id, current_user, require_write=False)
    notes = db.execute(
        select(CaseNote).where(CaseNote.case_id == case.id).order_by(CaseNote.created_at.desc())
    ).scalars().all()
    author_ids = {n.author_id for n in notes}
    users_by_id = (
        {u.id: u for u in db.execute(select(User).where(User.id.in_(author_ids))).scalars().all()}
        if author_ids
        else {}
    )
    out: list[CaseNoteResponse] = []
    for n in notes:
        u = users_by_id.get(n.author_id)
        out.append(
            CaseNoteResponse(
                id=n.id,
                case_id=n.case_id,
                author_id=n.author_id,
                author_name=u.full_name if u else None,
                note_type=n.note_type,
                content=n.content,
                created_at=n.created_at,
            )
        )
    return out


@router.post("/{case_id}/notes", response_model=CaseNoteResponse, status_code=status.HTTP_201_CREATED)
def add_case_note(
    case_id: str,
    payload: CaseNoteCreateRequest,
    request: Request,
    current_user: User = Depends(require_roles(*CAN_EDIT_CASE)),
    db: Session = Depends(get_db),
) -> CaseNoteResponse:
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    note = CaseNote(
        case_id=case.id,
        author_id=current_user.id,
        note_type=payload.note_type,
        content=payload.content.strip(),
    )
    db.add(note)
    record_security_audit(
        db,
        event_type="CASE_NOTE_ADDED",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case",
        entity_id=case.id,
        request=request,
        details={"note_type": note.note_type},
    )
    db.commit()
    db.refresh(note)
    return CaseNoteResponse(
        id=note.id,
        case_id=note.case_id,
        author_id=note.author_id,
        author_name=current_user.full_name,
        note_type=note.note_type,
        content=note.content,
        created_at=note.created_at,
    )


@router.get("/{case_id}/documents", response_model=list[CaseDocumentResponse])
def list_case_documents(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CaseDocumentResponse]:
    case = get_authorized_case(db, case_id, current_user, require_write=False)
    docs = db.execute(
        select(CaseDocument).where(CaseDocument.case_id == case.id).order_by(CaseDocument.created_at.desc())
    ).scalars().all()
    uploader_ids = {d.uploaded_by_id for d in docs}
    users_by_id = (
        {u.id: u for u in db.execute(select(User).where(User.id.in_(uploader_ids))).scalars().all()}
        if uploader_ids
        else {}
    )
    out: list[CaseDocumentResponse] = []
    for d in docs:
        u = users_by_id.get(d.uploaded_by_id)
        out.append(
            CaseDocumentResponse(
                id=d.id,
                case_id=d.case_id,
                uploaded_by_id=d.uploaded_by_id,
                uploaded_by_name=u.full_name if u else None,
                title=d.title,
                doc_type=d.doc_type,
                original_filename=d.original_filename,
                mime_type=d.mime_type,
                file_size_bytes=d.file_size_bytes,
                sha256_hash=d.sha256_hash,
                created_at=d.created_at,
            )
        )
    return out


@router.post("/{case_id}/documents", response_model=CaseDocumentResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(limit_upload)])
async def upload_case_document(
    case_id: str,
    request: Request,
    title: str = Form(..., min_length=2, max_length=255),
    doc_type: str = Form(default="AUTHORIZATION"),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles(*CAN_EDIT_CASE)),
    db: Session = Depends(get_db),
) -> CaseDocumentResponse:
    if doc_type not in VALID_DOC_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid doc_type.")
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    safe_name, content_type, raw_bytes, sha256_hex = await read_validated_upload(file)
    doc_code = f"DOC-{uuid.uuid4().hex[:8].upper()}"
    bucket, object_key, iv_b64 = EvidenceStorageService().store_encrypted(case.id, doc_code, safe_name, raw_bytes)

    doc = CaseDocument(
        case_id=case.id,
        uploaded_by_id=current_user.id,
        title=title.strip(),
        doc_type=doc_type,
        original_filename=safe_name,
        mime_type=content_type,
        file_size_bytes=len(raw_bytes),
        sha256_hash=sha256_hex,
        minio_bucket=bucket,
        minio_object_key=object_key,
        encryption_iv_b64=iv_b64,
    )
    db.add(doc)
    record_security_audit(
        db,
        event_type="CASE_DOC_UPLOADED",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case",
        entity_id=case.id,
        request=request,
        details={"doc_type": doc_type, "filename": safe_name, "sha256": sha256_hex},
    )
    db.commit()
    db.refresh(doc)
    return CaseDocumentResponse(
        id=doc.id,
        case_id=doc.case_id,
        uploaded_by_id=doc.uploaded_by_id,
        uploaded_by_name=current_user.full_name,
        title=doc.title,
        doc_type=doc.doc_type,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        sha256_hash=doc.sha256_hash,
        created_at=doc.created_at,
    )


@router.get("/{case_id}/documents/{doc_id}/download")
def download_case_document(
    case_id: str,
    doc_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    case = get_authorized_case(db, case_id, current_user, require_write=False)
    doc = db.execute(
        select(CaseDocument).where(CaseDocument.id == doc_id, CaseDocument.case_id == case.id)
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case document not found.")
    # Derive doc_code segment from object_key: cases/{case_id}/{doc_code}/...
    parts = doc.minio_object_key.split("/")
    doc_code = parts[2] if len(parts) > 2 else "DOC"
    plaintext = EvidenceStorageService().retrieve_decrypted(
        doc.minio_bucket, doc.minio_object_key, doc.encryption_iv_b64, case.id, doc_code
    )
    return Response(
        content=plaintext,
        media_type=doc.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{doc.original_filename}"',
            "X-Content-Type-Options": "nosniff",
            "X-Document-SHA256": doc.sha256_hash,
        },
    )


@router.get("/{case_id}/timeline")
def get_case_timeline(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    case = get_authorized_case(db, case_id, current_user, require_write=False)
    events: list[dict] = [
        {
            "timestamp": format_utc_iso(case.created_at),
            "category": "CASE",
            "title": f"Case {case.case_number} Opened",
            "detail": case.title,
        }
    ]
    if case.closed_at:
        events.append({
            "timestamp": format_utc_iso(case.closed_at),
            "category": "CASE_CLOSED",
            "title": f"Case {case.case_number} Closed",
            "detail": case.closed_reason or "Closed",
        })

    case_notes = db.execute(select(CaseNote).where(CaseNote.case_id == case.id)).scalars().all()
    note_author_ids = {n.author_id for n in case_notes}
    note_authors = (
        {u.id: u for u in db.execute(select(User).where(User.id.in_(note_author_ids))).scalars().all()}
        if note_author_ids
        else {}
    )
    for n in case_notes:
        u = note_authors.get(n.author_id)
        events.append({
            "timestamp": format_utc_iso(n.created_at),
            "category": "NOTE",
            "title": f"Note ({n.note_type}) by {u.full_name if u else 'Analyst'}",
            "detail": n.content,
        })

    for d in db.execute(select(CaseDocument).where(CaseDocument.case_id == case.id)).scalars().all():
        events.append({
            "timestamp": format_utc_iso(d.created_at),
            "category": "DOCUMENT",
            "title": f"Authorization Document: {d.title}",
            "detail": f"{d.doc_type} • {d.original_filename} • SHA-256 {d.sha256_hash[:16]}…",
        })

    ev_items = db.execute(select(EvidenceItem).where(EvidenceItem.case_id == case.id)).scalars().all()
    ev_ids = [e.id for e in ev_items]
    for e in ev_items:
        events.append({
            "timestamp": format_utc_iso(e.created_at),
            "category": "EVIDENCE" if e.generation == 0 else "DERIVATIVE",
            "title": f"{e.evidence_code} Registered (Gen {e.generation})",
            "detail": f"{e.title} • SHA-256 {e.sha256_hash[:16]}… • TX {e.blockchain_tx_id or '—'}",
        })

    if ev_ids:
        for c in db.execute(select(CustodyEvent).where(CustodyEvent.evidence_id.in_(ev_ids))).scalars().all():
            events.append({
                "timestamp": format_utc_iso(c.created_at),
                "category": "CUSTODY",
                "title": f"Custody Transfer ({c.status})",
                "detail": f"Location: {c.location} • Purpose: {c.purpose}",
            })
        for v in db.execute(select(VerificationLog).where(VerificationLog.evidence_id.in_(ev_ids))).scalars().all():
            events.append({
                "timestamp": format_utc_iso(v.created_at),
                "category": "VERIFICATION",
                "title": f"Integrity Check: {v.result}",
                "detail": f"File: {v.uploaded_filename} • SHA-256 {v.computed_sha256[:16]}…",
            })

    events.sort(key=lambda item: item["timestamp"], reverse=True)
    return events


@router.get("/{case_id}/report")
def generate_case_forensic_report(
    case_id: str,
    request: Request,
    fmt: str = Query(default="json", pattern="^(json|html|pdf)$"),
    tz: str | None = Query(default=None),
    utc_offset_minutes: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = get_authorized_case(db, case_id, current_user, require_write=False)
    case_resp = _case_to_response(db, case).model_dump(mode="json")
    ev_items = db.execute(
        select(EvidenceItem).where(EvidenceItem.case_id == case.id).order_by(EvidenceItem.created_at.asc())
    ).scalars().all()
    ev_ids = [e.id for e in ev_items]
    edges = (
        db.execute(select(EvidenceLineage).where(EvidenceLineage.child_evidence_id.in_(ev_ids))).scalars().all()
        if ev_ids
        else []
    )
    custody = (
        db.execute(select(CustodyEvent).where(CustodyEvent.evidence_id.in_(ev_ids)).order_by(CustodyEvent.created_at.asc())).scalars().all()
        if ev_ids
        else []
    )
    verifies = (
        db.execute(select(VerificationLog).where(VerificationLog.evidence_id.in_(ev_ids)).order_by(VerificationLog.created_at.desc())).scalars().all()
        if ev_ids
        else []
    )
    notes = db.execute(select(CaseNote).where(CaseNote.case_id == case.id).order_by(CaseNote.created_at.asc())).scalars().all()
    docs = db.execute(select(CaseDocument).where(CaseDocument.case_id == case.id).order_by(CaseDocument.created_at.asc())).scalars().all()

    record_security_audit(
        db,
        event_type="REPORT_EXPORT",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="case",
        entity_id=case.id,
        request=request,
        details={"case_number": case.case_number, "format": fmt},
    )
    db.commit()

    now_utc = datetime.now(timezone.utc)
    tz_label = describe_timezone_label(tz, utc_offset_minutes, at_instant=now_utc)
    report_data = {
        "report_generated_at": format_utc_iso(now_utc),
        "generated_by": {"id": current_user.id, "full_name": current_user.full_name, "email": current_user.email, "role": current_user.role},
        "case": case_resp,
        "authorization_documents": [
            {"id": d.id, "title": d.title, "doc_type": d.doc_type, "filename": d.original_filename, "sha256_hash": d.sha256_hash, "created_at": format_utc_iso(d.created_at)}
            for d in docs
        ],
        "notes": [
            {"id": n.id, "note_type": n.note_type, "content": n.content, "created_at": format_utc_iso(n.created_at)}
            for n in notes
        ],
        "evidence_items": [
            {
                "id": e.id,
                "evidence_code": e.evidence_code,
                "title": e.title,
                "generation": e.generation,
                "evidence_type": e.evidence_type,
                "original_filename": e.original_filename,
                "sha256_hash": e.sha256_hash,
                "storage_location": e.storage_location,
                "legal_hold": e.legal_hold,
                "disposition_status": e.disposition_status,
                "custody_status": e.custody_status,
                "blockchain_tx_id": e.blockchain_tx_id,
                "blockchain_mode": e.blockchain_mode,
                "created_at": format_utc_iso(e.created_at),
            }
            for e in ev_items
        ],
        "lineage_edges": [
            {
                "parent_evidence_id": ed.parent_evidence_id,
                "child_evidence_id": ed.child_evidence_id,
                "parent_hash": ed.parent_hash,
                "child_hash": ed.child_hash,
                "operation": ed.operation,
                "tool_name": ed.tool_name,
                "tool_version": ed.tool_version,
                "blockchain_tx_id": ed.blockchain_tx_id,
                "created_at": format_utc_iso(ed.created_at),
            }
            for ed in edges
        ],
        "custody_events": [
            {
                "id": c.id,
                "evidence_id": c.evidence_id,
                "sender_id": c.sender_id,
                "receiver_id": c.receiver_id,
                "location": c.location,
                "purpose": c.purpose,
                "status": c.status,
                "acknowledged_at": format_utc_iso(c.acknowledged_at) if c.acknowledged_at else None,
                "blockchain_tx_id": c.blockchain_tx_id,
            }
            for c in custody
        ],
        "verification_logs": [
            {
                "id": v.id,
                "evidence_id": v.evidence_id,
                "uploaded_filename": v.uploaded_filename,
                "computed_sha256": v.computed_sha256,
                "registered_sha256": v.registered_sha256,
                "result": v.result,
                "blockchain_tx_id": v.blockchain_tx_id,
                "created_at": format_utc_iso(v.created_at),
            }
            for v in verifies
        ],
    }

    if fmt == "json":
        return report_data

    if fmt == "pdf":
        report_id = f"CERT-{now_utc.strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
        ev_map = {e.id: e for e in ev_items}
        allowed_entities = {case.id, *ev_ids}
        case_audit_events = (
            db.execute(
                select(AccessAuditLog)
                .where(AccessAuditLog.evidence_id.in_(ev_ids))
                .order_by(AccessAuditLog.created_at.desc())
                .limit(60)
            )
            .scalars()
            .all()
            if ev_ids
            else []
        )
        case_security_events = (
            db.execute(
                select(SecurityAuditLog)
                .where(SecurityAuditLog.entity_id.in_(allowed_entities))
                .order_by(SecurityAuditLog.created_at.desc())
                .limit(60)
            )
            .scalars()
            .all()
        )
        builder = ForensicPdfBuilder(
            report_id=report_id,
            title="CASE FORENSIC AUDIT CERTIFICATE",
            subtitle=f"{case.case_number} - {case.title}",
            generated_at=format_report_timestamp(now_utc, tz, utc_offset_minutes),
            generated_by=f"{current_user.full_name} ({current_user.email})",
            timezone_label=tz_label,
        )
        builder.add_section(
            PdfSection(
                heading="1. Case Summary",
                kv_rows=[
                    ("Case Number / ID", f"{case.case_number} ({case.id})"),
                    ("Title & Priority", f"{case.title} [{case.priority}] | Status: {case.status}"),
                    ("Incident Type", f"{case.incident_type} @ {case.incident_location or 'Unspecified'}"),
                    ("Closure Reason", case.closed_reason or "Case Active"),
                ],
            )
        )
        builder.add_section(
            PdfSection(
                heading=f"2. Evidence & Baseline Hashes ({len(ev_items)})",
                items=[
                    [
                        f"{e.evidence_code} (Gen {e.generation}) - {e.title} [{e.evidence_type}]",
                        f"SHA-256: {e.sha256_hash}",
                        f"Location: {e.storage_location} | Custody: {e.custody_status} | TX: {e.blockchain_tx_id or 'N/A'} ({e.blockchain_mode})",
                    ]
                    for e in ev_items
                ],
            )
        )
        builder.add_section(
            PdfSection(
                heading=f"3. Lineage & Custody Summary ({len(edges)} Edges, {len(custody)} Transfers)",
                items=[
                    *[
                        [
                            f"Lineage: {ev_map[ed.parent_evidence_id].evidence_code if ed.parent_evidence_id in ev_map else ed.parent_evidence_id} -> "
                            f"{ev_map[ed.child_evidence_id].evidence_code if ed.child_evidence_id in ev_map else ed.child_evidence_id} ({ed.operation})",
                            f"Tool: {ed.tool_name} v{ed.tool_version} | Child Hash: {ed.child_hash} | TX: {ed.blockchain_tx_id or 'N/A'}",
                        ]
                        for ed in edges
                    ],
                    *[
                        [
                            f"Custody [{c.status}]: {ev_map[c.evidence_id].evidence_code if c.evidence_id in ev_map else c.evidence_id} | {c.location}",
                            f"Purpose: {c.purpose} | Time: {format_report_timestamp(c.created_at, tz, utc_offset_minutes)} | TX: {c.blockchain_tx_id or 'N/A'}",
                        ]
                        for c in custody
                    ],
                ],
            )
        )
        builder.add_section(
            PdfSection(
                heading=f"4. Relevant Case & Evidence Audit Events ({len(case_audit_events) + len(case_security_events)})",
                items=[
                    *[
                        [
                            f"[ACCESS:{a.action}] {ev_map[a.evidence_id].evidence_code if a.evidence_id in ev_map else a.evidence_id} | Time: {format_report_timestamp(a.created_at, tz, utc_offset_minutes)}",
                            f"IP: {a.ip_address or 'N/A'} | TX: {a.blockchain_tx_id or 'N/A'} ({a.blockchain_mode})",
                        ]
                        for a in case_audit_events[:40]
                    ],
                    *[
                        [
                            f"[{s.outcome}] {s.event_type} | Actor: {s.actor_email}",
                            f"Time: {format_report_timestamp(s.created_at, tz, utc_offset_minutes)} | TX: {s.blockchain_tx_id or 'N/A'}",
                        ]
                        for s in case_security_events[:40]
                    ],
                ],
            )
        )
        builder.add_disclaimer_box(DISCLAIMER_TEXT)
        return Response(
            content=builder.build_bytes(),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{case.case_number}-audit-certificate.pdf"',
                "X-Content-Type-Options": "nosniff",
                "X-Report-Id": report_id,
            },
        )

    # Safe HTML report (all user fields HTML-escaped to prevent XSS)
    esc = html.escape
    ev_rows = "".join(
        f"<tr><td>{esc(e['evidence_code'])}</td><td>G{e['generation']}</td><td>{esc(e['title'])}</td>"
        f"<td><code>{esc(e['sha256_hash'])}</code></td><td>{esc(e['storage_location'])}</td>"
        f"<td>{esc(e['blockchain_tx_id'] or '—')} ({esc(e['blockchain_mode'])})</td></tr>"
        for e in report_data["evidence_items"]
    )
    ver_rows = "".join(
        f"<tr><td>{esc(format_report_timestamp(v.created_at, tz, utc_offset_minutes))}</td><td>{esc(v.uploaded_filename)}</td>"
        f"<td>{esc(v.result)}</td><td><code>{esc(v.computed_sha256)}</code></td></tr>"
        for v in verifies
    )
    html_generated = format_report_timestamp(now_utc, tz, utc_offset_minutes)
    html_doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Forensic Case Report — {esc(case.case_number)}</title>
<style>body{{font-family:system-ui,sans-serif;background:#070e1c;color:#e2e8f0;padding:32px;max-width:1080px;margin:auto}}
h1,h2{{color:#22d3ee}}table{{width:100%;border-collapse:collapse;margin:12px 0 24px}}
th,td{{border:1px solid #1e3a5f;padding:8px;text-align:left;font-size:12px}}th{{background:#0b1526;color:#67e8f9}}
code{{font-family:monospace;color:#5eead4;word-break:break-all}}</style></head>
<body>
<h1>EvidenceTrace Forensic Case Report</h1>
<p><strong>Case:</strong> {esc(case.case_number)} — {esc(case.title)} | <strong>Status:</strong> {esc(case.status)} | <strong>Priority:</strong> {esc(case.priority)}</p>
<p><strong>Incident:</strong> {esc(case.incident_type)} ({esc(case.incident_location or 'Unspecified')})</p>
{"<p><strong>Closure Reason:</strong> " + esc(case.closed_reason) + "</p>" if case.closed_reason else ""}
<p><strong>Generated By:</strong> {esc(current_user.full_name)} ({esc(current_user.email)}) at {esc(html_generated)} | <strong>Display Timezone:</strong> {esc(tz_label)} (Stored: UTC)</p>
<h2>Registered Evidence &amp; Derivatives ({len(report_data['evidence_items'])})</h2>
<table><thead><tr><th>Code</th><th>Gen</th><th>Title</th><th>SHA-256</th><th>Location</th><th>Ledger TX</th></tr></thead>
<tbody>{ev_rows or '<tr><td colspan="6">None</td></tr>'}</tbody></table>
<h2>Integrity Verification History ({len(report_data['verification_logs'])})</h2>
<table><thead><tr><th>Timestamp</th><th>Artifact</th><th>Verdict</th><th>Computed SHA-256</th></tr></thead>
<tbody>{ver_rows or '<tr><td colspan="4">None</td></tr>'}</tbody></table>
</body></html>"""
    return Response(
        content=html_doc,
        media_type="text/html",
        headers={"Content-Disposition": f'attachment; filename="{case.case_number}-forensic-report.html"'},
    )
