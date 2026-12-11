-- EvidenceTrace Idempotent PostgreSQL Migration 002
-- Safely upgrades existing PostgreSQL databases initialized prior to:
--   1. UNIQUE constraint on blockchain_transactions(block_number)
--   2. Updated evidence_update_policy allowing pending custody receivers to acknowledge transfers
--
-- Usage (run as database owner/superuser, safe to re-run):
--   psql "$DATABASE_ADMIN_URL" -v ON_ERROR_STOP=1 -f backend/sql/002_unique_block_and_custody_rls.sql

BEGIN;

-- 1. Verify no duplicate block_number rows exist before enforcing UNIQUE constraint
DO $$
DECLARE
    dup_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO dup_count
    FROM (
        SELECT block_number
        FROM blockchain_transactions
        GROUP BY block_number
        HAVING COUNT(*) > 1
    ) dups;

    IF dup_count > 0 THEN
        RAISE EXCEPTION 'Cannot add UNIQUE constraint on blockchain_transactions(block_number): found % duplicate block_number group(s). Inspect and resolve before migrating.', dup_count;
    END IF;
END
$$;

-- 2. Add UNIQUE constraint on blockchain_transactions(block_number) only if not already present
DO $$
DECLARE
    has_unique BOOLEAN;
BEGIN
    SELECT EXISTS (
        SELECT 1
        FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
        WHERE c.conrelid = 'blockchain_transactions'::regclass
          AND c.contype = 'u'
          AND a.attname = 'block_number'
          AND array_length(c.conkey, 1) = 1
    ) INTO has_unique;

    IF NOT has_unique THEN
        ALTER TABLE blockchain_transactions
            ADD CONSTRAINT uq_blockchain_transactions_block_number UNIQUE (block_number);
    END IF;
END
$$;

-- 3. Update evidence_update_policy on evidence_items so pending custody receivers can acknowledge transfers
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

COMMIT;
