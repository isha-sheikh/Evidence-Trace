"""Tests for Railway production config normalization, cross-origin cookies, SQL migrations, and S3/MinIO wiring."""

from __future__ import annotations

import base64
import os
import secrets
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.responses import Response

from app.core.config import Settings
from app.services.storage import EvidenceStorageService
from sql.apply_migrations import apply_migrations, list_migration_files


def _valid_prod_kwargs(**overrides) -> dict:
    base = {
        "APP_ENV": "production",
        "FRONTEND_URL": "https://evidencetrace.vercel.app",
        "ALLOWED_ORIGINS": "https://evidencetrace.vercel.app/",
        "TRUST_PROXY_HEADERS": True,
        "COOKIE_SAMESITE": "none",
        "DATABASE_URL": "postgresql://evidencetrace_app:StrongPass123!@postgres.railway.internal:5432/railway",
        "JWT_SECRET_KEY": secrets.token_urlsafe(48),
        "AES_256_MASTER_KEY_B64": base64.b64encode(os.urandom(32)).decode("ascii"),
        "FABRIC_LEDGER_SIGNING_KEY": secrets.token_hex(32),
        "STORAGE_BACKEND": "minio",
        "MINIO_ENDPOINT": "storage.example.org:9000",
        "MINIO_ACCESS_KEY": "minioaccess",
        "MINIO_SECRET_KEY": "miniosecret123",
        "MINIO_BUCKET_NAME": "evidencetrace-vault",
        "MINIO_SECURE": True,
        "FABRIC_MODE": "simulation",
        "EMAIL_MODE": "smtp",
        "SMTP_HOST": "smtp.gmail.com",
        "SMTP_PORT": 587,
        "SMTP_USE_TLS": True,
        "SMTP_USERNAME": "alerts@example.org",
        "SMTP_PASSWORD": "app-password-token",
    }
    base.update(overrides)
    return base


def test_production_database_url_and_cors_normalization():
    cfg_pg = Settings(**_valid_prod_kwargs(DATABASE_URL="postgres://u:p@db.internal:5432/railway"))
    assert cfg_pg.DATABASE_URL.startswith("postgresql+psycopg://u:p@db.internal:5432/railway")

    cfg_pg2 = Settings(**_valid_prod_kwargs(DATABASE_URL="postgresql://u:p@db.internal:5432/railway"))
    assert cfg_pg2.DATABASE_URL.startswith("postgresql+psycopg://u:p@db.internal:5432/railway")

    assert cfg_pg2.cors_origins == ["https://evidencetrace.vercel.app"]
    assert Settings.model_fields["MAX_UPLOAD_SIZE_BYTES"].default == 50 * 1024 * 1024
    assert cfg_pg2.COOKIE_SAMESITE == "none"


def test_production_config_rejects_unsafe_cookie_and_endpoint_schemes():
    with pytest.raises(ValueError, match="MINIO_ENDPOINT"):
        Settings(**_valid_prod_kwargs(MINIO_ENDPOINT="https://storage.example.org"))

    with pytest.raises(ValueError, match="COOKIE_SAMESITE=none"):
        Settings(
            APP_ENV="development",
            COOKIE_SAMESITE="none",
            AES_256_MASTER_KEY_B64=base64.b64encode(os.urandom(32)).decode("ascii"),
        )

    # Ephemeral local storage is rejected in production; persistent postgres storage works without MinIO keys
    with pytest.raises(ValueError, match="STORAGE_BACKEND"):
        Settings(**_valid_prod_kwargs(STORAGE_BACKEND="local"))

    pg_storage_cfg = Settings(
        **_valid_prod_kwargs(STORAGE_BACKEND="postgres", MINIO_ACCESS_KEY="", MINIO_SECRET_KEY="")
    )
    assert pg_storage_cfg.STORAGE_BACKEND == "postgres"


def test_refresh_cookie_uses_configured_samesite_and_secure_in_production():
    from types import SimpleNamespace

    from starlette.requests import Request

    from app.api.v1.auth import _clear_refresh_cookie, _issue_refresh_cookie
    from app.core.config import get_settings

    prod_settings = Settings(**_valid_prod_kwargs(COOKIE_SAMESITE="none"))
    mock_db = MagicMock()
    req = Request({"type": "http", "method": "POST", "path": "/api/v1/auth/login", "headers": [], "client": ("10.0.0.2", 12345)})
    resp = Response()

    with patch("app.api.v1.auth.get_settings", return_value=prod_settings):
        _issue_refresh_cookie(mock_db, resp, user=SimpleNamespace(id="u-1"), request=req)
        set_hdr_lower = (resp.headers.get("set-cookie") or "").lower()
        assert "httponly" in set_hdr_lower
        assert "secure" in set_hdr_lower
        assert "samesite=none" in set_hdr_lower

        clr = Response()
        _clear_refresh_cookie(clr)
        clr_hdr = clr.headers.get("set-cookie", "").lower()
        assert "secure" in clr_hdr
        assert "samesite=none" in clr_hdr

    get_settings.cache_clear()


def test_minio_storage_uses_region_and_aes_encryption_compatible():
    prod_settings = Settings(**_valid_prod_kwargs(MINIO_REGION="auto", MAX_UPLOAD_SIZE_BYTES=50 * 1024 * 1024))
    captured: dict = {}

    class FakeMinio:
        def __init__(self, endpoint, access_key, secret_key, secure, region=None):
            captured["init"] = {
                "endpoint": endpoint,
                "access_key": access_key,
                "secret_key": secret_key,
                "secure": secure,
                "region": region,
            }

        def bucket_exists(self, bucket):
            return True

        def put_object(self, bucket, object_key, stream, length, content_type):
            captured["put"] = {
                "bucket": bucket,
                "object_key": object_key,
                "ciphertext": stream.read(),
                "length": length,
                "content_type": content_type,
            }

        def get_object(self, bucket, object_key):
            resp = MagicMock()
            resp.read.return_value = captured["put"]["ciphertext"]
            return resp

    with (
        patch("app.services.storage.get_settings", return_value=prod_settings),
        patch("app.core.security.get_settings", return_value=prod_settings),
        patch("app.services.storage.Minio", FakeMinio),
    ):
        svc = EvidenceStorageService()
        plaintext = b"%PDF-1.7\nforensic payload"
        bucket, key, iv_b64 = svc.store_encrypted("case-1", "EVD-1", "report.pdf", plaintext)
        assert bucket == "evidencetrace-vault"
        assert captured["init"]["region"] == "auto"
        assert captured["init"]["secure"] is True
        assert captured["put"]["ciphertext"] != plaintext

        decrypted = svc.retrieve_decrypted(bucket, key, iv_b64, "case-1", "EVD-1")
        assert decrypted == plaintext


def test_postgres_migration_order_and_rls_policy_fix():
    files = list_migration_files()
    names = [f.name for f in files]
    assert names == [
        "001_schema_and_rls.sql",
        "002_unique_block_and_custody_rls.sql",
        "003_forensic_modules_upgrade.sql",
        "004_phase1_roles_refresh_and_rls.sql",
        "005_phase3_workflow_and_rbac.sql",
        "006_phase4_theme_preference.sql",
        "007_canonical_senior_investigator_role.sql",
        "008_encrypted_objects_table.sql",
        "009_performance_indexes.sql",
    ]
    assert apply_migrations("", dry_run=True) == names

    sql_005 = (Path(__file__).resolve().parents[1] / "sql" / "005_phase3_workflow_and_rbac.sql").read_text(encoding="utf-8")
    assert "DROP POLICY IF EXISTS cases_select_policy ON cases;" in sql_005
    assert "CREATE POLICY cases_select_policy ON cases" in sql_005


def test_postgres_persistent_encrypted_blob_storage_roundtrip(client):
    prod_settings = Settings(
        **_valid_prod_kwargs(STORAGE_BACKEND="postgres", MINIO_ACCESS_KEY="", MINIO_SECRET_KEY="")
    )
    with (
        patch("app.services.storage.get_settings", return_value=prod_settings),
        patch("app.core.security.get_settings", return_value=prod_settings),
    ):
        svc = EvidenceStorageService()
        health = svc.check_health()
        assert health == {"backend": "postgres", "healthy": True, "endpoint": "postgresql:encrypted_objects"}

        raw = b"%PDF-1.7\nforensic evidence stored in encrypted_objects"
        bucket, key, iv_b64 = svc.store_encrypted("case-pg-1", "EVD-PG-1", "artifact.pdf", raw)
        assert bucket == "evidencetrace-vault"
        assert svc.retrieve_decrypted(bucket, key, iv_b64, "case-pg-1", "EVD-PG-1") == raw

        # Rollback deletion removes uncommitted blob cleanly
        svc.delete_object(bucket, key)
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            svc.retrieve_decrypted(bucket, key, iv_b64, "case-pg-1", "EVD-PG-1")
        assert exc_info.value.status_code == 404


def test_gmail_smtp_config_validation_and_ssl_465_delivery():
    from app.services.email_service import EmailDeliveryError, EmailService

    # Missing/invalid SMTP settings must not crash startup (reported safely via email_configuration_issue and send-time error)
    missing_pw = Settings(**_valid_prod_kwargs(EMAIL_MODE="smtp", SMTP_HOST="smtp.gmail.com", SMTP_PASSWORD=""))
    assert "SMTP_PASSWORD" in (missing_pw.email_configuration_issue() or "")
    with patch("app.services.email_service.get_settings", return_value=missing_pw):
        with pytest.raises(EmailDeliveryError, match="SMTP_PASSWORD"):
            EmailService().send_email(to_email="u@example.org", subject="Test", body_text="Body")

    bad_from = Settings(**_valid_prod_kwargs(EMAIL_MODE="smtp", SMTP_FROM_EMAIL="invalid-sender"))
    assert "SMTP_FROM_EMAIL" in (bad_from.email_configuration_issue() or "")
    with patch("app.services.email_service.get_settings", return_value=bad_from):
        with pytest.raises(EmailDeliveryError, match="SMTP_FROM_EMAIL"):
            EmailService().send_email(to_email="u@example.org", subject="Test", body_text="Body")

    ssl_settings = Settings(
        **_valid_prod_kwargs(
            EMAIL_MODE="smtp",
            SMTP_HOST="smtp.gmail.com",
            SMTP_PORT=465,
            SMTP_USE_TLS=True,
            SMTP_USERNAME="forensics@gmail.com",
            SMTP_PASSWORD="gmail-app-password-token",
            SMTP_FROM_EMAIL="forensics@gmail.com",
            SMTP_FROM_NAME="EvidenceTrace",
        )
    )
    sent: dict = {}

    class FakeSSLSMTP:
        def __init__(self, host, port, timeout=15, context=None):
            sent["host"] = host
            sent["port"] = port
            sent["has_context"] = context is not None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def login(self, user, pw):
            sent["login"] = (user, pw)

        def send_message(self, msg):
            sent["from"] = msg["From"]
            sent["to"] = msg["To"]

    with (
        patch("app.services.email_service.get_settings", return_value=ssl_settings),
        patch("app.services.email_service.smtplib.SMTP_SSL", FakeSSLSMTP),
    ):
        res = EmailService().send_email(
            to_email="investigator@example.org",
            subject="Verify Account",
            body_text="Verify link",
        )
        assert res.delivered is True
        assert res.mode == "smtp"
        assert sent["host"] == "smtp.gmail.com"
        assert sent["port"] == 465
        assert sent["has_context"] is True
        assert sent["from"] == "EvidenceTrace <forensics@gmail.com>"
        assert sent["to"] == "investigator@example.org"


def test_sqlite_to_postgres_migration_preserves_data_and_verifies_hashes(tmp_path: Path):
    import hashlib
    import sqlite3
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from sql.migrate_sqlite_to_postgres import TABLE_MIGRATION_ORDER, migrate_all

    aes_key = os.urandom(32)
    aes_b64 = base64.b64encode(aes_key).decode("ascii")
    plaintext = b"%PDF-1.7\nforensic evidence stream"
    sha256_hex = hashlib.sha256(plaintext).hexdigest()
    nonce = os.urandom(12)
    aad = b"case-uuid-1:EVD-2026-001"
    ciphertext = AESGCM(aes_key).encrypt(nonce, plaintext, aad)
    iv_b64 = base64.b64encode(nonce).decode("ascii")

    vault_dir = tmp_path / "vault"
    obj_key = "cases/case-uuid-1/EVD-2026-001/doc.pdf.enc"
    enc_path = vault_dir / "evidencetrace-vault" / obj_key
    enc_path.parent.mkdir(parents=True, exist_ok=True)
    enc_path.write_bytes(ciphertext)

    sqlite_file = tmp_path / "src.db"
    sc = sqlite3.connect(sqlite_file)
    for t in TABLE_MIGRATION_ORDER:
        if t == "users":
            sc.execute(
                "CREATE TABLE users (id TEXT, email TEXT, full_name TEXT, role TEXT, password_hash TEXT, "
                "is_active INTEGER, is_verified INTEGER, is_deleted INTEGER, onboarding_completed INTEGER, analytics_opt_in INTEGER)"
            )
            sc.execute(
                "INSERT INTO users VALUES ('u-1','a@b.org','Analyst','Forensic Investigator','hash',1,1,0,1,1)"
            )
        elif t == "evidence_items":
            sc.execute(
                "CREATE TABLE evidence_items (id TEXT, evidence_code TEXT, case_id TEXT, sha256_hash TEXT, "
                "minio_bucket TEXT, minio_object_key TEXT, encryption_iv_b64 TEXT, legal_hold INTEGER, created_at TEXT)"
            )
            sc.execute(
                "INSERT INTO evidence_items VALUES (?,?,?,?,?,?,?,?,?)",
                ("ev-1", "EVD-2026-001", "case-uuid-1", sha256_hex, "evidencetrace-vault", obj_key, iv_b64, 0, "2026-12-13T00:00:00Z"),
            )
        elif t == "case_documents":
            sc.execute(
                "CREATE TABLE case_documents (id TEXT, case_id TEXT, sha256_hash TEXT, minio_bucket TEXT, minio_object_key TEXT, encryption_iv_b64 TEXT)"
            )
        else:
            sc.execute(f"CREATE TABLE \"{t}\" (id TEXT)")
    sc.commit()
    sc.close()

    # Dry-run checks local vault integrity & SHA-256 without external connections
    dry = migrate_all(sqlite_path=sqlite_file, vault_dir=vault_dir, postgres_url="", aes_key_b64=aes_b64, dry_run=True)
    assert dry["dry_run"] is True
    assert dry["checked_objects"] == 1
    assert dry["decrypted_verified"] == 1

    # Mock target Postgres & MinIO bucket and verify live migration path end-to-end
    pg_tables: dict[str, list[tuple]] = {t: [] for t in TABLE_MIGRATION_ORDER}
    stored_objects: dict[tuple[str, str], bytes] = {}

    class FakePgCursor:
        def __init__(self) -> None:
            self._last_count = 0

        def execute(self, sql: str, params=None) -> None:
            if sql.startswith("INSERT INTO "):
                tname = sql.split('"')[1]
                pg_tables[tname].append(params)
            elif sql.startswith("SELECT COUNT(*) FROM "):
                tname = sql.split('"')[1]
                self._last_count = len(pg_tables[tname])

        def fetchone(self):
            return (self._last_count,)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class FakePgConn:
        def cursor(self):
            return FakePgCursor()

        def commit(self) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class FakeMinioBucket:
        def bucket_exists(self, _b):
            return True

        def put_object(self, bucket, key, stream, length, content_type):
            stored_objects[(bucket, key)] = stream.read()

        def get_object(self, bucket, key):
            resp = MagicMock()
            resp.read.return_value = stored_objects[(bucket, key)]
            return resp

    with patch("psycopg.connect", return_value=FakePgConn()):
        res = migrate_all(
            sqlite_path=sqlite_file,
            vault_dir=vault_dir,
            postgres_url="postgresql://postgres:pass@db.neon.tech:5432/neondb?sslmode=require",
            minio_client=FakeMinioBucket(),
            aes_key_b64=aes_b64,
            dry_run=False,
        )

    assert res["dry_run"] is False
    assert res["postgres_counts"]["users"] == 1
    assert res["postgres_counts"]["evidence_items"] == 1
    assert res["uploaded_objects"] == 1
    assert res["verified_remote_objects"] == 1


def test_production_cors_500_headers_docs_disabled_and_login_flow(tmp_path: Path):
    import uuid
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from app.core.config import get_settings
    from app.db.models import StrUUID, User
    from app.db import session as db_session
    from app.main import create_app
    from tests.conftest import create_verified_user

    # Verify StrUUID converts PostgreSQL-style uuid.UUID values back to str
    u_id = uuid.uuid4()
    conv = StrUUID()
    assert conv.process_result_value(u_id, None) == str(u_id)
    assert isinstance(conv.process_result_value(u_id, None), str)
    assert conv.process_bind_param(u_id, None) == str(u_id)

    prod_env = {
        "APP_ENV": "production",
        "FRONTEND_URL": "https://evidencetrace.vercel.app",
        "ALLOWED_ORIGINS": "https://evidencetrace.vercel.app,https://evidencetrace-a2izvb266-byte-forge-ba64.vercel.app",
        "ALLOWED_ORIGIN_REGEX": r"^https://evidencetrace-[a-z0-9-]+-byte-forge-ba64\.vercel\.app$",
        "TRUST_PROXY_HEADERS": "true",
        "COOKIE_SAMESITE": "none",
        "DATABASE_URL": "postgresql://evidencetrace_app:StrongPass123!@pg.internal:5432/evidencetrace",
        "STORAGE_BACKEND": "postgres",
        "EMAIL_MODE": "smtp",
        "SMTP_HOST": "smtp.gmail.com",
        "SMTP_PORT": "587",
        "SMTP_USE_TLS": "true",
        "SMTP_USERNAME": "forensics.sender@gmail.com",
        "SMTP_PASSWORD": "gmail-app-password-token",
        "SMTP_FROM_EMAIL": "forensics.sender@gmail.com",
        "SMTP_FROM_NAME": "EvidenceTrace",
    }

    # Verify overly permissive regex is rejected in production
    with pytest.raises(ValueError, match="ALLOWED_ORIGIN_REGEX"):
        Settings(**_valid_prod_kwargs(ALLOWED_ORIGIN_REGEX=".*"))

    user_id = create_verified_user(
        email="prod.login.check@example.org",
        full_name="Prod Login Checker",
        role="Forensic Investigator",
    )
    assert user_id

    with patch.dict(os.environ, prod_env, clear=False):
        get_settings.cache_clear()
        prod_app = create_app()
        prod_client = TestClient(prod_app, raise_server_exceptions=False)

        # 1. Docs stay disabled in production (404)
        docs_res = prod_client.get("/docs")
        assert docs_res.status_code == 404

        # 2. Health check succeeds and reports schema status
        health_res = prod_client.get("/health")
        assert health_res.status_code == 200
        assert health_res.json()["status"] == "ok"
        assert health_res.json()["database_schema"] == "ready"

        # 3. CORS preflight allows both main Vercel domain and deployment alias origin (plus regex match)
        for allowed_origin in (
            "https://evidencetrace.vercel.app",
            "https://evidencetrace-a2izvb266-byte-forge-ba64.vercel.app",
            "https://evidencetrace-5j01zjzs1-byte-forge-ba64.vercel.app",
        ):
            opt = prod_client.options(
                "/api/v1/auth/login",
                headers={
                    "Origin": allowed_origin,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                },
            )
            assert opt.status_code == 200, opt.text
            assert opt.headers.get("access-control-allow-origin") == allowed_origin
            assert opt.headers.get("access-control-allow-credentials") == "true"

        disallowed = prod_client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "https://evil.example.org",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert disallowed.status_code == 400
        assert "access-control-allow-origin" not in disallowed.headers

        # 4. Real POST /api/v1/auth/login succeeds cross-origin with CORS headers and Secure SameSite=None cookie
        login_res = prod_client.post(
            "/api/v1/auth/login",
            headers={"Origin": "https://evidencetrace-a2izvb266-byte-forge-ba64.vercel.app"},
            json={"email": "prod.login.check@example.org", "password": "ForensicPass!2026"},
        )
        assert login_res.status_code == 200, login_res.text
        assert login_res.headers.get("access-control-allow-origin") == "https://evidencetrace-a2izvb266-byte-forge-ba64.vercel.app"
        assert login_res.json()["user"]["email"] == "prod.login.check@example.org"
        assert login_res.json()["access_token"]

        # 5. Unhandled exception (500) preserves CORS and security headers so browsers receive ApiError(500)
        with patch("app.api.v1.auth.verify_password", side_effect=RuntimeError("simulated db failure")):
            err_res = prod_client.post(
                "/api/v1/auth/login",
                headers={"Origin": "https://evidencetrace.vercel.app"},
                json={"email": "prod.login.check@example.org", "password": "ForensicPass!2026"},
            )
        assert err_res.status_code == 500
        assert err_res.json() == {"detail": "An internal server error occurred."}
        assert err_res.headers.get("access-control-allow-origin") == "https://evidencetrace.vercel.app"
        assert err_res.headers.get("access-control-allow-credentials") == "true"
        assert err_res.headers.get("x-content-type-options") == "nosniff"

    get_settings.cache_clear()


def test_postgres_jsonb_dialect_compilation_and_safe_db_error_logging(client):
    from sqlalchemy import insert, select
    from sqlalchemy.dialects import postgresql, sqlite
    from sqlalchemy.exc import ProgrammingError
    from starlette.requests import Request
    from app.db.models import AccessAuditLog, BlockchainTransaction, SecurityAuditLog, TelemetryEvent
    from app.db import session as db_session
    from app.main import _log_unhandled_exception

    pg_dialect = postgresql.dialect(driver="psycopg")
    sqlite_dialect = sqlite.dialect()

    affected = [
        (AccessAuditLog, AccessAuditLog.metadata_json, "metadata_json"),
        (BlockchainTransaction, BlockchainTransaction.payload_json, "payload_json"),
        (TelemetryEvent, TelemetryEvent.metadata_json, "metadata_json"),
        (SecurityAuditLog, SecurityAuditLog.details_json, "details_json"),
    ]
    for model_cls, _col_attr, col_name in affected:
        model_attr_type = model_cls.__table__.c[col_name].type
        assert model_attr_type.compile(dialect=pg_dialect) == "JSONB"
        assert model_attr_type.compile(dialect=sqlite_dialect) == "JSON"

        stmt_sql = str(insert(model_cls).compile(dialect=pg_dialect))
        assert f"%({col_name})s::JSONB" in stmt_sql
        assert f"%({col_name})s::JSON)" not in stmt_sql
        assert f"%({col_name})s::JSON," not in stmt_sql

    # SQLite runtime compatibility remains intact for telemetry & security audit logging
    tel_res = client.post(
        "/api/v1/telemetry",
        json={"category": "analytics", "event_name": "page_view", "route": "/login", "metadata": {"source": "test"}},
    )
    assert tel_res.status_code == 202
    assert tel_res.json() == {"accepted": True}

    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "nonexistent.jsonb.check@example.org", "password": "InvalidPassword123!"},
    )
    assert bad_login.status_code == 401
    with db_session.SessionLocal() as db:
        tel_rows = db.execute(select(TelemetryEvent)).scalars().all()
        audit_rows = db.execute(select(SecurityAuditLog)).scalars().all()
        assert len(tel_rows) == 1
        assert tel_rows[0].metadata_json == {"source": "test"}
        assert len(audit_rows) == 1
        assert audit_rows[0].details_json == {"reason": "account_not_found"}

    # Safe DBAPIError logging records SQLSTATE + redacted diagnostic without leaking secrets or SQL params
    class FakePgError(Exception):
        sqlstate = "42804"

        def __str__(self) -> str:
            return (
                'column "details_json" is of type jsonb but expression is of type json '
                'at postgresql://neondb_owner:SuperSecretPass@ep-host.neon.tech/neondb '
                'token=secret-jwt-value'
            )

    db_err = ProgrammingError(
        "INSERT INTO security_audit_logs VALUES (:secret_param)",
        {"secret_param": "TopSecretParamValue123!"},
        FakePgError(),
    )
    req = Request({"type": "http", "method": "POST", "path": "/api/v1/auth/login", "headers": []})
    logged_records: list[str] = []

    with patch("app.main.logger.error", side_effect=lambda msg, *args: logged_records.append(msg % args)):
        _log_unhandled_exception(req, db_err)

    assert len(logged_records) == 1
    log_line = logged_records[0]
    assert "ProgrammingError" in log_line
    assert "sqlstate=42804" in log_line
    assert 'column "details_json" is of type jsonb' in log_line
    assert "SuperSecretPass" not in log_line
    assert "neondb_owner" not in log_line
    assert "TopSecretParamValue123!" not in log_line
    assert "secret-jwt-value" not in log_line


def test_postgres_uuid_dialect_binding_across_models():
    import uuid
    from sqlalchemy import create_engine, insert
    from sqlalchemy.dialects import sqlite
    from app.db.models import (
        AccessAuditLog,
        ApprovalRequest,
        AuthToken,
        EvidenceItem,
        RefreshToken,
        SecurityAuditLog,
        StrUUID,
        TelemetryEvent,
        User,
        VerificationLog,
    )

    pg_engine = create_engine("postgresql+psycopg://u:p@localhost/d")
    pg_dialect = pg_engine.dialect
    sqlite_dialect = sqlite.dialect()
    assert pg_dialect._bind_typing_render_casts is True

    expected_uuid_cols = {
        TelemetryEvent: ("id", "user_id"),
        SecurityAuditLog: ("id", "user_id"),
        AccessAuditLog: ("id", "evidence_id", "user_id"),
        VerificationLog: ("id", "evidence_id", "verified_by_id"),
        EvidenceItem: ("id", "case_id", "parent_evidence_id", "root_evidence_id", "archived_by_id", "current_custodian_id", "registered_by_id"),
        RefreshToken: ("id", "user_id", "family_id", "replaced_by_id"),
        User: ("id",),
        AuthToken: ("id", "user_id"),
        ApprovalRequest: ("id", "entity_id", "requested_by_id", "reviewed_by_id"),
    }

    for model_cls, uuid_cols in expected_uuid_cols.items():
        compiled_insert = str(insert(model_cls).compile(dialect=pg_dialect))
        for col_name in uuid_cols:
            col_type = model_cls.__table__.c[col_name].type
            assert isinstance(col_type, StrUUID)
            assert col_type.compile(dialect=pg_dialect) == "UUID"
            assert col_type.compile(dialect=sqlite_dialect) == "VARCHAR(36)"
            assert f"%({col_name})s::UUID" in compiled_insert, compiled_insert
            assert f"%({col_name})s::VARCHAR" not in compiled_insert, compiled_insert

    # Verify telemetry INSERT specifically binds id/user_id as UUID and metadata_json as JSONB
    tel_sql = str(
        insert(TelemetryEvent)
        .values(
            id=str(uuid.uuid4()),
            user_id=None,
            category="analytics",
            event_name="login_view",
            metadata_json={"ok": "1"},
        )
        .compile(dialect=pg_dialect)
    )
    assert "%(id)s::UUID" in tel_sql
    assert "%(user_id)s::UUID" in tel_sql
    assert "%(metadata_json)s::JSONB" in tel_sql
    assert "%(id)s::VARCHAR" not in tel_sql

    # Verify SecurityAuditLog.entity_id remains VARCHAR(64) (matches 003 DDL) while id/user_id bind as UUID
    audit_sql = str(insert(SecurityAuditLog).compile(dialect=pg_dialect))
    assert "%(id)s::UUID" in audit_sql
    assert "%(user_id)s::UUID" in audit_sql
    assert "%(entity_id)s::VARCHAR" in audit_sql
    assert "%(details_json)s::JSONB" in audit_sql

    # Verify StrUUID returns str from both PostgreSQL UUID objects and strings (API boundary compatibility)
    sample_uuid = uuid.uuid4()
    bp = StrUUID().bind_processor(pg_dialect)
    rp = StrUUID().result_processor(pg_dialect, None)
    assert (bp(sample_uuid) if bp else str(sample_uuid)) == str(sample_uuid)
    assert isinstance(rp(sample_uuid), str)
    assert rp(sample_uuid) == str(sample_uuid)


def test_postgres_enum_columns_and_dashboard_audit_end_to_end(client):
    from sqlalchemy import String, cast, create_engine, func, insert, or_, select
    from sqlalchemy.dialects import sqlite
    from app.db.models import (
        AccessAuditLog,
        CustodyEvent,
        EvidenceItem,
        ForensicCase,
        SecurityAuditLog,
        VerificationLog,
    )
    from tests.conftest import create_verified_user, login_token

    pg_engine = create_engine("postgresql+psycopg://u:p@localhost/d")
    pg_dialect = pg_engine.dialect
    sqlite_dialect = sqlite.dialect()

    enum_cols = [
        (EvidenceItem, "evidence_type", "evidence_type_enum", "document"),
        (EvidenceItem, "custody_status", "custody_status_enum", "REGISTERED"),
        (AccessAuditLog, "action", "audit_action_enum", "VIEW"),
        (VerificationLog, "result", "verification_result_enum", "VERIFIED_MATCH"),
    ]
    for model_cls, col_name, pg_type_name, sample_val in enum_cols:
        col = model_cls.__table__.c[col_name]
        assert col.type.compile(dialect=pg_dialect) == pg_type_name
        assert col.type.compile(dialect=sqlite_dialect).startswith("VARCHAR(")

        ins_sql = str(insert(model_cls).compile(dialect=pg_dialect))
        assert f"%({col_name})s::VARCHAR" not in ins_sql, ins_sql

        where_sql = str(select(func.count(model_cls.id)).where(col == sample_val).compile(dialect=pg_dialect))
        assert "::VARCHAR" not in where_sql, where_sql

    # Verify SecurityAuditLog.entity_id subqueries cast UUID to VARCHAR cleanly
    cast_sql = str(
        select(SecurityAuditLog)
        .where(
            or_(
                SecurityAuditLog.entity_id.in_(select(cast(EvidenceItem.id, String))),
                SecurityAuditLog.entity_id.in_(select(cast(ForensicCase.id, String))),
                SecurityAuditLog.entity_id.in_(select(cast(CustodyEvent.id, String))),
            )
        )
        .compile(dialect=pg_dialect)
    )
    assert "CAST(evidence_items.id AS VARCHAR)" in cast_sql
    assert "CAST(cases.id AS VARCHAR)" in cast_sql
    assert "CAST(custody_events.id AS VARCHAR)" in cast_sql

    # End-to-end verification across Dashboard and all primary forensic modules
    create_verified_user(email="dash.admin@example.org", full_name="Dash Admin", role="Administrator")
    create_verified_user(email="dash.inv@example.org", full_name="Dash Investigator", role="Forensic Investigator")
    create_verified_user(email="dash.recv@example.org", full_name="Dash Receiver", role="Police Officer")

    adm_tok = login_token(client, "dash.admin@example.org")
    inv_tok = login_token(client, "dash.inv@example.org")
    adm_h = {"Authorization": f"Bearer {adm_tok}"}
    inv_h = {"Authorization": f"Bearer {inv_tok}"}

    # 1. Dashboard loads cleanly for both Administrator and non-privileged Investigator
    assert client.get("/api/v1/dashboard/summary", headers=adm_h).status_code == 200
    assert client.get("/api/v1/dashboard/summary", headers=inv_h).status_code == 200

    # 2. Case creation + Evidence upload + Derivative + Verify + Audit + Blockchain + Notifications
    case_res = client.post(
        "/api/v1/cases",
        headers=inv_h,
        json={"case_number": "CASE-PG-E2E-001", "title": "PostgreSQL Dashboard Fix Verification", "priority": "HIGH"},
    )
    assert case_res.status_code == 201, case_res.text
    case_id = case_res.json()["id"]

    ev_res = client.post(
        "/api/v1/evidence",
        headers=inv_h,
        data={"case_id": case_id, "title": "System Audit Extract", "evidence_type": "log", "purpose": "Verify full pipeline"},
        files={"file": ("sys.log", b"2026-12-14T00:00:00Z boot ok\n", "text/plain")},
    )
    assert ev_res.status_code == 201, ev_res.text
    ev_id = ev_res.json()["id"]

    # Invalid enum/UUID filter guards return empty list cleanly without 500
    assert client.get("/api/v1/evidence?evidence_type=nonexistent", headers=inv_h).json() == []
    assert client.get("/api/v1/evidence?custody_status=BOGUS", headers=inv_h).json() == []
    assert client.get("/api/v1/blockchain/transactions?entity_id=not-a-uuid", headers=inv_h).status_code == 200

    ver_res = client.post(
        f"/api/v1/verify/{ev_id}",
        headers=inv_h,
        data={"notes": "Baseline verification"},
        files={"file": ("sys.log", b"2026-12-14T00:00:00Z boot ok\n", "text/plain")},
    )
    assert ver_res.status_code == 200, ver_res.text
    assert ver_res.json()["result"] == "VERIFIED_MATCH"

    # Re-check Dashboard, Access/Security Audit, Blockchain, Notifications, and Admin overview after live records exist
    inv_dash = client.get("/api/v1/dashboard/summary", headers=inv_h)
    assert inv_dash.status_code == 200, inv_dash.text
    assert inv_dash.json()["metrics"]["total_cases"] == 1
    assert inv_dash.json()["metrics"]["total_evidence"] == 1
    assert inv_dash.json()["metrics"]["verified_match"] == 1

    assert client.get("/api/v1/dashboard/summary", headers=adm_h).status_code == 200
    assert client.get("/api/v1/audit", headers=inv_h).status_code == 200
    assert client.get("/api/v1/audit/security", headers=inv_h).status_code == 200
    assert client.get("/api/v1/blockchain/status", headers=inv_h).status_code == 200
    assert client.get("/api/v1/blockchain/transactions", headers=inv_h).status_code == 200
    assert client.get("/api/v1/notifications/unread-count", headers=inv_h).status_code == 200
    assert client.get("/api/v1/users/admin/overview", headers=adm_h).status_code == 200


def test_smtp_error_no_secret_leak_case_insensitive_email_and_admin_restoration(client):
    import smtplib
    from app.services.admin_bootstrap import get_user_role_summary, promote_first_administrator
    from app.db import session as db_session
    from tests.conftest import create_verified_user, login_token

    # 1. Verified user login succeeds without calling EmailService.send_email
    create_verified_user(email="existing.admin@example.org", full_name="Orig Admin", role="Administrator")
    create_verified_user(email="existing.inv@example.org", full_name="Orig Investigator", role="Forensic Investigator")

    with patch("app.services.email_service.EmailService.send_email") as mock_send:
        adm_tok = login_token(client, "EXISTING.ADMIN@EXAMPLE.ORG")
        inv_tok = login_token(client, "Existing.Inv@Example.Org")
        assert adm_tok and inv_tok
        mock_send.assert_not_called()

    # 2. Case-insensitive duplicate registration is rejected (409)
    dup_res = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Existing.Inv@Example.Org",
            "full_name": "Duplicate Check",
            "organization": "Forensics Unit",
            "password": "ForensicPass!2026",
        },
    )
    assert dup_res.status_code == 409

    # 3. SMTP failure surfaces clear error without leaking Gmail App Password
    prod_smtp = Settings(
        **_valid_prod_kwargs(
            EMAIL_MODE="smtp",
            SMTP_HOST="smtp.gmail.com",
            SMTP_PORT=587,
            SMTP_USE_TLS=True,
            SMTP_USERNAME="forensics@gmail.com",
            SMTP_PASSWORD="gmail-secret-app-password-never-leak",
            SMTP_FROM_EMAIL="forensics@gmail.com",
            SMTP_FROM_NAME="EvidenceTrace",
        )
    )

    class AuthFailSMTP:
        def __init__(self, *_a, **_kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def login(self, *_a):
            raise smtplib.SMTPAuthenticationError(535, b"Bad credentials")

        def send_message(self, *_a):
            pass

    with (
        patch("app.services.email_service.get_settings", return_value=prod_smtp),
        patch("app.services.email_service.smtplib.SMTP", AuthFailSMTP),
    ):
        reg_err = client.post(
            "/api/v1/auth/register",
            json={
                "email": "other.investigator@example.org",
                "full_name": "Other Investigator",
                "organization": "Forensics Unit",
                "password": "ForensicPass!2026",
            },
        )
        assert reg_err.status_code == 502
        detail = reg_err.json()["detail"]
        assert "SMTP authentication failed" in detail
        assert "gmail-secret-app-password-never-leak" not in detail

    # 4. Read-only role summary & RBAC + Admin user management checks
    with db_session.SessionLocal() as db:
        summary = get_user_role_summary(db)
        assert summary["total_accounts"] == 2
        assert summary["by_role"]["Administrator"] == 1
        assert summary["by_role"]["Forensic Investigator"] == 1
        assert summary["duplicate_emails_count"] == 0

        # Simulate pre-admin DB state by temporarily checking promote_first_administrator rejects duplicate admin
        from app.services.admin_bootstrap import AdminBootstrapError
        with pytest.raises(AdminBootstrapError):
            promote_first_administrator(db, email="existing.inv@example.org", actor_email="cli:op", method="cli")

    # Non-admin cannot access Admin endpoints
    assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {inv_tok}"}).status_code == 403
    assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {adm_tok}"}).status_code == 200


def test_gmail_smtp_registration_resend_verify_and_password_reset_flow(client):
    import re
    import smtplib
    from urllib.parse import parse_qs, urlparse
    from app.services.email_service import EmailService

    sent_messages: list[dict] = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            self.host = host
            self.port = port
            self.timeout = timeout
            self.events: list[str] = []
            self.tls_context = None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def ehlo(self):
            self.events.append("ehlo")

        def starttls(self, context=None):
            self.events.append("starttls")
            self.tls_context = context

        def login(self, user, password):
            self.events.append(f"login:{user}")
            assert user == "forensics.sender@gmail.com"
            assert password == "abcd efgh ijkl mnop"

        def send_message(self, msg):
            self.events.append("send_message")
            sent_messages.append(
                {
                    "host": self.host,
                    "port": self.port,
                    "events": list(self.events),
                    "has_ssl_context": self.tls_context is not None,
                    "from": msg["From"],
                    "to": msg["To"],
                    "subject": msg["Subject"],
                    "body": msg.get_content(),
                }
            )

    gmail_settings = Settings(
        **_valid_prod_kwargs(
            EMAIL_MODE="smtp",
            SMTP_HOST="smtp.gmail.com",
            SMTP_PORT=587,
            SMTP_USE_TLS=False,  # Even if omitted, port 587 must enforce STARTTLS
            SMTP_USERNAME="forensics.sender@gmail.com",
            SMTP_PASSWORD="abcd efgh ijkl mnop",
            SMTP_FROM_EMAIL="forensics.sender@gmail.com",
            SMTP_FROM_NAME="EvidenceTrace",
        )
    )

    with (
        patch("app.services.email_service.get_settings", return_value=gmail_settings),
        patch("app.api.v1.auth.get_settings", return_value=gmail_settings),
        patch("app.services.email_service.smtplib.SMTP", FakeSMTP),
    ):
        # 1. Registration sends verification email via Gmail STARTTLS SMTP
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": "gmail.analyst@example.org",
                "full_name": "Gmail SMTP Analyst",
                "organization": "Digital Forensics Lab",
                "password": "StrongGmail!2026",
            },
        )
        assert reg.status_code == 201, reg.text
        assert reg.json()["delivery_mode"] == "smtp"
        assert len(sent_messages) == 1
        assert sent_messages[0]["host"] == "smtp.gmail.com"
        assert sent_messages[0]["port"] == 587
        assert sent_messages[0]["events"] == ["ehlo", "starttls", "ehlo", "login:forensics.sender@gmail.com", "send_message"]
        assert sent_messages[0]["has_ssl_context"] is True
        assert sent_messages[0]["from"] == "EvidenceTrace <forensics.sender@gmail.com>"
        assert sent_messages[0]["to"] == "gmail.analyst@example.org"

        # Extract initial verification token
        m1 = re.search(r"https?://[^\s]+verify-email\?token=([A-Za-z0-9\-_]+)", sent_messages[0]["body"])
        assert m1 is not None
        first_token = m1.group(1)

        # 2. Resend verification sends a fresh token and invalidates the old one
        resend = client.post("/api/v1/auth/resend-verification", json={"email": "gmail.analyst@example.org"})
        assert resend.status_code == 200
        assert resend.json()["delivery_mode"] == "smtp"
        assert len(sent_messages) == 2
        m2 = re.search(r"https?://[^\s]+verify-email\?token=([A-Za-z0-9\-_]+)", sent_messages[1]["body"])
        assert m2 is not None
        second_token = m2.group(1)
        assert second_token != first_token

        # Old token must be rejected; latest token verifies account
        assert client.post("/api/v1/auth/verify-email", json={"token": first_token}).status_code == 400
        assert client.post("/api/v1/auth/verify-email", json={"token": second_token}).status_code == 200

        # 3. Verified user signs in and RBAC remains enforced (Forensic Investigator != Administrator)
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": "gmail.analyst@example.org", "password": "StrongGmail!2026"},
        )
        assert login_res.status_code == 200, login_res.text
        jwt_tok = login_res.json()["access_token"]
        assert login_res.json()["user"]["role"] == "Forensic Investigator"
        assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {jwt_tok}"}).status_code == 403

        # 4. Forgot-password & reset-password via Gmail SMTP
        forgot = client.post("/api/v1/auth/forgot-password", json={"email": "gmail.analyst@example.org"})
        assert forgot.status_code == 200
        assert len(sent_messages) == 3
        m_reset = re.search(r"https?://[^\s]+reset-password\?token=([A-Za-z0-9\-_]+)", sent_messages[2]["body"])
        assert m_reset is not None
        reset_tok = m_reset.group(1)

        reset = client.post(
            "/api/v1/auth/reset-password",
            json={"token": reset_tok, "new_password": "UpdatedGmail!2026"},
        )
        assert reset.status_code == 200
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "gmail.analyst@example.org", "password": "UpdatedGmail!2026"},
            ).status_code
            == 200
        )

    # 5. Graceful failure handling & zero secret leakage on SMTPAuthenticationError / TimeoutError / SMTPException
    secret_app_pw = "super-secret-gmail-app-pw"
    fail_settings = Settings(
        **_valid_prod_kwargs(
            EMAIL_MODE="smtp",
            SMTP_HOST="smtp.gmail.com",
            SMTP_PORT=587,
            SMTP_USE_TLS=True,
            SMTP_USERNAME="forensics.sender@gmail.com",
            SMTP_PASSWORD=secret_app_pw,
            SMTP_FROM_EMAIL="forensics.sender@gmail.com",
            SMTP_FROM_NAME="EvidenceTrace",
        )
    )

    for exc_instance, expected_fragment in [
        (smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted"), "SMTP authentication failed"),
        (TimeoutError("timed out"), "timed out"),
        (smtplib.SMTPException("relay denied"), "SMTP email delivery failed"),
    ]:
        class FailingSMTP:
            def __init__(self, *_args, **_kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def ehlo(self):
                pass

            def starttls(self, context=None):
                pass

            def login(self, *_args):
                raise exc_instance

            def send_message(self, *_args):
                pass

        logged: list[str] = []
        with (
            patch("app.services.email_service.get_settings", return_value=fail_settings),
            patch("app.services.email_service.smtplib.SMTP", FailingSMTP),
            patch("app.services.email_service.logger.error", side_effect=lambda msg, *a: logged.append(msg % a)),
        ):
            fail_res = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "smtp.error.check@example.org",
                    "full_name": "SMTP Error Check",
                    "organization": "Lab",
                    "password": "StrongGmail!2026",
                },
            )
            assert fail_res.status_code == 502
            assert expected_fragment in fail_res.json()["detail"]
            assert secret_app_pw not in fail_res.json()["detail"]
            assert all(secret_app_pw not in entry for entry in logged)


def test_render_port_binding_nonblocking_lifespan_and_health_resilience():
    import socket
    import subprocess
    import sys
    import time
    import httpx
    from fastapi.testclient import TestClient
    from app.core.config import get_settings
    from app.db import session as db_session
    from app.main import create_app

    # 1. PostgreSQL engine sets bounded connect_timeout=5 so cold DB never hangs startup indefinitely
    pg_eng = db_session._build_engine("postgresql+psycopg://u:p@localhost:5432/db")
    try:
        # Verify _check_database_schema / /health returns 200 even if DB connection fails
        prod_env = {
            "APP_ENV": "production",
            "DATABASE_URL": "postgresql://u:p@localhost:5432/db",
            "STORAGE_BACKEND": "postgres",
            "EMAIL_MODE": "smtp",
            "SMTP_HOST": "smtp.gmail.com",
            "SMTP_PORT": "587",
            "SMTP_USE_TLS": "true",
            "SMTP_USERNAME": "forensics@gmail.com",
            "SMTP_PASSWORD": "gmail-app-password-token",
            "SMTP_FROM_EMAIL": "forensics@gmail.com",
        }
        with patch.dict(os.environ, prod_env, clear=False):
            get_settings.cache_clear()
            app = create_app()
            with patch.object(db_session.engine, "connect", side_effect=TimeoutError("simulated Neon wake timeout")):
                t0 = time.monotonic()
                with TestClient(app) as c:
                    elapsed = time.monotonic() - t0
                    assert elapsed < 2.0
                    h = c.get("/health")
                    assert h.status_code == 200
                    body = h.json()
                    assert body["status"] == "ok"
                    assert body["database_connected"] is False
                    assert body["database_schema"] == "unavailable"
    finally:
        pg_eng.dispose()
        get_settings.cache_clear()

    # 2. Verify Dockerfile binds 0.0.0.0:${PORT:-8000} cleanly
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text(encoding="utf-8")
    assert "--host 0.0.0.0" in dockerfile
    assert "${PORT:-8000}" in dockerfile

    # 3. Boot real Uvicorn subprocess on 0.0.0.0:$PORT and verify /health responds HTTP 200
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        free_port = s.getsockname()[1]

    backend_dir = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PORT"] = str(free_port)
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", str(free_port), "--workers", "1"],
        cwd=str(backend_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        health_body = None
        for _ in range(40):
            try:
                r = httpx.get(f"http://127.0.0.1:{free_port}/health", timeout=1.0)
                if r.status_code == 200:
                    health_body = r.json()
                    break
            except Exception:
                time.sleep(0.25)
        assert health_body is not None, "Uvicorn did not respond on 0.0.0.0:$PORT/health"
        assert health_body["status"] == "ok"
        assert health_body["database_connected"] is True
        assert health_body["database_schema"] == "ready"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_brevo_https_email_lifecycle_retries_resilience_and_secret_redaction(client):
    import re
    import httpx
    from fastapi.testclient import TestClient
    from app.core.config import get_settings
    from app.db import session as db_session
    from app.main import create_app

    secret_api_key = "xkeysib-super-secret-brevo-key-never-leak"

    # 1. Missing Brevo credentials in production MUST NOT crash app startup or /health
    incomplete_env = {
        "APP_ENV": "production",
        "DATABASE_URL": "postgresql://u:p@localhost:5432/db",
        "STORAGE_BACKEND": "postgres",
        "EMAIL_MODE": "brevo",
        "BREVO_API_KEY": "",
        "BREVO_FROM_EMAIL": "",
    }
    with patch.dict(os.environ, incomplete_env, clear=False):
        get_settings.cache_clear()
        incomplete_app = create_app()
        with patch.object(db_session.engine, "connect", side_effect=TimeoutError("skip remote connect")):
            with TestClient(incomplete_app) as c:
                h = c.get("/health")
                assert h.status_code == 200
                assert h.json()["email_mode"] == "brevo"
                assert h.json()["email_configured"] is False
    get_settings.cache_clear()

    brevo_settings = Settings(
        **_valid_prod_kwargs(
            EMAIL_MODE="brevo",
            BREVO_API_KEY=secret_api_key,
            BREVO_FROM_EMAIL="ishasheikh117@gmail.com",
            BREVO_FROM_NAME="EvidenceTrace",
            EMAIL_RETRY_ATTEMPTS=2,
        )
    )
    assert brevo_settings.email_configuration_issue() is None

    sent_requests: list[dict] = []
    call_counter = {"count": 0}

    class FakeBrevoClient:
        def __init__(self, timeout=15.0):
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, url, json=None, headers=None):
            call_counter["count"] += 1
            # Simulate transient 503 on very first register send, succeeding on retry
            if call_counter["count"] == 1:
                return httpx.Response(status_code=503, json={"message": "temporary upstream overload"})
            sent_requests.append({"url": url, "json": json, "headers": headers})
            return httpx.Response(status_code=201, json={"messageId": f"<msg-{len(sent_requests)}@brevo>"})

    with (
        patch("app.services.email_service.get_settings", return_value=brevo_settings),
        patch("app.api.v1.auth.get_settings", return_value=brevo_settings),
        patch("app.services.email_service.httpx.Client", FakeBrevoClient),
        patch("app.services.email_service.time.sleep", return_value=None),
    ):
        # 2. Registration succeeds via HTTPS port 443 Brevo API after transient 503 retry
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": "Brevo.Analyst@Example.Org",
                "full_name": "Brevo HTTPS Analyst",
                "organization": "Digital Forensics Lab",
                "password": "StrongBrevo!2026",
            },
        )
        assert reg.status_code == 201, reg.text
        assert reg.json()["delivery_mode"] == "brevo"
        assert len(sent_requests) == 1
        assert sent_requests[0]["url"] == "https://api.brevo.com/v3/smtp/email"
        assert sent_requests[0]["headers"]["api-key"] == secret_api_key
        assert sent_requests[0]["json"]["sender"] == {"name": "EvidenceTrace", "email": "ishasheikh117@gmail.com"}
        assert sent_requests[0]["json"]["to"] == [{"email": "brevo.analyst@example.org"}]
        assert '<a href="https://evidencetrace.vercel.app/verify-email?token=' in sent_requests[0]["json"]["htmlContent"]

        m1 = re.search(r"https?://[^\s]+verify-email\?token=([A-Za-z0-9\-_]+)", sent_requests[0]["json"]["textContent"])
        assert m1 is not None
        first_token = m1.group(1)

        # 3. Resend verification invalidates old token and verifies account cleanly
        resend = client.post("/api/v1/auth/resend-verification", json={"email": "brevo.analyst@example.org"})
        assert resend.status_code == 200
        assert resend.json()["delivery_mode"] == "brevo"
        assert len(sent_requests) == 2
        m2 = re.search(r"https?://[^\s]+verify-email\?token=([A-Za-z0-9\-_]+)", sent_requests[1]["json"]["textContent"])
        assert m2 is not None
        second_token = m2.group(1)
        assert second_token != first_token

        assert client.post("/api/v1/auth/verify-email", json={"token": first_token}).status_code == 400
        assert client.post("/api/v1/auth/verify-email", json={"token": second_token}).status_code == 200

        # 4. Verified user logs in (case-insensitive) and non-admin RBAC blocks admin endpoints
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": "BREVO.ANALYST@example.org", "password": "StrongBrevo!2026"},
        )
        assert login_res.status_code == 200, login_res.text
        tok = login_res.json()["access_token"]
        assert login_res.json()["user"]["role"] == "Forensic Investigator"
        assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {tok}"}).status_code == 403

        # 5. Repeated forgot-password invalidates older token; latest token resets password & logs in
        forgot1 = client.post("/api/v1/auth/forgot-password", json={"email": "brevo.analyst@example.org"})
        assert forgot1.status_code == 200
        forgot = client.post("/api/v1/auth/forgot-password", json={"email": "brevo.analyst@example.org"})
        assert forgot.status_code == 200
        assert len(sent_requests) == 4
        m_old_reset = re.search(
            r"https?://[^\s]+reset-password\?token=([A-Za-z0-9\-_]+)",
            sent_requests[2]["json"]["textContent"],
        )
        m_reset = re.search(
            r"https?://[^\s]+reset-password\?token=([A-Za-z0-9\-_]+)",
            sent_requests[3]["json"]["textContent"],
        )
        assert m_old_reset is not None and m_reset is not None
        assert '<a href="https://evidencetrace.vercel.app/reset-password?token=' in sent_requests[3]["json"]["htmlContent"]
        assert (
            client.post(
                "/api/v1/auth/reset-password",
                json={"token": m_old_reset.group(1), "new_password": "UpdatedBrevo!2026"},
            ).status_code
            == 400
        )
        reset = client.post(
            "/api/v1/auth/reset-password",
            json={"token": m_reset.group(1), "new_password": "UpdatedBrevo!2026"},
        )
        assert reset.status_code == 200
        # Single-use reset token cannot be reused
        assert (
            client.post(
                "/api/v1/auth/reset-password",
                json={"token": m_reset.group(1), "new_password": "UpdatedBrevoAgain!2026"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "brevo.analyst@example.org", "password": "UpdatedBrevo!2026"},
            ).status_code
            == 200
        )

    # 6. Brevo 403 / timeout errors redact API key in both HTTP response and logs
    for behavior in ("403", "timeout"):
        class ErrBrevoClient:
            def __init__(self, timeout=15.0):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def post(self, *_args, **_kwargs):
                if behavior == "timeout":
                    raise httpx.TimeoutException("connect timed out")
                return httpx.Response(
                    status_code=403,
                    json={"code": "unauthorized", "message": f"Invalid key {secret_api_key}"},
                )

        logged: list[str] = []
        with (
            patch("app.services.email_service.get_settings", return_value=brevo_settings),
            patch("app.services.email_service.httpx.Client", ErrBrevoClient),
            patch("app.services.email_service.time.sleep", return_value=None),
            patch("app.services.email_service.logger.error", side_effect=lambda msg, *a: logged.append(msg % a)),
        ):
            fail_res = client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"brevo.{behavior}@example.org",
                    "full_name": "Error Check",
                    "organization": "Lab",
                    "password": "StrongBrevo!2026",
                },
            )
            assert fail_res.status_code == 502
            assert secret_api_key not in fail_res.json()["detail"]
            assert all(secret_api_key not in entry for entry in logged)


def test_aes_master_key_validation_and_railway_settings():
    from pydantic import ValidationError

    # 1. Placeholder (which stripped of '_' had 29 Base64 chars) fails with explicit AES_256_MASTER_KEY_B64 guidance
    with pytest.raises(ValidationError, match="AES_256_MASTER_KEY_B64"):
        Settings(**_valid_prod_kwargs(AES_256_MASTER_KEY_B64="CHANGE_ME_BASE64_32_BYTE_AES256_KEY"))

    # 2. Truncated 29-char string fails clearly instead of raw binascii 29-char exception
    with pytest.raises(ValidationError, match="AES_256_MASTER_KEY_B64"):
        Settings(**_valid_prod_kwargs(AES_256_MASTER_KEY_B64="A" * 29))

    # 3. Placeholder or short FABRIC_LEDGER_SIGNING_KEY is rejected in production
    with pytest.raises(ValidationError, match="FABRIC_LEDGER_SIGNING_KEY"):
        Settings(**_valid_prod_kwargs(FABRIC_LEDGER_SIGNING_KEY="CHANGE_ME_SIMULATION_HMAC_KEY"))

    # 4. Quoted/whitespace-trimmed and URL-safe/unpadded 32-byte keys decode byte-for-byte identically
    raw_key = b"\x01\x23\x45\x67\x89\xab\xcd\xef" * 4
    std_b64 = base64.b64encode(raw_key).decode("ascii")
    url_unpadded = base64.urlsafe_b64encode(raw_key).decode("ascii").rstrip("=")

    cfg_std = Settings(**_valid_prod_kwargs(AES_256_MASTER_KEY_B64=f'  "{std_b64}"  '))
    cfg_url = Settings(**_valid_prod_kwargs(AES_256_MASTER_KEY_B64=url_unpadded))
    assert cfg_std.aes_master_key == raw_key
    assert cfg_url.aes_master_key == raw_key
    assert len(cfg_std.aes_master_key) == 32


def test_cors_preflight_origins_and_health_storage_probe():
    from fastapi.testclient import TestClient
    from app.core.config import get_settings
    from app.main import create_app

    # FRONTEND_URL is included automatically and JSON-array ALLOWED_ORIGINS / CORS_ORIGINS alias work cleanly
    json_origins_cfg = Settings(
        **_valid_prod_kwargs(
            FRONTEND_URL="https://evidencetrace.vercel.app/",
            ALLOWED_ORIGINS='["https://preview-1.vercel.app"]',
        )
    )
    assert "https://preview-1.vercel.app" in json_origins_cfg.cors_origins
    assert "https://evidencetrace.vercel.app" in json_origins_cfg.cors_origins

    # Test real OPTIONS preflight against /api/v1/auth/login and /api/v1/telemetry
    cors_env = {
        "APP_ENV": "production",
        "FRONTEND_URL": "https://evidencetrace.vercel.app",
        "ALLOWED_ORIGINS": "https://evidencetrace.vercel.app",
        "ALLOWED_ORIGIN_REGEX": r"^https://evidencetrace-[a-z0-9-]+-byte-forge-ba64\.vercel\.app$",
        "DATABASE_URL": "postgresql://u:p@localhost:5432/db",
        "STORAGE_BACKEND": "postgres",
        "EMAIL_MODE": "brevo",
        "COOKIE_SAMESITE": "none",
    }
    with patch.dict(os.environ, cors_env, clear=False):
        get_settings.cache_clear()
        app = create_app()
        with patch("app.main.EvidenceStorageService.check_health", return_value={"backend": "postgres", "healthy": True}):
            with TestClient(app) as c:
                for path in ("/api/v1/auth/login", "/api/v1/telemetry"):
                    opt = c.options(
                        path,
                        headers={
                            "Origin": "https://evidencetrace.vercel.app",
                            "Access-Control-Request-Method": "POST",
                            "Access-Control-Request-Headers": "authorization,content-type",
                        },
                    )
                    assert opt.status_code == 200, opt.text
                    assert opt.headers.get("access-control-allow-origin") == "https://evidencetrace.vercel.app"
                    assert opt.headers.get("access-control-allow-credentials") == "true"

                # Preview deployment URL also passes regex CORS preflight
                prev_opt = c.options(
                    "/api/v1/auth/login",
                    headers={
                        "Origin": "https://evidencetrace-nhzk2fxlo-byte-forge-ba64.vercel.app",
                        "Access-Control-Request-Method": "POST",
                    },
                )
                assert prev_opt.status_code == 200
                assert prev_opt.headers.get("access-control-allow-origin") == "https://evidencetrace-nhzk2fxlo-byte-forge-ba64.vercel.app"

                with (
                    patch("app.main.db_session.engine.connect"),
                    patch("app.main._check_database_schema", return_value="ready"),
                ):
                    h = c.get("/health")
                    assert h.status_code == 200
                    assert h.json()["database_connected"] is True
                    assert h.json()["storage_connected"] is True
                    assert h.json()["storage_status"] == "ready"

        # Hung MinIO/storage probe must NEVER block /health past 2.5s (prevents Railway healthcheck kill loop)
        import time

        def _slow_storage():
            time.sleep(6.0)
            return {"backend": "minio", "healthy": False}

        with (
            patch("app.main.EvidenceStorageService.check_health", side_effect=_slow_storage),
            patch("app.main.db_session.engine.connect", side_effect=TimeoutError("skip remote connect")),
        ):
            with TestClient(app) as c:
                t0 = time.monotonic()
                h = c.get("/health")
                elapsed = time.monotonic() - t0
                assert h.status_code == 200
                assert elapsed < 3.0
                assert h.json()["storage_connected"] is False
                assert h.json()["storage_status"] == "unavailable"
    get_settings.cache_clear()

    # Verify outer quotes & Neon 'psql ...' copy-paste normalization in production Settings
    quoted_cfg = Settings(
        **_valid_prod_kwargs(
            DATABASE_URL="psql 'postgresql://u:p@ep-neon.aws.neon.tech/neondb?sslmode=require&channel_binding=require'",
            JWT_SECRET_KEY=f'"{secrets.token_urlsafe(48)}"',
            FABRIC_LEDGER_SIGNING_KEY=f"'{secrets.token_hex(32)}'",
        )
    )
    assert quoted_cfg.DATABASE_URL.startswith("postgresql+psycopg://u:p@ep-neon.aws.neon.tech/neondb")
    assert not quoted_cfg.JWT_SECRET_KEY.startswith('"')
    assert not quoted_cfg.FABRIC_LEDGER_SIGNING_KEY.startswith("'")
