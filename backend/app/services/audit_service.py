"""Granular forensic access audit logging, security audit logging, and notification helpers."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.rate_limit import get_client_ip
from app.db.models import AccessAuditLog, Notification, SecurityAuditLog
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


def record_security_audit(
    db: Session,
    *,
    event_type: str,
    actor_email: str,
    user_id: str | None = None,
    entity_type: str = "system",
    entity_id: str | None = None,
    outcome: Literal["SUCCESS", "FAILURE", "DENIED"] = "SUCCESS",
    request: Request | None = None,
    details: dict[str, Any] | None = None,
    blockchain_tx_id: str | None = None,
) -> SecurityAuditLog:
    ip_addr = get_client_ip(request) if request else None
    ua = (request.headers.get("user-agent") or "")[:500] if request else None
    entry = SecurityAuditLog(
        user_id=user_id,
        actor_email=actor_email[:255],
        event_type=event_type[:64],
        entity_type=entity_type[:64],
        entity_id=entity_id[:64] if entity_id else None,
        outcome=outcome,
        ip_address=ip_addr,
        user_agent=ua,
        details_json=details or {},
        blockchain_tx_id=blockchain_tx_id,
    )
    db.add(entry)
    db.flush()
    return entry


def create_notification(
    db: Session,
    *,
    user_id: str,
    title: str,
    message: str,
    category: str = "SYSTEM",
    link_path: str | None = None,
    dedupe_key: str | None = None,
    source_entity_type: str | None = None,
    source_entity_id: str | None = None,
) -> Notification:
    if dedupe_key:
        existing = (
            db.execute(
                select(Notification).where(
                    Notification.user_id == user_id,
                    Notification.dedupe_key == dedupe_key[:160],
                    Notification.is_read.is_(False),
                )
            )
            .scalars()
            .first()
        )
        if existing is not None:
            return existing

    notif = Notification(
        user_id=user_id,
        title=title[:200],
        message=message,
        category=category[:32],
        link_path=link_path[:255] if link_path else None,
        dedupe_key=dedupe_key[:160] if dedupe_key else None,
        source_entity_type=source_entity_type[:32] if source_entity_type else None,
        source_entity_id=source_entity_id[:64] if source_entity_id else None,
    )
    db.add(notif)
    db.flush()
    return notif


def resolve_workflow_notifications(
    db: Session,
    *,
    user_id: str | None,
    source_entity_type: str,
    source_entity_id: str,
) -> None:
    """Immediately mark workflow notifications read when the related decision completes."""
    stmt = (
        update(Notification)
        .where(
            Notification.source_entity_type == source_entity_type,
            Notification.source_entity_id == source_entity_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )
    if user_id is not None:
        stmt = stmt.where(Notification.user_id == user_id)
    db.execute(stmt)
