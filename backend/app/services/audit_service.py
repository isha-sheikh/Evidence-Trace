"""Granular forensic access audit logging service (VIEW, DOWNLOAD, DERIVE, TRANSFER, EXPORT)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.rate_limit import get_client_ip
from app.db.models import AccessAuditLog
from app.services.blockchain import BlockchainService

AuditAction = Literal["VIEW", "DOWNLOAD", "DERIVE", "TRANSFER", "EXPORT"]


def record_access_audit(
    db: Session,
    *,
    evidence_id: str,
    user_id: str,
    action: AuditAction,
    request: Request | None = None,
    metadata: dict[str, Any] | None = None,
    record_on_chain: bool = True,
) -> AccessAuditLog:
    ip_addr = get_client_ip(request) if request else None
    ua = (request.headers.get("user-agent") or "")[:500] if request else None
    meta = metadata or {}
    audit_id = str(uuid.uuid4())

    tx_id: str | None = None
    tx_mode = "simulation"
    if record_on_chain:
        bc = BlockchainService()
        tx = bc.record_transaction(
            db,
            event_type="ACCESS_AUDIT",
            entity_type="evidence",
            entity_id=evidence_id,
            actor_id=user_id,
            payload={
                "audit_id": audit_id,
                "evidence_id": evidence_id,
                "user_id": user_id,
                "action": action,
                "metadata": meta,
            },
        )
        tx_id = tx.tx_id
        tx_mode = tx.mode

    log = AccessAuditLog(
        id=audit_id,
        evidence_id=evidence_id,
        user_id=user_id,
        action=action,
        ip_address=ip_addr,
        user_agent=ua,
        metadata_json=meta,
        blockchain_tx_id=tx_id,
        blockchain_mode=tx_mode,
    )
    db.add(log)
    db.flush()
    return log
