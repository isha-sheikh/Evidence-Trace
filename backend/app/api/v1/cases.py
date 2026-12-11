"""Forensic Case Management endpoints with strict RBAC and IDOR protections."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_authorized_case, get_current_user, require_roles
from app.db.models import CaseMember, EvidenceItem, ForensicCase, User
from app.db.session import get_db
from app.schemas.schemas import (
    CaseCreateRequest,
    CaseMemberAssignRequest,
    CaseResponse,
    CaseUpdateRequest,
)

router = APIRouter(prefix="/cases", tags=["Cases"])


def _case_to_response(db: Session, case: ForensicCase) -> CaseResponse:
    owner = db.execute(select(User).where(User.id == case.owner_id)).scalar_one_or_none()
    ev_count = db.execute(select(func.count(EvidenceItem.id)).where(EvidenceItem.case_id == case.id)).scalar_one()
    return CaseResponse(
        id=case.id,
        case_number=case.case_number,
        title=case.title,
        description=case.description,
        status=case.status,
        priority=case.priority,
        owner_id=case.owner_id,
        owner_name=owner.full_name if owner else None,
        evidence_count=ev_count,
        created_at=case.created_at,
        updated_at=case.updated_at,
    )


@router.get("", response_model=list[CaseResponse])
def list_cases(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CaseResponse]:
    if current_user.role in ("Administrator", "Verifier"):
        cases = db.execute(select(ForensicCase).order_by(ForensicCase.created_at.desc())).scalars().all()
    else:
        member_case_ids = select(CaseMember.case_id).where(CaseMember.user_id == current_user.id)
        cases = (
            db.execute(
                select(ForensicCase)
                .where(or_(ForensicCase.owner_id == current_user.id, ForensicCase.id.in_(member_case_ids)))
                .order_by(ForensicCase.created_at.desc())
            )
            .scalars()
            .all()
        )
    return [_case_to_response(db, c) for c in cases]


@router.post("", response_model=CaseResponse, status_code=status.HTTP_201_CREATED)
def create_case(
    payload: CaseCreateRequest,
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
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
        owner_id=current_user.id,
    )
    db.add(case)
    db.flush()
    db.add(CaseMember(case_id=case.id, user_id=current_user.id, case_role="Lead Investigator", assigned_by=current_user.id))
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
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> CaseResponse:
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    if payload.title is not None:
        case.title = payload.title.strip()
    if payload.description is not None:
        case.description = payload.description.strip()
    if payload.status is not None:
        case.status = payload.status
    if payload.priority is not None:
        case.priority = payload.priority
    case.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(case)
    return _case_to_response(db, case)


@router.delete("/{case_id}")
def delete_case(
    case_id: str,
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> dict:
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    if current_user.role != "Administrator" and case.owner_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the case owner or Administrator can delete a case.")
    ev_count = db.execute(select(func.count(EvidenceItem.id)).where(EvidenceItem.case_id == case.id)).scalar_one()
    if ev_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete case with registered digital evidence; close or archive the case instead.",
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
    result = []
    for row in rows:
        u = db.execute(select(User).where(User.id == row.user_id)).scalar_one_or_none()
        if u:
            result.append(
                {
                    "user_id": u.id,
                    "full_name": u.full_name,
                    "email": u.email,
                    "role": u.role,
                    "case_role": row.case_role,
                    "assigned_at": row.assigned_at,
                }
            )
    return result


@router.post("/{case_id}/members", status_code=status.HTTP_201_CREATED)
def assign_case_member(
    case_id: str,
    payload: CaseMemberAssignRequest,
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> dict:
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    if current_user.role != "Administrator" and case.owner_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only case owner or Administrator can assign members.")

    target = db.execute(select(User).where(User.id == payload.user_id, User.is_active.is_(True), User.is_deleted.is_(False))).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found.")

    existing = db.execute(
        select(CaseMember).where(CaseMember.case_id == case.id, CaseMember.user_id == target.id)
    ).scalar_one_or_none()
    if existing is None:
        db.add(CaseMember(case_id=case.id, user_id=target.id, case_role=payload.case_role, assigned_by=current_user.id))
        db.commit()
    return {"message": "Member assigned to case."}


@router.delete("/{case_id}/members/{user_id}")
def remove_case_member(
    case_id: str,
    user_id: str,
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> dict:
    case = get_authorized_case(db, case_id, current_user, require_write=True)
    if current_user.role != "Administrator" and case.owner_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only case owner or Administrator can remove members.")
    if user_id == case.owner_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot remove the case owner from the case.")

    member = db.execute(
        select(CaseMember).where(CaseMember.case_id == case.id, CaseMember.user_id == user_id)
    ).scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case member not found.")
    db.delete(member)
    db.commit()
    return {"message": "Member removed from case."}
