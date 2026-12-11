"""Evidence Registration, Vault Search/Sorting, Encrypted Download, Retention/Hold, Provenance Export & Lineage."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response as FastAPIResponse, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import (
    authorized_evidence_ids_stmt,
    get_authorized_case,
    get_authorized_evidence,
    get_current_user,
    require_roles,
)
from app.core.rate_limit import limit_upload
from app.core.security import compute_sha256_bytes
from app.db.models import (
    CustodyEvent,
    EvidenceItem,
    EvidenceLineage,
    ForensicCase,
    User,
    VerificationLog,
)
from app.db.session import get_db
from app.schemas.schemas import (
    EvidenceDispositionRequest,
    EvidenceHoldRequest,
    EvidenceResponse,
    EvidenceUpdateRequest,
    LineageEdgeResponse,
    LineageGraphResponse,
)
from app.services.audit_service import record_access_audit, record_security_audit
from app.services.blockchain import BlockchainService
from app.services.storage import EvidenceStorageService, read_validated_upload

router = APIRouter(tags=["Evidence & Lineage"])

VALID_EVIDENCE_TYPES = {
    "image", "video", "document", "email", "log", "mobile_extraction", "chat_record", "other"
}


def _evidence_to_response(db: Session, ev: EvidenceItem) -> EvidenceResponse:
    case = db.execute(select(ForensicCase).where(ForensicCase.id == ev.case_id)).scalar_one_or_none()
    custodian = db.execute(select(User).where(User.id == ev.current_custodian_id)).scalar_one_or_none()
    registrar = db.execute(select(User).where(User.id == ev.registered_by_id)).scalar_one_or_none()
    return EvidenceResponse(
        id=ev.id,
        evidence_code=ev.evidence_code,
        case_id=ev.case_id,
        case_number=case.case_number if case else None,
        parent_evidence_id=ev.parent_evidence_id,
        root_evidence_id=ev.root_evidence_id,
        generation=ev.generation,
        title=ev.title,
        description=ev.description,
        evidence_type=ev.evidence_type,
        original_filename=ev.original_filename,
        mime_type=ev.mime_type,
        file_size_bytes=ev.file_size_bytes,
        sha256_hash=ev.sha256_hash,
        encryption_alg=ev.encryption_alg,
        purpose=ev.purpose,
        derivation_operation=ev.derivation_operation,
        storage_location=ev.storage_location,
        legal_hold=ev.legal_hold,
        legal_hold_reason=ev.legal_hold_reason,
        retention_until=ev.retention_until,
        disposition_status=ev.disposition_status,
        disposition_notes=ev.disposition_notes,
        archived_at=ev.archived_at,
        custody_status=ev.custody_status,
        current_custodian_id=ev.current_custodian_id,
        current_custodian_name=custodian.full_name if custodian else None,
        registered_by_id=ev.registered_by_id,
        registered_by_name=registrar.full_name if registrar else None,
        blockchain_tx_id=ev.blockchain_tx_id,
        blockchain_mode=ev.blockchain_mode,
        created_at=ev.created_at,
    )


def _edge_to_response(db: Session, edge: EvidenceLineage) -> LineageEdgeResponse:
    actor = db.execute(select(User).where(User.id == edge.performed_by_id)).scalar_one_or_none()
    return LineageEdgeResponse(
        id=edge.id,
        parent_evidence_id=edge.parent_evidence_id,
        child_evidence_id=edge.child_evidence_id,
        parent_hash=edge.parent_hash,
        child_hash=edge.child_hash,
        operation=edge.operation,
        tool_name=edge.tool_name,
        tool_version=edge.tool_version,
        notes=edge.notes,
        performed_by_id=edge.performed_by_id,
        performed_by_name=actor.full_name if actor else None,
        blockchain_tx_id=edge.blockchain_tx_id,
        blockchain_mode=edge.blockchain_mode,
        created_at=edge.created_at,
    )


def _authorized_evidence_query(user: User):
    if user.role in ("Administrator", "Verifier"):
        return select(EvidenceItem)
    return select(EvidenceItem).where(EvidenceItem.id.in_(authorized_evidence_ids_stmt(user)))


@router.get("/evidence", response_model=list[EvidenceResponse])
def list_evidence(
    response: FastAPIResponse,
    case_id: str | None = Query(default=None),
    evidence_type: str | None = Query(default=None),
    classification: str | None = Query(default=None),  # original | derivative
    custody_status: str | None = Query(default=None),
    disposition_status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[EvidenceResponse]:
    stmt = _authorized_evidence_query(current_user)
    if case_id:
        stmt = stmt.where(EvidenceItem.case_id == case_id)
    if evidence_type:
        stmt = stmt.where(EvidenceItem.evidence_type == evidence_type)
    if classification == "original":
        stmt = stmt.where(EvidenceItem.generation == 0)
    elif classification == "derivative":
        stmt = stmt.where(EvidenceItem.generation > 0)
    if custody_status:
        stmt = stmt.where(EvidenceItem.custody_status == custody_status)
    if disposition_status:
        stmt = stmt.where(EvidenceItem.disposition_status == disposition_status)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                EvidenceItem.title.ilike(term),
                EvidenceItem.evidence_code.ilike(term),
                EvidenceItem.sha256_hash.ilike(term),
                EvidenceItem.original_filename.ilike(term),
                EvidenceItem.storage_location.ilike(term),
            )
        )

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    response.headers["X-Total-Count"] = str(total)

    sort_col_map = {
        "created_at": EvidenceItem.created_at,
        "title": EvidenceItem.title,
        "evidence_code": EvidenceItem.evidence_code,
        "generation": EvidenceItem.generation,
        "file_size_bytes": EvidenceItem.file_size_bytes,
    }
    col = sort_col_map.get(sort_by, EvidenceItem.created_at)
    order_expr = col.asc() if sort_dir.lower() == "asc" else col.desc()

    items = db.execute(stmt.order_by(order_expr).offset(offset).limit(limit)).scalars().all()
    return [_evidence_to_response(db, item) for item in items]


@router.post(
    "/evidence",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_upload)],
)
async def register_evidence(
    request: Request,
    case_id: str = Form(..., min_length=36, max_length=36),
    title: str = Form(..., min_length=2, max_length=255),
    evidence_type: str = Form(...),
    purpose: str = Form(..., min_length=2, max_length=2000),
    description: str = Form(default="", max_length=4000),
    storage_location: str = Form(default="Digital Vault", max_length=255),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    if evidence_type not in VALID_EVIDENCE_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid evidence_type.")

    case = get_authorized_case(db, case_id, current_user, require_write=True)
    if case.status == "CLOSED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot register new evidence in a closed case.")

    safe_name, content_type, raw_bytes, sha256_hex = await read_validated_upload(file)

    evidence_id = str(uuid.uuid4())
    date_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    evidence_code = f"EVD-{date_tag}-{uuid.uuid4().hex[:6].upper()}"

    storage = EvidenceStorageService()
    bucket, object_key, iv_b64 = storage.store_encrypted(case.id, evidence_code, safe_name, raw_bytes)

    try:
        tx = BlockchainService().record_transaction(
            db,
            event_type="EVIDENCE_REGISTERED",
            entity_type="evidence",
            entity_id=evidence_id,
            actor_id=current_user.id,
            payload={
                "evidence_id": evidence_id,
                "evidence_code": evidence_code,
                "case_id": case.id,
                "sha256_hash": sha256_hex,
                "evidence_type": evidence_type,
                "purpose": purpose.strip(),
                "registered_by": current_user.id,
            },
        )

        ev = EvidenceItem(
            id=evidence_id,
            evidence_code=evidence_code,
            case_id=case.id,
            parent_evidence_id=None,
            root_evidence_id=evidence_id,
            generation=0,
            title=title.strip(),
            description=description.strip(),
            evidence_type=evidence_type,
            original_filename=safe_name,
            mime_type=content_type,
            file_size_bytes=len(raw_bytes),
            sha256_hash=sha256_hex,
            minio_bucket=bucket,
            minio_object_key=object_key,
            encryption_alg="AES-256-GCM",
            encryption_iv_b64=iv_b64,
            purpose=purpose.strip(),
            storage_location=storage_location.strip() or "Digital Vault",
            custody_status="REGISTERED",
            current_custodian_id=current_user.id,
            registered_by_id=current_user.id,
            blockchain_tx_id=tx.tx_id,
            blockchain_mode=tx.mode,
        )
        db.add(ev)
        record_security_audit(
            db,
            event_type="EVIDENCE_REGISTERED",
            actor_email=current_user.email,
            user_id=current_user.id,
            entity_type="evidence",
            entity_id=evidence_id,
            request=request,
            details={"evidence_code": evidence_code, "sha256_hash": sha256_hex, "case_id": case.id},
            blockchain_tx_id=tx.tx_id,
        )
        db.commit()
        db.refresh(ev)
        return _evidence_to_response(db, ev)
    except Exception:
        db.rollback()
        storage.delete_object(bucket, object_key)
        raise


@router.get("/evidence/{evidence_id}", response_model=EvidenceResponse)
def get_evidence_detail(
    evidence_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    audit_log = record_access_audit(
        db,
        evidence_id=ev.id,
        user_id=current_user.id,
        action="VIEW",
        request=request,
        metadata={"evidence_code": ev.evidence_code, "sha256": ev.sha256_hash},
    )
    record_security_audit(
        db,
        event_type="EVIDENCE_VIEW",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="evidence",
        entity_id=ev.id,
        request=request,
        details={"evidence_code": ev.evidence_code},
        blockchain_tx_id=audit_log.blockchain_tx_id,
    )
    db.commit()
    return _evidence_to_response(db, ev)


@router.patch("/evidence/{evidence_id}", response_model=EvidenceResponse)
def update_evidence_metadata(
    evidence_id: str,
    payload: EvidenceUpdateRequest,
    request: Request,
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=True)
    if payload.title is not None:
        ev.title = payload.title.strip()
    if payload.description is not None:
        ev.description = payload.description.strip()
    if payload.purpose is not None:
        ev.purpose = payload.purpose.strip()
    if payload.storage_location is not None:
        ev.storage_location = payload.storage_location.strip()
    record_security_audit(
        db,
        event_type="EVIDENCE_METADATA_UPDATE",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="evidence",
        entity_id=ev.id,
        request=request,
        details={"evidence_code": ev.evidence_code, "storage_location": ev.storage_location},
    )
    db.commit()
    db.refresh(ev)
    return _evidence_to_response(db, ev)


@router.post("/evidence/{evidence_id}/hold", response_model=EvidenceResponse)
def set_evidence_legal_hold(
    evidence_id: str,
    payload: EvidenceHoldRequest,
    request: Request,
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=True)
    if not payload.legal_hold and ev.legal_hold and current_user.role != "Administrator":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an Administrator can directly release an active legal hold (or submit an approval request).",
        )
    ev.legal_hold = payload.legal_hold
    ev.legal_hold_reason = payload.legal_hold_reason.strip() if payload.legal_hold else None
    if payload.retention_until is not None:
        ev.retention_until = payload.retention_until
    if payload.legal_hold:
        ev.disposition_status = "LEGAL_HOLD"
    elif ev.disposition_status == "LEGAL_HOLD":
        ev.disposition_status = "ACTIVE"

    tx = BlockchainService().record_transaction(
        db,
        event_type="EVIDENCE_HOLD_UPDATED",
        entity_type="evidence",
        entity_id=ev.id,
        actor_id=current_user.id,
        payload={"evidence_id": ev.id, "legal_hold": ev.legal_hold, "reason": ev.legal_hold_reason or ""},
    )
    record_security_audit(
        db,
        event_type="EVIDENCE_HOLD",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="evidence",
        entity_id=ev.id,
        request=request,
        details={"legal_hold": ev.legal_hold, "reason": ev.legal_hold_reason},
        blockchain_tx_id=tx.tx_id,
    )
    db.commit()
    db.refresh(ev)
    return _evidence_to_response(db, ev)


@router.post("/evidence/{evidence_id}/disposition", response_model=EvidenceResponse)
def update_evidence_disposition(
    evidence_id: str,
    payload: EvidenceDispositionRequest,
    request: Request,
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=True)
    if ev.legal_hold and payload.disposition_status in ("ARCHIVED", "DISPOSED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Evidence is under active Legal Hold and cannot be archived or disposed.",
        )
    if payload.disposition_status == "DISPOSED" and current_user.role != "Administrator":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an Administrator can mark evidence as DISPOSED.",
        )
    if ev.custody_status == "PENDING_TRANSFER" and payload.disposition_status in ("ARCHIVED", "DISPOSED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Resolve pending custody transfer before archiving or disposing evidence.",
        )

    now = datetime.now(timezone.utc)
    ev.disposition_status = payload.disposition_status
    ev.disposition_notes = payload.disposition_notes.strip()
    if payload.disposition_status in ("ARCHIVED", "DISPOSED"):
        ev.archived_at = now
        ev.archived_by_id = current_user.id
        if payload.disposition_status == "ARCHIVED":
            ev.custody_status = "ARCHIVED"
    else:
        ev.custody_status = "IN_CUSTODY"

    tx = BlockchainService().record_transaction(
        db,
        event_type="EVIDENCE_DISPOSITION",
        entity_type="evidence",
        entity_id=ev.id,
        actor_id=current_user.id,
        payload={"evidence_id": ev.id, "disposition_status": ev.disposition_status, "notes": ev.disposition_notes},
    )
    record_security_audit(
        db,
        event_type="EVIDENCE_DISPOSITION",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="evidence",
        entity_id=ev.id,
        request=request,
        details={"disposition_status": ev.disposition_status},
        blockchain_tx_id=tx.tx_id,
    )
    db.commit()
    db.refresh(ev)
    return _evidence_to_response(db, ev)


@router.get("/evidence/{evidence_id}/label")
def get_evidence_label(
    evidence_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return deterministic barcode/QR label data and deterministic matrix SVG for physical evidence tagging."""
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    case = db.execute(select(ForensicCase).where(ForensicCase.id == ev.case_id)).scalar_one_or_none()
    return {
        "evidence_id": ev.id,
        "evidence_code": ev.evidence_code,
        "case_number": case.case_number if case else ev.case_id,
        "sha256_hash": ev.sha256_hash,
        "storage_location": ev.storage_location,
        "custody_status": ev.custody_status,
        "barcode_value": f"ET:{ev.evidence_code}:{ev.sha256_hash[:16]}",
        "qr_payload": f"evidencetrace://evidence/{ev.id}?code={ev.evidence_code}&sha256={ev.sha256_hash}",
    }


@router.delete("/evidence/{evidence_id}")
def delete_evidence(
    evidence_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=True)
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Forensic retention policy prohibits deleting registered evidence ({ev.evidence_code}).",
    )


@router.get("/evidence/{evidence_id}/download")
def download_evidence(
    evidence_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    storage = EvidenceStorageService()
    plaintext = storage.retrieve_decrypted(
        ev.minio_bucket,
        ev.minio_object_key,
        ev.encryption_iv_b64,
        ev.case_id,
        ev.evidence_code,
    )
    computed = compute_sha256_bytes(plaintext)
    integrity_ok = computed == ev.sha256_hash

    audit_log = record_access_audit(
        db,
        evidence_id=ev.id,
        user_id=current_user.id,
        action="DOWNLOAD",
        request=request,
        metadata={
            "evidence_code": ev.evidence_code,
            "filename": ev.original_filename,
            "integrity_at_download": integrity_ok,
        },
    )
    record_security_audit(
        db,
        event_type="EVIDENCE_DOWNLOAD",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="evidence",
        entity_id=ev.id,
        request=request,
        details={"evidence_code": ev.evidence_code, "integrity_at_download": integrity_ok},
        blockchain_tx_id=audit_log.blockchain_tx_id,
    )
    db.commit()

    return Response(
        content=plaintext,
        media_type=ev.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{ev.original_filename}"',
            "X-Content-Type-Options": "nosniff",
            "X-Evidence-SHA256": ev.sha256_hash,
            "X-Evidence-Integrity-Verified": "true" if integrity_ok else "false",
        },
    )


@router.get("/evidence/{evidence_id}/export")
def export_evidence_provenance(
    evidence_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    root_id = ev.root_evidence_id or ev.id
    nodes = db.execute(
        select(EvidenceItem)
        .where(or_(EvidenceItem.root_evidence_id == root_id, EvidenceItem.id == root_id))
        .order_by(EvidenceItem.generation.asc(), EvidenceItem.created_at.asc())
    ).scalars().all()
    node_ids = [n.id for n in nodes]
    edges = db.execute(
        select(EvidenceLineage).where(EvidenceLineage.child_evidence_id.in_(node_ids)).order_by(EvidenceLineage.created_at.asc())
    ).scalars().all()
    custody = db.execute(
        select(CustodyEvent).where(CustodyEvent.evidence_id == ev.id).order_by(CustodyEvent.created_at.asc())
    ).scalars().all()
    verifications = db.execute(
        select(VerificationLog).where(VerificationLog.evidence_id == ev.id).order_by(VerificationLog.created_at.desc())
    ).scalars().all()

    audit_log = record_access_audit(
        db,
        evidence_id=ev.id,
        user_id=current_user.id,
        action="EXPORT",
        request=request,
        metadata={"evidence_code": ev.evidence_code, "export_format": "json_forensic_bundle"},
    )
    record_security_audit(
        db,
        event_type="EVIDENCE_EXPORT",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="evidence",
        entity_id=ev.id,
        request=request,
        details={"evidence_code": ev.evidence_code},
        blockchain_tx_id=audit_log.blockchain_tx_id,
    )
    db.commit()

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "exported_by": current_user.email,
        "export_audit_tx_id": audit_log.blockchain_tx_id,
        "evidence": _evidence_to_response(db, ev).model_dump(mode="json"),
        "lineage": {
            "root_evidence_id": root_id,
            "nodes": [_evidence_to_response(db, n).model_dump(mode="json") for n in nodes],
            "edges": [_edge_to_response(db, e).model_dump(mode="json") for e in edges],
        },
        "custody_history": [
            {
                "id": c.id,
                "sender_id": c.sender_id,
                "receiver_id": c.receiver_id,
                "location": c.location,
                "purpose": c.purpose,
                "status": c.status,
                "acknowledged_at": c.acknowledged_at.isoformat() if c.acknowledged_at else None,
                "blockchain_tx_id": c.blockchain_tx_id,
                "created_at": c.created_at.isoformat(),
            }
            for c in custody
        ],
        "verification_history": [
            {
                "id": v.id,
                "computed_sha256": v.computed_sha256,
                "registered_sha256": v.registered_sha256,
                "result": v.result,
                "blockchain_tx_id": v.blockchain_tx_id,
                "created_at": v.created_at.isoformat(),
            }
            for v in verifications
        ],
    }


@router.post(
    "/evidence/{evidence_id}/derivatives",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_upload)],
)
async def register_derivative(
    evidence_id: str,
    request: Request,
    title: str = Form(..., min_length=2, max_length=255),
    evidence_type: str = Form(...),
    operation: str = Form(..., min_length=2, max_length=128),
    purpose: str = Form(..., min_length=2, max_length=2000),
    tool_name: str = Form(default="Forensic Workbench", max_length=128),
    tool_version: str = Form(default="1.0", max_length=64),
    storage_location: str = Form(default="Digital Vault", max_length=255),
    description: str = Form(default="", max_length=4000),
    notes: str = Form(default="", max_length=2000),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    if evidence_type not in VALID_EVIDENCE_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid evidence_type.")

    parent = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    if current_user.role != "Administrator":
        parent_case = get_authorized_case(db, parent.case_id, current_user, require_write=True)
    else:
        parent_case = db.execute(select(ForensicCase).where(ForensicCase.id == parent.case_id)).scalar_one()

    if parent_case.status == "CLOSED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot derive artifacts in a closed case.")
    if parent.disposition_status == "DISPOSED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot derive from disposed evidence.")

    safe_name, content_type, raw_bytes, child_sha256 = await read_validated_upload(file)
    root_id = parent.root_evidence_id or parent.id

    existing_desc_count = db.execute(
        select(func.count(EvidenceItem.id)).where(EvidenceItem.root_evidence_id == root_id)
    ).scalar_one()
    child_id = str(uuid.uuid4())
    if child_id == parent.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invalid self-referential lineage cycle.")

    child_code = f"{parent.evidence_code.split('-D')[0]}-D{existing_desc_count:02d}"
    if db.execute(select(EvidenceItem).where(EvidenceItem.evidence_code == child_code)).scalar_one_or_none():
        child_code = f"{child_code}-{uuid.uuid4().hex[:4].upper()}"

    storage = EvidenceStorageService()
    bucket, object_key, iv_b64 = storage.store_encrypted(parent.case_id, child_code, safe_name, raw_bytes)

    try:
        tx = BlockchainService().record_transaction(
            db,
            event_type="DERIVATIVE_LINKED",
            entity_type="lineage",
            entity_id=child_id,
            actor_id=current_user.id,
            payload={
                "parent_evidence_id": parent.id,
                "child_evidence_id": child_id,
                "parent_hash": parent.sha256_hash,
                "child_hash": child_sha256,
                "operation": operation.strip(),
                "tool_name": tool_name.strip() or "Forensic Workbench",
                "tool_version": tool_version.strip() or "1.0",
                "user_id": current_user.id,
            },
        )

        child = EvidenceItem(
            id=child_id,
            evidence_code=child_code,
            case_id=parent.case_id,
            parent_evidence_id=parent.id,
            root_evidence_id=root_id,
            generation=parent.generation + 1,
            title=title.strip(),
            description=description.strip(),
            evidence_type=evidence_type,
            original_filename=safe_name,
            mime_type=content_type,
            file_size_bytes=len(raw_bytes),
            sha256_hash=child_sha256,
            minio_bucket=bucket,
            minio_object_key=object_key,
            encryption_alg="AES-256-GCM",
            encryption_iv_b64=iv_b64,
            purpose=purpose.strip(),
            derivation_operation=operation.strip(),
            storage_location=storage_location.strip() or parent.storage_location,
            custody_status="REGISTERED",
            current_custodian_id=current_user.id,
            registered_by_id=current_user.id,
            blockchain_tx_id=tx.tx_id,
            blockchain_mode=tx.mode,
        )
        db.add(child)
        db.flush()

        edge = EvidenceLineage(
            parent_evidence_id=parent.id,
            child_evidence_id=child.id,
            parent_hash=parent.sha256_hash,
            child_hash=child.sha256_hash,
            operation=operation.strip(),
            tool_name=tool_name.strip() or "Forensic Workbench",
            tool_version=tool_version.strip() or "1.0",
            notes=notes.strip(),
            performed_by_id=current_user.id,
            blockchain_tx_id=tx.tx_id,
            blockchain_mode=tx.mode,
        )
        db.add(edge)

        record_access_audit(
            db,
            evidence_id=parent.id,
            user_id=current_user.id,
            action="DERIVE",
            request=request,
            metadata={
                "child_evidence_id": child.id,
                "child_evidence_code": child.evidence_code,
                "operation": operation.strip(),
                "tool_name": edge.tool_name,
                "tool_version": edge.tool_version,
                "parent_hash": parent.sha256_hash,
                "child_hash": child.sha256_hash,
            },
        )
        record_security_audit(
            db,
            event_type="EVIDENCE_DERIVE",
            actor_email=current_user.email,
            user_id=current_user.id,
            entity_type="evidence",
            entity_id=child.id,
            request=request,
            details={"parent_id": parent.id, "child_code": child.evidence_code, "operation": edge.operation},
            blockchain_tx_id=tx.tx_id,
        )
        db.commit()
        db.refresh(child)
        return _evidence_to_response(db, child)
    except Exception:
        db.rollback()
        storage.delete_object(bucket, object_key)
        raise


@router.get("/evidence/{evidence_id}/lineage", response_model=LineageGraphResponse)
def get_evidence_lineage_graph(
    evidence_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LineageGraphResponse:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    root_id = ev.root_evidence_id or ev.id
    nodes = db.execute(
        select(EvidenceItem)
        .where(or_(EvidenceItem.root_evidence_id == root_id, EvidenceItem.id == root_id))
        .order_by(EvidenceItem.generation.asc(), EvidenceItem.created_at.asc())
    ).scalars().all()
    node_ids = [n.id for n in nodes]
    edges = db.execute(
        select(EvidenceLineage).where(EvidenceLineage.child_evidence_id.in_(node_ids)).order_by(EvidenceLineage.created_at.asc())
    ).scalars().all()
    return LineageGraphResponse(
        root_evidence_id=root_id,
        nodes=[_evidence_to_response(db, n) for n in nodes],
        edges=[_edge_to_response(db, e) for e in edges],
    )


@router.get("/lineage", response_model=list[LineageEdgeResponse])
def list_lineage_edges(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[LineageEdgeResponse]:
    auth_ev_ids = _authorized_evidence_query(current_user).with_only_columns(EvidenceItem.id)
    edges = db.execute(
        select(EvidenceLineage)
        .where(EvidenceLineage.child_evidence_id.in_(auth_ev_ids))
        .order_by(EvidenceLineage.created_at.desc())
    ).scalars().all()
    return [_edge_to_response(db, e) for e in edges]
