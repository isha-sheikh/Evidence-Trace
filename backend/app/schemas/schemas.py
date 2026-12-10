"""Strict Pydantic v2 schemas (extra='forbid' prevents mass-assignment & ownership tampering)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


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
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class AdminUserUpdateRequest(StrictModel):
    role: Literal["Administrator", "Investigator", "Verifier"] | None = None
    is_active: bool | None = None
    is_verified: bool | None = None


# --- Case Schemas ---
class CaseCreateRequest(StrictModel):
    case_number: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(default="", max_length=4000)
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"


class CaseUpdateRequest(StrictModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    status: Literal["OPEN", "IN_PROGRESS", "UNDER_REVIEW", "CLOSED"] | None = None
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None


class CaseMemberAssignRequest(StrictModel):
    user_id: str = Field(min_length=36, max_length=36)
    case_role: Literal["Investigator", "Co-Investigator", "Verifier"] = "Investigator"


class CaseResponse(BaseModel):
    id: str
    case_number: str
    title: str
    description: str
    status: str
    priority: str
    owner_id: str
    owner_name: str | None = None
    evidence_count: int = 0
    created_at: datetime
    updated_at: datetime


# --- Evidence & Lineage Schemas ---
class EvidenceUpdateRequest(StrictModel):
    title: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    purpose: str | None = Field(default=None, min_length=2, max_length=2000)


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
    custody_status: str
    current_custodian_id: str
    current_custodian_name: str | None = None
    registered_by_id: str
    registered_by_name: str | None = None
    blockchain_tx_id: str | None
    blockchain_mode: str
    created_at: datetime


class LineageEdgeResponse(BaseModel):
    id: str
    parent_evidence_id: str
    child_evidence_id: str
    parent_hash: str
    child_hash: str
    operation: str
    notes: str
    performed_by_id: str
    performed_by_name: str | None = None
    blockchain_tx_id: str | None
    blockchain_mode: str
    created_at: datetime


class LineageGraphResponse(BaseModel):
    root_evidence_id: str
    nodes: list[EvidenceResponse]
    edges: list[LineageEdgeResponse]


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
    acknowledged_at: datetime | None
    acknowledgement_note: str
    blockchain_tx_id: str | None
    blockchain_mode: str
    created_at: datetime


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
    created_at: datetime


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
    created_at: datetime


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
    created_at: datetime


class TelemetryCreateRequest(StrictModel):
    category: Literal["analytics", "error"]
    event_name: str = Field(min_length=2, max_length=128)
    route: str | None = Field(default=None, max_length=255)
    metadata: dict[str, Any] = Field(default_factory=dict)
