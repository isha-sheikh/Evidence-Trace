"""Blockchain Audit History & Hyperledger Fabric status endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import authorized_evidence_ids_stmt, get_authorized_evidence, get_current_user
from app.core.config import get_settings
from app.core.permissions import CAN_READ_ALL_CASES, normalize_role
from app.db.models import BlockchainTransaction, CustodyEvent, User, VerificationLog
from app.db.session import get_db
from app.schemas.schemas import BlockchainTxResponse
from app.services.blockchain import BlockchainService

router = APIRouter(prefix="/blockchain", tags=["Blockchain Audit"])


def _txs_to_responses(db: Session, txs: list[BlockchainTransaction]) -> list[BlockchainTxResponse]:
    if not txs:
        return []
    actor_ids = {tx.actor_id for tx in txs}
    actors_by_id = {
        u.id: u
        for u in db.execute(select(User).where(User.id.in_(actor_ids))).scalars().all()
    }
    return [
        BlockchainTxResponse(
            id=tx.id,
            tx_id=tx.tx_id,
            block_number=tx.block_number,
            previous_tx_hash=tx.previous_tx_hash,
            payload_hash=tx.payload_hash,
            event_type=tx.event_type,
            entity_type=tx.entity_type,
            entity_id=tx.entity_id,
            actor_id=tx.actor_id,
            actor_name=actors_by_id[tx.actor_id].full_name if tx.actor_id in actors_by_id else None,
            channel_name=tx.channel_name,
            chaincode_name=tx.chaincode_name,
            mode=tx.mode,
            payload_json=tx.payload_json,
            signature=tx.signature,
            created_at=tx.created_at,
        )
        for tx in txs
    ]


def _tx_to_response(db: Session, tx: BlockchainTransaction) -> BlockchainTxResponse:
    return _txs_to_responses(db, [tx])[0]


@router.get("/status")
def blockchain_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    verification = BlockchainService.verify_ledger_chain(db)
    return {
        "configured_mode": settings.FABRIC_MODE,
        "is_live_fabric": settings.FABRIC_MODE == "fabric",
        "channel_name": settings.FABRIC_CHANNEL_NAME,
        "chaincode_name": settings.FABRIC_CHAINCODE_NAME,
        "msp_id": settings.FABRIC_MSP_ID,
        **verification,
    }


@router.get("/transactions", response_model=list[BlockchainTxResponse])
def list_blockchain_transactions(
    event_type: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BlockchainTxResponse]:
    stmt = select(BlockchainTransaction)
    if normalize_role(current_user.role) not in CAN_READ_ALL_CASES:
        auth_ev_ids = authorized_evidence_ids_stmt(current_user)
        auth_custody_ids = select(CustodyEvent.id).where(CustodyEvent.evidence_id.in_(auth_ev_ids))
        auth_verify_ids = select(VerificationLog.id).where(VerificationLog.evidence_id.in_(auth_ev_ids))
        stmt = stmt.where(
            or_(
                BlockchainTransaction.actor_id == current_user.id,
                BlockchainTransaction.entity_id.in_(auth_ev_ids),
                BlockchainTransaction.entity_id.in_(auth_custody_ids),
                BlockchainTransaction.entity_id.in_(auth_verify_ids),
            )
        )
    if event_type:
        stmt = stmt.where(BlockchainTransaction.event_type == event_type)
    if mode:
        stmt = stmt.where(BlockchainTransaction.mode == mode)
    if entity_id:
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            try:
                uuid.UUID(entity_id)
            except ValueError:
                return []
        stmt = stmt.where(BlockchainTransaction.entity_id == entity_id)

    txs = db.execute(stmt.order_by(BlockchainTransaction.block_number.desc()).limit(300)).scalars().all()
    return _txs_to_responses(db, txs)


@router.get("/fabric/health")
def fabric_gateway_health(current_user: User = Depends(get_current_user)) -> dict:
    return BlockchainService().probe_fabric_gateway()


@router.get("/fabric/evaluate/{evidence_id}")
def evaluate_evidence_on_fabric(
    evidence_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _ = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    return BlockchainService().evaluate_evidence_on_fabric(evidence_id)
