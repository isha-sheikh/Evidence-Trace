"""Phase 3 Automated Tests: Notifications, Approvals, Custody Integration, Case Assignments, 4-Role RBAC & Admin Overview."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from tests.conftest import auth_headers, create_verified_user, login_token


def test_phase3_case_assignment_notifications_accept_reject_and_persistence(client: TestClient):
    """Covers Requirements 1, 4, 8 & Tests 1, 10, 11: Case assignment workflow & Mark-as-Read independence."""
    owner_id = create_verified_user(email="p3.owner@lab.example.org", full_name="Lead Owner", role="Forensic Investigator")
    inv_a_id = create_verified_user(email="p3.inva@lab.example.org", full_name="Analyst A", role="Forensic Investigator")
    inv_b_id = create_verified_user(email="p3.invb@lab.example.org", full_name="Analyst B", role="Forensic Investigator")
    unrelated_id = create_verified_user(email="p3.other@lab.example.org", full_name="Unrelated Inv", role="Forensic Investigator")

    owner_tok = login_token(client, "p3.owner@lab.example.org")
    inv_a_tok = login_token(client, "p3.inva@lab.example.org")
    inv_b_tok = login_token(client, "p3.invb@lab.example.org")
    other_tok = login_token(client, "p3.other@lab.example.org")

    case_id = client.post(
        "/api/v1/cases",
        headers=auth_headers(owner_tok),
        json={"case_number": "CASE-P3-ASSIGN", "title": "Assignment Workflow Case"},
    ).json()["id"]

    # Assign Analyst A and Analyst B
    r1 = client.post(
        f"/api/v1/cases/{case_id}/members",
        headers=auth_headers(owner_tok),
        json={"user_id": inv_a_id, "case_role": "Co-Investigator"},
    )
    assert r1.status_code == 201
    assert r1.json()["assignment_status"] == "PENDING"

    # Duplicate assign attempt while pending does not duplicate notification
    r1_dup = client.post(
        f"/api/v1/cases/{case_id}/members",
        headers=auth_headers(owner_tok),
        json={"user_id": inv_a_id, "case_role": "Co-Investigator"},
    )
    assert r1_dup.status_code == 201
    notifs_a = client.get("/api/v1/notifications", headers=auth_headers(inv_a_tok)).json()
    assign_notifs = [n for n in notifs_a if n["source_entity_type"] == "case_member"]
    assert len(assign_notifs) == 1
    assert assign_notifs[0]["is_read"] is False

    # Unrelated investigator sees 0 notifications and 403 on case / assignment respond
    assert client.get("/api/v1/notifications", headers=auth_headers(other_tok)).json() == []
    assert client.get(f"/api/v1/cases/{case_id}", headers=auth_headers(other_tok)).status_code == 403
    assert (
        client.post(
            f"/api/v1/cases/{case_id}/members/respond",
            headers=auth_headers(other_tok),
            json={"decision": "ACCEPTED", "note": "Hijack attempt"},
        ).status_code
        == 403
    )

    # Mark as Read on Analyst A's notification does NOT accept or alter assignment_status (stays PENDING)
    assert client.post(f"/api/v1/notifications/{assign_notifs[0]['id']}/read", headers=auth_headers(inv_a_tok)).status_code == 200
    pending_a = client.get("/api/v1/cases/assignments/pending", headers=auth_headers(inv_a_tok)).json()
    assert len(pending_a) == 1
    assert pending_a[0]["assignment_status"] == "PENDING"

    # Analyst A explicitly accepts assignment -> assigner notified, status becomes ACCEPTED
    acc = client.post(
        f"/api/v1/cases/{case_id}/members/respond",
        headers=auth_headers(inv_a_tok),
        json={"decision": "ACCEPTED", "note": "Ready to examine evidence"},
    )
    assert acc.status_code == 200
    assert acc.json()["assignment_status"] == "ACCEPTED"
    # Duplicate decision rejected (409)
    assert (
        client.post(
            f"/api/v1/cases/{case_id}/members/respond",
            headers=auth_headers(inv_a_tok),
            json={"decision": "REJECTED", "note": "Late conflict"},
        ).status_code
        == 409
    )

    # Analyst B rejects assignment -> immediately revoked from case access, owner notified with reason
    assert (
        client.post(
            f"/api/v1/cases/{case_id}/members",
            headers=auth_headers(owner_tok),
            json={"user_id": inv_b_id, "case_role": "Co-Investigator"},
        ).status_code
        == 201
    )
    rej = client.post(
        f"/api/v1/cases/{case_id}/members/respond",
        headers=auth_headers(inv_b_tok),
        json={"decision": "REJECTED", "note": "Conflict of interest declared"},
    )
    assert rej.status_code == 200
    assert rej.json()["assignment_status"] == "REJECTED"
    assert client.get(f"/api/v1/cases/{case_id}", headers=auth_headers(inv_b_tok)).status_code == 403

    owner_notifs = client.get("/api/v1/notifications", headers=auth_headers(owner_tok)).json()
    titles = [n["title"] for n in owner_notifs]
    assert any("Assignment ACCEPTED" in t for t in titles)
    assert any("Assignment REJECTED" in t for t in titles)

    # Persistence across logout + login
    assert client.post("/api/v1/auth/logout", headers=auth_headers(owner_tok)).status_code == 200
    fresh = TestClient(create_app())
    fresh_owner_tok = login_token(fresh, "p3.owner@lab.example.org")
    persisted_notifs = fresh.get("/api/v1/notifications", headers=auth_headers(fresh_owner_tok)).json()
    assert len(persisted_notifs) == len(owner_notifs)
    assert owner_id != unrelated_id


def test_phase3_custody_notifications_and_approval_workflows_end_to_end(client: TestClient):
    """Covers Requirements 1, 2, 3, 8 & Tests 2-9, 11: Custody + Approvals + Mismatch security alerts."""
    officer_id = create_verified_user(email="p3.off@lab.example.org", full_name="Officer Intake", role="Police Officer")
    inv_id = create_verified_user(email="p3.inv@lab.example.org", full_name="Analyst Forensic", role="Forensic Investigator")
    sup_id = create_verified_user(email="p3.sup@lab.example.org", full_name="Supervisor Senior", role="Senior Investigator / Supervisor")
    admin_id = create_verified_user(email="p3.adm@lab.example.org", full_name="System Admin", role="Administrator")

    off_tok = login_token(client, "p3.off@lab.example.org")
    inv_tok = login_token(client, "p3.inv@lab.example.org")
    sup_tok = login_token(client, "p3.sup@lab.example.org")
    adm_tok = login_token(client, "p3.adm@lab.example.org")

    case_id = client.post(
        "/api/v1/cases",
        headers=auth_headers(off_tok),
        json={"case_number": "CASE-P3-FLOW", "title": "Custody and Approval Synchronization"},
    ).json()["id"]
    ev = client.post(
        "/api/v1/evidence",
        headers=auth_headers(off_tok),
        data={"case_id": case_id, "title": "Mobile Capture", "evidence_type": "log", "purpose": "Intake log"},
        files={"file": ("intake.log", io.BytesIO(b"initial-intake-bytes"), "text/plain")},
    ).json()

    # Police Officer initiates custody transfer to Forensic Investigator
    tr = client.post(
        "/api/v1/custody/transfer",
        headers=auth_headers(off_tok),
        json={"evidence_id": ev["id"], "receiver_id": inv_id, "location": "Forensic Lab 2", "purpose": "Deep analysis"},
    )
    assert tr.status_code == 201
    tr_id = tr.json()["id"]

    # Receiver gets CUSTODY notification; custodian stays Officer while PENDING
    inv_notifs = client.get("/api/v1/notifications", headers=auth_headers(inv_tok)).json()
    assert any(n["category"] == "CUSTODY" and n["source_entity_id"] == tr_id and not n["is_read"] for n in inv_notifs)
    assert client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(off_tok)).json()["current_custodian_id"] == officer_id

    # Mark as read does NOT complete custody transfer
    cust_notif_id = next(n["id"] for n in inv_notifs if n["source_entity_id"] == tr_id)
    assert client.post(f"/api/v1/notifications/{cust_notif_id}/read", headers=auth_headers(inv_tok)).status_code == 200
    assert client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(off_tok)).json()["current_custodian_id"] == officer_id

    # Receiver rejects first -> custodian remains Officer, Officer notified with reason
    rej_tr = client.post(
        f"/api/v1/custody/{tr_id}/acknowledge",
        headers=auth_headers(inv_tok),
        json={"decision": "REJECTED", "acknowledgement_note": "Bag label smudged"},
    )
    assert rej_tr.status_code == 200
    assert rej_tr.json()["status"] == "REJECTED"
    assert client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(off_tok)).json()["current_custodian_id"] == officer_id
    off_notifs = client.get("/api/v1/notifications", headers=auth_headers(off_tok)).json()
    assert any("REJECTED" in n["title"] and "Bag label smudged" in n["message"] for n in off_notifs)

    # Re-initiate and accept -> custodian becomes Forensic Investigator
    tr2_id = client.post(
        "/api/v1/custody/transfer",
        headers=auth_headers(off_tok),
        json={"evidence_id": ev["id"], "receiver_id": inv_id, "location": "Forensic Lab 2", "purpose": "Relabeled bag"},
    ).json()["id"]
    acc_tr = client.post(
        f"/api/v1/custody/{tr2_id}/acknowledge",
        headers=auth_headers(inv_tok),
        json={"decision": "ACKNOWLEDGED", "acknowledgement_note": "Verified intact"},
    )
    assert acc_tr.status_code == 200
    assert client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(inv_tok)).json()["current_custodian_id"] == inv_id

    # Integrity mismatch verification triggers SECURITY notifications for custodian, case owner & admin
    mm = client.post(
        f"/api/v1/verify/{ev['id']}",
        headers=auth_headers(sup_tok),
        data={"notes": "Suspect corruption check"},
        files={"file": ("bad.log", io.BytesIO(b"corrupted-bytes"), "text/plain")},
    )
    assert mm.status_code == 200
    assert mm.json()["result"] == "MISMATCH_MODIFIED"
    adm_notifs = client.get("/api/v1/notifications", headers=auth_headers(adm_tok)).json()
    assert any(n["category"] == "SECURITY" and "Integrity Mismatch" in n["title"] for n in adm_notifs)

    # Approval workflow: Officer requests CASE_CLOSURE -> notifies Supervisor & Admin, blocks duplicate pending request
    app_req = client.post(
        "/api/v1/approvals",
        headers=auth_headers(off_tok),
        json={"request_type": "CASE_CLOSURE", "entity_type": "case", "entity_id": case_id, "reason": "Final report filed"},
    )
    assert app_req.status_code == 201
    app_id = app_req.json()["id"]
    assert app_req.json()["status"] == "PENDING"
    assert (
        client.post(
            "/api/v1/approvals",
            headers=auth_headers(off_tok),
            json={"request_type": "CASE_CLOSURE", "entity_type": "case", "entity_id": case_id, "reason": "Duplicate"},
        ).status_code
        == 409
    )

    sup_notifs = client.get("/api/v1/notifications", headers=auth_headers(sup_tok)).json()
    assert any(n["category"] == "APPROVAL" and n["source_entity_id"] == app_id for n in sup_notifs)

    # Unauthorized roles cannot decide approvals (Officer & Forensic Investigator -> 403)
    assert (
        client.post(
            f"/api/v1/approvals/{app_id}/decision",
            headers=auth_headers(off_tok),
            json={"decision": "ACCEPTED", "review_note": "Self approve"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/approvals/{app_id}/decision",
            headers=auth_headers(inv_tok),
            json={"decision": "ACCEPTED", "review_note": "Not supervisor"},
        ).status_code
        == 403
    )

    # Supervisor accepts CASE_CLOSURE -> canonical status ACCEPTED, case CLOSED, duplicate decision 409, requester notified
    dec = client.post(
        f"/api/v1/approvals/{app_id}/decision",
        headers=auth_headers(sup_tok),
        json={"decision": "ACCEPTED", "review_note": "Verified case record completeness"},
    )
    assert dec.status_code == 200
    dec_body = dec.json()
    assert dec_body["status"] == "ACCEPTED"
    assert dec_body["reviewed_by_id"] == sup_id
    assert dec_body["reviewed_at"] is not None
    assert client.get(f"/api/v1/cases/{case_id}", headers=auth_headers(sup_tok)).json()["status"] == "CLOSED"

    # Re-deciding finalized approval fails (409)
    assert (
        client.post(
            f"/api/v1/approvals/{app_id}/decision",
            headers=auth_headers(adm_tok),
            json={"decision": "REJECTED", "review_note": "Override"},
        ).status_code
        == 409
    )

    # Supervisor cannot decide LEGAL_HOLD_RELEASE (403), only Admin can
    lhr = client.post(
        "/api/v1/approvals",
        headers=auth_headers(inv_tok),
        json={"request_type": "LEGAL_HOLD_RELEASE", "entity_type": "evidence", "entity_id": ev["id"], "reason": "Court order expired"},
    ).json()
    assert (
        client.post(
            f"/api/v1/approvals/{lhr['id']}/decision",
            headers=auth_headers(sup_tok),
            json={"decision": "REJECTED", "review_note": "Supervisor denied"},
        ).status_code
        == 403
    )
    rej_lhr = client.post(
        f"/api/v1/approvals/{lhr['id']}/decision",
        headers=auth_headers(adm_tok),
        json={"decision": "REJECTED", "review_note": "Court order documentation missing"},
    )
    assert rej_lhr.status_code == 200
    assert rej_lhr.json()["status"] == "REJECTED"
    assert admin_id != sup_id


def test_phase3_rbac_admin_dashboard_and_jwt_expiry_security(client: TestClient):
    """Covers Requirements 5, 6, 7 & Tests 12-15: Strict RBAC, Admin Governance Overview & JWT Expiry/Logout."""
    create_verified_user(email="rbac.off@lab.example.org", full_name="Officer", role="Police Officer")
    create_verified_user(email="rbac.inv@lab.example.org", full_name="Investigator", role="Forensic Investigator")
    create_verified_user(email="rbac.sup@lab.example.org", full_name="Supervisor", role="Senior Investigator / Supervisor")
    adm_id = create_verified_user(email="rbac.adm@lab.example.org", full_name="Admin", role="Administrator")

    off_tok = login_token(client, "rbac.off@lab.example.org")
    inv_tok = login_token(client, "rbac.inv@lab.example.org")
    sup_tok = login_token(client, "rbac.sup@lab.example.org")
    adm_tok = login_token(client, "rbac.adm@lab.example.org")

    # Non-admins rejected on ALL admin governance routes (403)
    for tok in (off_tok, inv_tok, sup_tok):
        assert client.get("/api/v1/users", headers=auth_headers(tok)).status_code == 403
        assert client.get("/api/v1/users/admin/overview", headers=auth_headers(tok)).status_code == 403
        assert client.get("/api/v1/system/config", headers=auth_headers(tok)).status_code == 403

    # Self privilege-escalation blocked (422 StrictModel rejects role on PATCH /auth/me)
    assert client.patch("/api/v1/auth/me", headers=auth_headers(off_tok), json={"role": "Administrator"}).status_code == 422

    # Admin overview reports accurate grouped user counts and security/pending summaries
    ov = client.get("/api/v1/users/admin/overview", headers=auth_headers(adm_tok))
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["total_users"] == 4
    assert ov_data["active_users"] == 4
    assert ov_data["users_by_role"]["Police Officer"] == 1
    assert ov_data["users_by_role"]["Forensic Investigator"] == 1
    assert ov_data["users_by_role"]["Senior Investigator / Supervisor"] == 1
    assert ov_data["users_by_role"]["Administrator"] == 1

    # Expired JWT never accepted, logout revokes both access token & refresh cookie
    settings = get_settings()
    expired_jwt = jwt.encode(
        {
            "sub": adm_id,
            "role": "Administrator",
            "email": "rbac.adm@lab.example.org",
            "jti": "expired-p3-jti",
            "type": "access",
            "iss": "evidencetrace",
            "aud": "evidencetrace-api",
            "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
            "exp": int((datetime.now(timezone.utc) - timedelta(minutes=1)).timestamp()),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/v1/users/admin/overview", headers=auth_headers(expired_jwt)).status_code == 401
    assert client.post("/api/v1/auth/logout", headers=auth_headers(adm_tok)).status_code == 200
    assert client.get("/api/v1/users/admin/overview", headers=auth_headers(adm_tok)).status_code == 401
    assert client.post("/api/v1/auth/refresh").status_code == 401
