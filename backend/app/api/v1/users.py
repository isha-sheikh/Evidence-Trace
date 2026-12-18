"""User directory and Administrator role/account management endpoints."""

from __future__ import annotations

import hmac
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.config import get_settings
from app.core.permissions import (
    OPERATIONAL_ROLES,
    PERMISSION_MATRIX,
    ROLE_ADMIN,
    SYSTEM_ROLES,
    normalize_role,
)
from app.core.rate_limit import limit_auth
from app.core.security import hash_password
from app.core.time_utils import format_utc_iso
from app.db.models import (
    AccessAuditLog,
    ApprovalRequest,
    CustodyEvent,
    EvidenceItem,
    RefreshToken,
    SecurityAuditLog,
    User,
    VerificationLog,
)
from app.db.session import get_db
from app.schemas.schemas import (
    AdminBootstrapRequest,
    AdminBootstrapResponse,
    AdminRoleAssignRequest,
    AdminUserCreateRequest,
    AdminUserUpdateRequest,
    UserResponse,
)
from app.services.admin_bootstrap import AdminBootstrapError, promote_first_administrator
from app.services.audit_service import create_notification, record_security_audit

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
        theme_preference=u.theme_preference or "dark",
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
        "operational_roles": list(OPERATIONAL_ROLES),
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


@router.get("/admin/overview")
def get_admin_governance_overview(
    _admin: User = Depends(require_roles("Administrator")),
    db: Session = Depends(get_db),
) -> dict:
    """Administrator-only governance metrics across users, roles, pending queues, alerts, and audit activity."""
    all_users = db.execute(select(User).where(User.is_deleted.is_(False))).scalars().all()
    role_counts: dict[str, int] = {r: 0 for r in SYSTEM_ROLES}
    active_users = 0
    verified_users = 0
    for u in all_users:
        r = normalize_role(u.role)
        role_counts[r] = role_counts.get(r, 0) + 1
        if u.is_active:
            active_users += 1
        if u.is_verified:
            verified_users += 1

    pending_approvals_count = db.execute(
        select(func.count(ApprovalRequest.id)).where(ApprovalRequest.status == "PENDING")
    ).scalar_one()
    pending_custody_rows = (
        db.execute(select(CustodyEvent).where(CustodyEvent.status == "PENDING").order_by(CustodyEvent.created_at.desc()).limit(25))
        .scalars()
        .all()
    )
    pending_custody_count = db.execute(
        select(func.count(CustodyEvent.id)).where(CustodyEvent.status == "PENDING")
    ).scalar_one()

    custody_ev_ids = {c.evidence_id for c in pending_custody_rows}
    custody_user_ids = {c.sender_id for c in pending_custody_rows} | {c.receiver_id for c in pending_custody_rows}
    ev_by_id = (
        {ev.id: ev for ev in db.execute(select(EvidenceItem).where(EvidenceItem.id.in_(custody_ev_ids))).scalars().all()}
        if custody_ev_ids
        else {}
    )
    users_by_id = (
        {u.id: u for u in db.execute(select(User).where(User.id.in_(custody_user_ids))).scalars().all()}
        if custody_user_ids
        else {}
    )
    pending_custody_list = [
        {
            "id": c.id,
            "evidence_id": c.evidence_id,
            "evidence_code": ev_by_id[c.evidence_id].evidence_code if c.evidence_id in ev_by_id else c.evidence_id,
            "evidence_title": ev_by_id[c.evidence_id].title if c.evidence_id in ev_by_id else "",
            "sender_name": users_by_id[c.sender_id].full_name if c.sender_id in users_by_id else c.sender_id,
            "receiver_name": users_by_id[c.receiver_id].full_name if c.receiver_id in users_by_id else c.receiver_id,
            "location": c.location,
            "created_at": c.created_at,
        }
        for c in pending_custody_rows
    ]

    security_alerts_count = db.execute(
        select(func.count(SecurityAuditLog.id)).where(SecurityAuditLog.outcome.in_(["FAILURE", "DENIED"]))
    ).scalar_one()
    integrity_mismatch_count = db.execute(
        select(func.count(VerificationLog.id)).where(VerificationLog.result == "MISMATCH_MODIFIED")
    ).scalar_one()
    access_audit_count = db.execute(select(func.count(AccessAuditLog.id))).scalar_one()
    security_audit_count = db.execute(select(func.count(SecurityAuditLog.id))).scalar_one()

    return {
        "total_users": len(all_users),
        "active_users": active_users,
        "inactive_users": len(all_users) - active_users,
        "verified_users": verified_users,
        "users_by_role": role_counts,
        "pending_approvals_count": int(pending_approvals_count),
        "pending_custody_count": int(pending_custody_count),
        "pending_custody": pending_custody_list,
        "security_alerts_count": int(security_alerts_count),
        "integrity_mismatch_count": int(integrity_mismatch_count),
        "access_audit_count": int(access_audit_count),
        "security_audit_count": int(security_audit_count),
    }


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
    existing = db.execute(select(User).where(func.lower(User.email) == normalized_email)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")
    try:
        pw_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    requested_role = payload.role.strip()
    if requested_role == ROLE_ADMIN:
        record_security_audit(
            db,
            event_type="ROLE_CHANGE_DENIED",
            actor_email=admin.email,
            user_id=admin.id,
            entity_type="user",
            outcome="DENIED",
            request=request,
            details={
                "action": "CREATE_USER_ROLE_REJECTED",
                "admin_user_id": admin.id,
                "requested_role": requested_role,
                "target_email": normalized_email,
            },
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role cannot be assigned through User Management.",
        )
    if requested_role not in OPERATIONAL_ROLES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Role must be one of: {', '.join(OPERATIONAL_ROLES)}.",
        )

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        organization=payload.organization.strip(),
        badge_number=payload.badge_number.strip() if payload.badge_number else None,
        role=requested_role,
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


def _apply_operational_role_assignment(
    db: Session,
    *,
    admin: User,
    target: User,
    requested_role_raw: str,
    request: Request,
) -> tuple[bool, str, str]:
    """Validate and apply an operational role change with notifications, audit logs, and token invalidation."""
    requested_role = requested_role_raw.strip()
    previous_role = normalize_role(target.role)

    if requested_role == ROLE_ADMIN:
        record_security_audit(
            db,
            event_type="ROLE_CHANGE_DENIED",
            actor_email=admin.email,
            user_id=admin.id,
            entity_type="user",
            entity_id=target.id,
            outcome="DENIED",
            request=request,
            details={
                "action": "ROLE_ASSIGNMENT_REJECTED",
                "reason": "administrator_role_not_assignable",
                "admin_user_id": admin.id,
                "affected_user_id": target.id,
                "previous_role": previous_role,
                "requested_role": requested_role,
            },
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role cannot be assigned through operational user management.",
        )

    if target.id == admin.id or previous_role == ROLE_ADMIN:
        record_security_audit(
            db,
            event_type="ROLE_CHANGE_DENIED",
            actor_email=admin.email,
            user_id=admin.id,
            entity_type="user",
            entity_id=target.id,
            outcome="DENIED",
            request=request,
            details={
                "action": "ROLE_ASSIGNMENT_REJECTED",
                "reason": "protected_administrator_account",
                "admin_user_id": admin.id,
                "affected_user_id": target.id,
                "previous_role": previous_role,
                "requested_role": requested_role,
            },
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrator accounts cannot have their role altered through operational role assignment.",
        )

    if requested_role not in OPERATIONAL_ROLES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid operational role. Permitted roles: {', '.join(OPERATIONAL_ROLES)}.",
        )

    if requested_role == previous_role:
        return False, previous_role, requested_role

    now = datetime.now(timezone.utc)
    target.role = requested_role
    target.tokens_valid_after = now
    target.updated_at = now
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )

    changed_ts = now.strftime("%Y-%m-%d %H:%M:%S UTC")
    create_notification(
        db,
        user_id=target.id,
        title="Role Updated by Administrator",
        message=(
            f"An Administrator ({admin.full_name}) changed your role from {previous_role} "
            f"to {requested_role} on {changed_ts}. Sign in or refresh your session to apply updated permissions."
        ),
        category="RBAC_ROLE_CHANGE",
        link_path="/settings",
        source_entity_type="user",
        source_entity_id=target.id,
        dedupe_key=f"role-chg:{target.id}:{requested_role}:{int(now.timestamp() * 1000000)}",
    )
    record_security_audit(
        db,
        event_type="USER_ROLE_ASSIGNED",
        actor_email=admin.email,
        user_id=admin.id,
        entity_type="user",
        entity_id=target.id,
        outcome="SUCCESS",
        request=request,
        details={
            "action": "ROLE_ASSIGNED",
            "admin_user_id": admin.id,
            "affected_user_id": target.id,
            "affected_email": target.email,
            "previous_role": previous_role,
            "new_role": requested_role,
            "timestamp": format_utc_iso(now),
        },
    )
    return True, previous_role, requested_role


@router.patch("/{user_id}/role", response_model=UserResponse)
def admin_assign_operational_role(
    user_id: str,
    payload: AdminRoleAssignRequest,
    request: Request,
    admin: User = Depends(require_roles("Administrator")),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Assign one of the three operational roles (Police Officer, Forensic Investigator, Senior Investigator)."""
    target = db.execute(select(User).where(User.id == user_id, User.is_deleted.is_(False))).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    _apply_operational_role_assignment(
        db,
        admin=admin,
        target=target,
        requested_role_raw=payload.role,
        request=request,
    )
    db.commit()
    db.refresh(target)
    return _serialize_user(target)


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

    # Prevent administrators from self-deactivating accidentally
    if target.id == admin.id and payload.is_active is False:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Administrators cannot deactivate themselves.")

    role_changed = False
    if payload.role is not None:
        role_changed, _prev, _new = _apply_operational_role_assignment(
            db,
            admin=admin,
            target=target,
            requested_role_raw=payload.role,
            request=request,
        )

    other_changed = False
    if payload.is_active is not None:
        target.is_active = payload.is_active
        other_changed = True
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
        other_changed = True

    if other_changed or not role_changed:
        target.updated_at = datetime.now(timezone.utc)
        record_security_audit(
            db,
            event_type="ADMIN_USER_UPDATED",
            actor_email=admin.email,
            user_id=admin.id,
            entity_type="user",
            entity_id=target.id,
            request=request,
            details={"role": normalize_role(target.role), "is_active": target.is_active, "is_verified": target.is_verified},
        )
    db.commit()
    db.refresh(target)
    return _serialize_user(target)


@router.post("/bootstrap-admin", response_model=AdminBootstrapResponse)
def bootstrap_first_administrator(
    payload: AdminBootstrapRequest,
    request: Request,
    _rate: None = Depends(limit_auth),
    bootstrap_token: str | None = Header(default=None, alias="X-Bootstrap-Token"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AdminBootstrapResponse:
    """One-time protected backend endpoint to promote the authenticated verified user to Administrator."""
    settings = get_settings()
    expected = (settings.ADMIN_BOOTSTRAP_TOKEN or "").strip()
    if len(expected) < 24:
        record_security_audit(
            db,
            event_type="ADMIN_BOOTSTRAP_DENIED",
            actor_email=current_user.email,
            user_id=current_user.id,
            entity_type="user",
            entity_id=current_user.id,
            outcome="DENIED",
            request=request,
            details={"reason": "bootstrap_token_not_configured", "method": "api"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator bootstrap endpoint is disabled because ADMIN_BOOTSTRAP_TOKEN is not configured.",
        )

    provided = (bootstrap_token or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        record_security_audit(
            db,
            event_type="ADMIN_BOOTSTRAP_DENIED",
            actor_email=current_user.email,
            user_id=current_user.id,
            entity_type="user",
            entity_id=current_user.id,
            outcome="DENIED",
            request=request,
            details={"reason": "invalid_bootstrap_token", "method": "api"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing X-Bootstrap-Token header.",
        )

    if payload.email.strip().lower() != current_user.email.strip().lower():
        record_security_audit(
            db,
            event_type="ADMIN_BOOTSTRAP_DENIED",
            actor_email=current_user.email,
            user_id=current_user.id,
            entity_type="user",
            entity_id=current_user.id,
            outcome="DENIED",
            request=request,
            details={
                "reason": "caller_email_mismatch",
                "requested_email": payload.email.strip().lower(),
                "method": "api",
            },
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only bootstrap the currently authenticated verified account.",
        )

    try:
        promoted = promote_first_administrator(
            db,
            email=current_user.email,
            actor_email=current_user.email,
            actor_user_id=current_user.id,
            method="api",
            request=request,
        )
    except AdminBootstrapError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return AdminBootstrapResponse(
        message="Account promoted to Administrator. Please log in again to receive a fresh Administrator session.",
        requires_relogin=True,
        user=_serialize_user(promoted),
    )
