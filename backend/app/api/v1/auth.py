"""Authentication, Email Verification, Password Reset, Profile & Account Deletion endpoints."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_token_claims, get_current_user
from app.core.config import get_settings
from app.core.logging import logger
from app.core.permissions import ROLE_FORENSIC_INVESTIGATOR, normalize_role
from app.core.rate_limit import (
    get_client_ip,
    limit_auth,
    limit_auth_register,
    limit_auth_resend,
    limit_auth_reset,
    limit_auth_verify,
)
from app.core.security import (
    create_access_token,
    generate_one_time_token,
    hash_one_time_token,
    hash_password,
    verify_password,
)
from app.db.models import (
    AuthToken,
    CustodyEvent,
    EvidenceItem,
    RefreshToken,
    RevokedToken,
    User,
)
from app.db.session import get_db
from app.schemas.schemas import (
    AuthResponse,
    ChangePasswordRequest,
    DeleteAccountRequest,
    EmailVerificationRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    UserResponse,
)
from app.services.admin_bootstrap import provision_initial_administrator_if_eligible
from app.services.audit_service import record_security_audit
from app.services.email_service import EmailDeliveryError, EmailService

router = APIRouter(prefix="/auth", tags=["Authentication"])

REFRESH_COOKIE_NAME = "evidencetrace_refresh"


def _issue_refresh_cookie(
    db: Session,
    response: Response,
    *,
    user: User,
    request: Request,
    family_id: str | None = None,
) -> RefreshToken:
    settings = get_settings()
    raw_refresh, token_hash = generate_one_time_token()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    rt = RefreshToken(
        id=str(uuid.uuid4()),
        user_id=user.id,
        family_id=family_id or str(uuid.uuid4()),
        token_hash=token_hash,
        expires_at=expires_at,
        ip_address=get_client_ip(request),
        user_agent=(request.headers.get("user-agent") or "")[:500],
    )
    db.add(rt)
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh,
        httponly=True,
        secure=settings.APP_ENV == "production",
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )
    return rt


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
        httponly=True,
        secure=settings.APP_ENV == "production",
        samesite=settings.COOKIE_SAMESITE,
    )


def _revoke_user_refresh_tokens(db: Session, user_id: str, now: datetime) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        organization=user.organization,
        badge_number=user.badge_number,
        role=normalize_role(user.role),
        is_active=user.is_active,
        is_verified=user.is_verified,
        onboarding_completed=user.onboarding_completed,
        analytics_opt_in=user.analytics_opt_in,
        theme_preference=user.theme_preference or "dark",
        created_at=user.created_at,
    )


@router.post("/register", status_code=status.HTTP_201_CREATED, dependencies=[Depends(limit_auth_register)])
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> dict:
    normalized_email = payload.email.strip().lower()
    existing = db.execute(select(User).where(func.lower(User.email) == normalized_email)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")

    try:
        pw_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    # Least privilege: self-registration always assigns 'Forensic Investigator' (never Administrator or Supervisor)
    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        organization=payload.organization.strip(),
        badge_number=payload.badge_number.strip() if payload.badge_number else None,
        role=ROLE_FORENSIC_INVESTIGATOR,
        password_hash=pw_hash,
        is_active=True,
        is_verified=False,
    )
    db.add(user)
    db.flush()

    settings = get_settings()
    raw_token, token_hash = generate_one_time_token()
    auth_token = AuthToken(
        user_id=user.id,
        token_type="email_verify",
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.EMAIL_VERIFY_TOKEN_EXPIRE_HOURS),
    )
    db.add(auth_token)
    db.flush()

    verify_url = f"{settings.FRONTEND_URL.rstrip('/')}/verify-email?token={raw_token}"
    try:
        delivery = EmailService().send_email(
            to_email=user.email,
            subject="Verify your EvidenceTrace account",
            body_text=(
                f"Hello {user.full_name},\n\n"
                f"Please verify your EvidenceTrace digital forensics account by opening:\n{verify_url}\n\n"
                f"This link expires in {settings.EMAIL_VERIFY_TOKEN_EXPIRE_HOURS} hours."
            ),
            metadata={"token_type": "email_verify", "verification_url": verify_url, "token": raw_token},
        )
    except EmailDeliveryError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    db.commit()
    logger.info(
        "New user registered: user_id=%s delivery_mode=%s provider_status=%s message_id=%s",
        user.id,
        delivery.mode,
        delivery.provider_status,
        delivery.message_id or "none",
    )
    msg = (
        "Registration successful. Verification email sent to your inbox. Please verify your email before signing in."
        if delivery.mode in {"brevo", "smtp"}
        else "Registration successful. Local dev outbox mode is active (no external email provider configured); use the Verify Email page dev outbox helper to retrieve your token."
    )
    return {
        "message": msg,
        "delivery_mode": delivery.mode,
        "user": _to_user_response(user).model_dump(),
    }


@router.post("/verify-email", dependencies=[Depends(limit_auth_verify)])
def verify_email(
    payload: EmailVerificationRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    token_hash = hash_one_time_token(payload.token.strip())
    record = db.execute(
        select(AuthToken).where(
            AuthToken.token_hash == token_hash,
            AuthToken.token_type == "email_verify",
        )
    ).scalar_one_or_none()
    if record is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid verification token.")

    user = db.execute(select(User).where(User.id == record.user_id)).scalar_one_or_none()
    if user is None or user.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if record.used_at is not None:
        if user.is_verified:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This verification token has already been used. Your email is already verified — you may sign in.",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or already used verification token. Please use the latest verification link or resend.",
        )

    now = datetime.now(timezone.utc)
    exp = record.expires_at if record.expires_at.tzinfo else record.expires_at.replace(tzinfo=timezone.utc)
    if exp < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verification token has expired.")

    user.is_verified = True
    record.used_at = now
    promoted = provision_initial_administrator_if_eligible(db, user=user, request=request)
    db.commit()
    if promoted:
        return {"message": "Email verified successfully. Initial Administrator privileges provisioned; you may now sign in."}
    return {"message": "Email verified successfully. You may now sign in."}


@router.post("/resend-verification", dependencies=[Depends(limit_auth_resend)])
def resend_verification(payload: ResendVerificationRequest, db: Session = Depends(get_db)) -> dict:
    settings = get_settings()
    normalized_email = payload.email.strip().lower()
    user = db.execute(
        select(User).where(func.lower(User.email) == normalized_email, User.is_deleted.is_(False))
    ).scalar_one_or_none()
    delivery_mode = settings.EMAIL_MODE
    if user and not user.is_verified:
        now = datetime.now(timezone.utc)
        # Invalidate prior unused verification tokens for this user
        db.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.token_type == "email_verify",
                AuthToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        raw_token, token_hash = generate_one_time_token()
        db.add(
            AuthToken(
                user_id=user.id,
                token_type="email_verify",
                token_hash=token_hash,
                expires_at=now + timedelta(hours=settings.EMAIL_VERIFY_TOKEN_EXPIRE_HOURS),
            )
        )
        db.flush()
        verify_url = f"{settings.FRONTEND_URL.rstrip('/')}/verify-email?token={raw_token}"
        try:
            delivery = EmailService().send_email(
                to_email=user.email,
                subject="Verify your EvidenceTrace account",
                body_text=(
                    f"Hello {user.full_name},\n\n"
                    f"Verify your account using this link (expires in {settings.EMAIL_VERIFY_TOKEN_EXPIRE_HOURS} hours):\n"
                    f"{verify_url}"
                ),
                metadata={"token_type": "email_verify", "verification_url": verify_url, "token": raw_token},
            )
            delivery_mode = delivery.mode
        except EmailDeliveryError as exc:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
        db.commit()

    msg = (
        "If an unverified account exists for that email, a verification link has been sent."
        if delivery_mode in {"brevo", "smtp"}
        else "If an unverified account exists for that email, a verification link was written to the local development outbox."
    )
    return {"message": msg, "delivery_mode": delivery_mode}


@router.get("/dev-outbox")
def get_dev_outbox(
    request: Request,
    email: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    """
    Development-only helper to retrieve verification/reset tokens when EMAIL_MODE=outbox.
    Strictly disabled (404) in production, test, or SMTP mode, and restricted to loopback clients.
    """
    settings = get_settings()
    if settings.APP_ENV != "development" or settings.EMAIL_MODE != "outbox":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not available.")

    client_ip = get_client_ip(request)
    if client_ip not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Localhost access only.")

    outbox_dir = Path(settings.EMAIL_OUTBOX_DIR)
    if not outbox_dir.exists():
        return {"email_mode": "outbox", "items": []}

    target_email = email.strip().lower() if email else None
    loaded: list[tuple[str, dict]] = []
    for path in outbox_dir.glob("*.json"):
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if target_email and (entry.get("to") or "").lower() != target_email:
            continue
        sort_key = str(entry.get("sent_at") or "")
        loaded.append((sort_key, entry))

    loaded.sort(key=lambda pair: pair[0], reverse=True)
    now = datetime.now(timezone.utc)
    items: list[dict] = []
    for _, entry in loaded[:5]:
        meta = entry.get("metadata") or {}
        raw_tok = meta.get("token")
        tok_status = "unknown"
        if isinstance(raw_tok, str) and raw_tok:
            rec = db.execute(
                select(AuthToken).where(AuthToken.token_hash == hash_one_time_token(raw_tok))
            ).scalar_one_or_none()
            if rec is not None:
                usr = db.execute(select(User).where(User.id == rec.user_id)).scalar_one_or_none()
                exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
                if rec.token_type == "email_verify" and usr is not None and usr.is_verified:
                    tok_status = "verified"
                elif rec.used_at is not None:
                    tok_status = "used"
                elif exp < now:
                    tok_status = "expired"
                else:
                    tok_status = "active"
        items.append(
            {
                "id": entry.get("id"),
                "to": entry.get("to"),
                "subject": entry.get("subject"),
                "sent_at": entry.get("sent_at"),
                "token_type": meta.get("token_type"),
                "token_status": tok_status,
                "verification_url": meta.get("verification_url"),
                "reset_url": meta.get("reset_url"),
                "token": raw_tok,
            }
        )
    return {"email_mode": "outbox", "items": items}


@router.post("/login", response_model=AuthResponse, dependencies=[Depends(limit_auth)])
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> AuthResponse:
    normalized_email = payload.email.strip().lower()
    user = db.execute(select(User).where(func.lower(User.email) == normalized_email)).scalar_one_or_none()

    if user is None or user.is_deleted:
        record_security_audit(
            db,
            event_type="LOGIN_FAILED",
            actor_email=normalized_email,
            entity_type="auth",
            outcome="FAILURE",
            request=request,
            details={"reason": "account_not_found"},
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    now = datetime.now(timezone.utc)
    if user.locked_until is not None:
        locked_until = user.locked_until if user.locked_until.tzinfo else user.locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            record_security_audit(
                db,
                event_type="LOGIN_FAILED",
                actor_email=normalized_email,
                user_id=user.id,
                entity_type="auth",
                entity_id=user.id,
                outcome="DENIED",
                request=request,
                details={"reason": "account_locked"},
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Account temporarily locked due to repeated failed login attempts.",
            )

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= 5:
            user.locked_until = now + timedelta(minutes=15)
        record_security_audit(
            db,
            event_type="LOGIN_FAILED",
            actor_email=normalized_email,
            user_id=user.id,
            entity_type="auth",
            entity_id=user.id,
            outcome="FAILURE",
            request=request,
            details={"reason": "invalid_password", "failed_attempts": user.failed_login_attempts},
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    if not user.is_active:
        record_security_audit(
            db,
            event_type="LOGIN_FAILED",
            actor_email=normalized_email,
            user_id=user.id,
            entity_type="auth",
            entity_id=user.id,
            outcome="DENIED",
            request=request,
            details={"reason": "account_inactive"},
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account has been deactivated by an administrator.")
    if not user.is_verified:
        record_security_audit(
            db,
            event_type="LOGIN_FAILED",
            actor_email=normalized_email,
            user_id=user.id,
            entity_type="auth",
            entity_id=user.id,
            outcome="DENIED",
            request=request,
            details={"reason": "email_unverified"},
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Email address is not verified yet.")

    provision_initial_administrator_if_eligible(db, user=user, request=request)
    user.role = normalize_role(user.role)
    user.failed_login_attempts = 0
    user.locked_until = None
    _issue_refresh_cookie(db, response, user=user, request=request)
    record_security_audit(
        db,
        event_type="LOGIN",
        actor_email=user.email,
        user_id=user.id,
        entity_type="auth",
        entity_id=user.id,
        outcome="SUCCESS",
        request=request,
        details={"role": user.role},
    )
    db.commit()

    settings = get_settings()
    token, _jti, _exp = create_access_token(
        user.id, user.role, user.email, not_before_or_at=user.tokens_valid_after
    )
    return AuthResponse(
        access_token=token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=_to_user_response(user),
    )


@router.post("/refresh", response_model=AuthResponse)
def refresh_session(request: Request, response: Response, db: Session = Depends(get_db)) -> AuthResponse:
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session missing.")

    token_hash = hash_one_time_token(raw_refresh.strip())
    rt = db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash)).scalar_one_or_none()
    if rt is None:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh session.")

    now = datetime.now(timezone.utc)
    user = db.execute(select(User).where(User.id == rt.user_id, User.is_deleted.is_(False))).scalar_one_or_none()

    # Reuse detection: revoked or already rotated refresh token invalidates the whole token family
    if rt.revoked_at is not None or rt.replaced_by_id is not None:
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == rt.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        if user is not None:
            user.tokens_valid_after = now
        record_security_audit(
            db,
            event_type="REFRESH_TOKEN_REUSE",
            actor_email=user.email if user else "unknown",
            user_id=rt.user_id,
            entity_type="auth",
            entity_id=rt.family_id,
            outcome="DENIED",
            request=request,
            details={"reason": "revoked_or_rotated_refresh_token_reused"},
        )
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected. Please sign in again.",
        )

    exp = rt.expires_at if rt.expires_at.tzinfo else rt.expires_at.replace(tzinfo=timezone.utc)
    if exp <= now:
        rt.revoked_at = now
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session expired.")

    if user is None or not user.is_active or not user.is_verified:
        rt.revoked_at = now
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive or unavailable.")

    provision_initial_administrator_if_eligible(db, user=user, request=request)
    user.role = normalize_role(user.role)
    new_rt = _issue_refresh_cookie(db, response, user=user, request=request, family_id=rt.family_id)
    rt.revoked_at = now
    rt.replaced_by_id = new_rt.id
    record_security_audit(
        db,
        event_type="SESSION_REFRESH",
        actor_email=user.email,
        user_id=user.id,
        entity_type="auth",
        entity_id=user.id,
        outcome="SUCCESS",
        request=request,
        details={"family_id": rt.family_id},
    )
    db.commit()

    settings = get_settings()
    access_token, _jti, _exp = create_access_token(
        user.id, user.role, user.email, not_before_or_at=user.tokens_valid_after
    )
    return AuthResponse(
        access_token=access_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=_to_user_response(user),
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    claims: dict = Depends(get_current_token_claims),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    jti = claims["jti"]
    exp = datetime.fromtimestamp(claims["exp"], tz=timezone.utc)
    existing = db.execute(select(RevokedToken).where(RevokedToken.jti == jti)).scalar_one_or_none()
    if existing is None:
        db.add(RevokedToken(jti=jti, user_id=current_user.id, expires_at=exp))

    now = datetime.now(timezone.utc)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_refresh:
        token_hash = hash_one_time_token(raw_refresh.strip())
        rt = db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash)).scalar_one_or_none()
        if rt is not None:
            db.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == rt.family_id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now)
            )
    _revoke_user_refresh_tokens(db, current_user.id, now)

    _clear_refresh_cookie(response)
    record_security_audit(
        db,
        event_type="LOGOUT",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="auth",
        entity_id=current_user.id,
        outcome="SUCCESS",
        request=request,
    )
    db.commit()
    return {"message": "Signed out and session token invalidated."}


@router.post("/forgot-password", dependencies=[Depends(limit_auth_reset)])
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    normalized_email = payload.email.strip().lower()
    user = db.execute(
        select(User).where(func.lower(User.email) == normalized_email, User.is_deleted.is_(False), User.is_active.is_(True))
    ).scalar_one_or_none()
    if user is None:
        record_security_audit(
            db,
            event_type="PASSWORD_RESET_REQUESTED",
            actor_email=normalized_email,
            entity_type="auth",
            outcome="FAILURE",
            request=request,
            details={"reason": "account_not_found_or_inactive"},
        )
        db.commit()
    else:
        settings = get_settings()
        now = datetime.now(timezone.utc)
        # Invalidate prior unused reset tokens so the user always uses the latest link
        db.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.token_type == "password_reset",
                AuthToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        raw_token, token_hash = generate_one_time_token()
        db.add(
            AuthToken(
                user_id=user.id,
                token_type="password_reset",
                token_hash=token_hash,
                expires_at=now + timedelta(minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES),
            )
        )
        db.flush()
        reset_url = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={raw_token}"
        try:
            delivery = EmailService().send_email(
                to_email=user.email,
                subject="EvidenceTrace Password Reset",
                body_text=(
                    f"Hello {user.full_name},\n\n"
                    f"Reset your password using this link (expires in {settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES} minutes):\n"
                    f"{reset_url}"
                ),
                metadata={"token_type": "password_reset", "reset_url": reset_url, "token": raw_token},
            )
        except EmailDeliveryError as exc:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
        record_security_audit(
            db,
            event_type="PASSWORD_RESET_REQUESTED",
            actor_email=user.email,
            user_id=user.id,
            entity_type="auth",
            entity_id=user.id,
            outcome="SUCCESS",
            request=request,
            details={
                "delivery_mode": delivery.mode,
                "provider_status": delivery.provider_status,
                "message_id": delivery.message_id,
            },
        )
        db.commit()
    return {"message": "If an account exists for that email, password reset instructions have been sent."}


@router.post("/reset-password", dependencies=[Depends(limit_auth_reset)])
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)) -> dict:
    token_hash = hash_one_time_token(payload.token.strip())
    record = db.execute(
        select(AuthToken).where(
            AuthToken.token_hash == token_hash,
            AuthToken.token_type == "password_reset",
            AuthToken.used_at.is_(None),
        )
    ).scalar_one_or_none()
    if record is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or already used password reset token.")

    now = datetime.now(timezone.utc)
    exp = record.expires_at if record.expires_at.tzinfo else record.expires_at.replace(tzinfo=timezone.utc)
    if exp < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password reset token has expired.")

    user = db.execute(select(User).where(User.id == record.user_id, User.is_deleted.is_(False))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    try:
        user.password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    # Invalidate all previously issued JWTs and refresh tokens upon password reset
    user.tokens_valid_after = now
    user.failed_login_attempts = 0
    user.locked_until = None
    record.used_at = now
    _revoke_user_refresh_tokens(db, user.id, now)
    db.commit()
    return {"message": "Password updated successfully. Please sign in with your new password."}


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return _to_user_response(current_user)


@router.patch("/me", response_model=UserResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.organization is not None:
        current_user.organization = payload.organization.strip()
    if payload.badge_number is not None:
        current_user.badge_number = payload.badge_number.strip() or None
    if payload.analytics_opt_in is not None:
        current_user.analytics_opt_in = payload.analytics_opt_in
    if payload.onboarding_completed is not None:
        current_user.onboarding_completed = payload.onboarding_completed
    if payload.theme_preference is not None:
        current_user.theme_preference = payload.theme_preference
    current_user.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(current_user)
    return _to_user_response(current_user)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    claims: dict = Depends(get_current_token_claims),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    try:
        current_user.password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    now = datetime.now(timezone.utc)
    current_user.tokens_valid_after = now
    _revoke_user_refresh_tokens(db, current_user.id, now)
    _issue_refresh_cookie(db, response, user=current_user, request=request)
    jti = claims.get("jti")
    exp_ts = claims.get("exp")
    if jti and exp_ts is not None:
        existing_revoked = db.execute(select(RevokedToken).where(RevokedToken.jti == jti)).scalar_one_or_none()
        if existing_revoked is None:
            db.add(
                RevokedToken(
                    jti=jti,
                    user_id=current_user.id,
                    expires_at=datetime.fromtimestamp(float(exp_ts), tz=timezone.utc),
                )
            )
    record_security_audit(
        db,
        event_type="PASSWORD_CHANGED",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="auth",
        entity_id=current_user.id,
        outcome="SUCCESS",
        request=request,
    )
    db.commit()
    settings = get_settings()
    fresh_token, _jti, _exp = create_access_token(
        current_user.id, current_user.role, current_user.email, not_before_or_at=now
    )
    return {
        "message": "Password changed successfully. Other active sessions have been invalidated.",
        "access_token": fresh_token,
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


@router.post("/delete-account")
def delete_account(
    payload: DeleteAccountRequest,
    response: Response,
    claims: dict = Depends(get_current_token_claims),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if not verify_password(payload.password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Password verification failed.")

    # Evidence-retention safeguards: block deletion while holding active custody or pending transfers
    active_custody_count = db.execute(
        select(func.count(EvidenceItem.id)).where(
            EvidenceItem.current_custodian_id == current_user.id,
            EvidenceItem.custody_status != "ARCHIVED",
        )
    ).scalar_one()
    if active_custody_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Account deletion blocked by evidence-retention policy: you currently hold active custody of "
                f"{active_custody_count} evidence item(s). Transfer custody to another investigator first."
            ),
        )

    pending_transfers = db.execute(
        select(func.count(CustodyEvent.id)).where(
            CustodyEvent.status == "PENDING",
            or_(CustodyEvent.sender_id == current_user.id, CustodyEvent.receiver_id == current_user.id),
        )
    ).scalar_one()
    if pending_transfers > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account deletion blocked: resolve all pending custody transfers before deleting your account.",
        )

    now = datetime.now(timezone.utc)
    # Retain immutable forensic provenance & audit history while anonymizing credentials and PII
    current_user.is_active = False
    current_user.is_deleted = True
    current_user.deleted_at = now
    current_user.tokens_valid_after = now
    current_user.email = f"deleted-{current_user.id}@redacted.evidencetrace.local"
    current_user.full_name = f"Former Investigator ({current_user.id[:8]})"
    current_user.badge_number = None
    current_user.password_hash = "!REDACTED_ACCOUNT_DELETED!"

    _revoke_user_refresh_tokens(db, current_user.id, now)
    _clear_refresh_cookie(response)
    db.add(
        RevokedToken(
            jti=claims["jti"],
            user_id=current_user.id,
            expires_at=datetime.fromtimestamp(claims["exp"], tz=timezone.utc),
        )
    )
    db.commit()
    return {
        "message": "Account deactivated and PII anonymized. Immutable forensic provenance and audit records remain retained."
    }
