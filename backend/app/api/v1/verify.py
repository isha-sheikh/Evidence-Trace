"""Cryptographic Integrity Verification endpoints (Uploaded File & Stored Vault SHA-256 comparison)."""

from __future__ import annotations

import hmac
import uuid
from datetime import datetime, timezone
from typing import Literal

from cryptography.exceptions import InvalidTag
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import authorized_evidence_ids_stmt, get_authorized_evidence, get_current_user
from app.core.permissions import CAN_READ_ALL_CASES, ROLE_ADMIN, normalize_role
from app.core.rate_limit import limit_upload
from app.core.security import compute_sha256_bytes
from app.core.time_utils import describe_timezone_label, format_report_timestamp, format_utc_iso
from app.db.models import EvidenceItem, ForensicCase, User, VerificationLog
from app.db.session import get_db
from app.schemas.schemas import TamperSimulationRequest, TamperSimulationResponse, VerificationResponse
from app.services.audit_service import create_notification, record_security_audit
from app.services.blockchain import BlockchainService
from app.services.pdf_report import DISCLAIMER_TEXT, ForensicPdfBuilder, PdfSection
from app.services.storage import EvidenceStorageService, read_validated_upload

router = APIRouter(prefix="/verify", tags=["Integrity Verification"])


def _verifies_to_responses(db: Session, logs: list[VerificationLog]) -> list[VerificationResponse]:
    if not logs:
        return []
    ev_ids = {v.evidence_id for v in logs}
    user_ids = {v.verified_by_id for v in logs}
    ev_by_id = {
        ev.id: ev
        for ev in db.execute(select(EvidenceItem).where(EvidenceItem.id.in_(ev_ids))).scalars().all()
    }
    users_by_id = {
        u.id: u
        for u in db.execute(select(User).where(User.id.in_(user_ids))).scalars().all()
    }
    out: list[VerificationResponse] = []
    for v in logs:
        ev = ev_by_id.get(v.evidence_id)
        user = users_by_id.get(v.verified_by_id)
        label = "VERIFIED / MATCH" if v.result == "VERIFIED_MATCH" else "MISMATCH / POSSIBLE MODIFICATION"
        out.append(
            VerificationResponse(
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
        )
    return out


def _verify_to_response(db: Session, v: VerificationLog) -> VerificationResponse:
    return _verifies_to_responses(db, [v])[0]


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
    if not is_match:
        case_row = db.execute(select(ForensicCase).where(ForensicCase.id == ev.case_id)).scalar_one_or_none()
        admins = db.execute(
            select(User).where(
                User.role == ROLE_ADMIN,
                User.is_active.is_(True),
                User.is_verified.is_(True),
                User.is_deleted.is_(False),
            )
        ).scalars().all()
        recipient_ids = {ev.current_custodian_id, current_user.id, *(adm.id for adm in admins)}
        if case_row:
            recipient_ids.add(case_row.owner_id)
        for uid in recipient_ids:
            create_notification(
                db,
                user_id=uid,
                title=f"Security Alert: Integrity Mismatch on {ev.evidence_code}",
                message=(
                    f"Verification run {verification_id[:8]} reported hash divergence for {ev.title} ({filename}). "
                    f"Registered baseline remains protected; review verification certificate."
                ),
                category="SECURITY",
                link_path=f"/verify?evidenceId={ev.id}",
                dedupe_key=f"verify:mismatch:{verification_id}:{uid}",
                source_entity_type="verification",
                source_entity_id=verification_id,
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


@router.post("/{evidence_id}/simulate-tamper", response_model=TamperSimulationResponse)
def simulate_tamper_detection(
    evidence_id: str,
    request: Request,
    payload: TamperSimulationRequest = Body(default_factory=TamperSimulationRequest),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TamperSimulationResponse:
    """
    Safe controlled demonstration on an isolated in-memory copy.
    Never modifies the registered original artifact or baseline SHA-256 hash.
    """
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    storage = EvidenceStorageService()
    try:
        isolated_copy = storage.retrieve_decrypted(
            ev.minio_bucket,
            ev.minio_object_key,
            ev.encryption_iv_b64,
            ev.case_id,
            ev.evidence_code,
        )
    except (InvalidTag, HTTPException) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot execute controlled simulation because the stored evidence object is missing or failed decryption.",
        ) from exc

    pre_check_sha256 = compute_sha256_bytes(isolated_copy)
    if not hmac.compare_digest(pre_check_sha256.lower(), ev.sha256_hash.lower()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stored file baseline already differs from registered SHA-256; resolve integrity check before running simulation.",
        )

    # Modify ONLY an isolated copy in memory
    mutated = bytearray(isolated_copy)
    if payload.mutation_mode == "flip_byte" and len(mutated) > 0:
        mutated[0] ^= 0x01
    else:
        mutated.extend(b"\n[EVIDENCETRACE-CONTROLLED-SIMULATION-COPY]")
    simulated_modified_sha256 = compute_sha256_bytes(bytes(mutated))

    # Post-simulation re-read confirms stored original remains 100% untouched
    post_original = storage.retrieve_decrypted(
        ev.minio_bucket,
        ev.minio_object_key,
        ev.encryption_iv_b64,
        ev.case_id,
        ev.evidence_code,
    )
    post_check_sha256 = compute_sha256_bytes(post_original)
    original_unchanged = hmac.compare_digest(post_check_sha256.lower(), ev.sha256_hash.lower())
    mismatch_detected = not hmac.compare_digest(ev.sha256_hash.lower(), simulated_modified_sha256.lower())

    simulation_id = f"SIM-{uuid.uuid4().hex[:12].upper()}"
    now = datetime.now(timezone.utc)
    tx = BlockchainService().record_transaction(
        db,
        event_type="TAMPER_SIMULATION",
        entity_type="evidence",
        entity_id=ev.id,
        actor_id=current_user.id,
        payload={
            "simulation_id": simulation_id,
            "is_simulation": True,
            "evidence_id": ev.id,
            "evidence_code": ev.evidence_code,
            "mutation_mode": payload.mutation_mode,
            "registered_sha256": ev.sha256_hash,
            "simulated_modified_sha256": simulated_modified_sha256,
            "original_unchanged": original_unchanged,
            "performed_by_id": current_user.id,
        },
    )
    record_security_audit(
        db,
        event_type="TAMPER_SIMULATION",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="evidence",
        entity_id=ev.id,
        outcome="SUCCESS",
        request=request,
        details={
            "simulation_id": simulation_id,
            "is_simulation": True,
            "label": "CONTROLLED SIMULATION (NOT REAL-WORLD TAMPERING)",
            "evidence_code": ev.evidence_code,
            "mutation_mode": payload.mutation_mode,
            "registered_sha256": ev.sha256_hash,
            "simulated_modified_sha256": simulated_modified_sha256,
            "original_unchanged": original_unchanged,
            "notes": payload.notes.strip(),
        },
        blockchain_tx_id=tx.tx_id,
    )
    create_notification(
        db,
        user_id=current_user.id,
        title=f"[SIMULATION] Integrity Mismatch Drill ({ev.evidence_code})",
        message=(
            f"Controlled tamper simulation {simulation_id} mutated an isolated copy via '{payload.mutation_mode}', "
            f"detected SHA-256 divergence ({simulated_modified_sha256[:12]}...), and confirmed the registered artifact remains unchanged."
        ),
        category="SECURITY",
        link_path=f"/verify?evidenceId={ev.id}",
        dedupe_key=f"tamper:sim:{simulation_id}:{current_user.id}",
        source_entity_type="evidence",
        source_entity_id=ev.id,
    )
    db.commit()

    return TamperSimulationResponse(
        simulation_id=simulation_id,
        is_simulation=True,
        label="CONTROLLED SIMULATION — NOT REAL-WORLD TAMPERING",
        evidence_id=ev.id,
        evidence_code=ev.evidence_code,
        evidence_title=ev.title,
        mutation_mode=payload.mutation_mode,
        registered_sha256=ev.sha256_hash,
        pre_check_original_sha256=pre_check_sha256,
        simulated_modified_sha256=simulated_modified_sha256,
        post_check_original_sha256=post_check_sha256,
        original_unchanged=original_unchanged,
        mismatch_detected=mismatch_detected,
        integrity_verdict="MISMATCH DETECTED ON ISOLATED COPY (SIMULATION)",
        blockchain_tx_id=tx.tx_id,
        blockchain_mode=tx.mode,
        notification_created=True,
        performed_by_id=current_user.id,
        performed_by_name=current_user.full_name,
        created_at=now,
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
    elif normalize_role(current_user.role) not in CAN_READ_ALL_CASES:
        auth_ev_ids = authorized_evidence_ids_stmt(current_user)
        stmt = stmt.where(
            or_(VerificationLog.verified_by_id == current_user.id, VerificationLog.evidence_id.in_(auth_ev_ids))
        )
    logs = db.execute(stmt.order_by(VerificationLog.created_at.desc())).scalars().all()
    return _verifies_to_responses(db, logs)


@router.get("/{verification_id}/report")
def get_verification_report(
    verification_id: str,
    fmt: Literal["json", "pdf"] = Query(default="json"),
    tz: str | None = Query(default=None),
    utc_offset_minutes: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    log = db.execute(select(VerificationLog).where(VerificationLog.id == verification_id)).scalar_one_or_none()
    if log is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification record not found.")
    ev = get_authorized_evidence(db, log.evidence_id, current_user, require_modify=False)
    resp = _verify_to_response(db, log)
    if fmt == "json":
        return resp.model_dump(mode="json")

    case = db.execute(select(ForensicCase).where(ForensicCase.id == ev.case_id)).scalar_one_or_none()
    now_utc = datetime.now(timezone.utc)
    tz_label = describe_timezone_label(tz, utc_offset_minutes, at_instant=now_utc)
    report_id = f"VER-{now_utc.strftime('%Y%m%d')}-{log.id[:8].upper()}"
    builder = ForensicPdfBuilder(
        report_id=report_id,
        title="INTEGRITY VERIFICATION CERTIFICATE",
        subtitle=f"{ev.evidence_code} - {resp.verdict_label}",
        generated_at=format_report_timestamp(now_utc, tz, utc_offset_minutes),
        generated_by=f"{current_user.full_name} ({current_user.email})",
        timezone_label=tz_label,
    )
    builder.add_section(
        PdfSection(
            heading="1. Verification Result & Hash Comparison",
            kv_rows=[
                ("Verification ID", log.id),
                ("Case Reference", f"{case.case_number} - {case.title}" if case else ev.case_id),
                ("Evidence Code", f"{ev.evidence_code} (Gen {ev.generation}) - {ev.title}"),
                ("Compared File", log.uploaded_filename),
                ("Verdict", resp.verdict_label),
                ("Computed SHA-256", log.computed_sha256),
                ("Registered SHA-256", log.registered_sha256),
                ("Verifier", resp.verified_by_name or log.verified_by_id),
                ("Verified At", format_report_timestamp(log.created_at, tz, utc_offset_minutes)),
                ("Verified At (UTC)", format_utc_iso(log.created_at) or "-"),
                ("Ledger TX Ref", f"{log.blockchain_tx_id or 'None'} ({log.blockchain_mode})"),
                ("Notes", log.notes or "-"),
            ],
        )
    )
    builder.add_disclaimer_box(DISCLAIMER_TEXT)
    return Response(
        content=builder.build_bytes(),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{ev.evidence_code}-verification-{log.id[:8]}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "X-Report-Id": report_id,
        },
    )
