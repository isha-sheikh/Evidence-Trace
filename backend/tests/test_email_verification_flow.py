"""Comprehensive tests for registration, email verification, resend, SMTP error handling, and dev-outbox gating."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import hash_one_time_token
from app.db import session as db_session
from app.db.models import AuthToken
from tests.conftest import read_latest_outbox_email


def test_register_resend_invalidates_old_token_and_verifies(client: TestClient):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "verifyflow@lab.example.org",
            "full_name": "Verify Tester",
            "organization": "Cyber Forensics",
            "password": "StrongVerify!2026",
        },
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["delivery_mode"] == "outbox"
    first_mail = read_latest_outbox_email()
    first_token = first_mail["metadata"]["token"]
    assert first_mail["metadata"]["verification_url"].startswith("http://localhost:5173/verify-email?token=")

    # Resend generates a new token and invalidates the old one
    resend = client.post(
        "/api/v1/auth/resend-verification",
        json={"email": "verifyflow@lab.example.org"},
    )
    assert resend.status_code == 200, resend.text
    assert resend.json()["delivery_mode"] == "outbox"
    second_mail = read_latest_outbox_email()
    second_token = second_mail["metadata"]["token"]
    assert second_token != first_token

    # Old token is rejected
    old_resp = client.post("/api/v1/auth/verify-email", json={"token": first_token})
    assert old_resp.status_code == 400

    # Latest token verifies successfully and cannot be reused
    ok_resp = client.post("/api/v1/auth/verify-email", json={"token": second_token})
    assert ok_resp.status_code == 200
    reuse_resp = client.post("/api/v1/auth/verify-email", json={"token": second_token})
    assert reuse_resp.status_code == 400

    # User can now log in
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "verifyflow@lab.example.org", "password": "StrongVerify!2026"},
    )
    assert login.status_code == 200


def test_expired_verification_token_is_rejected(client: TestClient):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "expired@lab.example.org",
            "full_name": "Expired Tester",
            "organization": "Cyber Forensics",
            "password": "StrongVerify!2026",
        },
    )
    assert reg.status_code == 201
    tok = read_latest_outbox_email()["metadata"]["token"]

    db = db_session.SessionLocal()
    try:
        rec = db.query(AuthToken).filter(AuthToken.token_hash == hash_one_time_token(tok)).one()
        rec.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
    finally:
        db.close()

    resp = client.post("/api/v1/auth/verify-email", json={"token": tok})
    assert resp.status_code == 400
    assert "expired" in resp.json()["detail"].lower()


def test_dev_outbox_gating_and_smtp_misconfiguration_rollback(client: TestClient):
    # In test mode, /auth/dev-outbox must be disabled (404)
    assert client.get("/api/v1/auth/dev-outbox").status_code == 404

    # Temporarily switch to development + outbox
    prev_env = os.environ.get("APP_ENV", "test")
    try:
        os.environ["APP_ENV"] = "development"
        get_settings.cache_clear()
        client.post(
            "/api/v1/auth/register",
            json={
                "email": "devbox@lab.example.org",
                "full_name": "Dev Box",
                "organization": "Lab",
                "password": "StrongVerify!2026",
            },
        )
        dev_box = client.get("/api/v1/auth/dev-outbox?email=devbox@lab.example.org")
        assert dev_box.status_code == 200
        items = dev_box.json()["items"]
        assert len(items) == 1
        assert items[0]["token"]

        # Switching to SMTP without Gmail credentials must fail cleanly (502) and roll back registration
        os.environ["EMAIL_MODE"] = "smtp"
        os.environ["SMTP_HOST"] = "smtp.gmail.com"
        os.environ["SMTP_USERNAME"] = ""
        os.environ["SMTP_PASSWORD"] = ""
        get_settings.cache_clear()

        # In SMTP mode, dev-outbox must return 404
        assert client.get("/api/v1/auth/dev-outbox").status_code == 404

        bad_smtp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "smtpfail@lab.example.org",
                "full_name": "SMTP Fail",
                "organization": "Lab",
                "password": "StrongVerify!2026",
            },
        )
        assert bad_smtp.status_code == 502
        assert "SMTP_USERNAME" in bad_smtp.json()["detail"]

        # Because registration rolled back on SMTP failure, switching back to outbox allows retrying same email!
        os.environ["EMAIL_MODE"] = "outbox"
        get_settings.cache_clear()
        retry = client.post(
            "/api/v1/auth/register",
            json={
                "email": "smtpfail@lab.example.org",
                "full_name": "SMTP Fail",
                "organization": "Lab",
                "password": "StrongVerify!2026",
            },
        )
        assert retry.status_code == 201
    finally:
        os.environ["APP_ENV"] = prev_env
        os.environ["EMAIL_MODE"] = "outbox"
        get_settings.cache_clear()


def test_dev_outbox_token_status_lifecycle_and_dashboard_login(client: TestClient):
    """Verify full dev outbox -> resend -> single-use verify -> login -> dashboard journey."""
    prev_env = os.environ.get("APP_ENV", "test")
    try:
        os.environ["APP_ENV"] = "development"
        get_settings.cache_clear()

        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": "journey@lab.example.org",
                "full_name": "Journey Analyst",
                "organization": "Cyber Forensics",
                "password": "StrongVerify!2026",
            },
        )
        assert reg.status_code == 201

        box1 = client.get("/api/v1/auth/dev-outbox?email=journey@lab.example.org").json()["items"]
        assert len(box1) == 1
        assert box1[0]["token_status"] == "active"
        tok1 = box1[0]["token"]

        # Resend marks first token used and new token active
        assert client.post("/api/v1/auth/resend-verification", json={"email": "journey@lab.example.org"}).status_code == 200
        box2 = client.get("/api/v1/auth/dev-outbox?email=journey@lab.example.org").json()["items"]
        assert len(box2) == 2
        assert box2[0]["token_status"] == "active"
        assert box2[1]["token_status"] == "used"
        tok2 = box2[0]["token"]
        assert tok2 != tok1

        # Verify with accidental surrounding whitespace works; invalid/reused fails
        assert client.post("/api/v1/auth/verify-email", json={"token": "invalid-token-123456"}).status_code == 400
        ok = client.post("/api/v1/auth/verify-email", json={"token": f"  {tok2}  "})
        assert ok.status_code == 200

        # Outbox now reports verified; reusing token fails with clear message
        box3 = client.get("/api/v1/auth/dev-outbox?email=journey@lab.example.org").json()["items"]
        assert box3[0]["token_status"] == "verified"
        reuse = client.post("/api/v1/auth/verify-email", json={"token": tok2})
        assert reuse.status_code == 400
        assert "already verified" in reuse.json()["detail"].lower()

        # Login and access dashboard
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "journey@lab.example.org", "password": "StrongVerify!2026"},
        )
        assert login.status_code == 200, login.text
        jwt_tok = login.json()["access_token"]
        dash = client.get("/api/v1/dashboard/summary", headers={"Authorization": f"Bearer {jwt_tok}"})
        assert dash.status_code == 200
        assert "metrics" in dash.json()
    finally:
        os.environ["APP_ENV"] = prev_env
        get_settings.cache_clear()


def test_verify_and_login_rate_limits_are_isolated_with_retry_after(client: TestClient):
    """Repeated verification calls use auth_verify bucket and do not lock out login."""
    rate_limiter.set_limit_for_testing("auth_verify", 2)
    for _ in range(2):
        r = client.post("/api/v1/auth/verify-email", json={"token": "nonexistent-token-123456"})
        assert r.status_code == 400
    r3 = client.post("/api/v1/auth/verify-email", json={"token": "nonexistent-token-123456"})
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers
    assert "retry in" in r3.json()["detail"].lower()

    # Login bucket remains independent
    login_resp = client.post("/api/v1/auth/login", json={"email": "nobody@lab.example.org", "password": "wrong"})
    assert login_resp.status_code == 401
