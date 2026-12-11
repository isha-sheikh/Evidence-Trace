"""Cryptographic Integrity Verification endpoints (Uploaded File & Stored Vault SHA-256 comparison)."""

from __future__ import annotations

import hmac
import uuid

from cryptography.exceptions import InvalidTag
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import authorized_evidence_ids_stmt, get_authorized_evidence, get_current_user
from app.core.rate_limit import limit_upload
from app.core.security import compute_sha256_bytes
from app.db.models import EvidenceItem, User, VerificationLog
from app.db.session import get_db
from app.schemas.schemas import VerificationResponse
from app.services.audit_service import record_security_audit
from app.services.blockchain import BlockchainService
from app.services.storage import EvidenceStorageService, read_validated_upload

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


def _record_verification(
    db: Session,
    *,
    ev: EvidenceItem,
    current_user: User,
    filename: str,
    computed_sha256: str,
    notes: str,
    request: Request,
    mode_label: str,
) -> VerificationResponse:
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
        uploaded_filename=filename,
        computed_sha256=computed_sha256,
        registered_sha256=ev.sha256_hash,
        result=result,
        notes=notes.strip(),
        blockchain_tx_id=tx.tx_id,
        blockchain_mode=tx.mode,
    )
    db.add(log)
    record_security_audit(
        db,
        event_type=mode_label,
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="evidence",
        entity_id=ev.id,
        outcome="SUCCESS" if is_match else "FAILURE",
        request=request,
        details={
            "evidence_code": ev.evidence_code,
            "result": result,
            "computed_sha256": computed_sha256,
            "registered_sha256": ev.sha256_hash,
        },
        blockchain_tx_id=tx.tx_id,
    )
    db.commit()
    db.refresh(log)
    return _verify_to_response(db, log)


@router.post("/{evidence_id}", response_model=VerificationResponse, dependencies=[Depends(limit_upload)])
async def verify_evidence_integrity(
    evidence_id: str,
    request: Request,
    notes: str = Form(default="", max_length=1000),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VerificationResponse:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    safe_name, _ctype, _raw, computed_sha256 = await read_validated_upload(file)
    return _record_verification(
        db,
        ev=ev,
        current_user=current_user,
        filename=safe_name,
        computed_sha256=computed_sha256,
        notes=notes,
        request=request,
        mode_label="VERIFY_UPLOAD",
    )


@router.post("/{evidence_id}/vault", response_model=VerificationResponse)
def verify_stored_vault_integrity(
    evidence_id: str,
    request: Request,
    notes: str = Form(default="Stored encrypted vault audit", max_length=1000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VerificationResponse:
    """Retrieve the encrypted off-chain file, decrypt with AES-256-GCM, recompute SHA-256, and compare."""
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    storage = EvidenceStorageService()
    try:
        plaintext = storage.retrieve_decrypted(
            ev.minio_bucket,
            ev.minio_object_key,
            ev.encryption_iv_b64,
            ev.case_id,
            ev.evidence_code,
        )
        computed_sha256 = compute_sha256_bytes(plaintext)
        effective_notes = notes.strip() or "Stored encrypted vault audit"
    except InvalidTag:
        # AES-GCM authentication tag failure proves ciphertext tampering or key mismatch
        computed_sha256 = "0" * 64
        effective_notes = f"AES-256-GCM authentication tag mismatch (ciphertext tampered). {notes}".strip()
    except HTTPException as exc:
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            computed_sha256 = "0" * 64
            effective_notes = f"Encrypted object missing from storage vault. {notes}".strip()
        else:
            raise

    return _record_verification(
        db,
        ev=ev,
        current_user=current_user,
        filename=f"[vault] {ev.original_filename}",
        computed_sha256=computed_sha256,
        notes=effective_notes,
        request=request,
        mode_label="VERIFY_VAULT",
    )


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


@router.get("/{verification_id}/report")
def get_verification_report(
    verification_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    log = db.execute(select(VerificationLog).where(VerificationLog.id == verification_id)).scalar_one_or_none()
    if log is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification record not found.")
    _ = get_authorized_evidence(db, log.evidence_id, current_user, require_modify=False)
    return _verify_to_response(db, log).model_dump(mode="json")
