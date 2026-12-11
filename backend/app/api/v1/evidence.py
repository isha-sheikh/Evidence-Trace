"""Evidence Registration, Encrypted Download, Provenance Export & Derivative Lineage endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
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
    CaseMember,
    CustodyEvent,
    EvidenceItem,
    EvidenceLineage,
    ForensicCase,
    User,
    VerificationLog,
)
from app.db.session import get_db
from app.schemas.schemas import (
    EvidenceResponse,
    EvidenceUpdateRequest,
    LineageEdgeResponse,
    LineageGraphResponse,
)
from app.services.audit_service import record_access_audit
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
    case_id: str | None = Query(default=None),
    evidence_type: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[EvidenceResponse]:
    stmt = _authorized_evidence_query(current_user)
    if case_id:
        stmt = stmt.where(EvidenceItem.case_id == case_id)
    if evidence_type:
        stmt = stmt.where(EvidenceItem.evidence_type == evidence_type)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                EvidenceItem.title.ilike(term),
                EvidenceItem.evidence_code.ilike(term),
                EvidenceItem.sha256_hash.ilike(term),
                EvidenceItem.original_filename.ilike(term),
            )
        )
    items = db.execute(stmt.order_by(EvidenceItem.created_at.desc())).scalars().all()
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
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    if evidence_type not in VALID_EVIDENCE_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid evidence_type.")

    case = get_authorized_case(db, case_id, current_user, require_write=True)
    safe_name, content_type, raw_bytes, sha256_hex = await read_validated_upload(file)

    evidence_id = str(uuid.uuid4())
    date_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    evidence_code = f"EVD-{date_tag}-{uuid.uuid4().hex[:6].upper()}"

    storage = EvidenceStorageService()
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
        custody_status="REGISTERED",
        current_custodian_id=current_user.id,
        registered_by_id=current_user.id,
        blockchain_tx_id=tx.tx_id,
        blockchain_mode=tx.mode,
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return _evidence_to_response(db, ev)


@router.get("/evidence/{evidence_id}", response_model=EvidenceResponse)
def get_evidence_detail(
    evidence_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    ev = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    record_access_audit(
        db,
        evidence_id=ev.id,
        user_id=current_user.id,
        action="VIEW",
        request=request,
        metadata={"evidence_code": ev.evidence_code, "sha256": ev.sha256_hash},
    )
    db.commit()
    return _evidence_to_response(db, ev)


@router.patch("/evidence/{evidence_id}", response_model=EvidenceResponse)
def update_evidence_metadata(
    evidence_id: str,
    payload: EvidenceUpdateRequest,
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
    db.commit()
    db.refresh(ev)
    return _evidence_to_response(db, ev)


@router.delete("/evidence/{evidence_id}")
def delete_evidence(
    evidence_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    # Forensic immutability: evidence deletion is forbidden once registered (only Admin may archive, never delete;
    # non-owners/Investigators get 403/405 depending on ownership).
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

    record_access_audit(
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
    description: str = Form(default="", max_length=4000),
    notes: str = Form(default="", max_length=2000),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("Administrator", "Investigator")),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    if evidence_type not in VALID_EVIDENCE_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid evidence_type.")

    parent = get_authorized_evidence(db, evidence_id, current_user, require_modify=False)
    # Must also have write authorization on parent's case or be parent custodian/owner
    if current_user.role != "Administrator":
        _ = get_authorized_case(db, parent.case_id, current_user, require_write=True)

    safe_name, content_type, raw_bytes, child_sha256 = await read_validated_upload(file)
    root_id = parent.root_evidence_id or parent.id

    existing_desc_count = db.execute(
        select(func.count(EvidenceItem.id)).where(EvidenceItem.root_evidence_id == root_id)
    ).scalar_one()
    child_id = str(uuid.uuid4())
    child_code = f"{parent.evidence_code.split('-D')[0]}-D{existing_desc_count:02d}"
    # Ensure uniqueness if branches collide
    if db.execute(select(EvidenceItem).where(EvidenceItem.evidence_code == child_code)).scalar_one_or_none():
        child_code = f"{child_code}-{uuid.uuid4().hex[:4].upper()}"

    storage = EvidenceStorageService()
    bucket, object_key, iv_b64 = storage.store_encrypted(parent.case_id, child_code, safe_name, raw_bytes)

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
            "parent_hash": parent.sha256_hash,
            "child_hash": child.sha256_hash,
        },
    )
    db.commit()
    db.refresh(child)
    return _evidence_to_response(db, child)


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
