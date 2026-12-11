"""Hyperledger Fabric integration & explicit cryptographic development simulation."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import logger
from app.core.security import sign_ledger_payload
from app.db.models import BlockchainTransaction


class BlockchainService:
    """
    Records provenance, lineage, custody, verification, and audit events on Hyperledger Fabric
    when FABRIC_MODE=fabric, or records cryptographically hash-chained development-simulation
    transactions when FABRIC_MODE=simulation (explicitly tagged as mode='simulation').
    """

    def record_transaction(
        self,
        db: Session,
        *,
        event_type: str,
        entity_type: str,
        entity_id: str,
        actor_id: str,
        payload: dict[str, Any],
    ) -> BlockchainTransaction:
        settings = get_settings()
        canonical_payload = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        payload_hash = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()

        last_tx = db.execute(
            select(BlockchainTransaction).order_by(BlockchainTransaction.block_number.desc()).limit(1)
        ).scalar_one_or_none()
        previous_tx_hash = last_tx.payload_hash if last_tx else ("0" * 64)
        next_block = (last_tx.block_number + 1) if last_tx else 1

        if settings.FABRIC_MODE == "fabric":
            tx_id, block_number = self._submit_to_fabric_gateway(
                event_type=event_type,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_id=actor_id,
                payload_hash=payload_hash,
                payload=payload,
                fallback_block=next_block,
            )
            mode = "fabric"
        else:
            tx_id = f"SIM-TX-{uuid.uuid4().hex[:20].upper()}"
            block_number = next_block
            mode = "simulation"

        signature = sign_ledger_payload(payload_hash, previous_tx_hash, tx_id)

        tx = BlockchainTransaction(
            tx_id=tx_id,
            block_number=block_number,
            previous_tx_hash=previous_tx_hash,
            payload_hash=payload_hash,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            actor_id=actor_id,
            channel_name=settings.FABRIC_CHANNEL_NAME,
            chaincode_name=settings.FABRIC_CHAINCODE_NAME,
            mode=mode,
            payload_json=payload,
            signature=signature,
            created_at=datetime.now(timezone.utc),
        )
        db.add(tx)
        db.flush()
        return tx

    def _submit_to_fabric_gateway(
        self,
        *,
        event_type: str,
        entity_type: str,
        entity_id: str,
        actor_id: str,
        payload_hash: str,
        payload: dict[str, Any],
        fallback_block: int,
    ) -> tuple[str, int]:
        settings = get_settings()
        headers = {"Content-Type": "application/json"}
        if settings.FABRIC_GATEWAY_API_KEY:
            headers["X-Gateway-Key"] = settings.FABRIC_GATEWAY_API_KEY
        fn_name = self._map_chaincode_fn(event_type)
        chaincode_args = self._build_chaincode_args(event_type, entity_id, actor_id, payload)
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    f"{settings.FABRIC_GATEWAY_URL.rstrip('/')}/api/fabric/invoke",
                    headers=headers,
                    json={
                        "channel": settings.FABRIC_CHANNEL_NAME,
                        "chaincode": settings.FABRIC_CHAINCODE_NAME,
                        "mspId": settings.FABRIC_MSP_ID,
                        "function": fn_name,
                        "arguments": chaincode_args,
                        "meta": {
                            "eventType": event_type,
                            "entityType": entity_type,
                            "entityId": entity_id,
                            "actorId": actor_id,
                            "payloadHash": payload_hash,
                        },
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                return data["txId"], int(data.get("blockNumber", fallback_block))
        except Exception as exc:
            logger.error("Hyperledger Fabric gateway invocation failed: %s", str(exc))
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Hyperledger Fabric network unavailable while FABRIC_MODE=fabric.",
            ) from exc

    @staticmethod
    def _build_chaincode_args(
        event_type: str,
        entity_id: str,
        actor_id: str,
        payload: dict[str, Any],
    ) -> list[str]:
        if event_type == "EVIDENCE_REGISTERED":
            return [
                str(payload.get("evidence_id", entity_id)),
                str(payload.get("evidence_code", "")),
                str(payload.get("case_id", "")),
                str(payload.get("sha256_hash", "")),
                str(payload.get("evidence_type", "")),
                str(payload.get("purpose", "")),
                str(payload.get("registered_by", actor_id)),
            ]
        if event_type == "DERIVATIVE_LINKED":
            return [
                str(payload.get("parent_evidence_id", "")),
                str(payload.get("child_evidence_id", entity_id)),
                str(payload.get("parent_hash", "")),
                str(payload.get("child_hash", "")),
                str(payload.get("operation", "")),
                str(payload.get("user_id", actor_id)),
            ]
        if event_type == "CUSTODY_INITIATED":
            return [
                str(payload.get("custody_event_id", entity_id)),
                str(payload.get("evidence_id", "")),
                str(payload.get("sender_id", actor_id)),
                str(payload.get("receiver_id", "")),
                str(payload.get("location", "")),
                str(payload.get("purpose", "")),
            ]
        if event_type in ("CUSTODY_ACKNOWLEDGED", "CUSTODY_REJECTED"):
            return [
                str(payload.get("custody_event_id", entity_id)),
                str(payload.get("decision", "")),
            ]
        if event_type == "INTEGRITY_VERIFIED":
            return [
                str(payload.get("verification_id", entity_id)),
                str(payload.get("evidence_id", "")),
                str(payload.get("computed_sha256", "")),
                str(payload.get("registered_sha256", "")),
                str(payload.get("result", "")),
                str(payload.get("verified_by_id", actor_id)),
            ]
        # ACCESS_AUDIT or fallback
        return [
            str(payload.get("audit_id", entity_id)),
            str(payload.get("evidence_id", entity_id)),
            str(payload.get("user_id", actor_id)),
            str(payload.get("action", event_type)),
            json.dumps(payload.get("metadata", {}), sort_keys=True, separators=(",", ":"), default=str),
        ]

    @staticmethod
    def _map_chaincode_fn(event_type: str) -> str:
        mapping = {
            "EVIDENCE_REGISTERED": "RegisterEvidence",
            "DERIVATIVE_LINKED": "RegisterDerivative",
            "CUSTODY_INITIATED": "RecordCustodyTransfer",
            "CUSTODY_ACKNOWLEDGED": "AcknowledgeCustodyTransfer",
            "CUSTODY_REJECTED": "AcknowledgeCustodyTransfer",
            "ACCESS_AUDIT": "RecordAccessAudit",
            "INTEGRITY_VERIFIED": "RecordVerification",
            "CASE_CLOSED": "RecordAccessAudit",
            "EVIDENCE_HOLD_UPDATED": "RecordAccessAudit",
            "EVIDENCE_DISPOSITION": "RecordAccessAudit",
        }
        return mapping.get(event_type, "RecordAccessAudit")

    def probe_fabric_gateway(self) -> dict[str, Any]:
        settings = get_settings()
        if settings.FABRIC_MODE != "fabric":
            return {"configured_mode": "simulation", "gateway_reachable": False, "detail": "Simulation mode active"}
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.get(f"{settings.FABRIC_GATEWAY_URL.rstrip('/')}/health")
                resp.raise_for_status()
                return {"configured_mode": "fabric", "gateway_reachable": True, "gateway": resp.json()}
        except Exception as exc:
            return {
                "configured_mode": "fabric",
                "gateway_reachable": False,
                "error": f"Fabric gateway unreachable ({type(exc).__name__})",
            }

    def evaluate_evidence_on_fabric(self, evidence_id: str) -> dict[str, Any]:
        settings = get_settings()
        if settings.FABRIC_MODE != "fabric":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Live Fabric evaluation requires FABRIC_MODE=fabric.",
            )
        headers = {"Content-Type": "application/json"}
        if settings.FABRIC_GATEWAY_API_KEY:
            headers["X-Gateway-Key"] = settings.FABRIC_GATEWAY_API_KEY
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    f"{settings.FABRIC_GATEWAY_URL.rstrip('/')}/api/fabric/evaluate",
                    headers=headers,
                    json={
                        "channel": settings.FABRIC_CHANNEL_NAME,
                        "chaincode": settings.FABRIC_CHAINCODE_NAME,
                        "mspId": settings.FABRIC_MSP_ID,
                        "function": "ReadEvidence",
                        "arguments": [evidence_id],
                    },
                )
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            logger.error("Fabric evaluateTransaction failed: %s", str(exc))
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Hyperledger Fabric gateway evaluation failed.",
            ) from exc

    @staticmethod
    def verify_ledger_chain(db: Session) -> dict[str, Any]:
        txs = db.execute(
            select(BlockchainTransaction).order_by(BlockchainTransaction.block_number.asc())
        ).scalars().all()
        expected_prev = "0" * 64
        broken_blocks: list[int] = []
        for tx in txs:
            canonical = json.dumps(tx.payload_json, sort_keys=True, separators=(",", ":"), default=str)
            computed_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            expected_sig = sign_ledger_payload(tx.payload_hash, tx.previous_tx_hash, tx.tx_id)
            if tx.previous_tx_hash != expected_prev or tx.payload_hash != computed_hash or tx.signature != expected_sig:
                broken_blocks.append(tx.block_number)
            expected_prev = tx.payload_hash

        fabric_count = db.execute(
            select(func.count(BlockchainTransaction.id)).where(BlockchainTransaction.mode == "fabric")
        ).scalar_one()
        sim_count = db.execute(
            select(func.count(BlockchainTransaction.id)).where(BlockchainTransaction.mode == "simulation")
        ).scalar_one()

        return {
            "total_transactions": len(txs),
            "fabric_transactions": fabric_count,
            "simulation_transactions": sim_count,
            "chain_intact": len(broken_blocks) == 0,
            "broken_blocks": broken_blocks,
        }
