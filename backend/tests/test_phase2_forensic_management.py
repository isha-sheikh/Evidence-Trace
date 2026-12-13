"""Phase 2 Automated Forensic Evidence Management, Versioning, Lineage, Tamper Simulation & PDF Report Tests."""

from __future__ import annotations

import hashlib
import io
import re
import sqlite3

from fastapi.testclient import TestClient

from app.api.v1.evidence import _would_create_cycle
from app.db.models import SecurityAuditLog
from app.main import create_app
from app.services.blockchain import BlockchainService
from app.services.pdf_report import DISCLAIMER_TEXT
from tests.conftest import auth_headers, create_verified_user, login_token


def _assert_valid_pdf_bytes(pdf_bytes: bytes, required_terms: list[str]) -> None:
    assert pdf_bytes.startswith(b"%PDF-1.4"), "Expected valid PDF 1.4 header"
    assert b"xref\n" in pdf_bytes
    assert b"startxref\n" in pdf_bytes
    assert pdf_bytes.rstrip().endswith(b"%%EOF")
    # Verify trailer startxref points to exact xref offset
    m = re.search(rb"startxref\n(\d+)\n%%EOF", pdf_bytes)
    assert m is not None
    xref_off = int(m.group(1))
    assert pdf_bytes[xref_off : xref_off + 4] == b"xref"
    # Extract rendered text across Tj runs (accounting for wrapped lines)
    text_view = pdf_bytes.decode("latin-1").replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
    rendered_text = " ".join(re.findall(r"\((.*?)\)\s*Tj", text_view))
    for term in required_terms:
        assert term in rendered_text or term in text_view, f"Missing expected PDF text: {term!r}"


def _setup_case_and_original(client: TestClient, token: str, case_num: str = "CASE-P2-001") -> tuple[dict, dict, bytes]:
    c_resp = client.post(
        "/api/v1/cases",
        headers=auth_headers(token),
        json={
            "case_number": case_num,
            "title": "Phase 2 Forensic Lineage Investigation",
            "description": "Investigate disk image, derivative extractions, and certificate generation.",
            "priority": "HIGH",
        },
    )
    assert c_resp.status_code == 201, c_resp.text
    case = c_resp.json()

    orig_bytes = b"ORIGINAL-FORENSIC-DISK-HEADER-0xCAFEBABE-PHASE2-BASELINE"
    ev_resp = client.post(
        "/api/v1/evidence",
        headers=auth_headers(token),
        data={
            "case_id": case["id"],
            "title": "Primary Forensic Image",
            "evidence_type": "log",
            "purpose": "Baseline workstation log capture",
            "storage_location": "Vault Rack A-12",
        },
        files={"file": ("baseline.log", io.BytesIO(orig_bytes), "text/plain")},
    )
    assert ev_resp.status_code == 201, ev_resp.text
    return case, ev_resp.json(), orig_bytes


def test_phase2_derivative_creation_multi_generation_and_versioning(client: TestClient):
    """Covers Requirements 1, 2, 3 and Tests 1-7: Derivatives, Gen 2 lineage, metadata edit vs file revision."""
    inv_id = create_verified_user(
        email="p2.inv@lab.example.org",
        full_name="Phase2 Forensic Analyst",
        role="Forensic Investigator",
    )
    tok = login_token(client, "p2.inv@lab.example.org")
    case, gen0, orig_bytes = _setup_case_and_original(client, tok, "CASE-P2-DERIV")

    orig_hash = hashlib.sha256(orig_bytes).hexdigest()
    assert gen0["sha256_hash"] == orig_hash
    assert gen0["generation"] == 0

    # 1. Create Gen 1 derivative from original
    gen1_bytes = b"FILTERED-SSH-EVENTS\n2026-12-13 10:00:00 Accepted publickey\n"
    d1 = client.post(
        f"/api/v1/evidence/{gen0['id']}/derivatives",
        headers=auth_headers(tok),
        data={
            "title": "Filtered Auth Log",
            "evidence_type": "log",
            "operation": "SSH Log Extraction",
            "purpose": "Isolate remote SSH authentication records",
            "tool_name": "LogParser Pro",
            "tool_version": "3.4.1",
            "description": "First pass extraction",
        },
        files={"file": ("ssh-only.log", io.BytesIO(gen1_bytes), "text/plain")},
    )
    assert d1.status_code == 201, d1.text
    gen1 = d1.json()
    assert gen1["id"] != gen0["id"]
    assert gen1["evidence_code"] != gen0["evidence_code"]
    assert gen1["generation"] == 1
    assert gen1["parent_evidence_id"] == gen0["id"]
    assert gen1["root_evidence_id"] == gen0["id"]
    assert gen1["sha256_hash"] == hashlib.sha256(gen1_bytes).hexdigest()
    assert gen1["sha256_hash"] != orig_hash

    # 2. Confirm original evidence remains unchanged (metadata + hash + decrypted bytes)
    gen0_after = client.get(f"/api/v1/evidence/{gen0['id']}", headers=auth_headers(tok)).json()
    assert gen0_after["sha256_hash"] == orig_hash
    assert gen0_after["title"] == gen0["title"]
    dl_orig = client.get(f"/api/v1/evidence/{gen0['id']}/download", headers=auth_headers(tok))
    assert dl_orig.status_code == 200
    assert dl_orig.content == orig_bytes

    # 3. Create Gen 2 derivative from Gen 1
    gen2_bytes = b"Timeline,Event\n10:00:00,SSH Accepted\n"
    d2 = client.post(
        f"/api/v1/evidence/{gen1['id']}/derivatives",
        headers=auth_headers(tok),
        data={
            "title": "SSH Timeline CSV",
            "evidence_type": "document",
            "operation": "Timeline Normalization",
            "purpose": "Normalize timestamps to UTC CSV",
            "tool_name": "Plaso",
            "tool_version": "20250101",
        },
        files={"file": ("timeline.csv", io.BytesIO(gen2_bytes), "text/csv")},
    )
    assert d2.status_code == 201, d2.text
    gen2 = d2.json()
    assert gen2["generation"] == 2
    assert gen2["parent_evidence_id"] == gen1["id"]
    assert gen2["root_evidence_id"] == gen0["id"]
    assert gen2["sha256_hash"] == hashlib.sha256(gen2_bytes).hexdigest()

    # 4 & 5. Edit derivative metadata without changing file hash
    meta_edit = client.patch(
        f"/api/v1/evidence/{gen1['id']}",
        headers=auth_headers(tok),
        json={"title": "Filtered Auth Log (Annotated)", "purpose": "Updated investigative summary"},
    )
    assert meta_edit.status_code == 200
    assert meta_edit.json()["title"] == "Filtered Auth Log (Annotated)"
    assert meta_edit.json()["sha256_hash"] == gen1["sha256_hash"]

    # Revision endpoint refuses Gen 0 original
    assert (
        client.post(
            f"/api/v1/evidence/{gen0['id']}/revise",
            headers=auth_headers(tok),
            data={"title": "Bad", "purpose": "Should fail on Gen 0"},
            files={"file": ("bad.txt", io.BytesIO(b"nope"), "text/plain")},
        ).status_code
        == 409
    )

    # 6 & 7. Create revised derivative version from Gen 2 -> produces Gen 3 preserving Gen 2
    rev_bytes = b"Timeline,Event,Risk\n10:00:00,SSH Accepted,Medium\n"
    rev_resp = client.post(
        f"/api/v1/evidence/{gen2['id']}/revise",
        headers=auth_headers(tok),
        data={
            "title": "SSH Timeline CSV v2",
            "purpose": "Add risk severity column without overwriting v1",
            "operation": "Column Enrichment Revision",
            "tool_name": "TimelineStudio",
            "tool_version": "2.1.0",
            "notes": "Revised exhibit after supervisor review",
        },
        files={"file": ("timeline-v2.csv", io.BytesIO(rev_bytes), "text/csv")},
    )
    assert rev_resp.status_code == 201, rev_resp.text
    gen3 = rev_resp.json()
    assert gen3["generation"] == 3
    assert gen3["parent_evidence_id"] == gen2["id"]
    assert gen3["root_evidence_id"] == gen0["id"]
    assert gen3["sha256_hash"] == hashlib.sha256(rev_bytes).hexdigest()
    assert gen3["sha256_hash"] != gen2["sha256_hash"]

    # Confirm previous derivative (Gen 2) still exists intact & downloadable
    dl_gen2 = client.get(f"/api/v1/evidence/{gen2['id']}/download", headers=auth_headers(tok))
    assert dl_gen2.status_code == 200
    assert dl_gen2.content == gen2_bytes

    # Confirm multi-generation lineage graph & tool metadata
    graph_resp = client.get(f"/api/v1/evidence/{gen3['id']}/lineage", headers=auth_headers(tok))
    assert graph_resp.status_code == 200
    graph = graph_resp.json()
    assert graph["root_evidence_id"] == gen0["id"]
    assert len(graph["nodes"]) == 4
    assert len(graph["edges"]) == 3
    assert graph["warnings"] == []

    edge_map = {e["child_evidence_id"]: e for e in graph["edges"]}
    assert edge_map[gen1["id"]]["tool_name"] == "LogParser Pro"
    assert edge_map[gen1["id"]]["tool_version"] == "3.4.1"
    assert edge_map[gen3["id"]]["parent_evidence_id"] == gen2["id"]
    assert edge_map[gen3["id"]]["parent_hash"] == gen2["sha256_hash"]
    assert edge_map[gen3["id"]]["child_hash"] == gen3["sha256_hash"]
    assert edge_map[gen3["id"]]["performed_by_id"] == inv_id
    assert case["id"] == gen0["case_id"]


def test_phase2_lineage_handles_missing_parent_and_cycles_gracefully():
    """Verify lineage endpoint degrades safely on missing parents and cycle helper blocks cycles."""
    import os
    from app.db import session as db_session

    create_verified_user(email="orphan@lab.example.org", full_name="Orphan Tester", role="Forensic Investigator")
    app = create_app()
    client = TestClient(app)
    tok = login_token(client, "orphan@lab.example.org")
    _, gen0, _ = _setup_case_and_original(client, tok, "CASE-P2-ORPHAN")

    d1 = client.post(
        f"/api/v1/evidence/{gen0['id']}/derivatives",
        headers=auth_headers(tok),
        data={"title": "Child", "evidence_type": "log", "operation": "Extract", "purpose": "Orphan check"},
        files={"file": ("child.log", io.BytesIO(b"child-data"), "text/plain")},
    ).json()

    # Check cycle prevention helper blocks self-link and ancestor back-edge
    db = db_session.SessionLocal()
    try:
        assert _would_create_cycle(db, gen0["id"], gen0["id"]) is True
        assert _would_create_cycle(db, d1["id"], gen0["id"]) is True
        assert _would_create_cycle(db, d1["id"], "new-child-uuid") is False
    finally:
        db.close()

    # Simulate legacy/corrupted DB record with missing parent via raw sqlite connection (FK pragma off by default)
    db_path = os.environ["DATABASE_URL"].replace("sqlite:///", "")
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "UPDATE evidence_items SET parent_evidence_id = ? WHERE id = ?",
            ("00000000-0000-0000-0000-00000000dead", d1["id"]),
        )
        conn.commit()
    finally:
        conn.close()

    lin = client.get(f"/api/v1/evidence/{d1['id']}/lineage", headers=auth_headers(tok))
    assert lin.status_code == 200
    body = lin.json()
    assert len(body["nodes"]) >= 1
    assert "00000000-0000-0000-0000-00000000dead" in body["missing_parent_ids"]
    assert any("Missing parent evidence record" in w for w in body["warnings"])


def test_phase2_integrity_verification_and_controlled_tamper_simulation(client: TestClient):
    """Covers Requirements 4, 5 and Tests 8-11: MATCH, MISMATCH, Vault Check, Controlled Simulation."""
    create_verified_user(email="ver2@lab.example.org", full_name="Verifier Analyst", role="Forensic Investigator")
    create_verified_user(email="recv2@lab.example.org", full_name="Custody Partner", role="Forensic Investigator")
    tok = login_token(client, "ver2@lab.example.org")
    _, ev, orig_bytes = _setup_case_and_original(client, tok, "CASE-P2-VER")

    # 8. Exact file MATCH & Vault verification MATCH
    r_match = client.post(
        f"/api/v1/verify/{ev['id']}",
        headers=auth_headers(tok),
        data={"notes": "Pre-hearing hash check"},
        files={"file": ("baseline.log", io.BytesIO(orig_bytes), "text/plain")},
    )
    assert r_match.status_code == 200, r_match.text
    match_data = r_match.json()
    assert match_data["result"] == "VERIFIED_MATCH"
    assert match_data["computed_sha256"] == ev["sha256_hash"]

    r_vault = client.post(f"/api/v1/verify/{ev['id']}/vault", headers=auth_headers(tok))
    assert r_vault.status_code == 200
    assert r_vault.json()["result"] == "VERIFIED_MATCH"

    # 9. Modified test copy -> MISMATCH_MODIFIED & baseline hash remains intact
    modified_copy = orig_bytes + b"-DIFFERENT-BYTE"
    r_mismatch = client.post(
        f"/api/v1/verify/{ev['id']}",
        headers=auth_headers(tok),
        data={"notes": "Suspect file comparison"},
        files={"file": ("suspect.log", io.BytesIO(modified_copy), "text/plain")},
    )
    assert r_mismatch.status_code == 200
    mismatch_data = r_mismatch.json()
    assert mismatch_data["result"] == "MISMATCH_MODIFIED"
    assert mismatch_data["registered_sha256"] == ev["sha256_hash"]
    assert mismatch_data["computed_sha256"] == hashlib.sha256(modified_copy).hexdigest()

    # 10 & 11. Controlled Tamper Detection Simulation (append_marker + flip_byte)
    sim1 = client.post(
        f"/api/v1/verify/{ev['id']}/simulate-tamper",
        headers=auth_headers(tok),
        json={"mutation_mode": "flip_byte", "notes": "Automated demonstration"},
    )
    assert sim1.status_code == 200, sim1.text
    sim_data = sim1.json()
    assert sim_data["is_simulation"] is True
    assert "SIMULATION" in sim_data["label"]
    assert sim_data["registered_sha256"] == ev["sha256_hash"]
    assert sim_data["pre_check_original_sha256"] == ev["sha256_hash"]
    assert sim_data["post_check_original_sha256"] == ev["sha256_hash"]
    assert sim_data["simulated_modified_sha256"] != ev["sha256_hash"]
    assert sim_data["original_unchanged"] is True
    assert sim_data["mismatch_detected"] is True
    assert sim_data["notification_created"] is True
    assert sim_data["blockchain_tx_id"] is not None

    # Confirm original evidence bytes and hash remain unchanged after simulation
    dl_after = client.get(f"/api/v1/evidence/{ev['id']}/download", headers=auth_headers(tok))
    assert dl_after.status_code == 200
    assert dl_after.content == orig_bytes
    ev_after = client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(tok)).json()
    assert ev_after["sha256_hash"] == ev["sha256_hash"]

    # Confirm simulation notification & security audit were recorded
    notifs = client.get("/api/v1/notifications", headers=auth_headers(tok)).json()
    assert any("[SIMULATION]" in n["title"] for n in notifs)
    sec_sims = client.get("/api/v1/audit/security?event_type=TAMPER_SIMULATION", headers=auth_headers(tok)).json()
    assert len(sec_sims) == 1
    assert sec_sims[0]["details_json"]["is_simulation"] is True


def test_phase2_provenance_export_pdf_certificates_and_relogin_persistence(client: TestClient):
    """Covers Requirements 6, 7 and Tests 12-15: Export Provenance JSON/PDF, PDF Audit Certificates, Persistence & Ledger."""
    inv_id = create_verified_user(email="cert.inv@lab.example.org", full_name="Cert Analyst", role="Forensic Investigator")
    recv_id = create_verified_user(email="cert.recv@lab.example.org", full_name="Cert Receiver", role="Forensic Investigator")
    tok = login_token(client, "cert.inv@lab.example.org")
    recv_tok = login_token(client, "cert.recv@lab.example.org")

    case, gen0, orig_bytes = _setup_case_and_original(client, tok, "CASE-P2-CERT")
    child = client.post(
        f"/api/v1/evidence/{gen0['id']}/derivatives",
        headers=auth_headers(tok),
        data={
            "title": "Parsed Report Artifact",
            "evidence_type": "document",
            "operation": "PDF Summary Build",
            "purpose": "Generate exhibit report",
            "tool_name": "EvidenceBuilder",
            "tool_version": "4.2",
        },
        files={"file": ("summary.txt", io.BytesIO(b"Summary forensic data"), "text/plain")},
    ).json()

    # Custody transfer + acknowledgement + integrity verification
    tr = client.post(
        "/api/v1/custody/transfer",
        headers=auth_headers(tok),
        json={"evidence_id": gen0["id"], "receiver_id": recv_id, "location": "Evidence Vault 2", "purpose": "Review"},
    )
    assert tr.status_code == 201
    assert (
        client.post(
            f"/api/v1/custody/{tr.json()['id']}/acknowledge",
            headers=auth_headers(recv_tok),
            json={"decision": "ACKNOWLEDGED", "acknowledgement_note": "Seal verified"},
        ).status_code
        == 200
    )
    ver = client.post(
        f"/api/v1/verify/{gen0['id']}",
        headers=auth_headers(recv_tok),
        data={"notes": "Receiver verification check"},
        files={"file": ("baseline.log", io.BytesIO(orig_bytes), "text/plain")},
    )
    assert ver.status_code == 200
    ver_id = ver.json()["id"]

    # 12. Export Provenance (JSON + PDF)
    exp_json = client.get(f"/api/v1/evidence/{child['id']}/export?fmt=json", headers=auth_headers(tok))
    assert exp_json.status_code == 200
    j_data = exp_json.json()
    assert j_data["case"]["case_number"] == "CASE-P2-CERT"
    assert j_data["original_evidence_hash"] == gen0["sha256_hash"]
    assert len(j_data["lineage"]["edges"]) == 1
    assert j_data["lineage"]["edges"][0]["tool_name"] == "EvidenceBuilder"
    assert j_data["disclaimer"] == DISCLAIMER_TEXT

    exp_pdf = client.get(f"/api/v1/evidence/{child['id']}/export?fmt=pdf", headers=auth_headers(tok))
    assert exp_pdf.status_code == 200
    assert exp_pdf.headers["content-type"] == "application/pdf"
    _assert_valid_pdf_bytes(
        exp_pdf.content,
        [
            "EVIDENCE PROVENANCE & LINEAGE REPORT",
            "CASE-P2-CERT",
            gen0["evidence_code"],
            child["evidence_code"],
            "EvidenceBuilder v4.2",
            gen0["sha256_hash"],
            child["sha256_hash"],
            DISCLAIMER_TEXT,
        ],
    )

    # 13. PDF Forensic Audit Certificates (Audit endpoint, Case endpoint, Verify endpoint)
    cert_resp = client.get(f"/api/v1/audit/certificate?evidence_id={gen0['id']}", headers=auth_headers(tok))
    assert cert_resp.status_code == 200
    assert cert_resp.headers["content-type"] == "application/pdf"
    report_id = cert_resp.headers["x-report-id"]
    assert report_id.startswith("CERT-")
    _assert_valid_pdf_bytes(
        cert_resp.content,
        [
            "FORENSIC AUDIT CERTIFICATE",
            report_id,
            "CASE-P2-CERT",
            gen0["evidence_code"],
            gen0["sha256_hash"],
            "DERIVE",
            "TRANSFER",
            DISCLAIMER_TEXT,
        ],
    )

    case_pdf = client.get(f"/api/v1/cases/{case['id']}/report?fmt=pdf", headers=auth_headers(tok))
    assert case_pdf.status_code == 200
    assert case_pdf.headers["content-type"] == "application/pdf"
    _assert_valid_pdf_bytes(case_pdf.content, ["CASE FORENSIC AUDIT CERTIFICATE", "CASE-P2-CERT", DISCLAIMER_TEXT])

    ver_pdf = client.get(f"/api/v1/verify/{ver_id}/report?fmt=pdf", headers=auth_headers(recv_tok))
    assert ver_pdf.status_code == 200
    assert ver_pdf.headers["content-type"] == "application/pdf"
    _assert_valid_pdf_bytes(ver_pdf.content, ["INTEGRITY VERIFICATION CERTIFICATE", "VERIFIED / MATCH", DISCLAIMER_TEXT])

    # 14. Logout + fresh TestClient instance login verifies persistence
    assert client.post("/api/v1/auth/logout", headers=auth_headers(tok)).status_code == 200
    fresh_client = TestClient(create_app())
    fresh_tok = login_token(fresh_client, "cert.inv@lab.example.org")
    persisted_graph = fresh_client.get(f"/api/v1/evidence/{gen0['id']}/lineage", headers=auth_headers(fresh_tok)).json()
    assert len(persisted_graph["nodes"]) == 2
    persisted_audits = fresh_client.get(f"/api/v1/audit?evidence_id={gen0['id']}", headers=auth_headers(fresh_tok)).json()
    assert {"DERIVE", "TRANSFER", "EXPORT"}.issubset({a["action"] for a in persisted_audits})

    # 15. Blockchain hash chain remains completely intact across all operations
    bc_status = fresh_client.get("/api/v1/blockchain/status", headers=auth_headers(fresh_tok)).json()
    assert bc_status["chain_intact"] is True
    assert bc_status["total_transactions"] >= 6
    from app.db import session as db_session

    db = db_session.SessionLocal()
    try:
        ledger_check = BlockchainService.verify_ledger_chain(db)
        assert ledger_check["chain_intact"] is True
        sec_types = {
            r.event_type
            for r in db.query(SecurityAuditLog).all()
        }
        assert {"EVIDENCE_DERIVE", "EVIDENCE_EXPORT", "AUDIT_CERTIFICATE_EXPORT"}.issubset(sec_types)
        assert inv_id != recv_id
    finally:
        db.close()
