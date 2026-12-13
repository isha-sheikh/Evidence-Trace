"""User directory and Administrator role/account management endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.permissions import PERMISSION_MATRIX, SYSTEM_ROLES, normalize_role
from app.core.security import hash_password
from app.db.models import RefreshToken, User
from app.db.session import get_db
from app.schemas.schemas import AdminUserCreateRequest, AdminUserUpdateRequest, UserResponse
from app.services.audit_service import record_security_audit

router = APIRouter(prefix="/users", tags=["Users & RBAC"])


def _serialize_user(u: User) -> UserResponse:
    return UserResponse(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        organization=u.organization,
        badge_number=u.badge_number,
        role=normalize_role(u.role),
        is_active=u.is_active,
        is_verified=u.is_verified,
        onboarding_completed=u.onboarding_completed,
        analytics_opt_in=u.analytics_opt_in,
        created_at=u.created_at,
    )


@router.get("/permissions")
def get_role_permission_matrix(
    current_user: User = Depends(get_current_user),
) -> dict:
    """Return authoritative 4-role RBAC permission matrix and current user's effective permissions."""
    role = normalize_role(current_user.role)
    return {
        "roles": list(SYSTEM_ROLES),
        "matrix": PERMISSION_MATRIX,
        "current_role": role,
        "current_permissions": PERMISSION_MATRIX.get(role, {}),
    }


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
            "role": normalize_role(u.role),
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


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def admin_create_user(
    payload: AdminUserCreateRequest,
    request: Request,
    admin: User = Depends(require_roles("Administrator")),
    db: Session = Depends(get_db),
) -> UserResponse:
    normalized_email = payload.email.strip().lower()
    existing = db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")
    try:
        pw_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        organization=payload.organization.strip(),
        badge_number=payload.badge_number.strip() if payload.badge_number else None,
        role=normalize_role(payload.role),
        password_hash=pw_hash,
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.flush()
    record_security_audit(
        db,
        event_type="ADMIN_USER_CREATED",
        actor_email=admin.email,
        user_id=admin.id,
        entity_type="user",
        entity_id=user.id,
        request=request,
        details={"created_email": user.email, "role": user.role},
    )
    db.commit()
    db.refresh(user)
    return _serialize_user(user)


@router.patch("/{user_id}", response_model=UserResponse)
def admin_update_user(
    user_id: str,
    payload: AdminUserUpdateRequest,
    request: Request,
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
        now = datetime.now(timezone.utc)
        target.role = normalize_role(payload.role)
        target.tokens_valid_after = now
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
    if payload.is_active is not None:
        target.is_active = payload.is_active
        if not payload.is_active:
            now = datetime.now(timezone.utc)
            target.tokens_valid_after = now
            db.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now)
            )
    if payload.is_verified is not None:
        target.is_verified = payload.is_verified

    target.updated_at = datetime.now(timezone.utc)
    record_security_audit(
        db,
        event_type="ADMIN_USER_UPDATED",
        actor_email=admin.email,
        user_id=admin.id,
        entity_type="user",
        entity_id=target.id,
        request=request,
        details={"role": target.role, "is_active": target.is_active, "is_verified": target.is_verified},
    )
    db.commit()
    db.refresh(target)
    return _serialize_user(target)
