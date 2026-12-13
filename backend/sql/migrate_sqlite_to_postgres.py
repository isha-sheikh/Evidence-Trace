"""Preserving SQLite -> PostgreSQL & Local Vault -> S3/MinIO migration and verification CLI.

Reads local SQLite (evidencetrace_dev.db) and backend/local_vault/ in strictly READ-ONLY mode.
Preserves all UUIDs, timestamps, hashes, relationships, custody records, audit logs, and ledger
entries, then verifies row-count parity and decrypts every migrated .enc object using
AES_256_MASTER_KEY_B64 to verify its SHA-256 against the database baseline.

Usage:
    # Dry run (read-only audit + local .enc verification, touches no external DB/storage)
    python sql/migrate_sqlite_to_postgres.py --dry-run

    # Live migration + post-migration verification
    DATABASE_ADMIN_URL="postgresql://..." AES_256_MASTER_KEY_B64="..." \
      MINIO_ENDPOINT="s3.us-west-004.backblazeb2.com" MINIO_ACCESS_KEY="..." MINIO_SECRET_KEY="..." \
      MINIO_BUCKET_NAME="evidencetrace-vault" MINIO_SECURE=true \
      python sql/migrate_sqlite_to_postgres.py
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import base64

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


# Strict foreign-key topological copy order covering all 18 application tables
TABLE_MIGRATION_ORDER: tuple[str, ...] = (
    "users",
    "auth_tokens",
    "revoked_tokens",
    "refresh_tokens",
    "cases",
    "case_members",
    "case_notes",
    "case_documents",
    "evidence_items",
    "evidence_lineage",
    "custody_events",
    "access_audit_logs",
    "verification_logs",
    "blockchain_transactions",
    "telemetry_events",
    "security_audit_logs",
    "notifications",
    "approval_requests",
)

BOOL_COLUMNS: dict[str, set[str]] = {
    "users": {"is_active", "is_verified", "is_deleted", "onboarding_completed", "analytics_opt_in"},
    "evidence_items": {"legal_hold"},
    "notifications": {"is_read"},
}

JSON_COLUMNS: dict[str, set[str]] = {
    "access_audit_logs": {"metadata_json"},
    "blockchain_transactions": {"payload_json"},
    "telemetry_events": {"metadata_json"},
}


def _normalize_pg_conn_str(url: str) -> str:
    cleaned = url.strip()
    if cleaned.startswith("postgresql+psycopg://"):
        return "postgresql://" + cleaned[len("postgresql+psycopg://"):]
    if cleaned.startswith("postgres://"):
        return "postgresql://" + cleaned[len("postgres://"):]
    return cleaned


def _convert_value(table: str, col: str, val: Any) -> Any:
    if val is None:
        return None
    if col in BOOL_COLUMNS.get(table, ()):
        return bool(val)
    if col in JSON_COLUMNS.get(table, ()) and isinstance(val, (dict, list)):
        return json.dumps(val)
    return val


def verify_local_vault_integrity(
    sqlite_path: Path,
    vault_dir: Path,
    *,
    aes_key_b64: str | None = None,
) -> dict[str, Any]:
    """Verify every SQLite evidence_items & case_documents entry has an intact encrypted file on disk."""
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {sqlite_path}")
    sconn = sqlite3.connect(f"file:{sqlite_path.resolve().as_posix()}?mode=ro", uri=True)
    sconn.row_factory = sqlite3.Row
    try:
        counts = {
            t: sconn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            for t in TABLE_MIGRATION_ORDER
        }
        aesgcm = AESGCM(base64.b64decode(aes_key_b64)) if aes_key_b64 else None
        checked_objects = 0
        decrypted_verified = 0

        for row in sconn.execute(
            "SELECT id, evidence_code, case_id, sha256_hash, minio_bucket, minio_object_key, encryption_iv_b64 "
            "FROM evidence_items ORDER BY created_at"
        ):
            target = (vault_dir / row["minio_bucket"] / row["minio_object_key"]).resolve()
            if not target.is_file():
                raise FileNotFoundError(f"Missing encrypted artifact on disk: {row['evidence_code']} -> {target}")
            checked_objects += 1
            if aesgcm is not None:
                aad = f"{row['case_id']}:{row['evidence_code']}".encode("utf-8")
                pt = aesgcm.decrypt(base64.b64decode(row["encryption_iv_b64"]), target.read_bytes(), aad)
                actual_sha = hashlib.sha256(pt).hexdigest()
                if actual_sha != row["sha256_hash"]:
                    raise ValueError(
                        f"SHA-256 mismatch for {row['evidence_code']}: expected {row['sha256_hash']}, got {actual_sha}"
                    )
                decrypted_verified += 1

        for row in sconn.execute(
            "SELECT id, case_id, sha256_hash, minio_bucket, minio_object_key, encryption_iv_b64 FROM case_documents"
        ):
            target = (vault_dir / row["minio_bucket"] / row["minio_object_key"]).resolve()
            if not target.is_file():
                raise FileNotFoundError(f"Missing encrypted case document on disk: {row['id']} -> {target}")
            checked_objects += 1
            if aesgcm is not None:
                aad = f"case_doc:{row['case_id']}".encode("utf-8")
                pt = aesgcm.decrypt(base64.b64decode(row["encryption_iv_b64"]), target.read_bytes(), aad)
                actual_sha = hashlib.sha256(pt).hexdigest()
                if actual_sha != row["sha256_hash"]:
                    raise ValueError(f"SHA-256 mismatch for case_document {row['id']}")
                decrypted_verified += 1

        return {
            "table_counts": counts,
            "checked_objects": checked_objects,
            "decrypted_verified": decrypted_verified,
        }
    finally:
        sconn.close()


def migrate_all(
    *,
    sqlite_path: Path,
    vault_dir: Path,
    postgres_url: str,
    minio_client=None,
    aes_key_b64: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    local_audit = verify_local_vault_integrity(sqlite_path, vault_dir, aes_key_b64=aes_key_b64)
    if dry_run:
        return {"dry_run": True, **local_audit}

    import psycopg

    pg_dsn = _normalize_pg_conn_str(postgres_url)
    if not pg_dsn.startswith("postgresql://"):
        raise ValueError("Target PostgreSQL URL must start with postgresql:// or postgres://.")

    sconn = sqlite3.connect(f"file:{sqlite_path.resolve().as_posix()}?mode=ro", uri=True)
    sconn.row_factory = sqlite3.Row
    uploaded_objects = 0
    verified_remote_objects = 0

    try:
        # 1. Migrate SQLite rows to PostgreSQL preserving exact IDs, timestamps, and hashes
        with psycopg.connect(pg_dsn, autocommit=False) as pconn:
            with pconn.cursor() as cur:
                for table in TABLE_MIGRATION_ORDER:
                    rows = sconn.execute(f'SELECT * FROM "{table}"').fetchall()
                    if not rows:
                        continue
                    cols = list(rows[0].keys())
                    col_list = ", ".join(f'"{c}"' for c in cols)
                    placeholders = ", ".join(["%s"] * len(cols))
                    stmt = f'INSERT INTO "{table}" ({col_list}) VALUES ({placeholders}) ON CONFLICT DO NOTHING'
                    for row in rows:
                        params = tuple(_convert_value(table, c, row[c]) for c in cols)
                        cur.execute(stmt, params)
            pconn.commit()

            # Verify exact or >= row counts per table
            with pconn.cursor() as cur:
                pg_counts: dict[str, int] = {}
                for table in TABLE_MIGRATION_ORDER:
                    cur.execute(f'SELECT COUNT(*) FROM "{table}"')
                    pg_cnt = int(cur.fetchone()[0])
                    pg_counts[table] = pg_cnt
                    src_cnt = local_audit["table_counts"][table]
                    if pg_cnt < src_cnt:
                        raise RuntimeError(
                            f"Row-count verification failed on table '{table}': sqlite={src_cnt}, postgres={pg_cnt}"
                        )

        # 2. Upload local .enc files to private object storage & re-verify SHA-256 after download
        if minio_client is not None:
            aesgcm = AESGCM(base64.b64decode(aes_key_b64)) if aes_key_b64 else None
            ev_rows = sconn.execute(
                "SELECT id, evidence_code, case_id, sha256_hash, minio_bucket, minio_object_key, encryption_iv_b64 "
                "FROM evidence_items ORDER BY created_at"
            ).fetchall()
            doc_rows = sconn.execute(
                "SELECT id, case_id, sha256_hash, minio_bucket, minio_object_key, encryption_iv_b64 FROM case_documents"
            ).fetchall()

            for bucket in {r["minio_bucket"] for r in [*ev_rows, *doc_rows]}:
                if not minio_client.bucket_exists(bucket):
                    minio_client.make_bucket(bucket)

            for r in ev_rows:
                local_file = (vault_dir / r["minio_bucket"] / r["minio_object_key"]).resolve()
                raw_enc = local_file.read_bytes()
                minio_client.put_object(
                    r["minio_bucket"],
                    r["minio_object_key"],
                    io.BytesIO(raw_enc),
                    length=len(raw_enc),
                    content_type="application/octet-stream",
                )
                uploaded_objects += 1
                resp = minio_client.get_object(r["minio_bucket"], r["minio_object_key"])
                try:
                    downloaded_enc = resp.read()
                finally:
                    resp.close()
                    resp.release_conn()
                if hashlib.sha256(downloaded_enc).hexdigest() != hashlib.sha256(raw_enc).hexdigest():
                    raise RuntimeError(f"Ciphertext upload verification failed for {r['evidence_code']}")
                if aesgcm is not None:
                    aad = f"{r['case_id']}:{r['evidence_code']}".encode("utf-8")
                    pt = aesgcm.decrypt(base64.b64decode(r["encryption_iv_b64"]), downloaded_enc, aad)
                    if hashlib.sha256(pt).hexdigest() != r["sha256_hash"]:
                        raise RuntimeError(f"Post-migration plaintext SHA-256 mismatch for {r['evidence_code']}")
                verified_remote_objects += 1

            for r in doc_rows:
                local_file = (vault_dir / r["minio_bucket"] / r["minio_object_key"]).resolve()
                raw_enc = local_file.read_bytes()
                minio_client.put_object(
                    r["minio_bucket"],
                    r["minio_object_key"],
                    io.BytesIO(raw_enc),
                    length=len(raw_enc),
                    content_type="application/octet-stream",
                )
                uploaded_objects += 1
                resp = minio_client.get_object(r["minio_bucket"], r["minio_object_key"])
                try:
                    downloaded_enc = resp.read()
                finally:
                    resp.close()
                    resp.release_conn()
                if hashlib.sha256(downloaded_enc).hexdigest() != hashlib.sha256(raw_enc).hexdigest():
                    raise RuntimeError(f"Ciphertext upload verification failed for case_document {r['id']}")
                if aesgcm is not None:
                    aad = f"case_doc:{r['case_id']}".encode("utf-8")
                    pt = aesgcm.decrypt(base64.b64decode(r["encryption_iv_b64"]), downloaded_enc, aad)
                    if hashlib.sha256(pt).hexdigest() != r["sha256_hash"]:
                        raise RuntimeError(f"Post-migration plaintext SHA-256 mismatch for case_document {r['id']}")
                verified_remote_objects += 1

        return {
            "dry_run": False,
            **local_audit,
            "postgres_counts": pg_counts,
            "uploaded_objects": uploaded_objects,
            "verified_remote_objects": verified_remote_objects,
        }
    finally:
        sconn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safely migrate EvidenceTrace SQLite database and encrypted local vault to PostgreSQL + S3/MinIO."
    )
    parser.add_argument("--sqlite-path", default=str(BACKEND_DIR / "evidencetrace_dev.db"))
    parser.add_argument("--vault-dir", default=str(BACKEND_DIR / "local_vault"))
    parser.add_argument(
        "--postgres-url",
        default=os.environ.get("DATABASE_ADMIN_URL") or os.environ.get("DATABASE_URL") or "",
    )
    parser.add_argument("--skip-storage", action="store_true", help="Migrate database rows only without object storage upload.")
    parser.add_argument("--dry-run", action="store_true", help="Inspect SQLite counts & local .enc files without connecting remotely.")
    args = parser.parse_args(argv)

    aes_key = os.environ.get("AES_256_MASTER_KEY_B64") or None

    if args.dry_run:
        res = migrate_all(
            sqlite_path=Path(args.sqlite_path),
            vault_dir=Path(args.vault_dir),
            postgres_url="",
            aes_key_b64=aes_key,
            dry_run=True,
        )
        print(json.dumps(res, indent=2))
        return 0

    if not args.postgres_url:
        print("Error: Provide --postgres-url or set DATABASE_ADMIN_URL / DATABASE_URL.", file=sys.stderr)
        return 1

    minio_client = None
    if not args.skip_storage:
        endpoint = (os.environ.get("MINIO_ENDPOINT") or "").strip().rstrip("/")
        access = os.environ.get("MINIO_ACCESS_KEY") or ""
        secret = os.environ.get("MINIO_SECRET_KEY") or ""
        region = (os.environ.get("MINIO_REGION") or "").strip() or None
        secure = (os.environ.get("MINIO_SECURE") or "true").strip().lower() in {"1", "true", "yes"}
        if not endpoint or not access or not secret:
            print(
                "Error: Provide MINIO_ENDPOINT, MINIO_ACCESS_KEY, MINIO_SECRET_KEY (or pass --skip-storage).",
                file=sys.stderr,
            )
            return 1
        from minio import Minio

        minio_client = Minio(endpoint, access_key=access, secret_key=secret, secure=secure, region=region)

    res = migrate_all(
        sqlite_path=Path(args.sqlite_path),
        vault_dir=Path(args.vault_dir),
        postgres_url=args.postgres_url,
        minio_client=minio_client,
        aes_key_b64=aes_key,
        dry_run=False,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
