"""Phase 1 comprehensive security, 4-role RBAC, refresh-rotation, upload validation, case closure & audit visibility tests."""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.permissions import PERMISSION_MATRIX, SYSTEM_ROLES
from app.db.models import User
from app.db.session import ensure_sqlite_migrations
from tests.conftest import auth_headers, create_verified_user, login_token


def _make_ooxml(kind: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>')
        if kind == "docx":
            zf.writestr("word/document.xml", "<w:document><w:body><w:p><w:r><w:t>Forensic Doc</w:t></w:r></w:p></w:body></w:document>")
        else:
            zf.writestr("xl/workbook.xml", "<workbook><sheets><sheet name='Sheet1' sheetId='1' r:id='rId1'/></sheets></workbook>")
    return buf.getvalue()


_VALID_SAMPLES: list[tuple[str, bytes, str, str]] = [
    ("photo.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "image/png", "image"),
    ("warrant.pdf", b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n", "application/pdf", "document"),
    ("statement.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64, "application/msword", "document"),
    ("report.docx", _make_ooxml("docx"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "document"),
    ("notes.txt", b"Forensic examiner field notes\nLine 2\n", "text/plain", "document"),
    ("records.csv", b"id,timestamp,event\n1,2026-12-13T00:00:00Z,LOGIN\n", "text/csv", "document"),
    ("ledger.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x01" * 64, "application/vnd.ms-excel", "document"),
    ("timeline.xlsx", _make_ooxml("xlsx"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "document"),
]


def test_phase1_jwt_refresh_rotation_reuse_detection_and_logout(client: TestClient):
    create_verified_user(email="sess@lab.example.org", full_name="Session Analyst", role="Forensic Investigator")

    # 1. Invalid login rejected
    bad = client.post("/api/v1/auth/login", json={"email": "sess@lab.example.org", "password": "WrongPassword!99"})
    assert bad.status_code == 401

    # 2. Valid login issues short-lived access token + HttpOnly refresh cookie
    login_resp = client.post("/api/v1/auth/login", json={"email": "sess@lab.example.org", "password": "ForensicPass!2026"})
    assert login_resp.status_code == 200
    tok1 = login_resp.json()["access_token"]
    assert client.get("/api/v1/auth/me", headers=auth_headers(tok1)).status_code == 200
    refresh_cookie_1 = login_resp.cookies.get("evidencetrace_refresh")
    assert refresh_cookie_1

    # 3. Expired and malformed JWTs rejected
    assert client.get("/api/v1/auth/me", headers=auth_headers("invalid.jwt.token")).status_code == 401
    settings = get_settings()
    expired_jwt = jwt.encode(
        {
            "sub": login_resp.json()["user"]["id"],
            "role": "Forensic Investigator",
            "email": "sess@lab.example.org",
            "jti": "expired-jti",
            "type": "access",
            "iss": "evidencetrace",
            "aud": "evidencetrace-api",
            "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
            "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers=auth_headers(expired_jwt)).status_code == 401

    # 4. Refresh rotation issues new access JWT & rotates refresh cookie
    client.cookies.set("evidencetrace_refresh", refresh_cookie_1)
    ref_resp = client.post("/api/v1/auth/refresh")
    assert ref_resp.status_code == 200, ref_resp.text
    tok2 = ref_resp.json()["access_token"]
    refresh_cookie_2 = ref_resp.cookies.get("evidencetrace_refresh")
    assert refresh_cookie_2 and refresh_cookie_2 != refresh_cookie_1
    assert client.get("/api/v1/auth/me", headers=auth_headers(tok2)).status_code == 200

    # 5. Reuse of rotated-out refresh_cookie_1 is detected, rejected (401), and invalidates entire family (cookie_2 too)
    client.cookies.set("evidencetrace_refresh", refresh_cookie_1)
    reuse_resp = client.post("/api/v1/auth/refresh")
    assert reuse_resp.status_code == 401
    assert "reuse" in reuse_resp.json()["detail"].lower()

    client.cookies.set("evidencetrace_refresh", refresh_cookie_2)
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert client.get("/api/v1/auth/me", headers=auth_headers(tok2)).status_code == 401

    # 6. Fresh login -> logout invalidates both access JWT and refresh cookie
    login2 = client.post("/api/v1/auth/login", json={"email": "sess@lab.example.org", "password": "ForensicPass!2026"})
    assert login2.status_code == 200
    tok3 = login2.json()["access_token"]
    cookie3 = login2.cookies.get("evidencetrace_refresh")
    assert cookie3
    assert client.post("/api/v1/auth/logout", headers=auth_headers(tok3)).status_code == 200
    assert client.get("/api/v1/auth/me", headers=auth_headers(tok3)).status_code == 401
    client.cookies.set("evidencetrace_refresh", cookie3)
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_phase1_four_roles_permission_matrix_and_legacy_migration(client: TestClient):
    from app.db import session as db_session

    create_verified_user(email="officer@lab.example.org", full_name="Officer One", role="Police Officer")
    forensic_id = create_verified_user(email="forensic@lab.example.org", full_name="Forensic One", role="Forensic Investigator")
    create_verified_user(email="sup@lab.example.org", full_name="Supervisor One", role="Senior Investigator / Supervisor")
    create_verified_user(email="adm4@lab.example.org", full_name="Admin Four", role="Administrator")

    # Legacy users created prior to upgrade are safely migrated by ensure_sqlite_migrations without deletion
    legacy_inv = create_verified_user(email="legacy_inv@lab.example.org", full_name="Legacy Inv", role="Investigator")
    legacy_ver = create_verified_user(email="legacy_ver@lab.example.org", full_name="Legacy Ver", role="Verifier")
    ensure_sqlite_migrations(db_session.engine)
    db = db_session.SessionLocal()
    try:
        legacy_inv_row = db.get(User, legacy_inv)
        legacy_ver_row = db.get(User, legacy_ver)
        sup_row = db.execute(select(User).where(User.email == "sup@lab.example.org")).scalar_one_or_none()
        assert legacy_inv_row is not None and legacy_inv_row.role == "Forensic Investigator"
        assert legacy_ver_row is not None and legacy_ver_row.role == "Senior Investigator"
        assert sup_row is not None and sup_row.role == "Senior Investigator"
    finally:
        db.close()

    off_tok = login_token(client, "officer@lab.example.org")
    for_tok = login_token(client, "forensic@lab.example.org")
    sup_tok = login_token(client, "sup@lab.example.org")
    adm_tok = login_token(client, "adm4@lab.example.org")

    # Permission matrix endpoint matches backend matrix
    matrix_resp = client.get("/api/v1/users/permissions", headers=auth_headers(adm_tok))
    assert matrix_resp.status_code == 200
    assert tuple(matrix_resp.json()["roles"]) == SYSTEM_ROLES
    assert matrix_resp.json()["matrix"] == PERMISSION_MATRIX

    # Police Officer creates a case and registers original evidence, but CANNOT derive or close cases or access /users
    c_off = client.post("/api/v1/cases", headers=auth_headers(off_tok), json={"case_number": "CASE-OFF-1", "title": "Field Seizure"})
    assert c_off.status_code == 201
    off_case_id = c_off.json()["id"]

    ev_off = client.post(
        "/api/v1/evidence",
        headers=auth_headers(off_tok),
        data={"case_id": off_case_id, "title": "Seized Photo", "evidence_type": "image", "purpose": "Intake"},
        files={"file": ("scene.png", _VALID_SAMPLES[0][1], "image/png")},
    )
    assert ev_off.status_code == 201
    off_ev_id = ev_off.json()["id"]

    # Police Officer CANNOT derive evidence or directly close case or place legal hold
    assert client.post(
        f"/api/v1/evidence/{off_ev_id}/derivatives",
        headers=auth_headers(off_tok),
        data={"title": "Copy", "evidence_type": "document", "operation": "Parse", "purpose": "Try"},
        files={"file": ("d.txt", io.BytesIO(b"hello"), "text/plain")},
    ).status_code == 403
    assert client.post(
        f"/api/v1/cases/{off_case_id}/close",
        headers=auth_headers(off_tok),
        json={"closed_reason": "Officer closing attempt"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/evidence/{off_ev_id}/hold",
        headers=auth_headers(off_tok),
        json={"legal_hold": True, "legal_hold_reason": "Attempt"},
    ).status_code == 403
    assert client.get("/api/v1/users", headers=auth_headers(off_tok)).status_code == 403

    # Forensic Investigator unrelated to off_case_id gets 403; once assigned, can derive and place legal hold
    assert client.get(f"/api/v1/cases/{off_case_id}", headers=auth_headers(for_tok)).status_code == 403
    assert client.post(
        f"/api/v1/cases/{off_case_id}/members",
        headers=auth_headers(off_tok),
        json={"user_id": forensic_id, "case_role": "Forensic Investigator"},
    ).status_code == 201
    deriv = client.post(
        f"/api/v1/evidence/{off_ev_id}/derivatives",
        headers=auth_headers(for_tok),
        data={
            "title": "Enhanced Image Hash",
            "evidence_type": "document",
            "operation": "EXIF Extract",
            "purpose": "Forensic metadata",
            "tool_name": "ExifTool",
            "tool_version": "12.9",
        },
        files={"file": ("exif.txt", io.BytesIO(b"Camera: Model X\n"), "text/plain")},
    )
    assert deriv.status_code == 201

    # Legal hold can be placed by Forensic Investigator or Supervisor, ONLY released by Administrator
    assert client.post(
        f"/api/v1/evidence/{off_ev_id}/hold",
        headers=auth_headers(sup_tok),
        json={"legal_hold": True, "legal_hold_reason": "Court Preservation Order #1"},
    ).status_code == 200
    assert client.post(
        f"/api/v1/evidence/{off_ev_id}/hold",
        headers=auth_headers(for_tok),
        json={"legal_hold": False},
    ).status_code == 403
    assert client.post(
        f"/api/v1/evidence/{off_ev_id}/hold",
        headers=auth_headers(adm_tok),
        json={"legal_hold": False},
    ).status_code == 200

    # Senior Investigator / Supervisor cannot register original evidence or manage users, but CAN close cases & review approvals
    assert client.post(
        "/api/v1/evidence",
        headers=auth_headers(sup_tok),
        data={"case_id": off_case_id, "title": "Sup", "evidence_type": "document", "purpose": "Intake"},
        files={"file": ("sup.txt", io.BytesIO(b"sup"), "text/plain")},
    ).status_code == 403
    assert client.get("/api/v1/users", headers=auth_headers(sup_tok)).status_code == 403
    assert client.post(
        f"/api/v1/cases/{off_case_id}/close",
        headers=auth_headers(sup_tok),
        json={"closed_reason": "Supervisor verified investigation completion."},
    ).status_code == 200


def test_phase1_document_formats_malformed_rejection_and_batch_upload(client: TestClient):
    create_verified_user(email="docs@lab.example.org", full_name="Docs Analyst", role="Forensic Investigator")
    tok = login_token(client, "docs@lab.example.org")

    case_id = client.post(
        "/api/v1/cases",
        headers=auth_headers(tok),
        json={"case_number": "CASE-DOCS-01", "title": "Multi-Format Upload Case"},
    ).json()["id"]

    # 1. Single uploads across PNG, PDF, DOC, DOCX, TXT, CSV, XLS, XLSX succeed & decrypt identically
    seen_codes: set[str] = set()
    for fname, raw, mime, etype in _VALID_SAMPLES:
        r = client.post(
            "/api/v1/evidence",
            headers=auth_headers(tok),
            data={
                "case_id": case_id,
                "title": f"Exhibit {fname}",
                "evidence_type": etype,
                "purpose": "Format verification",
                "storage_location": "Vault Rack A1",
            },
            files={"file": (fname, io.BytesIO(raw), mime)},
        )
        assert r.status_code == 201, f"{fname} failed: {r.text}"
        ev = r.json()
        assert ev["evidence_code"] not in seen_codes
        seen_codes.add(ev["evidence_code"])
        assert ev["storage_location"] == "Vault Rack A1"
        dl = client.get(f"/api/v1/evidence/{ev['id']}/download", headers=auth_headers(tok))
        assert dl.status_code == 200 and dl.content == raw

    # 2. Malformed & disguised uploads rejected even with trusted client extension/MIME
    malformed_cases = [
        ("fake.pdf", b"MZ\x90\x00not a pdf", "application/pdf"),
        ("corrupt.docx", b"not-a-zip-archive", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("bad_header.doc", b"PLAIN TEXT DISGUISED AS DOC", "application/msword"),
        ("bad_xlsx.xlsx", _make_ooxml("docx"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("script.txt", b"<html><script>alert(1)</script></html>", "text/plain"),
        ("mime_mismatch.pdf", _VALID_SAMPLES[1][1], "image/png"),
    ]
    for bad_name, bad_bytes, bad_mime in malformed_cases:
        resp = client.post(
            "/api/v1/evidence",
            headers=auth_headers(tok),
            data={"case_id": case_id, "title": "Bad", "evidence_type": "document", "purpose": "Reject check"},
            files={"file": (bad_name, io.BytesIO(bad_bytes), bad_mime)},
        )
        assert resp.status_code == 400, f"Expected 400 for {bad_name}, got {resp.status_code}: {resp.text}"

    # 3. Multiple Evidence Batch Upload with duplicate filename + partial failure safety
    batch_resp = client.post(
        "/api/v1/evidence/batch",
        headers=auth_headers(tok),
        data={
            "case_id": case_id,
            "evidence_type": "document",
            "purpose": "Bulk seizure intake",
            "storage_location": "Locker B2",
            "title_prefix": "Batch Intake",
        },
        files=[
            ("files", ("dup.txt", io.BytesIO(b"First version bytes"), "text/plain")),
            ("files", ("dup.txt", io.BytesIO(b"Second version distinct bytes"), "text/plain")),
            ("files", ("poison.pdf", io.BytesIO(b"MZfake-exe"), "application/pdf")),
        ],
    )
    assert batch_resp.status_code == 207, batch_resp.text
    body = batch_resp.json()
    assert body["registered_count"] == 2
    assert body["failed_count"] == 1
    assert body["failed"][0]["filename"] == "poison.pdf"
    r1, r2 = body["registered"]
    assert r1["id"] != r2["id"]
    assert r1["evidence_code"] != r2["evidence_code"]
    assert r1["sha256_hash"] != r2["sha256_hash"]


def test_phase1_original_evidence_protection_and_attempt_auditing(client: TestClient):
    create_verified_user(email="orig_owner@lab.example.org", full_name="Original Owner", role="Forensic Investigator")
    create_verified_user(email="orig_intruder@lab.example.org", full_name="Intruder", role="Forensic Investigator")
    create_verified_user(email="orig_adm@lab.example.org", full_name="Orig Admin", role="Administrator")

    owner_tok = login_token(client, "orig_owner@lab.example.org")
    intruder_tok = login_token(client, "orig_intruder@lab.example.org")
    adm_tok = login_token(client, "orig_adm@lab.example.org")

    case_id = client.post(
        "/api/v1/cases",
        headers=auth_headers(owner_tok),
        json={"case_number": "CASE-ORIG-1", "title": "Original Protection Case"},
    ).json()["id"]
    raw_pdf = _VALID_SAMPLES[1][1]
    ev = client.post(
        "/api/v1/evidence",
        headers=auth_headers(owner_tok),
        data={"case_id": case_id, "title": "Immutable Warrant", "evidence_type": "document", "purpose": "Locked purpose"},
        files={"file": ("warrant.pdf", io.BytesIO(raw_pdf), "application/pdf")},
    ).json()

    # Non-owner edit -> 403
    assert client.patch(
        f"/api/v1/evidence/{ev['id']}",
        headers=auth_headers(intruder_tok),
        json={"description": "Tampered"},
    ).status_code == 403

    # Owner cannot overwrite locked original title, purpose, or sha256_hash
    assert client.patch(
        f"/api/v1/evidence/{ev['id']}",
        headers=auth_headers(owner_tok),
        json={"title": "Altered Original Title"},
    ).status_code == 403
    assert client.patch(
        f"/api/v1/evidence/{ev['id']}",
        headers=auth_headers(owner_tok),
        json={"sha256_hash": "a" * 64},
    ).status_code == 422

    # Delete attempt -> 403 & logged
    assert client.delete(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(owner_tok)).status_code == 403

    # Authorized owner CAN download & update storage_location without touching hash or bytes
    assert client.patch(
        f"/api/v1/evidence/{ev['id']}",
        headers=auth_headers(owner_tok),
        json={"storage_location": "Safe 4B"},
    ).status_code == 200
    after = client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(owner_tok)).json()
    assert after["sha256_hash"] == ev["sha256_hash"]
    assert after["title"] == "Immutable Warrant"
    assert after["storage_location"] == "Safe 4B"
    dl = client.get(f"/api/v1/evidence/{ev['id']}/download", headers=auth_headers(owner_tok))
    assert dl.content == raw_pdf

    # Admin can see recorded denied modification & delete attempts in security audit logs
    sec_logs = client.get("/api/v1/audit/security", headers=auth_headers(adm_tok)).json()
    ev_events = {row["event_type"] for row in sec_logs if row["entity_id"] == ev["id"]}
    assert "EVIDENCE_DELETE_ATTEMPT" in ev_events
    assert "EVIDENCE_MODIFY_DENIED" in ev_events


def test_phase1_case_closure_all_paths_custody_guard_and_case_audit_visibility(client: TestClient):
    owner_id = create_verified_user(email="cl_owner@lab.example.org", full_name="Close Owner", role="Forensic Investigator")
    co_id = create_verified_user(email="cl_co@lab.example.org", full_name="Co Member", role="Forensic Investigator")
    create_verified_user(email="cl_other@lab.example.org", full_name="Unrelated Inv", role="Forensic Investigator")
    create_verified_user(email="cl_sup@lab.example.org", full_name="Close Sup", role="Senior Investigator")

    owner_tok = login_token(client, "cl_owner@lab.example.org")
    co_tok = login_token(client, "cl_co@lab.example.org")
    unrelated_tok = login_token(client, "cl_other@lab.example.org")
    sup_tok = login_token(client, "cl_sup@lab.example.org")

    case_id = client.post(
        "/api/v1/cases",
        headers=auth_headers(owner_tok),
        json={
            "case_number": "CASE-CLOSE-9",
            "title": "Closure Enforcement Case",
            "incident_type": "Data Exfiltration",
            "incident_location": "HQ Server Room",
        },
    ).json()["id"]

    # Assign co-member
    assert client.post(
        f"/api/v1/cases/{case_id}/members",
        headers=auth_headers(owner_tok),
        json={"user_id": co_id, "case_role": "Co-Investigator"},
    ).status_code == 201

    # Case-level SecurityAuditLog visibility: co-member sees owner's CASE_CREATE; unrelated user does NOT
    co_sec = client.get("/api/v1/audit/security", headers=auth_headers(co_tok)).json()
    assert any(r["entity_id"] == case_id and r["event_type"] == "CASE_CREATE" for r in co_sec)
    unrelated_sec = client.get("/api/v1/audit/security", headers=auth_headers(unrelated_tok)).json()
    assert not any(r["entity_id"] == case_id for r in unrelated_sec)

    # Register evidence & initiate PENDING custody transfer
    ev = client.post(
        "/api/v1/evidence",
        headers=auth_headers(owner_tok),
        data={"case_id": case_id, "title": "Disk Log", "evidence_type": "log", "purpose": "Transfer test"},
        files={"file": ("disk.log", io.BytesIO(b"entry-1\n"), "text/plain")},
    ).json()
    transfer = client.post(
        "/api/v1/custody/transfer",
        headers=auth_headers(owner_tok),
        json={"evidence_id": ev["id"], "receiver_id": co_id, "location": "Lab B", "purpose": "Analysis"},
    ).json()

    # Attempt closure without reason -> 422 on PATCH and POST /close
    assert client.patch(f"/api/v1/cases/{case_id}", headers=auth_headers(owner_tok), json={"status": "CLOSED"}).status_code == 422
    assert client.post(f"/api/v1/cases/{case_id}/close", headers=auth_headers(owner_tok), json={"closed_reason": "no"}).status_code == 422

    # Create CASE_CLOSURE approval request
    app_req = client.post(
        "/api/v1/approvals",
        headers=auth_headers(owner_tok),
        json={"request_type": "CASE_CLOSURE", "entity_type": "case", "entity_id": case_id, "reason": "Complete investigation findings"},
    ).json()

    # EVERY closure path MUST block with 409 while custody transfer is PENDING
    assert client.post(
        f"/api/v1/cases/{case_id}/close",
        headers=auth_headers(owner_tok),
        json={"closed_reason": "Valid closure justification"},
    ).status_code == 409
    assert client.patch(
        f"/api/v1/cases/{case_id}",
        headers=auth_headers(owner_tok),
        json={"status": "CLOSED", "closed_reason": "Valid closure justification"},
    ).status_code == 409
    assert client.post(
        f"/api/v1/approvals/{app_req['id']}/decision",
        headers=auth_headers(sup_tok),
        json={"decision": "APPROVED", "review_note": "Approve close"},
    ).status_code == 409

    # Resolve pending transfer, then close case cleanly
    assert client.post(
        f"/api/v1/custody/{transfer['id']}/acknowledge",
        headers=auth_headers(co_tok),
        json={"decision": "ACKNOWLEDGED", "acknowledgement_note": "Received cleanly"},
    ).status_code == 200

    closed = client.post(
        f"/api/v1/cases/{case_id}/close",
        headers=auth_headers(owner_tok),
        json={"closed_reason": "All custody transfers finalized and report submitted"},
    )
    assert closed.status_code == 200
    body = closed.json()
    assert body["status"] == "CLOSED"
    assert body["closed_by_id"] == owner_id
    assert body["closed_reason"] == "All custody transfers finalized and report submitted"
    assert body["closed_at"] is not None

    notes = client.get(f"/api/v1/cases/{case_id}/notes", headers=auth_headers(co_tok)).json()
    assert any(n["note_type"] == "CLOSURE" for n in notes)
    co_sec_after = client.get("/api/v1/audit/security", headers=auth_headers(co_tok)).json()
    assert any(r["entity_id"] == case_id and r["event_type"] == "CASE_CLOSE" for r in co_sec_after)
