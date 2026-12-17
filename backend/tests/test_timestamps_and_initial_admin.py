"""Regression tests for UTC timestamp consistency, PDF/API timezone handling, and INITIAL_ADMIN_EMAIL provisioning."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.time_utils import (
    describe_timezone_label,
    ensure_utc,
    format_report_timestamp,
    format_utc_iso,
)
from app.db import session as db_session
from app.db.models import SecurityAuditLog, User, VerificationLog
from tests.conftest import read_latest_outbox_email


def test_utc_timestamp_normalization_and_boundaries():
    # Naive datetime (e.g., read from SQLite or legacy row) is assumed UTC, never shifted twice
    naive_utc = datetime(2026, 12, 16, 15, 20, 36)
    aware_utc = ensure_utc(naive_utc)
    assert aware_utc.tzinfo == timezone.utc
    assert format_utc_iso(naive_utc) == "2026-12-16T15:20:36Z"
    assert format_utc_iso(aware_utc) == "2026-12-16T15:20:36Z"

    # Observed user issue: 15:20:36 UTC -> 08:50:36 PM IST (+05:30), NOT 03:20:36 PM
    ist_display = format_report_timestamp(naive_utc, "Asia/Kolkata")
    assert "16 December 2026" in ist_display
    assert "08:50:36 PM" in ist_display
    assert "IST" in ist_display
    assert "UTC+05:30" in ist_display

    # Explicit non-UTC offset converts faithfully to canonical UTC ISO without double shifting
    ist_input = datetime(2026, 12, 16, 20, 50, 36, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    assert format_utc_iso(ist_input) == "2026-12-16T15:20:36Z"

    # UTC midnight -> previous local date in US Eastern (-05:00) & same-day 05:30 AM in IST (+05:30)
    utc_midnight = datetime(2026, 12, 16, 0, 0, 0, tzinfo=timezone.utc)
    assert format_report_timestamp(utc_midnight, "America/New_York").startswith("15 December 2026, 07:00:00 PM EST (UTC-05:00)")
    assert format_report_timestamp(utc_midnight, "Asia/Kolkata").startswith("16 December 2026, 05:30:00 AM IST (UTC+05:30)")

    # Local midnight IST (18:30Z -> next day 00:00 AM IST)
    ist_midnight_utc = datetime(2026, 12, 16, 18, 30, 0, tzinfo=timezone.utc)
    assert format_report_timestamp(ist_midnight_utc, "Asia/Kolkata").startswith("17 December 2026, 12:00:00 AM IST (UTC+05:30)")

    # Month boundary & Year boundary
    month_end_utc = datetime(2026, 1, 31, 20, 0, 0, tzinfo=timezone.utc)
    assert "01 February 2026" in format_report_timestamp(month_end_utc, "Asia/Kolkata")

    year_end_utc = datetime(2026, 12, 31, 20, 0, 0, tzinfo=timezone.utc)
    assert "01 January 2027" in format_report_timestamp(year_end_utc, "Asia/Kolkata")

    year_start_utc = datetime(2027, 1, 1, 2, 0, 0, tzinfo=timezone.utc)
    assert "31 December 2026" in format_report_timestamp(year_start_utc, "America/New_York")

    # Daylight Saving Time in America/New_York (EDT UTC-04:00 in July vs EST UTC-05:00 in Dec)
    summer_utc = datetime(2026, 7, 16, 15, 20, 36, tzinfo=timezone.utc)
    summer_ny = format_report_timestamp(summer_utc, "America/New_York")
    assert "11:20:36 AM EDT (UTC-04:00)" in summer_ny

    # Invalid timezone name safely falls back to UTC without crashing
    assert "UTC+00:00" in format_report_timestamp(naive_utc, "Invalid/Timezone")
    assert describe_timezone_label("Invalid/Timezone") == "UTC (UTC+00:00)"


def test_api_utc_serialization_and_pdf_report_timezones(client):
    from tests.conftest import create_verified_user, login_token

    inv = create_verified_user(
        email="tz.investigator@example.org",
        password="StrongTzPassword!2026",
        role="Forensic Investigator",
        full_name="Timezone Investigator",
    )
    _ = inv
    token = login_token(client, "tz.investigator@example.org", "StrongTzPassword!2026")
    headers = {"Authorization": f"Bearer {token}"}

    case_res = client.post(
        "/api/v1/cases",
        headers=headers,
        json={
            "case_number": "CASE-TZ-2026",
            "title": "Timezone Boundary Verification Case",
            "priority": "HIGH",
        },
    )
    assert case_res.status_code == 201, case_res.text
    case_data = case_res.json()
    assert case_data["created_at"].endswith("Z")
    assert case_data["updated_at"].endswith("Z")

    case_id = case_data["id"]
    content = b"Forensic original timestamp check payload"
    ev_res = client.post(
        "/api/v1/evidence",
        headers=headers,
        data={
            "case_id": case_id,
            "title": "Timestamped Disk Capture",
            "evidence_type": "document",
            "purpose": "Verify UTC storage and local report display",
            "storage_location": "Vault A",
        },
        files={"file": ("artifact.txt", content, "text/plain")},
    )
    assert ev_res.status_code == 201, ev_res.text
    ev_data = ev_res.json()
    assert ev_data["created_at"].endswith("Z")
    ev_id = ev_data["id"]

    # Run integrity verification and pin DB timestamp to 2026-12-16 15:20:36 UTC
    ver_res = client.post(
        f"/api/v1/verify/{ev_id}",
        headers=headers,
        data={"notes": "Pre-trial hash check"},
        files={"file": ("artifact.txt", content, "text/plain")},
    )
    assert ver_res.status_code == 200, ver_res.text
    ver_id = ver_res.json()["id"]
    assert ver_res.json()["created_at"].endswith("Z")

    target_utc = datetime(2026, 12, 16, 15, 20, 36, tzinfo=timezone.utc)
    with db_session.SessionLocal() as db:
        row = db.execute(select(VerificationLog).where(VerificationLog.id == ver_id)).scalar_one()
        row.created_at = target_utc
        db.commit()
        db.refresh(row)
        # SQLite TypeDecorator must return tzinfo=timezone.utc
        assert row.created_at.tzinfo == timezone.utc

    # Verification history API MUST emit exact canonical UTC 'Z' (never bare naive ISO)
    hist_res = client.get(f"/api/v1/verify/history?evidence_id={ev_id}", headers=headers)
    assert hist_res.status_code == 200
    assert hist_res.json()[0]["created_at"] == "2026-12-16T15:20:36Z"

    # Record a VIEW access audit event so CSV export includes rows, then verify UTC 'Z'
    assert client.get(f"/api/v1/evidence/{ev_id}", headers=headers).status_code == 200
    csv_res = client.get(f"/api/v1/audit/export?fmt=csv&evidence_id={ev_id}", headers=headers)
    assert csv_res.status_code == 200
    assert "Z," in csv_res.text

    # PDF Verification Report converts event instant to requested timezone and labels timezone + UTC
    pdf_ist = client.get(
        f"/api/v1/verify/{ver_id}/report?fmt=pdf&tz=Asia/Kolkata",
        headers=headers,
    )
    assert pdf_ist.status_code == 200
    assert pdf_ist.content.startswith(b"%PDF-1.4")
    pdf_text = pdf_ist.content.decode("latin-1")
    assert "Asia/Kolkata" in pdf_text
    assert "08:50:36 PM IST" in pdf_text
    assert "UTC+05:30" in pdf_text
    assert "2026-12-16T15:20:36Z" in pdf_text

    # Same verification instant in New York renders EST (10:20:36 AM) without altering stored UTC DB value
    pdf_ny = client.get(
        f"/api/v1/verify/{ver_id}/report?fmt=pdf&tz=America/New_York",
        headers=headers,
    )
    assert pdf_ny.status_code == 200
    assert "10:20:36 AM EST" in pdf_ny.content.decode("latin-1")

    # Audit certificate, provenance PDF, and case report PDF all honor requested timezone
    cert_res = client.get(f"/api/v1/audit/certificate?evidence_id={ev_id}&tz=Asia/Kolkata", headers=headers)
    assert cert_res.status_code == 200 and cert_res.content.startswith(b"%PDF-1.4")
    assert b"Asia/Kolkata" in cert_res.content

    prov_res = client.get(f"/api/v1/evidence/{ev_id}/export?fmt=pdf&tz=Asia/Kolkata", headers=headers)
    assert prov_res.status_code == 200 and prov_res.content.startswith(b"%PDF-1.4")
    assert b"Asia/Kolkata" in prov_res.content

    case_pdf = client.get(f"/api/v1/cases/{case_id}/report?fmt=pdf&tz=Asia/Kolkata", headers=headers)
    assert case_pdf.status_code == 200 and case_pdf.content.startswith(b"%PDF-1.4")
    assert b"Asia/Kolkata" in case_pdf.content


def test_initial_admin_email_provisioning_and_anti_escalation(client):
    base_settings = get_settings()
    custom_settings = Settings(
        **{
            **base_settings.model_dump(),
            "INITIAL_ADMIN_EMAIL": "IshaSheikh117@Gmail.Com",
        }
    )

    with (
        patch("app.services.admin_bootstrap.get_settings", return_value=custom_settings),
        patch("app.api.v1.auth.get_settings", return_value=custom_settings),
        patch("app.services.email_service.get_settings", return_value=custom_settings),
    ):
        # 1. Self-registration rejects injected 'role' field (extra='forbid' -> 422)
        forbid_role_res = client.post(
            "/api/v1/auth/register",
            json={
                "email": "attacker@example.org",
                "full_name": "Unauthorized Escalation",
                "organization": "External",
                "password": "StrongAttacker!2026",
                "role": "Administrator",
            },
        )
        assert forbid_role_res.status_code == 422

        # 2. Normal user registers + verifies -> remains Forensic Investigator & blocked from Admin APIs
        reg_normal = client.post(
            "/api/v1/auth/register",
            json={
                "email": "ordinary.analyst@example.org",
                "full_name": "Ordinary Analyst",
                "organization": "Cyber Unit",
                "password": "StrongOrdinary!2026",
            },
        )
        assert reg_normal.status_code == 201
        normal_tok = read_latest_outbox_email()["metadata"]["token"]
        assert client.post("/api/v1/auth/verify-email", json={"token": normal_tok}).status_code == 200
        normal_login = client.post(
            "/api/v1/auth/login",
            json={"email": "ordinary.analyst@example.org", "password": "StrongOrdinary!2026"},
        )
        assert normal_login.status_code == 200
        assert normal_login.json()["user"]["role"] == "Forensic Investigator"
        normal_jwt = normal_login.json()["access_token"]
        assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {normal_jwt}"}).status_code == 403

        # 3. Configured INITIAL_ADMIN_EMAIL registers -> initially unverified Forensic Investigator; login denied until verified
        reg_admin = client.post(
            "/api/v1/auth/register",
            json={
                "email": "ishasheikh117@gmail.com",
                "full_name": "Isha Sheikh",
                "organization": "EvidenceTrace HQ",
                "password": "StrongInitialAdmin!2026",
            },
        )
        assert reg_admin.status_code == 201
        assert reg_admin.json()["user"]["role"] == "Forensic Investigator"
        admin_verify_tok = read_latest_outbox_email()["metadata"]["token"]

        pre_verify_login = client.post(
            "/api/v1/auth/login",
            json={"email": "ishasheikh117@gmail.com", "password": "StrongInitialAdmin!2026"},
        )
        assert pre_verify_login.status_code == 403

        # 4. Email verification triggers automatic, audit-logged Initial Administrator provisioning
        verify_admin = client.post("/api/v1/auth/verify-email", json={"token": admin_verify_tok})
        assert verify_admin.status_code == 200

        admin_login = client.post(
            "/api/v1/auth/login",
            json={"email": "ISHASHEIKH117@GMAIL.COM", "password": "StrongInitialAdmin!2026"},
        )
        assert admin_login.status_code == 200
        assert admin_login.json()["user"]["role"] == "Administrator"
        admin_jwt = admin_login.json()["access_token"]
        assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {admin_jwt}"}).status_code == 200

        # Audit log recorded promotion via initial_admin_email
        with db_session.SessionLocal() as db:
            promos = db.execute(
                select(SecurityAuditLog).where(SecurityAuditLog.event_type == "ADMIN_BOOTSTRAP_PROMOTION")
            ).scalars().all()
            assert len(promos) == 1
            assert promos[0].details_json.get("bootstrap_method") == "initial_admin_email"

        # 5. Idempotent: second login does NOT create duplicate promotion audits, and another user cannot become 2nd Admin
        second_login = client.post(
            "/api/v1/auth/login",
            json={"email": "ishasheikh117@gmail.com", "password": "StrongInitialAdmin!2026"},
        )
        assert second_login.status_code == 200
        with db_session.SessionLocal() as db:
            promos_after = db.execute(
                select(SecurityAuditLog).where(SecurityAuditLog.event_type == "ADMIN_BOOTSTRAP_PROMOTION")
            ).scalars().all()
            assert len(promos_after) == 1

    # Even if INITIAL_ADMIN_EMAIL changes to a second user later, 2nd Admin CANNOT be provisioned automatically
    second_settings = Settings(
        **{
            **base_settings.model_dump(),
            "INITIAL_ADMIN_EMAIL": "second.user@example.org",
        }
    )
    with (
        patch("app.services.admin_bootstrap.get_settings", return_value=second_settings),
        patch("app.api.v1.auth.get_settings", return_value=second_settings),
        patch("app.services.email_service.get_settings", return_value=second_settings),
    ):
        reg_second = client.post(
            "/api/v1/auth/register",
            json={
                "email": "second.user@example.org",
                "full_name": "Second User",
                "organization": "Cyber Unit",
                "password": "StrongSecond!2026",
            },
        )
        assert reg_second.status_code == 201
        sec_tok = read_latest_outbox_email()["metadata"]["token"]
        assert client.post("/api/v1/auth/verify-email", json={"token": sec_tok}).status_code == 200
        sec_login = client.post(
            "/api/v1/auth/login",
            json={"email": "second.user@example.org", "password": "StrongSecond!2026"},
        )
        assert sec_login.status_code == 200
        assert sec_login.json()["user"]["role"] == "Forensic Investigator"
