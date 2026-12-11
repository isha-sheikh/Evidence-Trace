"""Cryptographic Integrity Verification endpoints (SHA-256 comparison)."""

from __future__ import annotations

import hmac
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import authorized_evidence_ids_stmt, get_authorized_evidence, get_current_user
from app.core.rate_limit import limit_upload
from app.db.models import EvidenceItem, User, VerificationLog
from app.db.session import get_db
from app.schemas.schemas import VerificationResponse
from app.services.blockchain import BlockchainService
from app.services.storage import read_validated_upload

router = APIRouter(prefix="/verify", tags=["Integrity Verification"])


def _verify_to_response(db: Session, v: VerificationLog) -> VerificationResponse:
    ev = db.execute(select(EvidenceItem).where(EvidenceItem.id == v.evidence_id)).scalar_one_or_none()
    user = db.execute(select(User).where(User.id == v.verified_by_id)).scalar_one_or_none()
    label = "VERIFIED / MATCH" if v.result == "VERIFIED_MATCH" else "MISMATCH / POSSIBLE MODIFICATION"
    return VerificationResponse(
        id=v.id,
        evidence_id=v.evidence_id,
        evidence_code=ev.evidence_code if ev else None,
        evidence_title=ev.title if ev else None,
        verified_by_id=v.verified_by_id,
        verified_by_name=user.full_name if user else None,
        uploaded_filename=v.uploaded_filename,
        computed_sha256=v.computed_sha256,
        registered_sha256=v.registered_sha256,
        result=v.result,  # type: ignore[arg-type]
        verdict_label=label,
        notes=v.notes,
        blockchain_tx_id=v.blockchain_tx_id,
        blockchain_mode=v.blockchain_mode,
        created_at=v.created_at,
    )


@router.post("/{evidence_id}", response_model=VerificationResponse, dependencies=[Depends(limit_upload)])
async def verify_evidence_integrity(
    evidence_id: str,
    notes: str = Form(default="", max_length=1000),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VerificationResponse:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    safe_name, _ctype, _raw, computed_sha256 = await read_validated_upload(file)

    is_match = hmac.compare_digest(computed_sha256.lower(), ev.sha256_hash.lower())
    result = "VERIFIED_MATCH" if is_match else "MISMATCH_MODIFIED"

    verification_id = str(uuid.uuid4())
    tx = BlockchainService().record_transaction(
        db,
        event_type="INTEGRITY_VERIFIED",
        entity_type="verification",
        entity_id=verification_id,
        actor_id=current_user.id,
        payload={
            "verification_id": verification_id,
            "evidence_id": ev.id,
            "evidence_code": ev.evidence_code,
            "computed_sha256": computed_sha256,
            "registered_sha256": ev.sha256_hash,
            "result": result,
            "verified_by_id": current_user.id,
        },
    )

    log = VerificationLog(
        id=verification_id,
        evidence_id=ev.id,
        verified_by_id=current_user.id,
        uploaded_filename=safe_name,
        computed_sha256=computed_sha256,
        registered_sha256=ev.sha256_hash,
        result=result,
        notes=notes.strip(),
        blockchain_tx_id=tx.tx_id,
        blockchain_mode=tx.mode,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return _verify_to_response(db, log)


@router.get("/history", response_model=list[VerificationResponse])
def list_verification_history(
    evidence_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VerificationResponse]:
    stmt = select(VerificationLog)
    if evidence_id:
        _ = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
        stmt = stmt.where(VerificationLog.evidence_id == evidence_id)
    elif current_user.role not in ("Administrator", "Verifier"):
        auth_ev_ids = authorized_evidence_ids_stmt(current_user)
        stmt = stmt.where(
            or_(VerificationLog.verified_by_id == current_user.id, VerificationLog.evidence_id.in_(auth_ev_ids))
        )
    logs = db.execute(stmt.order_by(VerificationLog.created_at.desc())).scalars().all()
    return [_verify_to_response(db, v) for v in logs]
