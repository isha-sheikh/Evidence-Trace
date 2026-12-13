-- EvidenceTrace Idempotent PostgreSQL Migration 006 (Phase 4)
-- Adds persistent per-user theme preference ('dark' | 'light') to users table.

BEGIN;

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS theme_preference VARCHAR(16) NOT NULL DEFAULT 'dark';

COMMIT;
