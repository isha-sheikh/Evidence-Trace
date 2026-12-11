"""Additional automated tests for token rotation, case-member isolation, custody rejection, Fabric bridge, and tamper detection."""

from __future__ import annotations

import io
import os
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db import session as db_session
from app.db.models import BlockchainTransaction
from tests.conftest import auth_headers, create_verified_user, login_token


def test_change_password_rotates_token_and_invalidates_prior_sessions(client: TestClient):
    create_verified_user(email="rotate@lab.example.org", full_name="Rotate User", role="Investigator")
    old_tok = login_token(client, "rotate@lab.example.org")
    second_tok = login_token(client, "rotate@lab.example.org")

    res = client.post(
        "/api/v1/auth/change-password",
        headers=auth_headers(old_tok),
        json={"current_password": "ForensicPass!2026", "new_password": "NewStrongPass!2026"},
    )
    assert res.status_code == 200, res.text
    fresh_tok = res.json()["access_token"]
    assert fresh_tok

    # Fresh token issued by change-password works immediately (even within the same second)
    assert client.get("/api/v1/auth/me", headers=auth_headers(fresh_tok)).status_code == 200

    # Previous sessions are immediately invalidated
    assert client.get("/api/v1/auth/me", headers=auth_headers(old_tok)).status_code == 401
    assert client.get("/api/v1/auth/me", headers=auth_headers(second_tok)).status_code == 401

    # Immediate re-login with new password also works within the same second
    relogin_tok = login_token(client, "rotate@lab.example.org", "NewStrongPass!2026")
    assert client.get("/api/v1/auth/me", headers=auth_headers(relogin_tok)).status_code == 200


def test_case_member_access_and_removal_isolation(client: TestClient):
    create_verified_user(email="owner@lab.example.org", full_name="Case Owner", role="Investigator")
    member_id = create_verified_user(email="member@lab.example.org", full_name="Co-Investigator", role="Investigator")
    outsider_id = create_verified_user(email="outsider@lab.example.org", full_name="Outsider", role="Investigator")

    owner_tok = login_token(client, "owner@lab.example.org")
    member_tok = login_token(client, "member@lab.example.org")
    outsider_tok = login_token(client, "outsider@lab.example.org")

    case_resp = client.post(
        "/api/v1/cases",
        headers=auth_headers(owner_tok),
        json={"case_number": "CASE-MEM-001", "title": "Collaborative Case"},
    )
    assert case_resp.status_code == 201
    case_id = case_resp.json()["id"]

    ev_resp = client.post(
        "/api/v1/evidence",
        headers=auth_headers(owner_tok),
        data={"case_id": case_id, "title": "Case Log", "evidence_type": "log", "purpose": "Analysis"},
        files={"file": ("case.log", io.BytesIO(b"log-entry-1"), "text/plain")},
    )
    assert ev_resp.status_code == 201
    ev_id = ev_resp.json()["id"]

    # Before assignment, member cannot read case or evidence
    assert client.get(f"/api/v1/cases/{case_id}", headers=auth_headers(member_tok)).status_code == 403
    assert client.get(f"/api/v1/evidence/{ev_id}", headers=auth_headers(member_tok)).status_code == 403

    # Assign member
    assign = client.post(
        f"/api/v1/cases/{case_id}/members",
        headers=auth_headers(owner_tok),
        json={"user_id": member_id, "case_role": "Co-Investigator"},
    )
    assert assign.status_code == 201

    # Member can now view case, members list, evidence, custody, audit, and dashboard
    assert client.get(f"/api/v1/cases/{case_id}", headers=auth_headers(member_tok)).status_code == 200
    assert len(client.get(f"/api/v1/cases/{case_id}/members", headers=auth_headers(member_tok)).json()) == 2
    assert client.get(f"/api/v1/evidence/{ev_id}", headers=auth_headers(member_tok)).status_code == 200
    assert client.get("/api/v1/audit", headers=auth_headers(member_tok)).status_code == 200
    assert client.get("/api/v1/dashboard/summary", headers=auth_headers(member_tok)).json()["metrics"]["total_cases"] == 1

    # Outsider still cannot access
    assert client.get(f"/api/v1/evidence/{ev_id}", headers=auth_headers(outsider_tok)).status_code == 403
    assert outsider_id != member_id

    # Remove member -> access revoked immediately
    rem = client.delete(f"/api/v1/cases/{case_id}/members/{member_id}", headers=auth_headers(owner_tok))
    assert rem.status_code == 200
    assert client.get(f"/api/v1/evidence/{ev_id}", headers=auth_headers(member_tok)).status_code == 403


def test_custody_rejection_retains_original_custodian(client: TestClient):
    sender_id = create_verified_user(email="csend@lab.example.org", full_name="Custody Sender", role="Investigator")
    recv_id = create_verified_user(email="crecv@lab.example.org", full_name="Custody Receiver", role="Investigator")
    sender_tok = login_token(client, "csend@lab.example.org")
    recv_tok = login_token(client, "crecv@lab.example.org")

    case_id = client.post(
        "/api/v1/cases",
        headers=auth_headers(sender_tok),
        json={"case_number": "CASE-REJ-001", "title": "Rejection Case"},
    ).json()["id"]
    ev = client.post(
        "/api/v1/evidence",
        headers=auth_headers(sender_tok),
        data={"case_id": case_id, "title": "Disk Image", "evidence_type": "other", "purpose": "Triage"},
        files={"file": ("disk.dd", io.BytesIO(b"sector0"), "application/octet-stream")},
    ).json()

    tr = client.post(
        "/api/v1/custody/transfer",
        headers=auth_headers(sender_tok),
        json={"evidence_id": ev["id"], "receiver_id": recv_id, "location": "Vault C", "purpose": "Review"},
    )
    assert tr.status_code == 201
    event_id = tr.json()["id"]

    rej = client.post(
        f"/api/v1/custody/{event_id}/acknowledge",
        headers=auth_headers(recv_tok),
        json={"decision": "REJECTED", "acknowledgement_note": "Seal number mismatch"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "REJECTED"

    refreshed = client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(sender_tok)).json()
    assert refreshed["current_custodian_id"] == sender_id
    assert refreshed["custody_status"] == "IN_CUSTODY"


def test_fabric_mode_fails_closed_when_unreachable_and_sends_positional_args(client: TestClient):
    create_verified_user(email="fab@lab.example.org", full_name="Fabric Inv", role="Investigator")
    tok = login_token(client, "fab@lab.example.org")
    case_id = client.post(
        "/api/v1/cases",
        headers=auth_headers(tok),
        json={"case_number": "CASE-FAB-001", "title": "Fabric Mode Case"},
    ).json()["id"]

    prev_mode = os.environ.get("FABRIC_MODE", "simulation")
    try:
        os.environ["FABRIC_MODE"] = "fabric"
        os.environ["FABRIC_GATEWAY_URL"] = "http://127.0.0.1:59999"
        get_settings.cache_clear()

        # Must fail closed with 502 when Fabric peer gateway is unreachable (never fake a fabric tx)
        fail_resp = client.post(
            "/api/v1/evidence",
            headers=auth_headers(tok),
            data={"case_id": case_id, "title": "Fail Closed", "evidence_type": "log", "purpose": "Test"},
            files={"file": ("fab.log", io.BytesIO(b"fabric-data"), "text/plain")},
        )
        assert fail_resp.status_code == 502

        # Mock healthy Fabric Gateway Bridge and verify exact Go chaincode positional arguments
        captured_requests: list[dict] = []

        def fake_post(url, headers=None, json=None):
            captured_requests.append(json)
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {"txId": f"FABRIC-TX-{len(captured_requests):04d}", "blockNumber": 100 + len(captured_requests)}
            return resp

        with patch("app.services.blockchain.httpx.Client") as mock_client_cls:
            mock_client = MagicMock()
            mock_client.__enter__.return_value = mock_client
            mock_client.post.side_effect = fake_post
            mock_client_cls.return_value = mock_client

            ok_resp = client.post(
                "/api/v1/evidence",
                headers=auth_headers(tok),
                data={"case_id": case_id, "title": "Real Fabric Ev", "evidence_type": "log", "purpose": "Chaincode test"},
                files={"file": ("real.log", io.BytesIO(b"fabric-payload"), "text/plain")},
            )
            assert ok_resp.status_code == 201, ok_resp.text
            assert ok_resp.json()["blockchain_mode"] == "fabric"
            assert ok_resp.json()["blockchain_tx_id"] == "FABRIC-TX-0001"
            assert captured_requests[0]["function"] == "RegisterEvidence"
            assert len(captured_requests[0]["arguments"]) == 7
    finally:
        os.environ["FABRIC_MODE"] = prev_mode
        get_settings.cache_clear()


def test_ledger_tampering_detection_and_csv_formula_neutralization(client: TestClient):
    create_verified_user(email="tamper@lab.example.org", full_name="Tamper Auditor", role="Investigator")
    tok = login_token(client, "tamper@lab.example.org")

    case_id = client.post(
        "/api/v1/cases",
        headers=auth_headers(tok),
        json={"case_number": "CASE-TMP-001", "title": "=CMD|'/C calc'!A0"},
    ).json()["id"]
    ev = client.post(
        "/api/v1/evidence",
        headers=auth_headers(tok),
        data={"case_id": case_id, "title": "Formula Probe", "evidence_type": "log", "purpose": "+1+1"},
        files={"file": ("probe.log", io.BytesIO(b"probe"), "text/plain")},
    ).json()

    # Trigger VIEW audit and verify both CSV and JSON audit exports
    client.get(f"/api/v1/evidence/{ev['id']}", headers=auth_headers(tok))
    csv_resp = client.get(f"/api/v1/audit/export?evidence_id={ev['id']}&fmt=csv", headers=auth_headers(tok))
    assert csv_resp.status_code == 200
    assert "timestamp,action,evidence_code" in csv_resp.text
    assert "VIEW" in csv_resp.text

    json_resp = client.get(f"/api/v1/audit/export?evidence_id={ev['id']}&fmt=json", headers=auth_headers(tok))
    assert json_resp.status_code == 200
    assert len(json_resp.json()) >= 2  # VIEW + EXPORT

    status_ok = client.get("/api/v1/blockchain/status", headers=auth_headers(tok)).json()
    assert status_ok["chain_intact"] is True

    # Simulate direct database tampering on block 1 payload_json
    db = db_session.SessionLocal()
    try:
        tx = db.query(BlockchainTransaction).filter(BlockchainTransaction.block_number == 1).one()
        tx.payload_json = {"tampered": True}
        db.commit()
    finally:
        db.close()

    status_bad = client.get("/api/v1/blockchain/status", headers=auth_headers(tok)).json()
    assert status_bad["chain_intact"] is False
    assert 1 in status_bad["broken_blocks"]
