"""Protected one-time Administrator bootstrap service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import Request, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import ROLE_ADMIN, SYSTEM_ROLES, normalize_role
from app.core.time_utils import format_utc_iso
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
    all_users = db.execute(select(User).order_by(User.created_at.asc())).scalars().all()
    users = [u for u in all_users if not u.is_deleted]
    deleted_count = len(all_users) - len(users)
    by_role = {r: 0 for r in SYSTEM_ROLES}
    seen_emails: dict[str, int] = {}
    verified_count = 0
    unverified_count = 0
    active_count = 0
    inactive_count = 0
    for u in users:
        role = normalize_role(u.role)
        by_role[role] = by_role.get(role, 0) + 1
        if u.is_verified:
            verified_count += 1
        else:
            unverified_count += 1
        if u.is_active:
            active_count += 1
        else:
            inactive_count += 1
        norm = u.email.strip().lower()
        seen_emails[norm] = seen_emails.get(norm, 0) + 1
    duplicate_emails = [e for e, cnt in seen_emails.items() if cnt > 1]
    return {
        "total_accounts": len(users),
        "active_accounts": active_count,
        "inactive_accounts": inactive_count,
        "verified_accounts": verified_count,
        "unverified_accounts": unverified_count,
        "deleted_accounts": deleted_count,
        "by_role": by_role,
        "duplicate_emails_count": len(duplicate_emails),
    }


def inspect_account_status(db: Session, email: str) -> dict:
    """Return safe, redacted account diagnostics for a given email (never exposes password hashes)."""
    normalized = email.strip().lower()
    matches = db.execute(select(User).where(func.lower(User.email) == normalized)).scalars().all()
    if not matches:
        return {"email": normalized, "exists": False, "match_count": 0}
    u = matches[0]
    pw_hash = u.password_hash or ""
    hash_valid = pw_hash.startswith("$argon2id$") and len(pw_hash) >= 32
    return {
        "email": u.email,
        "exists": True,
        "match_count": len(matches),
        "role": normalize_role(u.role),
        "is_active": bool(u.is_active),
        "is_verified": bool(u.is_verified),
        "is_deleted": bool(u.is_deleted),
        "password_hash_valid": hash_valid,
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
            "tokens_invalidated_before": format_utc_iso(now),
        },
    )
    db.commit()
    db.refresh(target)
    return target


def provision_initial_administrator_if_eligible(
    db: Session,
    *,
    user: User,
    request: Request | None = None,
) -> bool:
    """
    Idempotently grant the Administrator role during account initialization/verification
    ONLY when:
      1. Server env var INITIAL_ADMIN_EMAIL is configured and matches user.email (case-insensitive),
      2. The user account is active, non-deleted, and email-verified, and
      3. No other active non-deleted Administrator already exists.
    Never promotes arbitrary accounts, never trusts frontend roles, and never overwrites existing Admins.
    """
    configured_email = (get_settings().INITIAL_ADMIN_EMAIL or "").strip().lower()
    if not configured_email:
        return False

    normalized_user_email = (user.email or "").strip().lower()
    if normalized_user_email != configured_email:
        return False

    if user.is_deleted or not user.is_active or not user.is_verified:
        return False

    current_role = normalize_role(user.role)
    if current_role == ROLE_ADMIN:
        return False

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
            actor_email=user.email,
            user_id=user.id,
            entity_type="user",
            entity_id=user.id,
            outcome="DENIED",
            request=request,
            details={
                "reason": "administrator_already_exists",
                "requested_email": normalized_user_email,
                "bootstrap_method": "initial_admin_email",
            },
        )
        return False

    now = datetime.now(timezone.utc)
    user.role = ROLE_ADMIN
    user.tokens_valid_after = now
    user.updated_at = now
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    record_security_audit(
        db,
        event_type="ADMIN_BOOTSTRAP_PROMOTION",
        actor_email=user.email,
        user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        outcome="SUCCESS",
        request=request,
        details={
            "promoted_email": user.email,
            "previous_role": current_role,
            "new_role": ROLE_ADMIN,
            "bootstrap_method": "initial_admin_email",
            "tokens_invalidated_before": format_utc_iso(now),
        },
    )
    db.flush()
    return True
