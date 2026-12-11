"""Comprehensive tests for registration, email verification, resend, SMTP error handling, and dev-outbox gating."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.core.config import get_settings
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
