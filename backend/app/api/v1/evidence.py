"""Evidence Registration, Vault Search/Sorting, Encrypted Download, Retention/Hold, Provenance Export & Lineage."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal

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
from app.core.permissions import (
    CAN_ARCHIVE_EVIDENCE,
    CAN_DERIVE_EVIDENCE,
    CAN_DISPOSE_EVIDENCE,
    CAN_EDIT_EVIDENCE_META,
    CAN_PLACE_LEGAL_HOLD,
    CAN_READ_ALL_CASES,
    CAN_REGISTER_EVIDENCE,
    CAN_RELEASE_LEGAL_HOLD,
    ROLE_ADMIN,
    normalize_role,
)
from app.core.rate_limit import limit_upload
from app.core.security import compute_sha256_bytes
from app.core.time_utils import describe_timezone_label, format_report_timestamp, format_utc_iso
from app.db.models import (
    AccessAuditLog,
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
from app.services.pdf_report import DISCLAIMER_TEXT, ForensicPdfBuilder, PdfSection
from app.services.storage import EvidenceStorageService, read_validated_upload

router = APIRouter(tags=["Evidence & Lineage"])

VALID_EVIDENCE_TYPES = {
    "image", "video", "document", "email", "log", "mobile_extraction", "chat_record", "other"
}
VALID_CUSTODY_STATUSES = {
    "REGISTERED", "IN_CUSTODY", "PENDING_TRANSFER", "TRANSFERRED", "ARCHIVED"
}


def _is_valid_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except (ValueError, AttributeError):
        return False


def _evidence_items_to_responses(db: Session, items: list[EvidenceItem]) -> list[EvidenceResponse]:
    if not items:
        return []
    case_ids = {ev.case_id for ev in items}
    user_ids = {ev.current_custodian_id for ev in items} | {ev.registered_by_id for ev in items}
    cases_by_id = {
        c.id: c
        for c in db.execute(select(ForensicCase).where(ForensicCase.id.in_(case_ids))).scalars().all()
    }
    users_by_id = {
        u.id: u
        for u in db.execute(select(User).where(User.id.in_(user_ids))).scalars().all()
    }
    return [
        EvidenceResponse(
            id=ev.id,
            evidence_code=ev.evidence_code,
            case_id=ev.case_id,
            case_number=cases_by_id[ev.case_id].case_number if ev.case_id in cases_by_id else None,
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
            current_custodian_name=(
                users_by_id[ev.current_custodian_id].full_name
                if ev.current_custodian_id in users_by_id
                else None
            ),
            registered_by_id=ev.registered_by_id,
            registered_by_name=(
                users_by_id[ev.registered_by_id].full_name if ev.registered_by_id in users_by_id else None
            ),
            blockchain_tx_id=ev.blockchain_tx_id,
            blockchain_mode=ev.blockchain_mode,
            created_at=ev.created_at,
        )
        for ev in items
    ]


def _evidence_to_response(db: Session, ev: EvidenceItem) -> EvidenceResponse:
    return _evidence_items_to_responses(db, [ev])[0]


def _edges_to_responses(db: Session, edges: list[EvidenceLineage]) -> list[LineageEdgeResponse]:
    if not edges:
        return []
    actor_ids = {edge.performed_by_id for edge in edges}
    actors_by_id = {
        u.id: u
        for u in db.execute(select(User).where(User.id.in_(actor_ids))).scalars().all()
    }
    return [
        LineageEdgeResponse(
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
            performed_by_name=(
                actors_by_id[edge.performed_by_id].full_name if edge.performed_by_id in actors_by_id else None
            ),
            blockchain_tx_id=edge.blockchain_tx_id,
            blockchain_mode=edge.blockchain_mode,
            created_at=edge.created_at,
        )
        for edge in edges
    ]


def _edge_to_response(db: Session, edge: EvidenceLineage) -> LineageEdgeResponse:
    return _edges_to_responses(db, [edge])[0]


def _authorized_evidence_query(user: User):
    if normalize_role(user.role) in CAN_READ_ALL_CASES:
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
        if db.bind is not None and db.bind.dialect.name == "postgresql" and not _is_valid_uuid(case_id):
            response.headers["X-Total-Count"] = "0"
            return []
        stmt = stmt.where(EvidenceItem.case_id == case_id)
    if evidence_type:
        if evidence_type not in VALID_EVIDENCE_TYPES:
            response.headers["X-Total-Count"] = "0"
            return []
        stmt = stmt.where(EvidenceItem.evidence_type == evidence_type)
    if classification == "original":
        stmt = stmt.where(EvidenceItem.generation == 0)
    elif classification == "derivative":
        stmt = stmt.where(EvidenceItem.generation > 0)
    if custody_status:
        if custody_status not in VALID_CUSTODY_STATUSES:
            response.headers["X-Total-Count"] = "0"
            return []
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
    return _evidence_items_to_responses(db, items)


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
    current_user: User = Depends(require_roles(*CAN_REGISTER_EVIDENCE)),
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


@router.post(
    "/evidence/batch",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_upload)],
)
async def register_multiple_evidence(
    request: Request,
    response: FastAPIResponse,
    case_id: str = Form(..., min_length=36, max_length=36),
    evidence_type: str = Form(...),
    purpose: str = Form(..., min_length=2, max_length=2000),
    description: str = Form(default="", max_length=4000),
    storage_location: str = Form(default="Digital Vault", max_length=255),
    title_prefix: str = Form(default="", max_length=150),
    files: list[UploadFile] = File(...),
    current_user: User = Depends(require_roles(*CAN_REGISTER_EVIDENCE)),
    db: Session = Depends(get_db),
) -> dict:
    """Register multiple independent evidence files under one case with per-file rollback safety."""
    if evidence_type not in VALID_EVIDENCE_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid evidence_type.")
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="At least one evidence file is required.")
    if len(files) > 20:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Maximum 20 files per batch upload.")

    case = get_authorized_case(db, case_id, current_user, require_write=True)
    if case.status == "CLOSED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot register new evidence in a closed case.")

    registered: list[dict] = []
    failed: list[dict] = []
    storage = EvidenceStorageService()
    date_tag = datetime.now(timezone.utc).strftime("%Y%m%d")

    for upload in files:
        raw_name = upload.filename or "unnamed"
        bucket = ""
        object_key = ""
        try:
            safe_name, content_type, raw_bytes, sha256_hex = await read_validated_upload(upload)
            evidence_id = str(uuid.uuid4())
            evidence_code = f"EVD-{date_tag}-{uuid.uuid4().hex[:6].upper()}"
            item_title = f"{title_prefix.strip()} — {safe_name}".strip(" —") if title_prefix.strip() else safe_name

            bucket, object_key, iv_b64 = storage.store_encrypted(case.id, evidence_code, safe_name, raw_bytes)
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
                title=item_title[:255],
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
                details={"evidence_code": evidence_code, "sha256_hash": sha256_hex, "case_id": case.id, "batch": True},
                blockchain_tx_id=tx.tx_id,
            )
            db.commit()
            db.refresh(ev)
            registered.append(_evidence_to_response(db, ev).model_dump(mode="json"))
        except HTTPException as exc:
            db.rollback()
            if bucket and object_key:
                storage.delete_object(bucket, object_key)
            failed.append({"filename": raw_name, "detail": str(exc.detail)})
        except Exception as exc:
            db.rollback()
            if bucket and object_key:
                storage.delete_object(bucket, object_key)
            failed.append({"filename": raw_name, "detail": f"Upload failed ({type(exc).__name__})."})

    if not registered and failed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"All {len(failed)} file(s) failed validation: {failed[0]['filename']} ({failed[0]['detail']})",
        )
    if failed:
        response.status_code = status.HTTP_207_MULTI_STATUS
    return {
        "total_submitted": len(files),
        "registered_count": len(registered),
        "failed_count": len(failed),
        "registered": registered,
        "failed": failed,
    }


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
    current_user: User = Depends(require_roles(*CAN_EDIT_EVIDENCE_META)),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=True)
    if ev.disposition_status in ("ARCHIVED", "DISPOSED") or ev.legal_hold:
        record_security_audit(
            db,
            event_type="EVIDENCE_MODIFY_DENIED",
            actor_email=current_user.email,
            user_id=current_user.id,
            entity_type="evidence",
            entity_id=ev.id,
            outcome="DENIED",
            request=request,
            details={"reason": "legal_hold_or_disposition_locked", "disposition_status": ev.disposition_status},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Evidence under Legal Hold or Archived/Disposed status cannot have metadata modified.",
        )
    if ev.generation == 0 and (payload.title is not None or payload.purpose is not None):
        if normalize_role(current_user.role) != ROLE_ADMIN:
            record_security_audit(
                db,
                event_type="EVIDENCE_MODIFY_DENIED",
                actor_email=current_user.email,
                user_id=current_user.id,
                entity_type="evidence",
                entity_id=ev.id,
                outcome="DENIED",
                request=request,
                details={"reason": "original_evidence_core_fields_locked"},
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Original evidence title and acquisition purpose are locked after registration.",
            )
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
    current_user: User = Depends(require_roles(*CAN_PLACE_LEGAL_HOLD)),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    role = normalize_role(current_user.role)
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=(role not in CAN_READ_ALL_CASES))
    if not payload.legal_hold and ev.legal_hold and role not in CAN_RELEASE_LEGAL_HOLD:
        record_security_audit(
            db,
            event_type="LEGAL_HOLD_RELEASE_DENIED",
            actor_email=current_user.email,
            user_id=current_user.id,
            entity_type="evidence",
            entity_id=ev.id,
            outcome="DENIED",
            request=request,
        )
        db.commit()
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
    current_user: User = Depends(require_roles(*CAN_ARCHIVE_EVIDENCE)),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    role = normalize_role(current_user.role)
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=(role not in CAN_READ_ALL_CASES))
    if ev.legal_hold and payload.disposition_status in ("ARCHIVED", "DISPOSED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Evidence is under active Legal Hold and cannot be archived or disposed.",
        )
    if payload.disposition_status == "DISPOSED" and role not in CAN_DISPOSE_EVIDENCE:
        record_security_audit(
            db,
            event_type="EVIDENCE_DISPOSITION_DENIED",
            actor_email=current_user.email,
            user_id=current_user.id,
            entity_type="evidence",
            entity_id=ev.id,
            outcome="DENIED",
            request=request,
        )
        db.commit()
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
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    record_security_audit(
        db,
        event_type="EVIDENCE_DELETE_ATTEMPT",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="evidence",
        entity_id=ev.id,
        outcome="DENIED",
        request=request,
        details={"evidence_code": ev.evidence_code, "role": normalize_role(current_user.role)},
    )
    db.commit()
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


def _would_create_cycle(db: Session, parent_id: str, candidate_child_id: str) -> bool:
    """Walk parent pointers upward to reject direct or transitive circular lineage relationships."""
    if parent_id == candidate_child_id:
        return True
    visited: set[str] = {candidate_child_id}
    cursor_id: str | None = parent_id
    for _ in range(512):
        if not cursor_id:
            return False
        if cursor_id in visited:
            return True
        visited.add(cursor_id)
        cursor_id = db.execute(
            select(EvidenceItem.parent_evidence_id).where(EvidenceItem.id == cursor_id)
        ).scalar_one_or_none()
    return True


def _collect_lineage_bundle(db: Session, ev: EvidenceItem) -> tuple[str, list[EvidenceItem], list[EvidenceLineage], list[str], list[str]]:
    """Collect lineage tree safely, handling missing parents or malformed cycles without failing."""
    warnings: list[str] = []
    missing_parent_ids: list[str] = []

    # Resolve true root while guarding against missing parents or broken links
    cursor: EvidenceItem | None = ev
    visited: set[str] = set()
    highest_reachable = ev
    while cursor is not None and cursor.id not in visited:
        visited.add(cursor.id)
        highest_reachable = cursor
        if not cursor.parent_evidence_id:
            break
        parent_row = db.execute(
            select(EvidenceItem).where(EvidenceItem.id == cursor.parent_evidence_id)
        ).scalar_one_or_none()
        if parent_row is None:
            missing_parent_ids.append(cursor.parent_evidence_id)
            warnings.append(
                f"Missing parent evidence record ({cursor.parent_evidence_id}) referenced by {cursor.evidence_code}."
            )
            break
        cursor = parent_row

    root_id = ev.root_evidence_id or highest_reachable.id
    nodes = db.execute(
        select(EvidenceItem)
        .where(
            or_(
                EvidenceItem.root_evidence_id == root_id,
                EvidenceItem.id == root_id,
                EvidenceItem.id == ev.id,
            )
        )
        .order_by(EvidenceItem.generation.asc(), EvidenceItem.created_at.asc())
    ).scalars().all()

    node_by_id = {n.id: n for n in nodes}
    # Check any missing parent references across all loaded nodes
    for node in list(nodes):
        pid = node.parent_evidence_id
        if pid and pid not in node_by_id:
            extra_parent = db.execute(select(EvidenceItem).where(EvidenceItem.id == pid)).scalar_one_or_none()
            if extra_parent is not None:
                node_by_id[extra_parent.id] = extra_parent
                nodes.append(extra_parent)
            elif pid not in missing_parent_ids:
                missing_parent_ids.append(pid)
                warnings.append(f"Missing parent evidence record ({pid}) referenced by {node.evidence_code}.")

    nodes.sort(key=lambda n: (n.generation, n.created_at))
    node_ids = [n.id for n in nodes]
    edges = (
        db.execute(
            select(EvidenceLineage)
            .where(or_(EvidenceLineage.child_evidence_id.in_(node_ids), EvidenceLineage.parent_evidence_id.in_(node_ids)))
            .order_by(EvidenceLineage.created_at.asc())
        )
        .scalars()
        .all()
        if node_ids
        else []
    )
    return root_id, nodes, edges, missing_parent_ids, warnings


@router.get("/evidence/{evidence_id}/export")
def export_evidence_provenance(
    evidence_id: str,
    request: Request,
    fmt: Literal["json", "pdf"] = Query(default="json"),
    tz: str | None = Query(default=None),
    utc_offset_minutes: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    case = db.execute(select(ForensicCase).where(ForensicCase.id == ev.case_id)).scalar_one_or_none()
    root_id, nodes, edges, missing_parent_ids, lineage_warnings = _collect_lineage_bundle(db, ev)
    node_ids = [n.id for n in nodes]
    root_node = next((n for n in nodes if n.generation == 0), nodes[0] if nodes else ev)

    custody = (
        db.execute(
            select(CustodyEvent)
            .where(CustodyEvent.evidence_id.in_(node_ids))
            .order_by(CustodyEvent.created_at.asc())
        )
        .scalars()
        .all()
        if node_ids
        else []
    )
    verifications = (
        db.execute(
            select(VerificationLog)
            .where(VerificationLog.evidence_id.in_(node_ids))
            .order_by(VerificationLog.created_at.desc())
        )
        .scalars()
        .all()
        if node_ids
        else []
    )
    access_events = (
        db.execute(
            select(AccessAuditLog)
            .where(AccessAuditLog.evidence_id.in_(node_ids))
            .order_by(AccessAuditLog.created_at.desc())
            .limit(100)
        )
        .scalars()
        .all()
        if node_ids
        else []
    )

    user_cache: dict[str, User] = {}

    def _user_label(uid: str | None) -> str:
        if not uid:
            return "System"
        if uid not in user_cache:
            row = db.execute(select(User).where(User.id == uid)).scalar_one_or_none()
            if row:
                user_cache[uid] = row
        u = user_cache.get(uid)
        return f"{u.full_name} ({u.email})" if u else uid

    report_id = f"PROV-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
    audit_log = record_access_audit(
        db,
        evidence_id=ev.id,
        user_id=current_user.id,
        action="EXPORT",
        request=request,
        metadata={
            "evidence_code": ev.evidence_code,
            "export_format": f"{fmt}_forensic_provenance",
            "report_id": report_id,
        },
    )
    record_security_audit(
        db,
        event_type="EVIDENCE_EXPORT",
        actor_email=current_user.email,
        user_id=current_user.id,
        entity_type="evidence",
        entity_id=ev.id,
        request=request,
        details={"evidence_code": ev.evidence_code, "format": fmt, "report_id": report_id},
        blockchain_tx_id=audit_log.blockchain_tx_id,
    )
    db.commit()

    now_utc = datetime.now(timezone.utc)
    tz_label = describe_timezone_label(tz, utc_offset_minutes, at_instant=now_utc)
    generated_at_iso = format_utc_iso(now_utc)
    ev_by_id = {n.id: n for n in nodes}

    if fmt == "pdf":
        builder = ForensicPdfBuilder(
            report_id=report_id,
            title="EVIDENCE PROVENANCE & LINEAGE REPORT",
            subtitle=f"{ev.evidence_code} - {ev.title}",
            generated_at=format_report_timestamp(now_utc, tz, utc_offset_minutes),
            generated_by=f"{current_user.full_name} ({current_user.email})",
            timezone_label=tz_label,
        )
        builder.add_section(
            PdfSection(
                heading="1. Target Evidence & Case Reference",
                kv_rows=[
                    ("Evidence Code / ID", f"{ev.evidence_code} ({ev.id})"),
                    ("Title & Type", f"{ev.title} [{ev.evidence_type}, Gen {ev.generation}]"),
                    ("Case Reference", f"{case.case_number} - {case.title}" if case else ev.case_id),
                    ("Target SHA-256", ev.sha256_hash),
                    ("Root Original Code", f"{root_node.evidence_code} (Gen {root_node.generation})"),
                    ("Original SHA-256", root_node.sha256_hash),
                    ("Original Filename", f"{ev.original_filename} ({ev.file_size_bytes} bytes, {ev.mime_type})"),
                    ("Storage & Custodian", f"{ev.storage_location} | Custodian: {_user_label(ev.current_custodian_id)}"),
                    ("Registered By", f"{_user_label(ev.registered_by_id)} @ {format_report_timestamp(ev.created_at, tz, utc_offset_minutes)}"),
                    ("Ledger TX Ref", f"{ev.blockchain_tx_id or 'None'} ({ev.blockchain_mode})"),
                ],
            )
        )

        lineage_items: list[list[str]] = []
        for edge in edges:
            p_node = ev_by_id.get(edge.parent_evidence_id)
            c_node = ev_by_id.get(edge.child_evidence_id)
            p_code = p_node.evidence_code if p_node else edge.parent_evidence_id
            c_code = c_node.evidence_code if c_node else edge.child_evidence_id
            lineage_items.append([
                f"{p_code} -> {c_code} | Op: {edge.operation} | Tool: {edge.tool_name} v{edge.tool_version}",
                f"Parent Hash: {edge.parent_hash}",
                f"Child Hash:  {edge.child_hash}",
                f"Analyst: {_user_label(edge.performed_by_id)} | Time: {format_report_timestamp(edge.created_at, tz, utc_offset_minutes)} | TX: {edge.blockchain_tx_id or 'N/A'}",
            ])
        if lineage_warnings:
            lineage_items.append(["WARNINGS: " + " ; ".join(lineage_warnings)])

        builder.add_section(
            PdfSection(
                heading=f"2. Parent-Child Derivative Lineage ({len(nodes)} Artifacts, {len(edges)} Edges)",
                items=lineage_items,
            )
        )

        custody_items = [
            [
                f"Evidence: {ev_by_id[c.evidence_id].evidence_code if c.evidence_id in ev_by_id else c.evidence_id} | Status: {c.status}",
                f"Transfer: {_user_label(c.sender_id)} -> {_user_label(c.receiver_id)} | Location: {c.location}",
                f"Purpose: {c.purpose} | Created: {format_report_timestamp(c.created_at, tz, utc_offset_minutes)} | TX: {c.blockchain_tx_id or 'N/A'}",
            ]
            for c in custody
        ]
        builder.add_section(PdfSection(heading=f"3. Chain of Custody History ({len(custody)})", items=custody_items))

        verify_items = [
            [
                f"Verdict: {v.result} | Artifact: {ev_by_id[v.evidence_id].evidence_code if v.evidence_id in ev_by_id else v.evidence_id} ({v.uploaded_filename})",
                f"Computed Hash:   {v.computed_sha256}",
                f"Registered Hash: {v.registered_sha256}",
                f"Verifier: {_user_label(v.verified_by_id)} | Time: {format_report_timestamp(v.created_at, tz, utc_offset_minutes)} | TX: {v.blockchain_tx_id or 'N/A'}",
            ]
            for v in verifications
        ]
        builder.add_section(
            PdfSection(heading=f"4. Integrity Verification Events ({len(verifications)})", items=verify_items)
        )

        access_items = [
            [
                f"{a.action} | {ev_by_id[a.evidence_id].evidence_code if a.evidence_id in ev_by_id else a.evidence_id} | Actor: {_user_label(a.user_id)}",
                f"Time: {format_report_timestamp(a.created_at, tz, utc_offset_minutes)} | IP: {a.ip_address or 'N/A'} | TX: {a.blockchain_tx_id or 'N/A'} ({a.blockchain_mode})",
            ]
            for a in access_events[:25]
        ]
        builder.add_section(
            PdfSection(heading=f"5. Recorded Access & Export Ledger Events ({len(access_events)})", items=access_items)
        )
        builder.add_disclaimer_box(DISCLAIMER_TEXT)
        pdf_bytes = builder.build_bytes()
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{ev.evidence_code}-provenance-report.pdf"',
                "X-Content-Type-Options": "nosniff",
                "X-Report-Id": report_id,
            },
        )

    return {
        "report_id": report_id,
        "exported_at": generated_at_iso,
        "exported_by": current_user.email,
        "exported_by_name": current_user.full_name,
        "export_audit_tx_id": audit_log.blockchain_tx_id,
        "disclaimer": DISCLAIMER_TEXT,
        "case": {
            "id": case.id,
            "case_number": case.case_number,
            "title": case.title,
            "status": case.status,
            "priority": case.priority,
        }
        if case
        else None,
        "original_evidence_hash": root_node.sha256_hash,
        "evidence": _evidence_to_response(db, ev).model_dump(mode="json"),
        "lineage": {
            "root_evidence_id": root_id,
            "missing_parent_ids": missing_parent_ids,
            "warnings": lineage_warnings,
            "nodes": [n_resp.model_dump(mode="json") for n_resp in _evidence_items_to_responses(db, nodes)],
            "edges": [e_resp.model_dump(mode="json") for e_resp in _edges_to_responses(db, edges)],
        },
        "custody_history": [
            {
                "id": c.id,
                "evidence_id": c.evidence_id,
                "evidence_code": ev_by_id[c.evidence_id].evidence_code if c.evidence_id in ev_by_id else None,
                "sender_id": c.sender_id,
                "sender_name": _user_label(c.sender_id),
                "receiver_id": c.receiver_id,
                "receiver_name": _user_label(c.receiver_id),
                "location": c.location,
                "purpose": c.purpose,
                "status": c.status,
                "acknowledged_at": format_utc_iso(c.acknowledged_at) if c.acknowledged_at else None,
                "blockchain_tx_id": c.blockchain_tx_id,
                "blockchain_mode": c.blockchain_mode,
                "created_at": format_utc_iso(c.created_at),
            }
            for c in custody
        ],
        "verification_history": [
            {
                "id": v.id,
                "evidence_id": v.evidence_id,
                "evidence_code": ev_by_id[v.evidence_id].evidence_code if v.evidence_id in ev_by_id else None,
                "uploaded_filename": v.uploaded_filename,
                "computed_sha256": v.computed_sha256,
                "registered_sha256": v.registered_sha256,
                "result": v.result,
                "verified_by_id": v.verified_by_id,
                "verified_by_name": _user_label(v.verified_by_id),
                "blockchain_tx_id": v.blockchain_tx_id,
                "blockchain_mode": v.blockchain_mode,
                "created_at": format_utc_iso(v.created_at),
            }
            for v in verifications
        ],
        "access_history": [
            {
                "id": a.id,
                "evidence_id": a.evidence_id,
                "action": a.action,
                "user_id": a.user_id,
                "user_label": _user_label(a.user_id),
                "ip_address": a.ip_address,
                "blockchain_tx_id": a.blockchain_tx_id,
                "blockchain_mode": a.blockchain_mode,
                "created_at": format_utc_iso(a.created_at),
            }
            for a in access_events
        ],
    }


async def _create_child_derivative_or_revision(
    *,
    db: Session,
    request: Request,
    current_user: User,
    parent: EvidenceItem,
    title: str,
    evidence_type: str,
    operation: str,
    purpose: str,
    tool_name: str,
    tool_version: str,
    storage_location: str,
    description: str,
    notes: str,
    file: UploadFile,
    audit_event_type: str,
) -> EvidenceResponse:
    if evidence_type not in VALID_EVIDENCE_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid evidence_type.")

    if normalize_role(current_user.role) != ROLE_ADMIN:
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
    if _would_create_cycle(db, parent.id, child_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invalid circular lineage relationship.")

    child_code = f"{parent.evidence_code.split('-D')[0]}-D{existing_desc_count:02d}"
    if db.execute(select(EvidenceItem).where(EvidenceItem.evidence_code == child_code)).scalar_one_or_none():
        child_code = f"{child_code}-{uuid.uuid4().hex[:4].upper()}"

    storage = EvidenceStorageService()
    bucket, object_key, iv_b64 = storage.store_encrypted(parent.case_id, child_code, safe_name, raw_bytes)

    clean_tool = tool_name.strip() or "Forensic Workbench"
    clean_ver = tool_version.strip() or "1.0"
    clean_op = operation.strip()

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
                "operation": clean_op,
                "tool_name": clean_tool,
                "tool_version": clean_ver,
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
            derivation_operation=clean_op,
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
            operation=clean_op,
            tool_name=clean_tool,
            tool_version=clean_ver,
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
                "operation": clean_op,
                "tool_name": clean_tool,
                "tool_version": clean_ver,
                "parent_hash": parent.sha256_hash,
                "child_hash": child.sha256_hash,
                "revision": audit_event_type == "EVIDENCE_DERIVATIVE_REVISED",
            },
        )
        record_security_audit(
            db,
            event_type=audit_event_type,
            actor_email=current_user.email,
            user_id=current_user.id,
            entity_type="evidence",
            entity_id=child.id,
            request=request,
            details={
                "parent_id": parent.id,
                "parent_code": parent.evidence_code,
                "child_code": child.evidence_code,
                "operation": clean_op,
                "tool_name": clean_tool,
                "tool_version": clean_ver,
            },
            blockchain_tx_id=tx.tx_id,
        )
        db.commit()
        db.refresh(child)
        return _evidence_to_response(db, child)
    except Exception:
        db.rollback()
        storage.delete_object(bucket, object_key)
        raise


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
    current_user: User = Depends(require_roles(*CAN_DERIVE_EVIDENCE)),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    parent = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    return await _create_child_derivative_or_revision(
        db=db,
        request=request,
        current_user=current_user,
        parent=parent,
        title=title,
        evidence_type=evidence_type,
        operation=operation,
        purpose=purpose,
        tool_name=tool_name,
        tool_version=tool_version,
        storage_location=storage_location,
        description=description,
        notes=notes,
        file=file,
        audit_event_type="EVIDENCE_DERIVE",
    )


@router.post(
    "/evidence/{evidence_id}/revise",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_upload)],
)
async def revise_derivative_artifact(
    evidence_id: str,
    request: Request,
    title: str = Form(..., min_length=2, max_length=255),
    purpose: str = Form(..., min_length=2, max_length=2000),
    operation: str = Form(default="Derivative Artifact Revision", min_length=2, max_length=128),
    tool_name: str = Form(default="Forensic Workbench", max_length=128),
    tool_version: str = Form(default="1.0", max_length=64),
    evidence_type: str | None = Form(default=None),
    storage_location: str | None = Form(default=None),
    description: str = Form(default="", max_length=4000),
    notes: str = Form(default="", max_length=2000),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles(*CAN_DERIVE_EVIDENCE)),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    """Create an immutable revised version of an existing derivative, preserving the previous version."""
    parent = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    if parent.generation == 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Original evidence (Generation 0) cannot be revised. Register a derivative artifact instead.",
        )
    return await _create_child_derivative_or_revision(
        db=db,
        request=request,
        current_user=current_user,
        parent=parent,
        title=title,
        evidence_type=evidence_type or parent.evidence_type,
        operation=operation,
        purpose=purpose,
        tool_name=tool_name,
        tool_version=tool_version,
        storage_location=storage_location if storage_location is not None else parent.storage_location,
        description=description,
        notes=notes,
        file=file,
        audit_event_type="EVIDENCE_DERIVATIVE_REVISED",
    )


@router.get("/evidence/{evidence_id}/lineage", response_model=LineageGraphResponse)
def get_evidence_lineage_graph(
    evidence_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LineageGraphResponse:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    root_id, nodes, edges, missing_parent_ids, warnings = _collect_lineage_bundle(db, ev)
    return LineageGraphResponse(
        root_evidence_id=root_id,
        nodes=_evidence_items_to_responses(db, nodes),
        edges=_edges_to_responses(db, edges),
        missing_parent_ids=missing_parent_ids,
        warnings=warnings,
    )


@router.get("/lineage", response_model=list[LineageEdgeResponse])
def list_lineage_edges(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[LineageEdgeResponse]:
    auth_ev_ids = authorized_evidence_ids_stmt(current_user)
    edges = db.execute(
        select(EvidenceLineage)
        .where(EvidenceLineage.child_evidence_id.in_(auth_ev_ids))
        .order_by(EvidenceLineage.created_at.desc())
    ).scalars().all()
    return _edges_to_responses(db, edges)
