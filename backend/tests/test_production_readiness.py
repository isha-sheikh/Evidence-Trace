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
    ]
    assert apply_migrations("", dry_run=True) == names

    sql_005 = (Path(__file__).resolve().parents[1] / "sql" / "005_phase3_workflow_and_rbac.sql").read_text(encoding="utf-8")
    assert "DROP POLICY IF EXISTS cases_select_policy ON cases;" in sql_005
    assert "CREATE POLICY cases_select_policy ON cases" in sql_005
