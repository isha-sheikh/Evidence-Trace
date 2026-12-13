-- EvidenceTrace Idempotent PostgreSQL Migration 007
-- Normalizes canonical Senior Investigator role name ('Senior Investigator / Supervisor' -> 'Senior Investigator')
-- while preserving all existing user accounts, credentials, and Row-Level Security guarantees.

BEGIN;

UPDATE users
SET role = 'Senior Investigator'
WHERE role IN ('Senior Investigator / Supervisor', 'Verifier');

ALTER TABLE users DROP CONSTRAINT IF EXISTS chk_users_role_4tier;
ALTER TABLE users ADD CONSTRAINT chk_users_role_4tier
    CHECK (role IN ('Police Officer', 'Forensic Investigator', 'Senior Investigator', 'Administrator'));

-- Update Row-Level Security policies to include canonical 'Senior Investigator'
DROP POLICY IF EXISTS cases_select_policy ON cases;
DROP POLICY IF EXISTS case_select_policy ON cases;
CREATE POLICY cases_select_policy ON cases FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
    OR owner_id = app_user_id()
    OR EXISTS (
        SELECT 1 FROM case_members cm
        WHERE cm.case_id = cases.id
          AND cm.user_id = app_user_id()
          AND cm.assignment_status <> 'REJECTED'
    )
);

DROP POLICY IF EXISTS cases_update_policy ON cases;
CREATE POLICY cases_update_policy ON cases FOR UPDATE USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
    OR owner_id = app_user_id()
    OR EXISTS (SELECT 1 FROM case_members cm WHERE cm.case_id = cases.id AND cm.user_id = app_user_id())
) WITH CHECK (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
    OR owner_id = app_user_id()
    OR EXISTS (SELECT 1 FROM case_members cm WHERE cm.case_id = cases.id AND cm.user_id = app_user_id())
);

DROP POLICY IF EXISTS evidence_select_policy ON evidence_items;
CREATE POLICY evidence_select_policy ON evidence_items FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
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

DROP POLICY IF EXISTS evidence_update_policy ON evidence_items;
CREATE POLICY evidence_update_policy ON evidence_items FOR UPDATE USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
    OR current_custodian_id = app_user_id()
    OR registered_by_id = app_user_id()
    OR EXISTS (
        SELECT 1 FROM custody_events ce
        WHERE ce.evidence_id = evidence_items.id
          AND ce.receiver_id = app_user_id()
          AND ce.status = 'PENDING'
    )
) WITH CHECK (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
    OR current_custodian_id = app_user_id()
    OR registered_by_id = app_user_id()
);

DROP POLICY IF EXISTS custody_select_policy ON custody_events;
CREATE POLICY custody_select_policy ON custody_events FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
    OR sender_id = app_user_id()
    OR receiver_id = app_user_id()
    OR EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id = custody_events.evidence_id)
);

DROP POLICY IF EXISTS audit_select_policy ON access_audit_logs;
CREATE POLICY audit_select_policy ON access_audit_logs FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
    OR user_id = app_user_id()
    OR EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id = access_audit_logs.evidence_id)
);

DROP POLICY IF EXISTS verify_select_policy ON verification_logs;
CREATE POLICY verify_select_policy ON verification_logs FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
    OR verified_by_id = app_user_id()
    OR EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.id = verification_logs.evidence_id)
);

DROP POLICY IF EXISTS case_notes_select_policy ON case_notes;
CREATE POLICY case_notes_select_policy ON case_notes FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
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
        app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
        OR EXISTS (
            SELECT 1 FROM cases c
            LEFT JOIN case_members cm ON cm.case_id = c.id
            WHERE c.id = case_notes.case_id
              AND (c.owner_id = app_user_id() OR cm.user_id = app_user_id())
        )
    )
);

DROP POLICY IF EXISTS case_documents_select_policy ON case_documents;
CREATE POLICY case_documents_select_policy ON case_documents FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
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
        app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
        OR EXISTS (
            SELECT 1 FROM cases c
            LEFT JOIN case_members cm ON cm.case_id = c.id
            WHERE c.id = case_documents.case_id
              AND (c.owner_id = app_user_id() OR cm.user_id = app_user_id())
        )
    )
);

DROP POLICY IF EXISTS security_audit_select_policy ON security_audit_logs;
CREATE POLICY security_audit_select_policy ON security_audit_logs FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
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

DROP POLICY IF EXISTS approvals_select_policy ON approval_requests;
CREATE POLICY approvals_select_policy ON approval_requests FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
    OR requested_by_id = app_user_id()
);

DROP POLICY IF EXISTS approvals_update_policy ON approval_requests;
CREATE POLICY approvals_update_policy ON approval_requests FOR UPDATE USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
);

DROP POLICY IF EXISTS case_member_select_policy ON case_members;
CREATE POLICY case_member_select_policy ON case_members FOR SELECT USING (
    app_user_role() IN ('Administrator', 'Senior Investigator', 'Senior Investigator / Supervisor')
    OR user_id = app_user_id()
    OR EXISTS (
        SELECT 1 FROM cases c WHERE c.id = case_members.case_id AND c.owner_id = app_user_id()
    )
);

COMMIT;
