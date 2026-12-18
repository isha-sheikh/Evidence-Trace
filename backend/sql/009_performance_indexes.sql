-- Safe, additive, idempotent performance indexes for high-frequency EvidenceTrace filters and sorts.
-- Never drops or alters existing tables, constraints, RLS policies, or forensic records.

CREATE INDEX IF NOT EXISTS idx_cases_status_created ON cases(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_case_members_user_status ON case_members(user_id, assignment_status);
CREATE INDEX IF NOT EXISTS idx_evidence_created_at ON evidence_items(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_evidence_root_gen_created ON evidence_items(root_evidence_id, generation, created_at);
CREATE INDEX IF NOT EXISTS idx_custody_status_created ON custody_events(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_custody_receiver_status ON custody_events(receiver_id, status);
CREATE INDEX IF NOT EXISTS idx_access_audit_created ON access_audit_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_verify_result_created ON verification_logs(result, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_notif_user_read_created ON notifications(user_id, is_read, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_approvals_status_created ON approval_requests(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_approvals_req_by ON approval_requests(requested_by_id, status);
CREATE INDEX IF NOT EXISTS idx_sec_audit_outcome_created ON security_audit_logs(outcome, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_blockchain_actor ON blockchain_transactions(actor_id);
CREATE INDEX IF NOT EXISTS idx_blockchain_block_desc ON blockchain_transactions(block_number DESC);
