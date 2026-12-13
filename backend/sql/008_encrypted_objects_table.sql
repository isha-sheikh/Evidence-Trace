-- EvidenceTrace Idempotent PostgreSQL Migration 008
-- Adds persistent AES-256-GCM encrypted blob storage inside PostgreSQL (`encrypted_objects`)
-- for deployments without external MinIO/Backblaze object storage (`STORAGE_BACKEND=postgres`).

BEGIN;

CREATE TABLE IF NOT EXISTS encrypted_objects (
    object_key VARCHAR(512) PRIMARY KEY,
    bucket VARCHAR(128) NOT NULL,
    ciphertext BYTEA NOT NULL,
    byte_size BIGINT NOT NULL CHECK (byte_size > 0),
    ciphertext_sha256 CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Prevent in-place modification of encrypted blobs, and allow DELETE only for uncommitted upload rollbacks
CREATE OR REPLACE FUNCTION guard_encrypted_object_mutation()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'Forensic immutability violation: encrypted_objects cannot be updated in place';
    END IF;
    IF TG_OP = 'DELETE' THEN
        IF EXISTS (SELECT 1 FROM evidence_items WHERE minio_object_key = OLD.object_key)
           OR EXISTS (SELECT 1 FROM case_documents WHERE minio_object_key = OLD.object_key) THEN
            RAISE EXCEPTION 'Forensic immutability violation: committed encrypted evidence object % cannot be deleted', OLD.object_key;
        END IF;
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_guard_encrypted_objects ON encrypted_objects;
CREATE TRIGGER trg_guard_encrypted_objects
BEFORE UPDATE OR DELETE ON encrypted_objects
FOR EACH ROW EXECUTE FUNCTION guard_encrypted_object_mutation();

GRANT SELECT, INSERT, DELETE ON encrypted_objects TO evidencetrace_app;
GRANT SELECT ON encrypted_objects TO evidencetrace_auditor;

COMMIT;
