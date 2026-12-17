"""SQLAlchemy ORM models for EvidenceTrace."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ENUM as PG_ENUM
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.time_utils import ensure_utc, utc_now
from app.db.session import Base


JSON_B = JSON().with_variant(JSONB(), "postgresql")


class UTCDateTime(TypeDecorator):
    """Store timezone-aware UTC datetimes in PostgreSQL TIMESTAMPTZ and SQLite, always reading back UTC-aware."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(DateTime(timezone=True))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return ensure_utc(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return ensure_utc(value)


def pg_enum_str(length: int, name: str, *values: str):
    """Store constrained strings in SQLite and native named ENUMs in PostgreSQL."""
    return String(length).with_variant(PG_ENUM(*values, name=name, create_type=False), "postgresql")


class StrUUID(TypeDecorator):
    """Store 36-char UUID strings in SQLite and native PostgreSQL UUIDs, returning str."""

    impl = String(36)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(PG_UUID(as_uuid=False))
        return dialect.type_descriptor(String(36))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return str(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return str(value)


def utcnow() -> datetime:
    return utc_now()


def new_uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    organization: Mapped[str] = mapped_column(String(150), nullable=False, default="Digital Forensics Unit")
    badge_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    role: Mapped[str] = mapped_column(String(48), nullable=False, default="Forensic Investigator")
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    analytics_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    theme_preference: Mapped[str] = mapped_column(String(16), nullable=False, default="dark")
    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    tokens_valid_after: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class AuthToken(Base):
    __tablename__ = "auth_tokens"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_type: Mapped[str] = mapped_column(String(32), nullable=False)  # email_verify | password_reset
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_id: Mapped[str] = mapped_column(StrUUID, nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    replaced_by_id: Mapped[str | None] = mapped_column(StrUUID, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)


class ForensicCase(Base):
    __tablename__ = "cases"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    case_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="MEDIUM")
    incident_type: Mapped[str] = mapped_column(String(100), nullable=False, default="Digital Forensics")
    incident_location: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    incident_date: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    closed_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    closed_by_id: Mapped[str | None] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    owner_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow, onupdate=utcnow)

    owner: Mapped[User] = relationship("User", foreign_keys=[owner_id])
    members: Mapped[list["CaseMember"]] = relationship("CaseMember", back_populates="case", cascade="all, delete-orphan")


class CaseNote(Base):
    __tablename__ = "case_notes"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    note_type: Mapped[str] = mapped_column(String(32), nullable=False, default="INVESTIGATION")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    author: Mapped[User] = relationship("User", foreign_keys=[author_id])


class CaseDocument(Base):
    __tablename__ = "case_documents"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True)
    uploaded_by_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(40), nullable=False, default="AUTHORIZATION")
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    minio_bucket: Mapped[str] = mapped_column(String(128), nullable=False)
    minio_object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    encryption_iv_b64: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    uploaded_by: Mapped[User] = relationship("User", foreign_keys=[uploaded_by_id])


class CaseMember(Base):
    __tablename__ = "case_members"
    __table_args__ = (UniqueConstraint("case_id", "user_id", name="uq_case_member"),)

    case_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    case_role: Mapped[str] = mapped_column(String(32), nullable=False, default="Investigator")
    assignment_status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACCEPTED")  # PENDING | ACCEPTED | REJECTED
    responded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    response_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    assigned_by: Mapped[str | None] = mapped_column(StrUUID, ForeignKey("users.id"), nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    case: Mapped[ForensicCase] = relationship("ForensicCase", back_populates="members")
    user: Mapped[User] = relationship("User", foreign_keys=[user_id])


class EvidenceItem(Base):
    __tablename__ = "evidence_items"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    evidence_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    case_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False, index=True)
    parent_evidence_id: Mapped[str | None] = mapped_column(StrUUID, ForeignKey("evidence_items.id", ondelete="RESTRICT"), nullable=True)
    root_evidence_id: Mapped[str | None] = mapped_column(StrUUID, ForeignKey("evidence_items.id", ondelete="RESTRICT"), nullable=True)
    generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_type: Mapped[str] = mapped_column(
        pg_enum_str(32, "evidence_type_enum", "image", "video", "document", "email", "log", "mobile_extraction", "chat_record", "other"),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    minio_bucket: Mapped[str] = mapped_column(String(128), nullable=False)
    minio_object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    encryption_alg: Mapped[str] = mapped_column(String(32), nullable=False, default="AES-256-GCM")
    encryption_iv_b64: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    derivation_operation: Mapped[str | None] = mapped_column(String(128), nullable=True)
    storage_location: Mapped[str] = mapped_column(String(255), nullable=False, default="Digital Vault")
    legal_hold: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    legal_hold_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    retention_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    disposition_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    disposition_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    archived_by_id: Mapped[str | None] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    custody_status: Mapped[str] = mapped_column(
        pg_enum_str(32, "custody_status_enum", "REGISTERED", "IN_CUSTODY", "PENDING_TRANSFER", "TRANSFERRED", "ARCHIVED"),
        nullable=False,
        default="REGISTERED",
    )
    current_custodian_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    registered_by_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    blockchain_tx_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    blockchain_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="simulation")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    case: Mapped[ForensicCase] = relationship("ForensicCase", foreign_keys=[case_id])
    current_custodian: Mapped[User] = relationship("User", foreign_keys=[current_custodian_id])
    registered_by: Mapped[User] = relationship("User", foreign_keys=[registered_by_id])


class EvidenceLineage(Base):
    __tablename__ = "evidence_lineage"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    parent_evidence_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("evidence_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    child_evidence_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("evidence_items.id", ondelete="RESTRICT"), unique=True, nullable=False)
    parent_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    child_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    operation: Mapped[str] = mapped_column(String(128), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False, default="Forensic Workbench")
    tool_version: Mapped[str] = mapped_column(String(64), nullable=False, default="1.0")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    performed_by_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    blockchain_tx_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    blockchain_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="simulation")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    performed_by: Mapped[User] = relationship("User", foreign_keys=[performed_by_id])


class CustodyEvent(Base):
    __tablename__ = "custody_events"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    evidence_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("evidence_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    sender_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    receiver_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    location: Mapped[str] = mapped_column(String(255), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    acknowledgement_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    blockchain_tx_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    blockchain_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="simulation")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    sender: Mapped[User] = relationship("User", foreign_keys=[sender_id])
    receiver: Mapped[User] = relationship("User", foreign_keys=[receiver_id])


class AccessAuditLog(Base):
    __tablename__ = "access_audit_logs"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    evidence_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("evidence_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(
        pg_enum_str(24, "audit_action_enum", "VIEW", "DOWNLOAD", "DERIVE", "TRANSFER", "EXPORT"),
        nullable=False,
        index=True,
    )  # VIEW|DOWNLOAD|DERIVE|TRANSFER|EXPORT
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON_B, nullable=False, default=dict)
    blockchain_tx_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    blockchain_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="simulation")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    user: Mapped[User] = relationship("User", foreign_keys=[user_id])


class VerificationLog(Base):
    __tablename__ = "verification_logs"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    evidence_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("evidence_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    verified_by_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    uploaded_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    computed_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    registered_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[str] = mapped_column(
        pg_enum_str(32, "verification_result_enum", "VERIFIED_MATCH", "MISMATCH_MODIFIED"),
        nullable=False,
    )  # VERIFIED_MATCH | MISMATCH_MODIFIED
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    blockchain_tx_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    blockchain_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="simulation")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    verified_by: Mapped[User] = relationship("User", foreign_keys=[verified_by_id])


class BlockchainTransaction(Base):
    __tablename__ = "blockchain_transactions"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    tx_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    block_number: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    previous_tx_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(StrUUID, nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    channel_name: Mapped[str] = mapped_column(String(64), nullable=False, default="evidencechannel")
    chaincode_name: Mapped[str] = mapped_column(String(64), nullable=False, default="evidencetrace")
    mode: Mapped[str] = mapped_column(String(24), nullable=False)  # fabric | simulation
    payload_json: Mapped[dict] = mapped_column(JSON_B, nullable=False)
    signature: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    actor: Mapped[User] = relationship("User", foreign_keys=[actor_id])


class TelemetryEvent(Base):
    __tablename__ = "telemetry_events"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    user_id: Mapped[str | None] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)  # analytics | error
    event_name: Mapped[str] = mapped_column(String(128), nullable=False)
    route: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON_B, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)


class SecurityAuditLog(Base):
    __tablename__ = "security_audit_logs"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    user_id: Mapped[str | None] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    actor_email: Mapped[str] = mapped_column(String(255), nullable=False, default="anonymous")
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False, default="SUCCESS")  # SUCCESS | FAILURE | DENIED
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    details_json: Mapped[dict] = mapped_column(JSON_B, nullable=False, default=dict)
    blockchain_tx_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="SYSTEM")
    link_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    source_entity_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    id: Mapped[str] = mapped_column(StrUUID, primary_key=True, default=new_uuid)
    request_type: Mapped[str] = mapped_column(String(48), nullable=False)  # CASE_CLOSURE | LEGAL_HOLD_RELEASE | EVIDENCE_ARCHIVE | EVIDENCE_DISPOSITION
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)  # case | evidence
    entity_id: Mapped[str] = mapped_column(StrUUID, nullable=False, index=True)
    requested_by_id: Mapped[str] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")  # PENDING | ACCEPTED | REJECTED
    reviewed_by_id: Mapped[str | None] = mapped_column(StrUUID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    requested_by: Mapped[User] = relationship("User", foreign_keys=[requested_by_id])
    reviewed_by: Mapped[User | None] = relationship("User", foreign_keys=[reviewed_by_id])


class EncryptedObject(Base):
    """Persistent AES-256-GCM encrypted evidence blob storage in PostgreSQL (used when STORAGE_BACKEND='postgres')."""

    __tablename__ = "encrypted_objects"

    object_key: Mapped[str] = mapped_column(String(512), primary_key=True)
    bucket: Mapped[str] = mapped_column(String(128), nullable=False)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ciphertext_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
