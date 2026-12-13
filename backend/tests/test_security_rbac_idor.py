"""Automated Security Test Suite covering all 14 required security controls."""

from __future__ import annotations

import hashlib
import io

from fastapi.testclient import TestClient

from app.core.rate_limit import rate_limiter
from tests.conftest import (
    auth_headers,
    create_verified_user,
    login_token,
    read_latest_outbox_email,
)


def _setup_case_and_evidence(client: TestClient, token: str, case_num: str, content: bytes = b"synthetic-evidence-payload"):
    case_resp = client.post(
        "/api/v1/cases",
        headers=auth_headers(token),
        json={"case_number": case_num, "title": f"Case {case_num}", "priority": "HIGH"},
    )
    assert case_resp.status_code == 201, case_resp.text
    case_id = case_resp.json()["id"]

    ev_resp = client.post(
        "/api/v1/evidence",
        headers=auth_headers(token),
        data={
            "case_id": case_id,
            "title": f"Artifact {case_num}",
            "evidence_type": "log",
            "purpose": "Synthetic security verification",
        },
        files={"file": ("syslog.log", io.BytesIO(content), "text/plain")},
    )
    assert ev_resp.status_code == 201, ev_resp.text
    return case_id, ev_resp.json()


def test_01_02_03_04_cross_user_isolation_and_authorized_access(client: TestClient):
    """Covers Requirements 1, 2, 3, 4: User A cannot read/modify/delete User B's evidence; User B can access own."""
    create_verified_user(email="alice@lab.example.org", full_name="Alice Inv", role="Investigator")
    create_verified_user(email="bob@lab.example.org", full_name="Bob Inv", role="Investigator")
    alice_tok = login_token(client, "alice@lab.example.org")
    bob_tok = login_token(client, "bob@lab.example.org")

    bob_case_id, bob_ev = _setup_case_and_evidence(client, bob_tok, "CASE-BOB-001")
    bob_ev_id = bob_ev["id"]

    # 1. User A (Alice) cannot READ User B's (Bob's) evidence, download, export, lineage, or case
    assert client.get(f"/api/v1/evidence/{bob_ev_id}", headers=auth_headers(alice_tok)).status_code == 403
    assert client.get(f"/api/v1/evidence/{bob_ev_id}/download", headers=auth_headers(alice_tok)).status_code == 403
    assert client.get(f"/api/v1/evidence/{bob_ev_id}/export", headers=auth_headers(alice_tok)).status_code == 403
    assert client.get(f"/api/v1/evidence/{bob_ev_id}/lineage", headers=auth_headers(alice_tok)).status_code == 403
    assert client.get(f"/api/v1/cases/{bob_case_id}", headers=auth_headers(alice_tok)).status_code == 403
    assert client.get(f"/api/v1/custody?evidence_id={bob_ev_id}", headers=auth_headers(alice_tok)).status_code == 403
    assert client.get(f"/api/v1/audit?evidence_id={bob_ev_id}", headers=auth_headers(alice_tok)).status_code == 403

    # Alice's list endpoint excludes Bob's evidence
    alice_list = client.get("/api/v1/evidence", headers=auth_headers(alice_tok)).json()
    assert all(item["id"] != bob_ev_id for item in alice_list)

    # 2. User A cannot MODIFY User B's evidence or derive/transfer it
    assert client.patch(
        f"/api/v1/evidence/{bob_ev_id}",
        headers=auth_headers(alice_tok),
        json={"title": "Tampered"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/evidence/{bob_ev_id}/derivatives",
        headers=auth_headers(alice_tok),
        data={"title": "Hijack", "evidence_type": "log", "operation": "Parse", "purpose": "Attack"},
        files={"file": ("deriv.txt", io.BytesIO(b"x"), "text/plain")},
    ).status_code == 403
    assert client.post(
        "/api/v1/custody/transfer",
        headers=auth_headers(alice_tok),
        json={"evidence_id": bob_ev_id, "receiver_id": bob_ev["registered_by_id"], "location": "Vault X", "purpose": "Hijack"},
    ).status_code == 403

    # 3. User A cannot DELETE User B's evidence or case
    assert client.delete(f"/api/v1/evidence/{bob_ev_id}", headers=auth_headers(alice_tok)).status_code == 403
    assert client.delete(f"/api/v1/cases/{bob_case_id}", headers=auth_headers(alice_tok)).status_code == 403

    # 4. User B CAN access own authorized records
    own = client.get(f"/api/v1/evidence/{bob_ev_id}", headers=auth_headers(bob_tok))
    assert own.status_code == 200
    assert own.json()["sha256_hash"] == hashlib.sha256(b"synthetic-evidence-payload").hexdigest()


def test_05_admin_least_privilege_boundaries(client: TestClient):
    """Covers Requirement 5: Administrators have only explicitly authorized privileges."""
    admin_id = create_verified_user(email="admin@lab.example.org", full_name="Admin User", role="Administrator")
    create_verified_user(email="inv@lab.example.org", full_name="Inv User", role="Investigator")
    admin_tok = login_token(client, "admin@lab.example.org")
    inv_tok = login_token(client, "inv@lab.example.org")

    _, ev = _setup_case_and_evidence(client, inv_tok, "CASE-ADM-01")
    # Admin cannot self-demote or self-deactivate
    assert client.patch(
        f"/api/v1/users/{admin_id}",
        headers=auth_headers(admin_tok),
        json={"role": "Forensic Investigator"},
    ).status_code == 400
    # Admin cannot delete registered evidence (forensic retention)
    assert client.delete(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(admin_tok)).status_code == 403
    # Admin cannot silently delete or modify audit logs
    audits = client.get(f"/api/v1/audit?evidence_id={ev['id']}", headers=auth_headers(admin_tok)).json()
    if not audits:
        client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(admin_tok))
        audits = client.get(f"/api/v1/audit?evidence_id={ev['id']}", headers=auth_headers(admin_tok)).json()
    assert len(audits) >= 1
    assert client.delete(f"/api/v1/audit/{audits[0]['id']}", headers=auth_headers(admin_tok)).status_code == 403


def test_06_07_unauthenticated_and_unauthorized_api_denied(client: TestClient):
    """Covers Requirements 6 & 7: Unauthenticated & unauthorized direct API calls are denied; logout invalidates JWT."""
    for path in ["/api/v1/cases", "/api/v1/evidence", "/api/v1/custody", "/api/v1/audit", "/api/v1/blockchain/status", "/api/v1/users", "/api/v1/auth/me"]:
        assert client.get(path).status_code == 401

    create_verified_user(email="verifier@lab.example.org", full_name="Verifier User", role="Verifier")
    create_verified_user(email="inv2@lab.example.org", full_name="Inv Two", role="Investigator")
    ver_tok = login_token(client, "verifier@lab.example.org")
    inv_tok = login_token(client, "inv2@lab.example.org")

    # Investigator cannot access Admin endpoints
    assert client.get("/api/v1/users", headers=auth_headers(inv_tok)).status_code == 403
    assert client.get("/api/v1/telemetry/summary", headers=auth_headers(inv_tok)).status_code == 403

    # Verifier cannot create cases or upload evidence
    assert client.post(
        "/api/v1/cases",
        headers=auth_headers(ver_tok),
        json={"case_number": "CASE-VER-1", "title": "Unauthorized"},
    ).status_code == 403

    # Logout invalidates JWT immediately
    assert client.post("/api/v1/auth/logout", headers=auth_headers(inv_tok)).status_code == 200
    assert client.get("/api/v1/auth/me", headers=auth_headers(inv_tok)).status_code == 401


def test_08_ownership_tampering_prevented(client: TestClient):
    """Covers Requirement 8: Ownership/role cannot be changed through request payload manipulation."""
    inv_id = create_verified_user(email="inv_own@lab.example.org", full_name="Owner One", role="Investigator")
    other_id = create_verified_user(email="other@lab.example.org", full_name="Other User", role="Investigator")
    tok = login_token(client, "inv_own@lab.example.org")

    # Mass assignment of role on registration is rejected
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "escalate@lab.example.org",
            "full_name": "Attacker",
            "password": "ForensicPass!2026",
            "role": "Administrator",
        },
    )
    assert reg.status_code == 422

    # Injecting owner_id on case creation is rejected
    case_bad = client.post(
        "/api/v1/cases",
        headers=auth_headers(tok),
        json={"case_number": "CASE-TAMPER-1", "title": "Tamper Test", "owner_id": other_id},
    )
    assert case_bad.status_code == 422

    # Legitimate creation binds server-side owner_id to authenticated user
    case_ok = client.post(
        "/api/v1/cases",
        headers=auth_headers(tok),
        json={"case_number": "CASE-LEGIT-1", "title": "Legit Case"},
    )
    assert case_ok.status_code == 201
    assert case_ok.json()["owner_id"] == inv_id


def test_09_invalid_and_oversized_uploads_rejected(client: TestClient):
    """Covers Requirement 9: Invalid extensions, dangerous MIME, empty & oversized uploads rejected."""
    create_verified_user(email="up@lab.example.org", full_name="Uploader", role="Investigator")
    tok = login_token(client, "up@lab.example.org")
    case_resp = client.post(
        "/api/v1/cases",
        headers=auth_headers(tok),
        json={"case_number": "CASE-UP-1", "title": "Upload Validation"},
    )
    case_id = case_resp.json()["id"]

    # Executable rejected
    r_exe = client.post(
        "/api/v1/evidence",
        headers=auth_headers(tok),
        data={"case_id": case_id, "title": "Bad", "evidence_type": "other", "purpose": "Test"},
        files={"file": ("malware.exe", io.BytesIO(b"MZ"), "application/octet-stream")},
    )
    assert r_exe.status_code == 400

    # SVG/XSS MIME rejected
    r_svg = client.post(
        "/api/v1/evidence",
        headers=auth_headers(tok),
        data={"case_id": case_id, "title": "SVG", "evidence_type": "image", "purpose": "Test"},
        files={"file": ("xss.png", io.BytesIO(b"<svg/>"), "image/svg+xml")},
    )
    assert r_svg.status_code == 400

    # Empty file rejected
    r_empty = client.post(
        "/api/v1/evidence",
        headers=auth_headers(tok),
        data={"case_id": case_id, "title": "Empty", "evidence_type": "log", "purpose": "Test"},
        files={"file": ("empty.log", io.BytesIO(b""), "text/plain")},
    )
    assert r_empty.status_code == 400

    # Oversized file (> 1 MiB test limit) rejected with 413
    r_big = client.post(
        "/api/v1/evidence",
        headers=auth_headers(tok),
        data={"case_id": case_id, "title": "Big", "evidence_type": "log", "purpose": "Test"},
        files={"file": ("huge.log", io.BytesIO(b"A" * (1024 * 1024 + 64)), "text/plain")},
    )
    assert r_big.status_code == 413


def test_10_rate_limiting_works(client: TestClient):
    """Covers Requirement 10: Rate limiting blocks excessive requests with 429."""
    rate_limiter.set_limit_for_testing("auth", 3)
    for _ in range(3):
        r = client.post("/api/v1/auth/login", json={"email": "nobody@lab.example.org", "password": "wrong"})
        assert r.status_code == 401
    r4 = client.post("/api/v1/auth/login", json={"email": "nobody@lab.example.org", "password": "wrong"})
    assert r4.status_code == 429
    assert "Retry-After" in r4.headers


def test_11_email_verification_and_password_reset(client: TestClient):
    """Covers Requirement 11: Email verification and password reset flow end-to-end."""
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "newuser@lab.example.org",
            "full_name": "New Investigator",
            "organization": "Cyber Lab",
            "password": "InitialPass!2026",
        },
    )
    assert reg.status_code == 201

    # Unverified login blocked
    assert client.post(
        "/api/v1/auth/login",
        json={"email": "newuser@lab.example.org", "password": "InitialPass!2026"},
    ).status_code == 403

    verify_mail = read_latest_outbox_email()
    verify_token = verify_mail["metadata"]["token"]
    assert client.post("/api/v1/auth/verify-email", json={"token": verify_token}).status_code == 200

    # Login succeeds after verification
    old_tok = login_token(client, "newuser@lab.example.org", "InitialPass!2026")

    # Forgot & reset password
    assert client.post("/api/v1/auth/forgot-password", json={"email": "newuser@lab.example.org"}).status_code == 200
    reset_mail = read_latest_outbox_email()
    reset_token = reset_mail["metadata"]["token"]
    assert client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_token, "new_password": "RotatedPass!2026"},
    ).status_code == 200

    # Old JWT invalidated after password reset
    assert client.get("/api/v1/auth/me", headers=auth_headers(old_tok)).status_code == 401
    # New password works
    _ = login_token(client, "newuser@lab.example.org", "RotatedPass!2026")


def test_12_integrity_verification_detects_modified_files(client: TestClient):
    """Covers Requirement 12: Integrity verification detects exact match vs 1-byte modification."""
    create_verified_user(email="ver_inv@lab.example.org", full_name="Inv", role="Investigator")
    create_verified_user(email="ver_aud@lab.example.org", full_name="Ver", role="Verifier")
    inv_tok = login_token(client, "ver_inv@lab.example.org")
    ver_tok = login_token(client, "ver_aud@lab.example.org")

    original_bytes = b"forensic-disk-sector-0x01-original"
    _, ev = _setup_case_and_evidence(client, inv_tok, "CASE-VER-99", content=original_bytes)

    match_resp = client.post(
        f"/api/v1/verify/{ev['id']}",
        headers=auth_headers(ver_tok),
        data={"notes": "Exact copy check"},
        files={"file": ("copy.log", io.BytesIO(original_bytes), "text/plain")},
    )
    assert match_resp.status_code == 200
    assert match_resp.json()["result"] == "VERIFIED_MATCH"
    assert match_resp.json()["verdict_label"] == "VERIFIED / MATCH"

    tampered_bytes = b"forensic-disk-sector-0x01-TAMPERED"
    mismatch_resp = client.post(
        f"/api/v1/verify/{ev['id']}",
        headers=auth_headers(ver_tok),
        data={"notes": "Suspect modified copy"},
        files={"file": ("suspect.log", io.BytesIO(tampered_bytes), "text/plain")},
    )
    assert mismatch_resp.status_code == 200
    assert mismatch_resp.json()["result"] == "MISMATCH_MODIFIED"
    assert mismatch_resp.json()["verdict_label"] == "MISMATCH / POSSIBLE MODIFICATION"


def test_13_derivative_lineage_multi_generation_preserved(client: TestClient):
    """Covers Requirement 13: Multi-generation derivative lineage stores Parent Hash, Child Hash, Operation, User."""
    inv_id = create_verified_user(email="lin@lab.example.org", full_name="Lineage Analyst", role="Investigator")
    tok = login_token(client, "lin@lab.example.org")

    orig_bytes = b"raw-mobile-backup"
    _, gen0 = _setup_case_and_evidence(client, tok, "CASE-LIN-1", content=orig_bytes)

    gen1_bytes = b'{"messages":[{"id":1,"body":"extracted-chat-messages"}]}'
    gen1_resp = client.post(
        f"/api/v1/evidence/{gen0['id']}/derivatives",
        headers=auth_headers(tok),
        data={
            "title": "Chat Extraction",
            "evidence_type": "chat_record",
            "operation": "Chat Extraction",
            "purpose": "Extract SQLite chat logs",
        },
        files={"file": ("chats.json", io.BytesIO(gen1_bytes), "application/json")},
    )
    assert gen1_resp.status_code == 201, gen1_resp.text
    gen1 = gen1_resp.json()
    assert gen1["generation"] == 1
    assert gen1["parent_evidence_id"] == gen0["id"]

    gen2_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
    gen2_resp = client.post(
        f"/api/v1/evidence/{gen1['id']}/derivatives",
        headers=auth_headers(tok),
        data={
            "title": "Forensic Report",
            "evidence_type": "document",
            "operation": "Report Generation",
            "purpose": "Court exhibit summary",
        },
        files={"file": ("report.pdf", io.BytesIO(gen2_bytes), "application/pdf")},
    )
    assert gen2_resp.status_code == 201, gen2_resp.text
    gen2 = gen2_resp.json()
    assert gen2["generation"] == 2
    assert gen2["root_evidence_id"] == gen0["id"]

    graph = client.get(f"/api/v1/evidence/{gen2['id']}/lineage", headers=auth_headers(tok)).json()
    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 2
    edge2 = [e for e in graph["edges"] if e["child_evidence_id"] == gen2["id"]][0]
    assert edge2["parent_hash"] == gen1["sha256_hash"]
    assert edge2["child_hash"] == gen2["sha256_hash"]
    assert edge2["operation"] == "Report Generation"
    assert edge2["performed_by_id"] == inv_id


def test_14_custody_and_audit_immutability_and_retention(client: TestClient):
    """Covers Requirement 14: Custody & audit events cannot be modified; account delete enforces retention."""
    create_verified_user(email="sender@lab.example.org", full_name="Sender Inv", role="Investigator")
    recv_id = create_verified_user(email="recv@lab.example.org", full_name="Receiver Inv", role="Investigator")
    sender_tok = login_token(client, "sender@lab.example.org")
    recv_tok = login_token(client, "recv@lab.example.org")

    _, ev = _setup_case_and_evidence(client, sender_tok, "CASE-CUS-1")

    # Account deletion blocked while sender holds active custody
    del_blocked = client.post(
        "/api/v1/auth/delete-account",
        headers=auth_headers(sender_tok),
        json={"password": "ForensicPass!2026", "confirmation_phrase": "DELETE MY ACCOUNT"},
    )
    assert del_blocked.status_code == 409

    # Transfer custody
    tr_resp = client.post(
        "/api/v1/custody/transfer",
        headers=auth_headers(sender_tok),
        json={"evidence_id": ev["id"], "receiver_id": recv_id, "location": "Vault B", "purpose": "Lab Analysis"},
    )
    assert tr_resp.status_code == 201
    event_id = tr_resp.json()["id"]

    # Direct PUT/PATCH/DELETE on custody event is denied
    assert client.patch(f"/api/v1/custody/{event_id}", headers=auth_headers(sender_tok), json={}).status_code == 403
    assert client.delete(f"/api/v1/custody/{event_id}", headers=auth_headers(sender_tok)).status_code == 403

    # Sender cannot acknowledge own transfer; receiver acknowledges
    assert client.post(
        f"/api/v1/custody/{event_id}/acknowledge",
        headers=auth_headers(sender_tok),
        json={"decision": "ACKNOWLEDGED"},
    ).status_code == 403
    ack = client.post(
        f"/api/v1/custody/{event_id}/acknowledge",
        headers=auth_headers(recv_tok),
        json={"decision": "ACKNOWLEDGED", "acknowledgement_note": "Received intact"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "ACKNOWLEDGED"

    # Re-acknowledging finalized custody event fails
    assert client.post(
        f"/api/v1/custody/{event_id}/acknowledge",
        headers=auth_headers(recv_tok),
        json={"decision": "REJECTED"},
    ).status_code == 409

    # Now sender no longer holds active custody and can safely delete/anonymize account while retaining records
    del_ok = client.post(
        "/api/v1/auth/delete-account",
        headers=auth_headers(sender_tok),
        json={"password": "ForensicPass!2026", "confirmation_phrase": "DELETE MY ACCOUNT"},
    )
    assert del_ok.status_code == 200
    # Evidence remains accessible to new custodian (receiver) with retained forensic provenance
    assert client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(recv_tok)).status_code == 200
