"""Protected one-time Administrator bootstrap service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import Request, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.permissions import ROLE_ADMIN, SYSTEM_ROLES, normalize_role
from app.db.models import RefreshToken, User
from app.services.audit_service import record_security_audit


class AdminBootstrapError(Exception):
    """Domain error raised when a one-time Administrator bootstrap attempt is rejected."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def get_user_role_summary(db: Session) -> dict:
    """Return read-only account counts by canonical role, verification/active state, and duplicate checks."""
    users = db.execute(select(User).where(User.is_deleted.is_(False)).order_by(User.created_at.asc())).scalars().all()
    by_role = {r: 0 for r in SYSTEM_ROLES}
    seen_emails: dict[str, int] = {}
    verified_count = 0
    active_count = 0
    for u in users:
        role = normalize_role(u.role)
        by_role[role] = by_role.get(role, 0) + 1
        if u.is_verified:
            verified_count += 1
        if u.is_active:
            active_count += 1
        norm = u.email.strip().lower()
        seen_emails[norm] = seen_emails.get(norm, 0) + 1
    duplicate_emails = [e for e, cnt in seen_emails.items() if cnt > 1]
    return {
        "total_accounts": len(users),
        "active_accounts": active_count,
        "verified_accounts": verified_count,
        "by_role": by_role,
        "duplicate_emails_count": len(duplicate_emails),
    }


def get_bootstrap_status(db: Session) -> tuple[int, list[User]]:
    """Return active non-deleted Administrator count and verified active candidate accounts."""
    admin_count = db.execute(
        select(func.count(User.id)).where(
            User.role == ROLE_ADMIN,
            User.is_deleted.is_(False),
            User.is_active.is_(True),
        )
    ).scalar_one()

    candidates = db.execute(
        select(User)
        .where(
            User.is_deleted.is_(False),
            User.is_active.is_(True),
            User.is_verified.is_(True),
        )
        .order_by(User.created_at.asc())
    ).scalars().all()
    return int(admin_count or 0), list(candidates)


def promote_first_administrator(
    db: Session,
    *,
    email: str,
    actor_email: str,
    actor_user_id: str | None = None,
    method: Literal["api", "cli"] = "api",
    request: Request | None = None,
) -> User:
    """Promote one existing active, verified account to Administrator while no Administrator exists."""
    normalized_email = email.strip().lower()
    if not normalized_email:
        raise AdminBootstrapError(status.HTTP_400_BAD_REQUEST, "Email address is required.")

    existing_admin = db.execute(
        select(User.id).where(
            User.role == ROLE_ADMIN,
            User.is_deleted.is_(False),
            User.is_active.is_(True),
        )
    ).first()
    if existing_admin is not None:
        record_security_audit(
            db,
            event_type="ADMIN_BOOTSTRAP_DENIED",
            actor_email=actor_email,
            user_id=actor_user_id,
            entity_type="user",
            outcome="DENIED",
            request=request,
            details={"reason": "administrator_already_exists", "requested_email": normalized_email, "method": method},
        )
        db.commit()
        raise AdminBootstrapError(
            status.HTTP_409_CONFLICT,
            "An Administrator account already exists. One-time bootstrap is closed.",
        )

    target = db.execute(
        select(User).where(func.lower(User.email) == normalized_email, User.is_deleted.is_(False))
    ).scalar_one_or_none()
    if target is None:
        record_security_audit(
            db,
            event_type="ADMIN_BOOTSTRAP_DENIED",
            actor_email=actor_email,
            user_id=actor_user_id,
            entity_type="user",
            outcome="FAILURE",
            request=request,
            details={"reason": "target_not_found", "requested_email": normalized_email, "method": method},
        )
        db.commit()
        raise AdminBootstrapError(status.HTTP_404_NOT_FOUND, "Target account was not found.")

    if not target.is_active:
        record_security_audit(
            db,
            event_type="ADMIN_BOOTSTRAP_DENIED",
            actor_email=actor_email,
            user_id=actor_user_id or target.id,
            entity_type="user",
            entity_id=target.id,
            outcome="DENIED",
            request=request,
            details={"reason": "target_inactive", "requested_email": target.email, "method": method},
        )
        db.commit()
        raise AdminBootstrapError(
            status.HTTP_403_FORBIDDEN,
            "Target account is deactivated and cannot be promoted to Administrator.",
        )

    if not target.is_verified:
        record_security_audit(
            db,
            event_type="ADMIN_BOOTSTRAP_DENIED",
            actor_email=actor_email,
            user_id=actor_user_id or target.id,
            entity_type="user",
            entity_id=target.id,
            outcome="DENIED",
            request=request,
            details={"reason": "target_unverified", "requested_email": target.email, "method": method},
        )
        db.commit()
        raise AdminBootstrapError(
            status.HTTP_400_BAD_REQUEST,
            "Target account must have a verified email address before Administrator promotion.",
        )

    previous_role = normalize_role(target.role)
    now = datetime.now(timezone.utc)
    target.role = ROLE_ADMIN
    target.tokens_valid_after = now
    target.updated_at = now

    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )

    record_security_audit(
        db,
        event_type="ADMIN_BOOTSTRAP_PROMOTION",
        actor_email=actor_email,
        user_id=actor_user_id or target.id,
        entity_type="user",
        entity_id=target.id,
        outcome="SUCCESS",
        request=request,
        details={
            "promoted_email": target.email,
            "previous_role": previous_role,
            "new_role": ROLE_ADMIN,
            "bootstrap_method": method,
            "tokens_invalidated_before": now.isoformat(),
        },
    )
    db.commit()
    db.refresh(target)
    return target
