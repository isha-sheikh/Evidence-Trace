-- EvidenceTrace Idempotent PostgreSQL Migration 005 (Phase 3)
-- Adds case assignment acknowledgement workflow columns, notification deduplication/source linking,
-- canonical approval status normalization (PENDING | ACCEPTED | REJECTED), duplicate-pending prevention,
-- and updated case_members/cases Row-Level Security policies.

BEGIN;

ALTER TABLE case_members
    ADD COLUMN IF NOT EXISTS assignment_status VARCHAR(24) NOT NULL DEFAULT 'ACCEPTED',
    ADD COLUMN IF NOT EXISTS responded_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS response_note TEXT NOT NULL DEFAULT '';

ALTER TABLE notifications
    ADD COLUMN IF NOT EXISTS dedupe_key VARCHAR(160),
    ADD COLUMN IF NOT EXISTS source_entity_type VARCHAR(32),
    ADD COLUMN IF NOT EXISTS source_entity_id VARCHAR(64);

CREATE INDEX IF NOT EXISTS idx_notifications_dedupe_key ON notifications(dedupe_key);
CREATE INDEX IF NOT EXISTS idx_notifications_source_entity ON notifications(source_entity_id);

-- Normalize any legacy APPROVED rows to canonical ACCEPTED status
UPDATE approval_requests
SET status = 'ACCEPTED'
WHERE status = 'APPROVED';

-- Prevent duplicate active PENDING approval requests for the same target entity/type
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_pending_approval
    ON approval_requests(request_type, entity_type, entity_id)
    WHERE status = 'PENDING';

-- Update case visibility RLS so REJECTED case assignments immediately lose case read access
DROP POLICY IF EXISTS case_select_policy ON cases;
DROP POLICY IF EXISTS cases_select_policy ON cases;
CREATE POLICY cases_select_policy ON cases
    FOR SELECT
    USING (
        app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
        OR owner_id = app_user_id()
        OR EXISTS (
            SELECT 1 FROM case_members cm
            WHERE cm.case_id = cases.id
              AND cm.user_id = app_user_id()
              AND cm.assignment_status <> 'REJECTED'
        )
    );

-- Allow assigned investigators to update their own case_members response (Accept/Reject) under RLS
ALTER TABLE case_members ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS case_member_select_policy ON case_members;
CREATE POLICY case_member_select_policy ON case_members
    FOR SELECT
    USING (
        app_user_role() IN ('Administrator', 'Senior Investigator / Supervisor')
        OR user_id = app_user_id()
        OR EXISTS (
            SELECT 1 FROM cases c WHERE c.id = case_members.case_id AND c.owner_id = app_user_id()
        )
    );

DROP POLICY IF EXISTS case_member_manage_policy ON case_members;
CREATE POLICY case_member_manage_policy ON case_members
    FOR ALL
    USING (
        app_user_role() = 'Administrator'
        OR EXISTS (
            SELECT 1 FROM cases c WHERE c.id = case_members.case_id AND c.owner_id = app_user_id()
        )
    )
    WITH CHECK (
        app_user_role() = 'Administrator'
        OR EXISTS (
            SELECT 1 FROM cases c WHERE c.id = case_members.case_id AND c.owner_id = app_user_id()
        )
    );

DROP POLICY IF EXISTS case_member_respond_self_policy ON case_members;
CREATE POLICY case_member_respond_self_policy ON case_members
    FOR UPDATE
    USING (user_id = app_user_id())
    WITH CHECK (user_id = app_user_id());

COMMIT;
