"""End-to-end functional workflow tests across all 7 modules + telemetry + ledger verification."""

from __future__ import annotations

import io

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, create_verified_user, login_token


def test_complete_forensic_lifecycle_and_all_7_modules(client: TestClient):
    create_verified_user(email="lead@lab.example.org", full_name="Lead Investigator", role="Investigator")
    tok = login_token(client, "lead@lab.example.org")

    # 1. Case & Evidence Registration (AES-256 encrypted off-chain + SHA-256 + Blockchain TX)
    c_resp = client.post(
        "/api/v1/cases",
        headers=auth_headers(tok),
        json={"case_number": "CASE-E2E-001", "title": "Ransomware Triage", "priority": "CRITICAL"},
    )
    assert c_resp.status_code == 201
    case_id = c_resp.json()["id"]

    raw_payload = b"2026-12-10T10:00:00Z sshd[1234]: Accepted publickey for analyst\n"
    ev_resp = client.post(
        "/api/v1/evidence",
        headers=auth_headers(tok),
        data={
            "case_id": case_id,
            "title": "Auth Log Snapshot",
            "evidence_type": "log",
            "purpose": "Initial intrusion timeline",
        },
        files={"file": ("auth.log", io.BytesIO(raw_payload), "text/plain")},
    )
    assert ev_resp.status_code == 201
    ev = ev_resp.json()

    # 2. Detail VIEW, encrypted DOWNLOAD (decrypted bytes match original), and EXPORT
    assert client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(tok)).status_code == 200

    dl = client.get(f"/api/v1/evidence/{ev['id']}/download", headers=auth_headers(tok))
    assert dl.status_code == 200
    assert dl.content == raw_payload
    assert dl.headers["X-Evidence-Integrity-Verified"] == "true"

    exp = client.get(f"/api/v1/evidence/{ev['id']}/export", headers=auth_headers(tok))
    assert exp.status_code == 200
    assert exp.json()["evidence"]["id"] == ev["id"]

    # 3. Derivative creation logs DERIVE
    d_resp = client.post(
        f"/api/v1/evidence/{ev['id']}/derivatives",
        headers=auth_headers(tok),
        data={
            "title": "Filtered IP Hits",
            "evidence_type": "document",
            "operation": "Log Filtering",
            "purpose": "Isolate external SSH IPs",
        },
        files={"file": ("filtered.txt", io.BytesIO(b"198.51.100.42\n"), "text/plain")},
    )
    assert d_resp.status_code == 201

    # 4. Access Audit differentiates VIEW, DOWNLOAD, DERIVE, EXPORT
    audits = client.get(f"/api/v1/audit?evidence_id={ev['id']}", headers=auth_headers(tok)).json()
    actions = {a["action"] for a in audits}
    assert {"VIEW", "DOWNLOAD", "DERIVE", "EXPORT"}.issubset(actions)

    # CSV Export works
    csv_resp = client.get("/api/v1/audit/export?fmt=csv", headers=auth_headers(tok))
    assert csv_resp.status_code == 200
    assert "timestamp,action,evidence_code" in csv_resp.text

    # 5. Integrity Verification
    v_resp = client.post(
        f"/api/v1/verify/{ev['id']}",
        headers=auth_headers(tok),
        files={"file": ("auth.log", io.BytesIO(raw_payload), "text/plain")},
    )
    assert v_resp.status_code == 200
    assert v_resp.json()["result"] == "VERIFIED_MATCH"

    # 6. Blockchain Ledger Integrity & Mode Transparency
    bc_status = client.get("/api/v1/blockchain/status", headers=auth_headers(tok)).json()
    assert bc_status["chain_intact"] is True
    assert bc_status["configured_mode"] == "simulation"
    assert bc_status["total_transactions"] >= 6

    # 7. Dashboard summary returns real counts
    dash = client.get("/api/v1/dashboard/summary", headers=auth_headers(tok)).json()
    assert dash["metrics"]["total_cases"] == 1
    assert dash["metrics"]["total_evidence"] == 2
    assert dash["metrics"]["derivative_evidence"] == 1
    assert dash["metrics"]["verified_match"] == 1

    # 8. Telemetry & Profile update
    assert client.post(
        "/api/v1/telemetry",
        headers=auth_headers(tok),
        json={"category": "analytics", "event_name": "page_view", "route": "/dashboard", "metadata": {}},
    ).status_code == 202
    assert client.patch(
        "/api/v1/auth/me",
        headers=auth_headers(tok),
        json={"onboarding_completed": True},
    ).json()["onboarding_completed"] is True
