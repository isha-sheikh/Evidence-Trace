"""User directory and Administrator role/account management endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.models import User
from app.db.session import get_db
from app.schemas.schemas import AdminUserUpdateRequest, UserResponse

router = APIRouter(prefix="/users", tags=["Users & RBAC"])


def _serialize_user(u: User) -> UserResponse:
    return UserResponse(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        organization=u.organization,
        badge_number=u.badge_number,
        role=u.role,
        is_active=u.is_active,
        is_verified=u.is_verified,
        onboarding_completed=u.onboarding_completed,
        analytics_opt_in=u.analytics_opt_in,
        created_at=u.created_at,
    )


@router.get("/directory")
def list_active_directory(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Minimal user directory for custody transfer recipient & case assignment selection."""
    users = db.execute(
        select(User).where(User.is_active.is_(True), User.is_deleted.is_(False), User.is_verified.is_(True)).order_by(User.full_name.asc())
    ).scalars().all()
    return [
        {
            "id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "organization": u.organization,
            "role": u.role,
        }
        for u in users
    ]


@router.get("", response_model=list[UserResponse])
def admin_list_users(
    _admin: User = Depends(require_roles("Administrator")),
    db: Session = Depends(get_db),
) -> list[UserResponse]:
    users = db.execute(select(User).where(User.is_deleted.is_(False)).order_by(User.created_at.desc())).scalars().all()
    return [_serialize_user(u) for u in users]


@router.patch("/{user_id}", response_model=UserResponse)
def admin_update_user(
    user_id: str,
    payload: AdminUserUpdateRequest,
    admin: User = Depends(require_roles("Administrator")),
    db: Session = Depends(get_db),
) -> UserResponse:
    target = db.execute(select(User).where(User.id == user_id, User.is_deleted.is_(False))).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    # Prevent administrators from self-demoting or locking themselves out accidentally
    if target.id == admin.id and (payload.is_active is False or (payload.role and payload.role != "Administrator")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Administrators cannot deactivate or demote themselves.")

    if payload.role is not None:
        target.role = payload.role
        target.tokens_valid_after = datetime.now(timezone.utc)
    if payload.is_active is not None:
        target.is_active = payload.is_active
        if not payload.is_active:
            target.tokens_valid_after = datetime.now(timezone.utc)
    if payload.is_verified is not None:
        target.is_verified = payload.is_verified

    target.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(target)
    return _serialize_user(target)
