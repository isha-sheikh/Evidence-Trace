"""Phase 4 Final End-to-End Integration, Theme Persistence & Cross-Module Consistency Tests."""

from __future__ import annotations

import hashlib
import io

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import auth_headers, create_verified_user, login_token


def test_phase4_theme_preference_persists_across_logout_and_relogin(client: TestClient):
    create_verified_user(email="theme@lab.example.org", full_name="Theme Analyst", role="Forensic Investigator")
    tok = login_token(client, "theme@lab.example.org")

    me_init = client.get("/api/v1/auth/me", headers=auth_headers(tok)).json()
    assert me_init["theme_preference"] == "dark"

    # Invalid theme rejected with 422
    assert (
        client.patch("/api/v1/auth/me", headers=auth_headers(tok), json={"theme_preference": "neon"}).status_code
        == 422
    )

    # Switch to light and persist
    upd = client.patch("/api/v1/auth/me", headers=auth_headers(tok), json={"theme_preference": "light"})
    assert upd.status_code == 200
    assert upd.json()["theme_preference"] == "light"

    # Logout and sign in with a fresh app instance -> preference remains persisted
    assert client.post("/api/v1/auth/logout", headers=auth_headers(tok)).status_code == 200
    fresh_client = TestClient(create_app())
    tok2 = login_token(fresh_client, "theme@lab.example.org")
    me_after = fresh_client.get("/api/v1/auth/me", headers=auth_headers(tok2)).json()
    assert me_after["theme_preference"] == "light"


def test_phase4_cross_module_data_consistency_and_multi_account_flow(client: TestClient):
    off_id = create_verified_user(email="p4.off@lab.example.org", full_name="Officer Phase4", role="Police Officer")
    inv_id = create_verified_user(email="p4.inv@lab.example.org", full_name="Analyst Phase4", role="Forensic Investigator")
    sup_id = create_verified_user(email="p4.sup@lab.example.org", full_name="Supervisor Phase4", role="Senior Investigator / Supervisor")
    adm_id = create_verified_user(email="p4.adm@lab.example.org", full_name="Admin Phase4", role="Administrator")

    off_tok = login_token(client, "p4.off@lab.example.org")
    inv_tok = login_token(client, "p4.inv@lab.example.org")
    sup_tok = login_token(client, "p4.sup@lab.example.org")
    adm_tok = login_token(client, "p4.adm@lab.example.org")

    case = client.post(
        "/api/v1/cases",
        headers=auth_headers(off_tok),
        json={"case_number": "CASE-P4-FINAL", "title": "Final Integration Case", "priority": "HIGH"},
    ).json()
    case_id = case["id"]

    # Assign Forensic Investigator -> accepts assignment
    assert (
        client.post(
            f"/api/v1/cases/{case_id}/members",
            headers=auth_headers(off_tok),
            json={"user_id": inv_id, "case_role": "Forensic Investigator"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/cases/{case_id}/members/respond",
            headers=auth_headers(inv_tok),
            json={"decision": "ACCEPTED", "note": "Accepted for forensic analysis"},
        ).status_code
        == 200
    )

    # Batch upload 2 files (PNG + TXT) into the case
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRphase4"
    txt_bytes = b"Evidence log line 1\nEvidence log line 2\n"
    batch = client.post(
        "/api/v1/evidence/batch",
        headers=auth_headers(off_tok),
        data={
            "case_id": case_id,
            "evidence_type": "document",
            "purpose": "Final intake artifacts",
            "storage_location": "Vault Shelf B-4",
            "title_prefix": "Exhibit",
        },
        files=[
            ("files", ("scene.png", io.BytesIO(png_bytes), "image/png")),
            ("files", ("notes.txt", io.BytesIO(txt_bytes), "text/plain")),
        ],
    )
    assert batch.status_code == 201, batch.text
    reg_items = batch.json()["registered"]
    assert len(reg_items) == 2
    ev_txt = next(i for i in reg_items if i["original_filename"] == "notes.txt")
    assert ev_txt["sha256_hash"] == hashlib.sha256(txt_bytes).hexdigest()

    # Dashboard & Evidence Vault reflect consistent counts (2 originals)
    vault_res = client.get(f"/api/v1/evidence?case_id={case_id}", headers=auth_headers(inv_tok))
    assert vault_res.status_code == 200
    assert int(vault_res.headers["X-Total-Count"]) == 2
    dash = client.get("/api/v1/dashboard/summary", headers=auth_headers(inv_tok)).json()
    assert dash["metrics"]["total_cases"] == 1
    assert dash["metrics"]["total_evidence"] == 2

    # Transfer custody Officer -> Investigator & accept
    tr = client.post(
        "/api/v1/custody/transfer",
        headers=auth_headers(off_tok),
        json={"evidence_id": ev_txt["id"], "receiver_id": inv_id, "location": "Lab Desk 3", "purpose": "Analysis"},
    ).json()
    assert (
        client.post(
            f"/api/v1/custody/{tr['id']}/acknowledge",
            headers=auth_headers(inv_tok),
            json={"decision": "ACKNOWLEDGED", "acknowledgement_note": "Custody verified"},
        ).status_code
        == 200
    )

    # Create derivative + revised derivative version
    deriv_bytes = b"filtered-ioc-output\n"
    gen1 = client.post(
        f"/api/v1/evidence/{ev_txt['id']}/derivatives",
        headers=auth_headers(inv_tok),
        data={
            "title": "Filtered Notes",
            "evidence_type": "document",
            "operation": "Keyword Filter",
            "purpose": "Extract IOC keywords",
            "tool_name": "GrepForensics",
            "tool_version": "1.2",
        },
        files={"file": ("filtered.txt", io.BytesIO(deriv_bytes), "text/plain")},
    ).json()
    gen2 = client.post(
        f"/api/v1/evidence/{gen1['id']}/revise",
        headers=auth_headers(inv_tok),
        data={"title": "Filtered Notes v2", "purpose": "Expanded IOC filter", "operation": "Revision"},
        files={"file": ("filtered-v2.txt", io.BytesIO(b"filtered-ioc-output-v2\n"), "text/plain")},
    ).json()

    # Lineage tree has 3 nodes (G0, G1, G2); dashboard now shows 4 total evidence items (2 orig + 2 deriv)
    lin = client.get(f"/api/v1/evidence/{gen2['id']}/lineage", headers=auth_headers(inv_tok)).json()
    assert len(lin["nodes"]) == 3
    assert len(lin["edges"]) == 2

    dash_after = client.get("/api/v1/dashboard/summary", headers=auth_headers(inv_tok)).json()
    assert dash_after["metrics"]["total_evidence"] == 4
    assert dash_after["metrics"]["derivative_evidence"] == 2

    # Tamper simulation + Provenance PDF + Audit Certificate PDF + Fabric health + Admin overview
    sim = client.post(f"/api/v1/verify/{ev_txt['id']}/simulate-tamper", headers=auth_headers(inv_tok), json={}).json()
    assert sim["original_unchanged"] is True

    assert client.get(f"/api/v1/evidence/{gen2['id']}/export?fmt=pdf", headers=auth_headers(sup_tok)).content.startswith(b"%PDF-1.4")
    assert client.get(f"/api/v1/audit/certificate?case_id={case_id}", headers=auth_headers(sup_tok)).content.startswith(b"%PDF-1.4")
    assert client.get("/api/v1/blockchain/status", headers=auth_headers(adm_tok)).json()["chain_intact"] is True
    assert client.get("/api/v1/blockchain/fabric/health", headers=auth_headers(adm_tok)).json()["configured_mode"] == "simulation"
    assert client.get("/api/v1/users/admin/overview", headers=auth_headers(adm_tok)).json()["total_users"] == 4
    assert off_id != sup_id and adm_id != inv_id
