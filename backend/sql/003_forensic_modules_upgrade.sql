-- EvidenceTrace Idempotent PostgreSQL Migration 003
-- Adds Case Incident/Closure metadata, Case Notes & Authorization Documents,
-- Evidence Physical Storage Location, Legal Hold, Retention, Archival & Disposition,
-- Lineage Tool Name/Version, Append-Only Security Audit Logs, Notifications, and Approval Workflows.

BEGIN;

ALTER TABLE cases
    ADD COLUMN IF NOT EXISTS incident_type VARCHAR(100) NOT NULL DEFAULT 'Digital Forensics',
    ADD COLUMN IF NOT EXISTS incident_location VARCHAR(255) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS incident_date TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS closed_reason TEXT,
    ADD COLUMN IF NOT EXISTS closed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS closed_by_id UUID REFERENCES users(id) ON DELETE SET NULL;

ALTER TABLE evidence_items
    ADD COLUMN IF NOT EXISTS storage_location VARCHAR(255) NOT NULL DEFAULT 'Digital Vault',
    ADD COLUMN IF NOT EXISTS legal_hold BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS legal_hold_reason TEXT,
    ADD COLUMN IF NOT EXISTS retention_until TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS disposition_status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
    ADD COLUMN IF NOT EXISTS disposition_notes TEXT,
    ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS archived_by_id UUID REFERENCES users(id) ON DELETE SET NULL;

ALTER TABLE evidence_lineage
    ADD COLUMN IF NOT EXISTS tool_name VARCHAR(128) NOT NULL DEFAULT 'Forensic Workbench',
    ADD COLUMN IF NOT EXISTS tool_version VARCHAR(64) NOT NULL DEFAULT '1.0';

CREATE TABLE IF NOT EXISTS case_notes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id UUID NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    author_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    note_type VARCHAR(32) NOT NULL DEFAULT 'INVESTIGATION',
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS case_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id UUID NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    uploaded_by_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    title VARCHAR(255) NOT NULL,
    doc_type VARCHAR(40) NOT NULL DEFAULT 'AUTHORIZATION',
    original_filename VARCHAR(255) NOT NULL,
    mime_type VARCHAR(128) NOT NULL,
    file_size_bytes BIGINT NOT NULL,
    sha256_hash CHAR(64) NOT NULL,
    minio_bucket VARCHAR(128) NOT NULL,
    minio_object_key VARCHAR(512) NOT NULL,
    encryption_iv_b64 VARCHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS security_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    actor_email VARCHAR(255) NOT NULL DEFAULT 'anonymous',
    event_type VARCHAR(64) NOT NULL,
    entity_type VARCHAR(64) NOT NULL DEFAULT 'system',
    entity_id VARCHAR(64),
    outcome VARCHAR(24) NOT NULL DEFAULT 'SUCCESS',
    ip_address VARCHAR(64),
    user_agent VARCHAR(512),
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    blockchain_tx_id VARCHAR(128),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    message TEXT NOT NULL,
    category VARCHAR(32) NOT NULL DEFAULT 'SYSTEM',
    link_path VARCHAR(255),
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS approval_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_type VARCHAR(48) NOT NULL,
    entity_type VARCHAR(32) NOT NULL,
    entity_id UUID NOT NULL,
    requested_by_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reason TEXT NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING',
    reviewed_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    review_note TEXT NOT NULL DEFAULT '',
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_case_notes_case ON case_notes(case_id);
CREATE INDEX IF NOT EXISTS idx_case_docs_case ON case_documents(case_id);
CREATE INDEX IF NOT EXISTS idx_sec_audit_type ON security_audit_logs(event_type);
CREATE INDEX IF NOT EXISTS idx_sec_audit_user ON security_audit_logs(user_id);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id);
CREATE INDEX IF NOT EXISTS idx_approvals_entity ON approval_requests(entity_id);

-- Enforce append-only immutability on security_audit_logs
DROP TRIGGER IF EXISTS trg_immutable_security_audit ON security_audit_logs;
CREATE TRIGGER trg_immutable_security_audit BEFORE UPDATE OR DELETE ON security_audit_logs
FOR EACH ROW EXECUTE FUNCTION prevent_immutable_mutation();

GRANT SELECT, INSERT ON security_audit_logs TO evidencetrace_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON case_notes, case_documents, notifications, approval_requests TO evidencetrace_app;
GRANT SELECT ON case_notes, case_documents, security_audit_logs, approval_requests TO evidencetrace_auditor;

COMMIT;
