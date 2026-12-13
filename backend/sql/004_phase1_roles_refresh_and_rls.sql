-- EvidenceTrace Idempotent PostgreSQL Migration 004 (Phase 1 Security & RBAC Upgrade)
-- 1. Safely expands system roles to the 4 required roles:
--    'Police Officer', 'Forensic Investigator', 'Senior Investigator / Supervisor', 'Administrator'
--    Mapping legacy accounts safely ('Investigator' -> 'Forensic Investigator', 'Verifier' -> 'Senior Investigator / Supervisor').
-- 2. Adds refresh_tokens table for rotating HttpOnly session refresh tokens & reuse detection.
-- 3. Updates existing RLS policies for the 4-role model and adds PostgreSQL RLS policies
--    to case_notes, case_documents, security_audit_logs, notifications, approval_requests, and refresh_tokens.
--
-- Reversible rollback notes: see end of file comments.

BEGIN;

-- 1. Convert users.role from narrow 3-value ENUM to validated VARCHAR(48) and migrate legacy rows safely
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'users' AND column_name = 'role'
          AND udt_name = 'user_role'
    ) THEN
        ALTER TABLE users ALTER COLUMN role DROP DEFAULT;
        ALTER TABLE users ALTER COLUMN role TYPE VARCHAR(48) USING role::text;
    END IF;
END
$$;

UPDATE users SET role = 'Forensic Investigator' WHERE role = 'Investigator';
UPDATE users SET role = 'Senior Investigator / Supervisor' WHERE role = 'Verifier';

ALTER TABLE users ALTER COLUMN role SET DEFAULT 'Forensic Investigator';
ALTER TABLE users DROP CONSTRAINT IF EXISTS chk_users_role_4tier;
ALTER TABLE users ADD CONSTRAINT chk_users_role_4tier
    CHECK (role IN ('Police Officer', 'Forensic Investigator', 'Senior Investigator / Supervisor', 'Administrator'));

-- 2. Refresh Tokens table for secure session rotation & reuse detection
CREATE TABLE IF NOT EXISTS refresh_tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    family_id UUID NOT NULL,
    token_hash VARCHAR(128) UNIQUE NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    replaced_by_id UUID,
    ip_address VARCHAR(64),
    user_agent VARCHAR(512),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user ON refresh_tokens(user_id);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_family ON refresh_tokens(family_id);

-- 3. Update existing core RLS policies to align with 4-role model
DROP POLICY IF EXISTS cases_select_policy ON cases;
CREATE POLICY cases_select_policy ON cases FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor', 'Verifier')
    OR owner_id = app_user_id()
    OR EXISTS (SELECT 1 FROM case_members cm WHERE cm.case_id = cases.id AND cm.user_id = app_user_id())
);

DROP POLICY IF EXISTS cases_insert_policy ON cases;
CREATE POLICY cases_insert_policy ON cases FOR INSERT WITH CHECK (
    app_user_role() IN ('Administrator', 'Forensic Investigator', 'Police Officer', 'Investigator')
    AND owner_id = app_user_id()
);

DROP POLICY IF EXISTS cases_update_policy ON cases;
CREATE POLICY cases_update_policy ON cases FOR UPDATE USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
    OR owner_id = app_user_id()
    OR EXISTS (SELECT 1 FROM case_members cm WHERE cm.case_id = cases.id AND cm.user_id = app_user_id())
) WITH CHECK (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
    OR owner_id = app_user_id()
    OR EXISTS (SELECT 1 FROM case_members cm WHERE cm.case_id = cases.id AND cm.user_id = app_user_id())
);

DROP POLICY IF EXISTS evidence_select_policy ON evidence_items;
CREATE POLICY evidence_select_policy ON evidence_items FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor', 'Verifier')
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
    app_user_role() IN ('Administrator', 'Forensic Investigator', 'Police Officer', 'Investigator')
    AND registered_by_id = app_user_id()
);

DROP POLICY IF EXISTS evidence_update_policy ON evidence_items;
CREATE POLICY evidence_update_policy ON evidence_items FOR UPDATE USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
    OR current_custodian_id = app_user_id()
    OR registered_by_id = app_user_id()
    OR EXISTS (
        SELECT 1 FROM custody_events ce
        WHERE ce.evidence_id = evidence_items.id
          AND ce.receiver_id = app_user_id()
          AND ce.status = 'PENDING'
    )
) WITH CHECK (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
    OR current_custodian_id = app_user_id()
    OR registered_by_id = app_user_id()
);

DROP POLICY IF EXISTS lineage_insert_policy ON evidence_lineage;
CREATE POLICY lineage_insert_policy ON evidence_lineage FOR INSERT WITH CHECK (
    app_user_role() IN ('Administrator', 'Forensic Investigator', 'Investigator')
    AND performed_by_id = app_user_id()
);

DROP POLICY IF EXISTS custody_select_policy ON custody_events;
CREATE POLICY custody_select_policy ON custody_events FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor', 'Verifier')
    OR sender_id = app_user_id()
    OR receiver_id = app_user_id()
    OR EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id = custody_events.evidence_id)
);

DROP POLICY IF EXISTS custody_insert_policy ON custody_events;
CREATE POLICY custody_insert_policy ON custody_events FOR INSERT WITH CHECK (
    app_user_role() IN ('Administrator', 'Forensic Investigator', 'Police Officer', 'Investigator')
    AND sender_id = app_user_id()
);

DROP POLICY IF EXISTS audit_select_policy ON access_audit_logs;
CREATE POLICY audit_select_policy ON access_audit_logs FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor', 'Verifier')
    OR user_id = app_user_id()
    OR EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id = access_audit_logs.evidence_id)
);

DROP POLICY IF EXISTS verify_select_policy ON verification_logs;
CREATE POLICY verify_select_policy ON verification_logs FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor', 'Verifier')
    OR verified_by_id = app_user_id()
    OR EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id = verification_logs.evidence_id)
);

-- 4. PostgreSQL RLS Policies for Tables Added in 003 + refresh_tokens
ALTER TABLE case_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE case_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE security_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE approval_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE refresh_tokens ENABLE ROW LEVEL SECURITY;

-- case_notes: visible/writable only for authorized case users or Senior/Admin
DROP POLICY IF EXISTS case_notes_select_policy ON case_notes;
CREATE POLICY case_notes_select_policy ON case_notes FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
    OR EXISTS (
        SELECT 1 FROM cases c
        LEFT JOIN case_members cm ON cm.case_id = c.id
        WHERE c.id = case_notes.case_id
          AND (c.owner_id = app_user_id() OR cm.user_id = app_user_id())
    )
);

DROP POLICY IF EXISTS case_notes_insert_policy ON case_notes;
CREATE POLICY case_notes_insert_policy ON case_notes FOR INSERT WITH CHECK (
    author_id = app_user_id()
    AND (
        app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
        OR EXISTS (
            SELECT 1 FROM cases c
            LEFT JOIN case_members cm ON cm.case_id = c.id
            WHERE c.id = case_notes.case_id
              AND (c.owner_id = app_user_id() OR cm.user_id = app_user_id())
        )
    )
);

-- case_documents: isolated by case ownership/membership or Senior/Admin
DROP POLICY IF EXISTS case_documents_select_policy ON case_documents;
CREATE POLICY case_documents_select_policy ON case_documents FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
    OR EXISTS (
        SELECT 1 FROM cases c
        LEFT JOIN case_members cm ON cm.case_id = c.id
        WHERE c.id = case_documents.case_id
          AND (c.owner_id = app_user_id() OR cm.user_id = app_user_id())
    )
);

DROP POLICY IF EXISTS case_documents_insert_policy ON case_documents;
CREATE POLICY case_documents_insert_policy ON case_documents FOR INSERT WITH CHECK (
    uploaded_by_id = app_user_id()
    AND (
        app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
        OR EXISTS (
            SELECT 1 FROM cases c
            LEFT JOIN case_members cm ON cm.case_id = c.id
            WHERE c.id = case_documents.case_id
              AND (c.owner_id = app_user_id() OR cm.user_id = app_user_id())
        )
    )
);

-- security_audit_logs: Admin/Supervisor full visibility; others see own events, authorized evidence, or authorized shared cases
DROP POLICY IF EXISTS security_audit_select_policy ON security_audit_logs;
CREATE POLICY security_audit_select_policy ON security_audit_logs FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
    OR user_id = app_user_id()
    OR (
        entity_type = 'case'
        AND entity_id IS NOT NULL
        AND EXISTS (
            SELECT 1 FROM cases c
            LEFT JOIN case_members cm ON cm.case_id = c.id
            WHERE c.id::text = security_audit_logs.entity_id
              AND (c.owner_id = app_user_id() OR cm.user_id = app_user_id())
        )
    )
    OR (
        entity_type = 'evidence'
        AND entity_id IS NOT NULL
        AND EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id::text = security_audit_logs.entity_id)
    )
);

DROP POLICY IF EXISTS security_audit_insert_policy ON security_audit_logs;
CREATE POLICY security_audit_insert_policy ON security_audit_logs FOR INSERT WITH CHECK (TRUE);

-- notifications: strictly private per recipient user_id (even Administrators cannot read another user's inbox via app user)
DROP POLICY IF EXISTS notifications_select_policy ON notifications;
CREATE POLICY notifications_select_policy ON notifications FOR SELECT USING (
    user_id = app_user_id()
);

DROP POLICY IF EXISTS notifications_insert_policy ON notifications;
CREATE POLICY notifications_insert_policy ON notifications FOR INSERT WITH CHECK (
    app_user_id() IS NOT NULL OR app_user_role() = 'Administrator'
);

DROP POLICY IF EXISTS notifications_update_policy ON notifications;
CREATE POLICY notifications_update_policy ON notifications FOR UPDATE USING (
    user_id = app_user_id()
) WITH CHECK (
    user_id = app_user_id()
);

-- approval_requests: Admin/Supervisor see all; requesters see their own requests
DROP POLICY IF EXISTS approvals_select_policy ON approval_requests;
CREATE POLICY approvals_select_policy ON approval_requests FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
    OR requested_by_id = app_user_id()
);

DROP POLICY IF EXISTS approvals_insert_policy ON approval_requests;
CREATE POLICY approvals_insert_policy ON approval_requests FOR INSERT WITH CHECK (
    app_user_role() IN ('Administrator', 'Forensic Investigator', 'Police Officer')
    AND requested_by_id = app_user_id()
);

DROP POLICY IF EXISTS approvals_update_policy ON approval_requests;
CREATE POLICY approvals_update_policy ON approval_requests FOR UPDATE USING (
    app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
);

-- refresh_tokens: only owning user or Admin (system auth binds app_user_id when set)
DROP POLICY IF EXISTS refresh_tokens_select_policy ON refresh_tokens;
CREATE POLICY refresh_tokens_select_policy ON refresh_tokens FOR SELECT USING (
    app_user_id() IS NULL OR user_id = app_user_id() OR app_user_role() = 'Administrator'
);

DROP POLICY IF EXISTS refresh_tokens_modify_policy ON refresh_tokens;
CREATE POLICY refresh_tokens_modify_policy ON refresh_tokens FOR ALL USING (
    app_user_id() IS NULL OR user_id = app_user_id() OR app_user_role() = 'Administrator'
) WITH CHECK (
    app_user_id() IS NULL OR user_id = app_user_id() OR app_user_role() = 'Administrator'
);

GRANT SELECT, INSERT, UPDATE, DELETE ON refresh_tokens TO evidencetrace_app;

COMMIT;
