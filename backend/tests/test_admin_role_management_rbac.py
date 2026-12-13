"""Comprehensive tests for Admin-controlled operational role assignment, RBAC enforcement, notifications & audit logs."""

from __future__ import annotations

import io
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import session as db_session
from app.db.models import Notification, SecurityAuditLog, User
from tests.conftest import auth_headers, create_verified_user, login_token, read_latest_outbox_email


def test_self_registration_defaults_to_forensic_investigator_and_rejects_role_tampering(client: TestClient):
    # Role supplied in public registration payload must be rejected (StrictModel extra='forbid')
    tamper = client.post(
        "/api/v1/auth/register",
        json={
            "email": "tamper.reg@lab.example.org",
            "full_name": "Tamper User",
            "organization": "Test Unit",
            "password": "ForensicPass!2026",
            "role": "Administrator",
        },
    )
    assert tamper.status_code == 422

    # Clean registration gets default Forensic Investigator
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new.inv@lab.example.org",
            "full_name": "New Investigator",
            "organization": "Test Unit",
            "password": "ForensicPass!2026",
        },
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["user"]["role"] == "Forensic Investigator"

    # Verify email and confirm profile cannot self-promote
    email_data = read_latest_outbox_email()
    tok = email_data["metadata"]["token"]
    assert client.post("/api/v1/auth/verify-email", json={"token": tok}).status_code == 200
    user_tok = login_token(client, "new.inv@lab.example.org")
    assert client.patch(
        "/api/v1/auth/me",
        headers=auth_headers(user_tok),
        json={"role": "Administrator"},
    ).status_code == 422


def test_admin_independent_operational_role_assignment_notifications_and_audit(client: TestClient):
    admin_id = create_verified_user(email="chief.admin@lab.example.org", full_name="Chief Admin", role="Administrator")
    target_id = create_verified_user(
        email="ops.user@lab.example.org", full_name="Ops Member", role="Forensic Investigator"
    )
    admin_tok = login_token(client, "chief.admin@lab.example.org")
    target_tok_before = login_token(client, "ops.user@lab.example.org")

    # Permissions endpoint exposes exact 4 system roles and 3 assignable operational roles
    perms = client.get("/api/v1/users/permissions", headers=auth_headers(admin_tok)).json()
    assert set(perms["roles"]) == {"Administrator", "Police Officer", "Forensic Investigator", "Senior Investigator"}
    assert perms["operational_roles"] == ["Police Officer", "Forensic Investigator", "Senior Investigator"]

    # Non-fixed transitions: Forensic Investigator -> Police Officer -> Senior Investigator -> Forensic Investigator
    transitions = [
        ("Forensic Investigator", "Police Officer"),
        ("Police Officer", "Senior Investigator"),
        ("Senior Investigator", "Forensic Investigator"),
        ("Forensic Investigator", "Senior Investigator"),
    ]

    for prev_role, next_role in transitions:
        resp = client.patch(
            f"/api/v1/users/{target_id}/role",
            headers=auth_headers(admin_tok),
            json={"role": next_role},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["role"] == next_role

        # Verify updated role is persisted in DB immediately
        db = db_session.SessionLocal()
        try:
            row = db.get(User, target_id)
            assert row is not None and row.role == next_role
        finally:
            db.close()

    # Old access token issued before role changes is invalidated
    assert client.get("/api/v1/auth/me", headers=auth_headers(target_tok_before)).status_code == 401

    # Fresh login reflects final assigned role ('Senior Investigator') and enforces Senior Investigator permissions
    fresh_target_tok = login_token(client, "ops.user@lab.example.org")
    me = client.get("/api/v1/auth/me", headers=auth_headers(fresh_target_tok)).json()
    assert me["role"] == "Senior Investigator"

    # Senior Investigator cannot register original evidence (Police/Forensic/Admin only), confirming real RBAC update
    case_resp = client.post(
        "/api/v1/cases",
        headers=auth_headers(admin_tok),
        json={"case_number": "CASE-RBAC-TR-1", "title": "RBAC Enforcement Check"},
    )
    assert case_resp.status_code == 201
    case_id = case_resp.json()["id"]
    assert (
        client.post(
            "/api/v1/evidence",
            headers=auth_headers(fresh_target_tok),
            data={"case_id": case_id, "title": "Blocked Upload", "evidence_type": "document", "purpose": "Test"},
            files={"file": ("note.txt", io.BytesIO(b"hello"), "text/plain")},
        ).status_code
        == 403
    )

    # Affected user received persistent notifications for every role change with prev/new role, admin attribution & unread count
    notifs_resp = client.get("/api/v1/notifications", headers=auth_headers(fresh_target_tok))
    assert notifs_resp.status_code == 200
    role_notifs = [n for n in notifs_resp.json() if n["category"] == "RBAC_ROLE_CHANGE"]
    assert len(role_notifs) == len(transitions)
    assert all(not n["is_read"] for n in role_notifs)
    assert "Chief Admin" in role_notifs[0]["message"]
    assert "Forensic Investigator" in role_notifs[0]["message"]
    assert "Senior Investigator" in role_notifs[0]["message"]

    unread_before = client.get("/api/v1/notifications/unread-count", headers=auth_headers(fresh_target_tok)).json()["unread_count"]
    assert unread_before >= len(transitions)
    assert client.post(f"/api/v1/notifications/{role_notifs[0]['id']}/read", headers=auth_headers(fresh_target_tok)).status_code == 200
    unread_after = client.get("/api/v1/notifications/unread-count", headers=auth_headers(fresh_target_tok)).json()["unread_count"]
    assert unread_after == unread_before - 1

    # Verify audit log recorded all 4 successful role assignments with exact fields
    sec_logs = client.get("/api/v1/audit/security", headers=auth_headers(admin_tok)).json()
    assigned_events = [s for s in sec_logs if s["event_type"] == "USER_ROLE_ASSIGNED" and s["entity_id"] == target_id]
    assert len(assigned_events) == len(transitions)
    latest_details = assigned_events[0]["details_json"]
    assert latest_details["admin_user_id"] == admin_id
    assert latest_details["affected_user_id"] == target_id
    assert latest_details["action"] == "ROLE_ASSIGNED"
    assert latest_details["previous_role"] == "Forensic Investigator"
    assert latest_details["new_role"] == "Senior Investigator"
    assert "timestamp" in latest_details


def test_role_assignment_security_blocks_admin_escalation_self_change_and_ordinary_users(client: TestClient):
    admin_id = create_verified_user(email="sec.admin@lab.example.org", full_name="Sec Admin", role="Administrator")
    other_admin_id = create_verified_user(email="sec.admin2@lab.example.org", full_name="Second Admin", role="Administrator")
    user_id = create_verified_user(email="sec.user@lab.example.org", full_name="Regular User", role="Police Officer")
    peer_id = create_verified_user(email="sec.peer@lab.example.org", full_name="Peer User", role="Forensic Investigator")

    admin_tok = login_token(client, "sec.admin@lab.example.org")
    user_tok = login_token(client, "sec.user@lab.example.org")

    # Ordinary user cannot view User Management, assign roles, or self-promote via API
    assert client.get("/api/v1/users", headers=auth_headers(user_tok)).status_code == 403
    assert client.patch(f"/api/v1/users/{user_id}/role", headers=auth_headers(user_tok), json={"role": "Senior Investigator"}).status_code == 403
    assert client.patch(f"/api/v1/users/{user_id}/role", headers=auth_headers(user_tok), json={"role": "Administrator"}).status_code == 403
    assert client.patch(f"/api/v1/users/{peer_id}/role", headers=auth_headers(user_tok), json={"role": "Administrator"}).status_code == 403
    assert client.patch(f"/api/v1/users/{peer_id}", headers=auth_headers(user_tok), json={"role": "Senior Investigator"}).status_code == 403

    # Administrator cannot assign 'Administrator' via normal user management (both /role, /{id}, and POST /users)
    assert client.patch(f"/api/v1/users/{user_id}/role", headers=auth_headers(admin_tok), json={"role": "Administrator"}).status_code == 403
    assert client.patch(f"/api/v1/users/{user_id}", headers=auth_headers(admin_tok), json={"role": "Administrator"}).status_code == 403
    assert (
        client.post(
            "/api/v1/users",
            headers=auth_headers(admin_tok),
            json={
                "email": "blocked.admin@lab.example.org",
                "full_name": "Blocked Admin",
                "organization": "HQ",
                "role": "Administrator",
                "password": "ForensicPass!2026",
            },
        ).status_code
        == 403
    )

    # Administrator cannot modify their own role or another Administrator's role via operational assignment
    assert client.patch(f"/api/v1/users/{admin_id}/role", headers=auth_headers(admin_tok), json={"role": "Police Officer"}).status_code == 400
    assert client.patch(f"/api/v1/users/{other_admin_id}/role", headers=auth_headers(admin_tok), json={"role": "Police Officer"}).status_code == 400

    # Invalid role strings rejected with 422
    assert client.patch(f"/api/v1/users/{user_id}/role", headers=auth_headers(admin_tok), json={"role": "SuperUser"}).status_code == 422

    # Confirm denied attempts were captured in security audit logs
    db = db_session.SessionLocal()
    try:
        denied_types = {
            row.event_type
            for row in db.execute(select(SecurityAuditLog).where(SecurityAuditLog.outcome == "DENIED")).scalars().all()
        }
        assert "ACCESS_DENIED" in denied_types
        assert "ROLE_CHANGE_DENIED" in denied_types
        # And confirm no unread notifications were erroneously created for rejected attempts
        assert db.execute(select(Notification).where(Notification.user_id == user_id)).scalars().all() == []
    finally:
        db.close()
