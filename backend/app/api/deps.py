"""Authentication, RBAC, RLS binding, and IDOR ownership verification dependencies."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.models import CaseMember, CustodyEvent, EvidenceItem, ForensicCase, RevokedToken, User
from app.db.session import apply_rls_context, get_db

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    jti = payload.get("jti")
    user_id = payload.get("sub")
    iat = payload.get("iat")
    if not jti or not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token.")

    revoked = db.execute(select(RevokedToken).where(RevokedToken.jti == jti)).scalar_one_or_none()
    if revoked is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has been invalidated.")

    user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None or not user.is_active or user.is_deleted:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive or unavailable.")

    if user.tokens_valid_after is not None and iat is not None:
        valid_after = user.tokens_valid_after
        if valid_after.tzinfo is None:
            valid_after = valid_after.replace(tzinfo=timezone.utc)
        if datetime.fromtimestamp(float(iat), tz=timezone.utc) <= valid_after:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired due to security update.")

    if not user.is_verified:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Email verification required.")

    apply_rls_context(db, user.id, user.role)
    return user


def get_current_token_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if not credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    try:
        return decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.")


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    def _guard(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions for this operation.",
            )
        return current_user

    return _guard


def get_authorized_case(
    db: Session,
    case_id: str,
    user: User,
    *,
    require_write: bool = False,
) -> ForensicCase:
    case = db.execute(select(ForensicCase).where(ForensicCase.id == case_id)).scalar_one_or_none()
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found.")

    if user.role == "Administrator":
        return case

    if require_write:
        if user.role != "Investigator":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Write access denied for this role.")
        is_member = db.execute(
            select(CaseMember).where(CaseMember.case_id == case.id, CaseMember.user_id == user.id)
        ).scalar_one_or_none()
        if case.owner_id != user.id and is_member is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have write access to this case.")
        return case

    if user.role == "Verifier":
        return case

    is_member = db.execute(
        select(CaseMember).where(CaseMember.case_id == case.id, CaseMember.user_id == user.id)
    ).scalar_one_or_none()
    if case.owner_id != user.id and is_member is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this case.")
    return case


def get_authorized_evidence(
    db: Session,
    evidence_id: str,
    user: User,
    *,
    require_modify: bool = False,
) -> EvidenceItem:
    ev = db.execute(select(EvidenceItem).where(EvidenceItem.id == evidence_id)).scalar_one_or_none()
    if ev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence item not found.")

    if user.role == "Administrator":
        return ev

    if require_modify:
        if user.role != "Investigator":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only authorized Investigators or Administrators can modify evidence.")
        if ev.registered_by_id != user.id and ev.current_custodian_id != user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not authorized to modify this evidence.")
        return ev

    if user.role == "Verifier":
        return ev

    # Investigator read access: owner/custodian/case member/custody receiver
    if ev.registered_by_id == user.id or ev.current_custodian_id == user.id:
        return ev

    case = db.execute(select(ForensicCase).where(ForensicCase.id == ev.case_id)).scalar_one_or_none()
    if case and case.owner_id == user.id:
        return ev

    is_member = db.execute(
        select(CaseMember).where(CaseMember.case_id == ev.case_id, CaseMember.user_id == user.id)
    ).scalar_one_or_none()
    if is_member is not None:
        return ev

    has_transfer = db.execute(
        select(CustodyEvent).where(CustodyEvent.evidence_id == ev.id, CustodyEvent.receiver_id == user.id)
    ).scalar_one_or_none()
    if has_transfer is not None:
        return ev

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this evidence record.")


def authorized_evidence_ids_stmt(user: User):
    """Return a SQLAlchemy selectable of EvidenceItem.id values the user is authorized to read."""
    if user.role in ("Administrator", "Verifier"):
        return select(EvidenceItem.id)
    owned_or_member_cases = (
        select(ForensicCase.id)
        .outerjoin(CaseMember, CaseMember.case_id == ForensicCase.id)
        .where(or_(ForensicCase.owner_id == user.id, CaseMember.user_id == user.id))
    )
    transfer_evidence_ids = select(CustodyEvent.evidence_id).where(CustodyEvent.receiver_id == user.id)
    return select(EvidenceItem.id).where(
        or_(
            EvidenceItem.registered_by_id == user.id,
            EvidenceItem.current_custodian_id == user.id,
            EvidenceItem.case_id.in_(owned_or_member_cases),
            EvidenceItem.id.in_(transfer_evidence_ids),
        )
    )
