"""Strict Pydantic v2 schemas (extra='forbid' prevents mass-assignment & ownership tampering)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.permissions import RoleName
from app.core.time_utils import UTCDatetime


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Auth & User Schemas ---
class RegisterRequest(StrictModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    organization: str = Field(default="Digital Forensics Unit", min_length=2, max_length=150)
    badge_number: str | None = Field(default=None, max_length=64)
    password: str = Field(min_length=10, max_length=128)


class LoginRequest(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class EmailVerificationRequest(StrictModel):
    token: str = Field(min_length=16, max_length=256)


class ResendVerificationRequest(StrictModel):
    email: EmailStr


class ForgotPasswordRequest(StrictModel):
    email: EmailStr


class ResetPasswordRequest(StrictModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=10, max_length=128)


class ProfileUpdateRequest(StrictModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    organization: str | None = Field(default=None, min_length=2, max_length=150)
    badge_number: str | None = Field(default=None, max_length=64)
    analytics_opt_in: bool | None = None
    onboarding_completed: bool | None = None
    theme_preference: Literal["dark", "light"] | None = None


class ChangePasswordRequest(StrictModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class DeleteAccountRequest(StrictModel):
    password: str = Field(min_length=1, max_length=128)
    confirmation_phrase: Literal["DELETE MY ACCOUNT"]


class UserResponse(BaseModel):
    id: str
    email: str
    full_name: str
    organization: str
    badge_number: str | None
    role: str
    is_active: bool
    is_verified: bool
    onboarding_completed: bool
    analytics_opt_in: bool
    theme_preference: str = "dark"
    created_at: UTCDatetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class AdminUserUpdateRequest(StrictModel):
    role: str | None = Field(default=None, min_length=2, max_length=64)
    is_active: bool | None = None
    is_verified: bool | None = None


class AdminRoleAssignRequest(StrictModel):
    role: str = Field(min_length=2, max_length=64)


# --- Case Schemas ---
class CaseCreateRequest(StrictModel):
    case_number: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(default="", max_length=4000)
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    incident_type: str = Field(default="Digital Forensics", min_length=2, max_length=100)
    incident_location: str = Field(default="", max_length=255)
    incident_date: UTCDatetime | None = None


class CaseUpdateRequest(StrictModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    status: Literal["OPEN", "IN_PROGRESS", "UNDER_REVIEW", "CLOSED"] | None = None
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None
    incident_type: str | None = Field(default=None, min_length=2, max_length=100)
    incident_location: str | None = Field(default=None, max_length=255)
    incident_date: UTCDatetime | None = None
    closed_reason: str | None = Field(default=None, max_length=2000)


class CaseCloseRequest(StrictModel):
    closed_reason: str = Field(min_length=5, max_length=2000)


class CaseNoteCreateRequest(StrictModel):
    note_type: Literal["INVESTIGATION", "HYPOTHESIS", "CLOSURE", "REVIEW"] = "INVESTIGATION"
    content: str = Field(min_length=2, max_length=4000)


class CaseNoteResponse(BaseModel):
    id: str
    case_id: str
    author_id: str
    author_name: str | None = None
    note_type: str
    content: str
    created_at: UTCDatetime


class CaseDocumentResponse(BaseModel):
    id: str
    case_id: str
    uploaded_by_id: str
    uploaded_by_name: str | None = None
    title: str
    doc_type: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    created_at: UTCDatetime


class CaseMemberAssignRequest(StrictModel):
    user_id: str = Field(min_length=36, max_length=36)
    case_role: Literal["Investigator", "Co-Investigator", "Verifier", "Police Officer", "Forensic Investigator", "Supervisor"] = "Investigator"


class CaseResponse(BaseModel):
    id: str
    case_number: str
    title: str
    description: str
    status: str
    priority: str
    incident_type: str = "Digital Forensics"
    incident_location: str = ""
    incident_date: UTCDatetime | None = None
    closed_reason: str | None = None
    closed_at: UTCDatetime | None = None
    closed_by_id: str | None = None
    owner_id: str
    owner_name: str | None = None
    evidence_count: int = 0
    created_at: UTCDatetime
    updated_at: UTCDatetime


# --- Evidence & Lineage Schemas ---
class EvidenceUpdateRequest(StrictModel):
    title: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    purpose: str | None = Field(default=None, min_length=2, max_length=2000)
    storage_location: str | None = Field(default=None, min_length=2, max_length=255)


class EvidenceHoldRequest(StrictModel):
    legal_hold: bool
    legal_hold_reason: str = Field(default="", max_length=2000)
    retention_until: UTCDatetime | None = None


class EvidenceDispositionRequest(StrictModel):
    disposition_status: Literal["ACTIVE", "ARCHIVED", "DISPOSED"]
    disposition_notes: str = Field(min_length=3, max_length=2000)


class EvidenceResponse(BaseModel):
    id: str
    evidence_code: str
    case_id: str
    case_number: str | None = None
    parent_evidence_id: str | None
    root_evidence_id: str | None
    generation: int
    title: str
    description: str
    evidence_type: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    encryption_alg: str
    purpose: str
    derivation_operation: str | None
    storage_location: str = "Digital Vault"
    legal_hold: bool = False
    legal_hold_reason: str | None = None
    retention_until: UTCDatetime | None = None
    disposition_status: str = "ACTIVE"
    disposition_notes: str | None = None
    archived_at: UTCDatetime | None = None
    custody_status: str
    current_custodian_id: str
    current_custodian_name: str | None = None
    registered_by_id: str
    registered_by_name: str | None = None
    blockchain_tx_id: str | None
    blockchain_mode: str
    created_at: UTCDatetime


class LineageEdgeResponse(BaseModel):
    id: str
    parent_evidence_id: str
    child_evidence_id: str
    parent_hash: str
    child_hash: str
    operation: str
    tool_name: str = "Forensic Workbench"
    tool_version: str = "1.0"
    notes: str
    performed_by_id: str
    performed_by_name: str | None = None
    blockchain_tx_id: str | None
    blockchain_mode: str
    created_at: UTCDatetime


class LineageGraphResponse(BaseModel):
    root_evidence_id: str
    nodes: list[EvidenceResponse]
    edges: list[LineageEdgeResponse]
    missing_parent_ids: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# --- Custody Schemas ---
class CustodyTransferCreateRequest(StrictModel):
    evidence_id: str = Field(min_length=36, max_length=36)
    receiver_id: str = Field(min_length=36, max_length=36)
    location: str = Field(min_length=2, max_length=255)
    purpose: str = Field(min_length=3, max_length=2000)


class CustodyAcknowledgeRequest(StrictModel):
    decision: Literal["ACKNOWLEDGED", "REJECTED"]
    acknowledgement_note: str = Field(default="", max_length=1000)


class CustodyEventResponse(BaseModel):
    id: str
    evidence_id: str
    evidence_code: str | None = None
    evidence_title: str | None = None
    sender_id: str
    sender_name: str | None = None
    receiver_id: str
    receiver_name: str | None = None
    location: str
    purpose: str
    status: str
    acknowledged_at: UTCDatetime | None
    acknowledgement_note: str
    blockchain_tx_id: str | None
    blockchain_mode: str
    created_at: UTCDatetime


# --- Audit, Verification & Blockchain Schemas ---
class AccessAuditResponse(BaseModel):
    id: str
    evidence_id: str
    evidence_code: str | None = None
    user_id: str
    user_name: str | None = None
    user_email: str | None = None
    action: str
    ip_address: str | None
    metadata_json: dict[str, Any]
    blockchain_tx_id: str | None
    blockchain_mode: str
    created_at: UTCDatetime


class VerificationResponse(BaseModel):
    id: str
    evidence_id: str
    evidence_code: str | None = None
    evidence_title: str | None = None
    verified_by_id: str
    verified_by_name: str | None = None
    uploaded_filename: str
    computed_sha256: str
    registered_sha256: str
    result: Literal["VERIFIED_MATCH", "MISMATCH_MODIFIED"]
    verdict_label: str
    notes: str
    blockchain_tx_id: str | None
    blockchain_mode: str
    created_at: UTCDatetime


class BlockchainTxResponse(BaseModel):
    id: str
    tx_id: str
    block_number: int
    previous_tx_hash: str
    payload_hash: str
    event_type: str
    entity_type: str
    entity_id: str
    actor_id: str
    actor_name: str | None = None
    channel_name: str
    chaincode_name: str
    mode: str
    payload_json: dict[str, Any]
    signature: str
    created_at: UTCDatetime


class TelemetryCreateRequest(StrictModel):
    category: Literal["analytics", "error"]
    event_name: str = Field(min_length=2, max_length=128)
    route: str | None = Field(default=None, max_length=255)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SecurityAuditResponse(BaseModel):
    id: str
    user_id: str | None
    actor_email: str
    event_type: str
    entity_type: str
    entity_id: str | None
    outcome: str
    ip_address: str | None
    details_json: dict[str, Any]
    blockchain_tx_id: str | None
    created_at: UTCDatetime


class NotificationResponse(BaseModel):
    id: str
    title: str
    message: str
    category: str
    link_path: str | None
    source_entity_type: str | None = None
    source_entity_id: str | None = None
    is_read: bool
    created_at: UTCDatetime


class ApprovalCreateRequest(StrictModel):
    request_type: Literal["CASE_CLOSURE", "LEGAL_HOLD_RELEASE", "EVIDENCE_ARCHIVE", "EVIDENCE_DISPOSITION"]
    entity_type: Literal["case", "evidence"]
    entity_id: str = Field(min_length=36, max_length=36)
    reason: str = Field(min_length=5, max_length=2000)


class ApprovalDecisionRequest(StrictModel):
    decision: Literal["ACCEPTED", "APPROVED", "REJECTED"]
    review_note: str = Field(default="", max_length=2000)


class ApprovalResponse(BaseModel):
    id: str
    request_type: str
    entity_type: str
    entity_id: str
    entity_label: str | None = None
    requested_by_id: str
    requested_by_name: str | None = None
    reason: str
    status: str
    reviewed_by_id: str | None = None
    reviewed_by_name: str | None = None
    review_note: str
    reviewed_at: UTCDatetime | None = None
    created_at: UTCDatetime


class CaseAssignmentDecisionRequest(StrictModel):
    decision: Literal["ACCEPTED", "REJECTED"]
    note: str = Field(default="", max_length=1000)


class CaseAssignmentResponse(BaseModel):
    case_id: str
    case_number: str
    case_title: str
    case_priority: str
    case_status: str
    case_role: str
    assignment_status: str
    assigned_by_id: str | None = None
    assigned_by_name: str | None = None
    assigned_at: UTCDatetime
    responded_at: UTCDatetime | None = None
    response_note: str = ""


class AdminUserCreateRequest(StrictModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    organization: str = Field(default="Digital Forensics Unit", min_length=2, max_length=150)
    badge_number: str | None = Field(default=None, max_length=64)
    role: str = Field(default="Forensic Investigator", min_length=2, max_length=64)
    password: str = Field(min_length=10, max_length=128)


class AdminBootstrapRequest(StrictModel):
    email: EmailStr


class AdminBootstrapResponse(BaseModel):
    message: str
    requires_relogin: bool = True
    user: UserResponse


class TamperSimulationRequest(StrictModel):
    mutation_mode: Literal["append_marker", "flip_byte"] = "append_marker"
    notes: str = Field(default="", max_length=500)


class TamperSimulationResponse(BaseModel):
    simulation_id: str
    is_simulation: bool = True
    label: str
    evidence_id: str
    evidence_code: str
    evidence_title: str
    mutation_mode: str
    registered_sha256: str
    pre_check_original_sha256: str
    simulated_modified_sha256: str
    post_check_original_sha256: str
    original_unchanged: bool
    mismatch_detected: bool
    integrity_verdict: str
    blockchain_tx_id: str | None = None
    blockchain_mode: str = "simulation"
    notification_created: bool = False
    performed_by_id: str
    performed_by_name: str | None = None
    created_at: UTCDatetime
