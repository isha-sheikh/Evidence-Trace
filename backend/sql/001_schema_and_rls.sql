-- EvidenceTrace PostgreSQL Schema, Immutability Triggers, Least-Privilege Roles & Row-Level Security (RLS)
-- Compatible with PostgreSQL 15+

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Least-Privilege Database Roles (created idempotently)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'evidencetrace_app') THEN
        CREATE ROLE evidencetrace_app NOINHERIT LOGIN PASSWORD 'CHANGE_ME_STRONG_DB_PASSWORD';
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'evidencetrace_auditor') THEN
        CREATE ROLE evidencetrace_auditor NOINHERIT LOGIN PASSWORD 'CHANGE_ME_AUDITOR_PASSWORD';
    END IF;
END
$$;

-- 2. Enumerated Types
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'user_role') THEN
        CREATE TYPE user_role AS ENUM ('Administrator', 'Investigator', 'Verifier');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'evidence_type_enum') THEN
        CREATE TYPE evidence_type_enum AS ENUM ('image', 'video', 'document', 'email', 'log', 'mobile_extraction', 'chat_record', 'other');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'custody_status_enum') THEN
        CREATE TYPE custody_status_enum AS ENUM ('REGISTERED', 'IN_CUSTODY', 'PENDING_TRANSFER', 'TRANSFERRED', 'ARCHIVED');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'audit_action_enum') THEN
        CREATE TYPE audit_action_enum AS ENUM ('VIEW', 'DOWNLOAD', 'DERIVE', 'TRANSFER', 'EXPORT');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'verification_result_enum') THEN
        CREATE TYPE verification_result_enum AS ENUM ('VERIFIED_MATCH', 'MISMATCH_MODIFIED');
    END IF;
END
$$;

-- 3. Core Tables
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) UNIQUE NOT NULL,
    full_name VARCHAR(150) NOT NULL,
    organization VARCHAR(150) NOT NULL DEFAULT 'Digital Forensics Unit',
    badge_number VARCHAR(64),
    role user_role NOT NULL DEFAULT 'Investigator',
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    onboarding_completed BOOLEAN NOT NULL DEFAULT FALSE,
    analytics_opt_in BOOLEAN NOT NULL DEFAULT TRUE,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TIMESTAMPTZ,
    tokens_valid_after TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS auth_tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_type VARCHAR(32) NOT NULL CHECK (token_type IN ('email_verify', 'password_reset')),
    token_hash VARCHAR(128) UNIQUE NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti VARCHAR(64) PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS cases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_number VARCHAR(64) UNIQUE NOT NULL,
    title VARCHAR(255) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status VARCHAR(32) NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'IN_PROGRESS', 'UNDER_REVIEW', 'CLOSED')),
    priority VARCHAR(24) NOT NULL DEFAULT 'MEDIUM' CHECK (priority IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    owner_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS case_members (
    case_id UUID NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    case_role VARCHAR(32) NOT NULL DEFAULT 'Investigator',
    assigned_by UUID REFERENCES users(id),
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (case_id, user_id)
);

CREATE TABLE IF NOT EXISTS evidence_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    evidence_code VARCHAR(64) UNIQUE NOT NULL,
    case_id UUID NOT NULL REFERENCES cases(id) ON DELETE RESTRICT,
    parent_evidence_id UUID REFERENCES evidence_items(id) ON DELETE RESTRICT,
    root_evidence_id UUID REFERENCES evidence_items(id) ON DELETE RESTRICT,
    generation INTEGER NOT NULL DEFAULT 0 CHECK (generation >= 0),
    title VARCHAR(255) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    evidence_type evidence_type_enum NOT NULL,
    original_filename VARCHAR(255) NOT NULL,
    mime_type VARCHAR(128) NOT NULL,
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes > 0),
    sha256_hash CHAR(64) NOT NULL,
    minio_bucket VARCHAR(128) NOT NULL,
    minio_object_key VARCHAR(512) NOT NULL,
    encryption_alg VARCHAR(32) NOT NULL DEFAULT 'AES-256-GCM',
    encryption_iv_b64 VARCHAR(64) NOT NULL,
    purpose TEXT NOT NULL,
    derivation_operation VARCHAR(128),
    custody_status custody_status_enum NOT NULL DEFAULT 'REGISTERED',
    current_custodian_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    registered_by_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    blockchain_tx_id VARCHAR(128),
    blockchain_mode VARCHAR(24) NOT NULL DEFAULT 'simulation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS evidence_lineage (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_evidence_id UUID NOT NULL REFERENCES evidence_items(id) ON DELETE RESTRICT,
    child_evidence_id UUID NOT NULL UNIQUE REFERENCES evidence_items(id) ON DELETE RESTRICT,
    parent_hash CHAR(64) NOT NULL,
    child_hash CHAR(64) NOT NULL,
    operation VARCHAR(128) NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    performed_by_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    blockchain_tx_id VARCHAR(128),
    blockchain_mode VARCHAR(24) NOT NULL DEFAULT 'simulation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS custody_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    evidence_id UUID NOT NULL REFERENCES evidence_items(id) ON DELETE RESTRICT,
    sender_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    receiver_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    location VARCHAR(255) NOT NULL,
    purpose TEXT NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'ACKNOWLEDGED', 'REJECTED')),
    acknowledged_at TIMESTAMPTZ,
    acknowledgement_note TEXT DEFAULT '',
    blockchain_tx_id VARCHAR(128),
    blockchain_mode VARCHAR(24) NOT NULL DEFAULT 'simulation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS access_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    evidence_id UUID NOT NULL REFERENCES evidence_items(id) ON DELETE RESTRICT,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    action audit_action_enum NOT NULL,
    ip_address VARCHAR(64),
    user_agent VARCHAR(512),
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    blockchain_tx_id VARCHAR(128),
    blockchain_mode VARCHAR(24) NOT NULL DEFAULT 'simulation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS verification_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    evidence_id UUID NOT NULL REFERENCES evidence_items(id) ON DELETE RESTRICT,
    verified_by_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    uploaded_filename VARCHAR(255) NOT NULL,
    computed_sha256 CHAR(64) NOT NULL,
    registered_sha256 CHAR(64) NOT NULL,
    result verification_result_enum NOT NULL,
    notes TEXT DEFAULT '',
    blockchain_tx_id VARCHAR(128),
    blockchain_mode VARCHAR(24) NOT NULL DEFAULT 'simulation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS blockchain_transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tx_id VARCHAR(128) UNIQUE NOT NULL,
    block_number BIGINT UNIQUE NOT NULL,
    previous_tx_hash CHAR(64) NOT NULL,
    payload_hash CHAR(64) NOT NULL,
    event_type VARCHAR(64) NOT NULL,
    entity_type VARCHAR(64) NOT NULL,
    entity_id UUID NOT NULL,
    actor_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    channel_name VARCHAR(64) NOT NULL DEFAULT 'evidencechannel',
    chaincode_name VARCHAR(64) NOT NULL DEFAULT 'evidencetrace',
    mode VARCHAR(24) NOT NULL CHECK (mode IN ('fabric', 'simulation')),
    payload_json JSONB NOT NULL,
    signature VARCHAR(256) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS telemetry_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    category VARCHAR(32) NOT NULL CHECK (category IN ('analytics', 'error')),
    event_name VARCHAR(128) NOT NULL,
    route VARCHAR(255),
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_cases_owner ON cases(owner_id);
CREATE INDEX IF NOT EXISTS idx_evidence_case ON evidence_items(case_id);
CREATE INDEX IF NOT EXISTS idx_evidence_owner ON evidence_items(registered_by_id);
CREATE INDEX IF NOT EXISTS idx_evidence_custodian ON evidence_items(current_custodian_id);
CREATE INDEX IF NOT EXISTS idx_evidence_hash ON evidence_items(sha256_hash);
CREATE INDEX IF NOT EXISTS idx_lineage_parent ON evidence_lineage(parent_evidence_id);
CREATE INDEX IF NOT EXISTS idx_custody_evidence ON custody_events(evidence_id);
CREATE INDEX IF NOT EXISTS idx_audit_evidence ON access_audit_logs(evidence_id);
CREATE INDEX IF NOT EXISTS idx_audit_action ON access_audit_logs(action);
CREATE INDEX IF NOT EXISTS idx_verify_evidence ON verification_logs(evidence_id);
CREATE INDEX IF NOT EXISTS idx_blockchain_entity ON blockchain_transactions(entity_id);

-- 4. Forensic Immutability Triggers (Prevent silent modification/deletion of audit, lineage, verification & blockchain records)
CREATE OR REPLACE FUNCTION prevent_immutable_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Forensic immutability violation: % operations are prohibited on %', TG_OP, TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_immutable_lineage ON evidence_lineage;
CREATE TRIGGER trg_immutable_lineage BEFORE UPDATE OR DELETE ON evidence_lineage
FOR EACH ROW EXECUTE FUNCTION prevent_immutable_mutation();

DROP TRIGGER IF EXISTS trg_immutable_audit ON access_audit_logs;
CREATE TRIGGER trg_immutable_audit BEFORE UPDATE OR DELETE ON access_audit_logs
FOR EACH ROW EXECUTE FUNCTION prevent_immutable_mutation();

DROP TRIGGER IF EXISTS trg_immutable_verification ON verification_logs;
CREATE TRIGGER trg_immutable_verification BEFORE UPDATE OR DELETE ON verification_logs
FOR EACH ROW EXECUTE FUNCTION prevent_immutable_mutation();

DROP TRIGGER IF EXISTS trg_immutable_blockchain ON blockchain_transactions;
CREATE TRIGGER trg_immutable_blockchain BEFORE UPDATE OR DELETE ON blockchain_transactions
FOR EACH ROW EXECUTE FUNCTION prevent_immutable_mutation();

CREATE OR REPLACE FUNCTION prevent_custody_delete_or_tamper()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Forensic immutability violation: custody_events cannot be deleted';
    END IF;
    -- Only allow status/acknowledgement transition from PENDING -> ACKNOWLEDGED/REJECTED
    IF OLD.status <> 'PENDING' THEN
        RAISE EXCEPTION 'Custody event already finalized and cannot be modified';
    END IF;
    IF NEW.evidence_id <> OLD.evidence_id OR NEW.sender_id <> OLD.sender_id OR NEW.receiver_id <> OLD.receiver_id THEN
        RAISE EXCEPTION 'Custody transfer parties and evidence cannot be altered';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_custody_guard ON custody_events;
CREATE TRIGGER trg_custody_guard BEFORE UPDATE OR DELETE ON custody_events
FOR EACH ROW EXECUTE FUNCTION prevent_custody_delete_or_tamper();

-- 5. Row-Level Security (RLS) Helpers & Policies
-- The backend sets `SET LOCAL app.current_user_id = '<uuid>'` and `SET LOCAL app.current_user_role = '<role>'` per transaction.
CREATE OR REPLACE FUNCTION app_user_id() RETURNS UUID AS $$
    SELECT NULLIF(current_setting('app.current_user_id', true), '')::uuid;
$$ LANGUAGE sql STABLE;

CREATE OR REPLACE FUNCTION app_user_role() RETURNS TEXT AS $$
    SELECT NULLIF(current_setting('app.current_user_role', true), '');
$$ LANGUAGE sql STABLE;

ALTER TABLE cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE evidence_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE evidence_lineage ENABLE ROW LEVEL SECURITY;
ALTER TABLE custody_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE verification_logs ENABLE ROW LEVEL SECURITY;

-- Cases RLS: Owner, assigned case member, Verifier (read-only), or Administrator
DROP POLICY IF EXISTS cases_select_policy ON cases;
CREATE POLICY cases_select_policy ON cases FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Verifier')
    OR owner_id = app_user_id()
    OR EXISTS (SELECT 1 FROM case_members cm WHERE cm.case_id = cases.id AND cm.user_id = app_user_id())
);

DROP POLICY IF EXISTS cases_insert_policy ON cases;
CREATE POLICY cases_insert_policy ON cases FOR INSERT WITH CHECK (
    app_user_role() IN ('Administrator', 'Investigator')
    AND owner_id = app_user_id()
);

DROP POLICY IF EXISTS cases_update_policy ON cases;
CREATE POLICY cases_update_policy ON cases FOR UPDATE USING (
    app_user_role() = 'Administrator' OR owner_id = app_user_id()
) WITH CHECK (
    app_user_role() = 'Administrator' OR owner_id = app_user_id()
);

DROP POLICY IF EXISTS cases_delete_policy ON cases;
CREATE POLICY cases_delete_policy ON cases FOR DELETE USING (
    app_user_role() = 'Administrator' OR owner_id = app_user_id()
);

-- Evidence Items RLS
DROP POLICY IF EXISTS evidence_select_policy ON evidence_items;
CREATE POLICY evidence_select_policy ON evidence_items FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Verifier')
    OR registered_by_id = app_user_id()
    OR current_custodian_id = app_user_id()
    OR EXISTS (
        SELECT 1 FROM cases c
        LEFT JOIN case_members cm ON cm.case_id = c.id
        WHERE c.id = evidence_items.case_id
          AND (c.owner_id = app_user_id() OR cm.user_id = app_user_id())
    )
    OR EXISTS (
        SELECT 1 FROM custody_events ce
        WHERE ce.evidence_id = evidence_items.id AND ce.receiver_id = app_user_id()
    )
);

DROP POLICY IF EXISTS evidence_insert_policy ON evidence_items;
CREATE POLICY evidence_insert_policy ON evidence_items FOR INSERT WITH CHECK (
    app_user_role() IN ('Administrator', 'Investigator')
    AND registered_by_id = app_user_id()
);

DROP POLICY IF EXISTS evidence_update_policy ON evidence_items;
CREATE POLICY evidence_update_policy ON evidence_items FOR UPDATE USING (
    app_user_role() = 'Administrator'
    OR current_custodian_id = app_user_id()
    OR registered_by_id = app_user_id()
    OR EXISTS (
        SELECT 1 FROM custody_events ce
        WHERE ce.evidence_id = evidence_items.id
          AND ce.receiver_id = app_user_id()
          AND ce.status = 'PENDING'
    )
) WITH CHECK (
    app_user_role() = 'Administrator'
    OR current_custodian_id = app_user_id()
    OR registered_by_id = app_user_id()
);

-- Evidence Lineage RLS
DROP POLICY IF EXISTS lineage_select_policy ON evidence_lineage;
CREATE POLICY lineage_select_policy ON evidence_lineage FOR SELECT USING (
    EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id = evidence_lineage.child_evidence_id)
);

DROP POLICY IF EXISTS lineage_insert_policy ON evidence_lineage;
CREATE POLICY lineage_insert_policy ON evidence_lineage FOR INSERT WITH CHECK (
    app_user_role() IN ('Administrator', 'Investigator')
    AND performed_by_id = app_user_id()
);

-- Custody Events RLS
DROP POLICY IF EXISTS custody_select_policy ON custody_events;
CREATE POLICY custody_select_policy ON custody_events FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Verifier')
    OR sender_id = app_user_id()
    OR receiver_id = app_user_id()
    OR EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id = custody_events.evidence_id)
);

DROP POLICY IF EXISTS custody_insert_policy ON custody_events;
CREATE POLICY custody_insert_policy ON custody_events FOR INSERT WITH CHECK (
    app_user_role() IN ('Administrator', 'Investigator')
    AND sender_id = app_user_id()
);

DROP POLICY IF EXISTS custody_update_policy ON custody_events;
CREATE POLICY custody_update_policy ON custody_events FOR UPDATE USING (
    receiver_id = app_user_id() OR app_user_role() = 'Administrator'
);

-- Access Audit Logs RLS
DROP POLICY IF EXISTS audit_select_policy ON access_audit_logs;
CREATE POLICY audit_select_policy ON access_audit_logs FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Verifier')
    OR user_id = app_user_id()
    OR EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id = access_audit_logs.evidence_id)
);

DROP POLICY IF EXISTS audit_insert_policy ON access_audit_logs;
CREATE POLICY audit_insert_policy ON access_audit_logs FOR INSERT WITH CHECK (
    user_id = app_user_id()
);

-- Verification Logs RLS
DROP POLICY IF EXISTS verify_select_policy ON verification_logs;
CREATE POLICY verify_select_policy ON verification_logs FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Verifier')
    OR verified_by_id = app_user_id()
    OR EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id = verification_logs.evidence_id)
);

DROP POLICY IF EXISTS verify_insert_policy ON verification_logs;
CREATE POLICY verify_insert_policy ON verification_logs FOR INSERT WITH CHECK (
    verified_by_id = app_user_id()
);

-- 6. Least-Privilege Grants
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO evidencetrace_app, evidencetrace_auditor;

GRANT SELECT, INSERT, UPDATE, DELETE ON users, auth_tokens, revoked_tokens, cases, case_members, telemetry_events TO evidencetrace_app;
GRANT SELECT, INSERT, UPDATE ON evidence_items, custody_events TO evidencetrace_app;
GRANT SELECT, INSERT ON evidence_lineage, access_audit_logs, verification_logs, blockchain_transactions TO evidencetrace_app;

-- Auditor role: strictly read-only across audit & provenance views/tables
GRANT SELECT ON cases, evidence_items, evidence_lineage, custody_events, access_audit_logs, verification_logs, blockchain_transactions TO evidencetrace_auditor;

COMMIT;
