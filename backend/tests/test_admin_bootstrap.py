"""Automated tests for secure one-time Administrator bootstrap and RBAC enforcement."""

from __future__ import annotations

import secrets

from sqlalchemy import select

from app.core.config import get_settings
from app.core.permissions import ROLE_ADMIN, ROLE_FORENSIC_INVESTIGATOR
from app.db import session as db_session
from app.db.bootstrap_admin import main as bootstrap_cli_main
from app.db.models import SecurityAuditLog, User
from tests.conftest import create_verified_user, login_token


def test_public_registration_rejects_role_and_defaults_to_investigator(client):
    # Attempting to pass role=Administrator on public registration must be rejected (StrictModel extra=forbid)
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "attacker@example.com",
            "full_name": "Unauthorized Attempt",
            "organization": "External Unit",
            "password": "StrongPass!2026",
            "role": "Administrator",
        },
    )
    assert resp.status_code == 422

    # Normal public registration creates a Forensic Investigator, never Administrator
    ok_resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "normal.user@example.com",
            "full_name": "Normal Investigator",
            "organization": "Digital Forensics Unit",
            "password": "StrongPass!2026",
        },
    )
    assert ok_resp.status_code == 201, ok_resp.text
    with db_session.SessionLocal() as db:
        u = db.execute(select(User).where(User.email == "normal.user@example.com")).scalar_one()
        assert u.role == ROLE_FORENSIC_INVESTIGATOR
        assert u.is_verified is False


def test_ordinary_user_cannot_self_promote_or_access_admin_endpoints(client, monkeypatch):
    bootstrap_secret = secrets.token_urlsafe(32)
    monkeypatch.setenv("ADMIN_BOOTSTRAP_TOKEN", bootstrap_secret)
    get_settings.cache_clear()

    create_verified_user(email="inv1@example.com", full_name="Investigator One", role=ROLE_FORENSIC_INVESTIGATOR)
    create_verified_user(email="inv2@example.com", full_name="Investigator Two", role=ROLE_FORENSIC_INVESTIGATOR)
    token1 = login_token(client, "inv1@example.com")
    headers1 = {"Authorization": f"Bearer {token1}"}

    # Ordinary user cannot access Admin endpoints
    assert client.get("/api/v1/users", headers=headers1).status_code == 403
    assert client.get("/api/v1/users/admin/overview", headers=headers1).status_code == 403

    # Ordinary user cannot inject role into PATCH /auth/me
    assert client.patch("/api/v1/auth/me", json={"role": ROLE_ADMIN}, headers=headers1).status_code == 422

    # Missing or invalid X-Bootstrap-Token is rejected with 403
    assert (
        client.post(
            "/api/v1/users/bootstrap-admin",
            json={"email": "inv1@example.com"},
            headers=headers1,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/users/bootstrap-admin",
            json={"email": "inv1@example.com"},
            headers={**headers1, "X-Bootstrap-Token": "wrong-token-value-1234567890"},
        ).status_code
        == 403
    )

    # Even with valid bootstrap token, user cannot bootstrap a DIFFERENT account
    mismatch_resp = client.post(
        "/api/v1/users/bootstrap-admin",
        json={"email": "inv2@example.com"},
        headers={**headers1, "X-Bootstrap-Token": bootstrap_secret},
    )
    assert mismatch_resp.status_code == 403


def test_bootstrap_endpoint_disabled_when_token_unconfigured(client, monkeypatch):
    monkeypatch.delenv("ADMIN_BOOTSTRAP_TOKEN", raising=False)
    get_settings.cache_clear()

    create_verified_user(email="inv.unconf@example.com", full_name="Inv Unconf", role=ROLE_FORENSIC_INVESTIGATOR)
    token = login_token(client, "inv.unconf@example.com")

    resp = client.post(
        "/api/v1/users/bootstrap-admin",
        json={"email": "inv.unconf@example.com"},
        headers={"Authorization": f"Bearer {token}", "X-Bootstrap-Token": "anything-at-all-12345678901234"},
    )
    assert resp.status_code == 403
    assert "not configured" in resp.json()["detail"].lower()


def test_one_time_bootstrap_api_promotes_only_target_invalidates_old_session_and_audits(client, monkeypatch):
    bootstrap_secret = secrets.token_urlsafe(32)
    monkeypatch.setenv("ADMIN_BOOTSTRAP_TOKEN", bootstrap_secret)
    get_settings.cache_clear()

    user1_id = create_verified_user(email="lead@example.com", full_name="Lead Account", role=ROLE_FORENSIC_INVESTIGATOR)
    user2_id = create_verified_user(email="peer@example.com", full_name="Peer Account", role=ROLE_FORENSIC_INVESTIGATOR)

    old_token = login_token(client, "lead@example.com")
    old_headers = {"Authorization": f"Bearer {old_token}"}

    # Unauthenticated bootstrap attempt is rejected
    unauth = client.post(
        "/api/v1/users/bootstrap-admin",
        json={"email": "lead@example.com"},
        headers={"X-Bootstrap-Token": bootstrap_secret},
    )
    assert unauth.status_code == 401

    # Valid authenticated + token-protected bootstrap succeeds once
    ok = client.post(
        "/api/v1/users/bootstrap-admin",
        json={"email": "lead@example.com"},
        headers={**old_headers, "X-Bootstrap-Token": bootstrap_secret},
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["requires_relogin"] is True
    assert body["user"]["role"] == ROLE_ADMIN

    # Pre-promotion access token is invalidated because role changed (tokens_valid_after updated)
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401

    # Fresh login reflects Administrator and grants Admin Users / Overview access
    fresh_token = login_token(client, "lead@example.com")
    fresh_headers = {"Authorization": f"Bearer {fresh_token}"}
    me_resp = client.get("/api/v1/auth/me", headers=fresh_headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["role"] == ROLE_ADMIN

    users_resp = client.get("/api/v1/users", headers=fresh_headers)
    assert users_resp.status_code == 200
    assert len(users_resp.json()) == 2
    assert client.get("/api/v1/users/admin/overview", headers=fresh_headers).status_code == 200

    # Other account was NOT promoted and still cannot hit admin routes
    peer_token = login_token(client, "peer@example.com")
    peer_headers = {"Authorization": f"Bearer {peer_token}"}
    assert client.get("/api/v1/users", headers=peer_headers).status_code == 403

    # Second bootstrap attempt fails with 409 Conflict (even with valid token)
    second_attempt = client.post(
        "/api/v1/users/bootstrap-admin",
        json={"email": "peer@example.com"},
        headers={**peer_headers, "X-Bootstrap-Token": bootstrap_secret},
    )
    assert second_attempt.status_code == 409

    # Verify security audit log persisted the promotion & denial
    with db_session.SessionLocal() as db:
        promo_log = db.execute(
            select(SecurityAuditLog).where(SecurityAuditLog.event_type == "ADMIN_BOOTSTRAP_PROMOTION")
        ).scalar_one_or_none()
        assert promo_log is not None
        assert promo_log.outcome == "SUCCESS"
        assert promo_log.entity_id == user1_id
        assert promo_log.details_json["promoted_email"] == "lead@example.com"
        assert promo_log.details_json["previous_role"] == ROLE_FORENSIC_INVESTIGATOR
        assert promo_log.details_json["new_role"] == ROLE_ADMIN

        peer_user = db.execute(select(User).where(User.id == user2_id)).scalar_one()
        assert peer_user.role == ROLE_FORENSIC_INVESTIGATOR


def test_cli_bootstrap_rejects_unverified_and_promotes_verified_once(client):
    # Create unverified account
    with db_session.SessionLocal() as db:
        from app.core.security import hash_password

        unverified = User(
            email="unverified@example.com",
            full_name="Unverified User",
            organization="Lab",
            role=ROLE_FORENSIC_INVESTIGATOR,
            password_hash=hash_password("ForensicPass!2026"),
            is_active=True,
            is_verified=False,
        )
        db.add(unverified)
        db.commit()

    create_verified_user(email="verified.owner@example.com", full_name="Verified Owner", role=ROLE_FORENSIC_INVESTIGATOR)
    create_verified_user(email="other.user@example.com", full_name="Other User", role=ROLE_FORENSIC_INVESTIGATOR)

    # CLI refuses unverified user
    assert bootstrap_cli_main(["--email", "unverified@example.com"]) == 2

    # CLI promotes the chosen verified account
    assert bootstrap_cli_main(["--email", "verified.owner@example.com"]) == 0

    # CLI refuses promoting a second Administrator
    assert bootstrap_cli_main(["--email", "other.user@example.com"]) == 2

    # Promoted user logs in and accesses admin dashboard/users; other user remains restricted
    owner_token = login_token(client, "verified.owner@example.com")
    assert client.get("/api/v1/users/admin/overview", headers={"Authorization": f"Bearer {owner_token}"}).status_code == 200

    other_token = login_token(client, "other.user@example.com")
    assert client.get("/api/v1/users/admin/overview", headers={"Authorization": f"Bearer {other_token}"}).status_code == 403
