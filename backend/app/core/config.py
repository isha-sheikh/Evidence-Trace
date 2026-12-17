"""Application configuration with fail-closed production secret validation."""

from __future__ import annotations

import base64
import binascii
import os
import re
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_DIR = Path(__file__).resolve().parents[2]


def _strip_outer_quotes(value: object) -> str:
    cleaned = str(value).strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {'"', "'"}:
        cleaned = cleaned[1:-1].strip()
    return cleaned


def _load_or_create_dev_secret(name: str, generator) -> str:
    """Persist dev-only fallback secrets across local reloads without touching .env or test/prod."""
    if os.environ.get("APP_ENV", "development") != "development":
        return generator()
    if os.environ.get(name):
        return os.environ[name]
    secrets_file = _BACKEND_DIR / ".dev_secrets.local"
    data: dict[str, str] = {}
    if secrets_file.exists():
        try:
            import json
            data = json.loads(secrets_file.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    if isinstance(data.get(name), str) and data[name]:
        return data[name]
    value = generator()
    data[name] = value
    try:
        import json
        secrets_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(_PROJECT_ROOT / ".env"), str(_BACKEND_DIR / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    APP_ENV: Literal["development", "test", "production"] = "development"
    APP_NAME: str = "EvidenceTrace"
    APP_VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"

    FRONTEND_URL: str = "http://localhost:5173"
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    ALLOWED_ORIGIN_REGEX: str = ""
    TRUST_PROXY_HEADERS: bool = False

    DATABASE_URL: str = "sqlite:///./evidencetrace_dev.db"

    JWT_SECRET_KEY: str = Field(
        default_factory=lambda: _load_or_create_dev_secret("JWT_SECRET_KEY", lambda: secrets.token_urlsafe(48))
    )
    ADMIN_BOOTSTRAP_TOKEN: str = Field(
        default_factory=lambda: (
            _load_or_create_dev_secret("ADMIN_BOOTSTRAP_TOKEN", lambda: secrets.token_urlsafe(36))
            if os.environ.get("APP_ENV", "development") == "development"
            else ""
        )
    )
    INITIAL_ADMIN_EMAIL: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    EMAIL_VERIFY_TOKEN_EXPIRE_HOURS: int = 24
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 30

    AES_256_MASTER_KEY_B64: str = Field(
        default_factory=lambda: _load_or_create_dev_secret(
            "AES_256_MASTER_KEY_B64", lambda: base64.b64encode(os.urandom(32)).decode("ascii")
        )
    )

    STORAGE_BACKEND: Literal["postgres", "minio", "local"] = "local"
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = ""
    MINIO_SECRET_KEY: str = ""
    MINIO_BUCKET_NAME: str = "evidencetrace-vault"
    MINIO_REGION: str = ""
    MINIO_SECURE: bool = False
    LOCAL_VAULT_DIR: str = "./local_vault"
    MAX_UPLOAD_SIZE_BYTES: int = 50 * 1024 * 1024  # 50 MiB

    FABRIC_MODE: Literal["fabric", "simulation"] = "simulation"
    FABRIC_GATEWAY_URL: str = "http://localhost:8090"
    FABRIC_GATEWAY_API_KEY: str = ""
    FABRIC_CHANNEL_NAME: str = "evidencechannel"
    FABRIC_CHAINCODE_NAME: str = "evidencetrace"
    FABRIC_MSP_ID: str = "ForensicsOrg1MSP"
    FABRIC_LEDGER_SIGNING_KEY: str = Field(
        default_factory=lambda: _load_or_create_dev_secret("FABRIC_LEDGER_SIGNING_KEY", lambda: secrets.token_hex(32))
    )

    EMAIL_MODE: Literal["brevo", "smtp", "outbox"] = "outbox"
    EMAIL_OUTBOX_DIR: str = "./email_outbox"
    EMAIL_RETRY_ATTEMPTS: int = 2
    BREVO_API_KEY: str = ""
    BREVO_FROM_EMAIL: str = ""
    BREVO_FROM_NAME: str = "EvidenceTrace"
    BREVO_API_URL: str = "https://api.brevo.com/v3/smtp/email"
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@evidencetrace.local"
    SMTP_FROM_NAME: str = "EvidenceTrace"
    SMTP_USE_TLS: bool = False

    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 120
    AUTH_RATE_LIMIT_PER_MINUTE: int = 15
    UPLOAD_RATE_LIMIT_PER_MINUTE: int = 30

    @model_validator(mode="before")
    @classmethod
    def apply_env_aliases(cls, data: object) -> object:
        if isinstance(data, dict):
            updated = dict(data)
            if "ALLOWED_ORIGINS" not in updated and "allowed_origins" not in updated:
                alias_cors = os.environ.get("CORS_ORIGINS", "").strip()
                if alias_cors:
                    updated["ALLOWED_ORIGINS"] = alias_cors
            if "FRONTEND_URL" not in updated and "frontend_url" not in updated:
                alias_fe = os.environ.get("FRONTEND_ORIGIN", "").strip()
                if alias_fe:
                    updated["FRONTEND_URL"] = alias_fe
            return updated
        return data

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        url = _strip_outer_quotes(v)
        if url.lower().startswith("psql "):
            url = _strip_outer_quotes(url[5:])
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

    @field_validator(
        "JWT_SECRET_KEY",
        "FABRIC_LEDGER_SIGNING_KEY",
        "MINIO_ACCESS_KEY",
        "MINIO_SECRET_KEY",
        "INITIAL_ADMIN_EMAIL",
        "BREVO_API_KEY",
        "BREVO_FROM_EMAIL",
        "BREVO_FROM_NAME",
        "FRONTEND_URL",
        mode="before",
    )
    @classmethod
    def strip_secret_quotes(cls, v: str) -> str:
        return _strip_outer_quotes(v)

    @field_validator("COOKIE_SAMESITE", mode="before")
    @classmethod
    def normalize_cookie_samesite(cls, v: str) -> str:
        return _strip_outer_quotes(v).lower()

    @field_validator("MINIO_ENDPOINT")
    @classmethod
    def validate_minio_endpoint(cls, v: str) -> str:
        cleaned = _strip_outer_quotes(v).rstrip("/")
        if cleaned.startswith(("http://", "https://")):
            raise ValueError(
                "MINIO_ENDPOINT must be host[:port] without http:// or https:// scheme (use MINIO_SECURE instead)."
            )
        return cleaned

    @field_validator("AES_256_MASTER_KEY_B64", mode="before")
    @classmethod
    def normalize_aes_key_b64(cls, v: str) -> str:
        return _strip_outer_quotes(v)

    @field_validator("ALLOWED_ORIGINS")
    @classmethod
    def validate_origins(cls, v: str) -> str:
        return v.strip()

    @field_validator("ALLOWED_ORIGIN_REGEX")
    @classmethod
    def validate_origin_regex(cls, v: str) -> str:
        cleaned = v.strip()
        if cleaned:
            try:
                re.compile(cleaned)
            except re.error as exc:
                raise ValueError(f"Invalid ALLOWED_ORIGIN_REGEX: {exc}") from exc
        return cleaned

    @property
    def cors_origins(self) -> list[str]:
        raw = self.ALLOWED_ORIGINS.strip()
        parsed: list[str] = []
        if raw.startswith("[") and raw.endswith("]"):
            try:
                import json

                loaded = json.loads(raw)
                if isinstance(loaded, list):
                    parsed = [str(item).strip().strip("'\"").rstrip("/") for item in loaded if str(item).strip()]
            except Exception:
                parsed = []
        if not parsed:
            parsed = [o.strip().strip("'\"").rstrip("/") for o in raw.split(",") if o.strip()]

        fe = self.FRONTEND_URL.strip().strip("'\"").rstrip("/")
        if fe.startswith(("http://", "https://")) and fe not in parsed and "*" not in parsed:
            parsed.append(fe)
        return parsed

    @property
    def cors_origin_regex(self) -> str | None:
        return self.ALLOWED_ORIGIN_REGEX or None

    @property
    def aes_master_key(self) -> bytes:
        cleaned = self.AES_256_MASTER_KEY_B64.strip()
        if not cleaned or "CHANGE_ME" in cleaned:
            raise ValueError(
                "AES_256_MASTER_KEY_B64 is not configured (empty or contains CHANGE_ME placeholder). "
                "Generate a valid 32-byte key with: "
                "python -c \"import os, base64; print(base64.b64encode(os.urandom(32)).decode())\""
            )
        # Support exact standard Base64 (44 chars) and unpadded/URL-safe 32-byte Base64 variants
        # while strictly rejecting truncated or non-Base64 strings with clear diagnostics.
        candidate = cleaned
        if len(candidate) % 4 in (2, 3) and re.fullmatch(r"[A-Za-z0-9+/_-]+", candidate):
            candidate = candidate + ("=" * (4 - (len(candidate) % 4)))
        try:
            if ("-" in candidate or "_" in candidate) and "+" not in candidate and "/" not in candidate:
                if not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", candidate):
                    raise binascii.Error("Unexpected characters in URL-safe Base64 string")
                raw = base64.urlsafe_b64decode(candidate)
            else:
                raw = base64.b64decode(candidate, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(
                "Invalid AES_256_MASTER_KEY_B64: must be a valid Base64-encoded 32-byte key (44 ASCII characters). "
                "Generate a valid key with: "
                "python -c \"import os, base64; print(base64.b64encode(os.urandom(32)).decode())\""
            ) from exc
        if len(raw) != 32:
            raise ValueError(
                f"Invalid AES_256_MASTER_KEY_B64: decoded to {len(raw)} bytes, expected exactly 32 bytes (256 bits)."
            )
        return raw

    def email_configuration_issue(self) -> str | None:
        """Return a safe description of missing email config, or None when send-ready (never blocks startup)."""
        if self.EMAIL_MODE == "brevo":
            missing: list[str] = []
            api_key = self.BREVO_API_KEY.strip()
            from_email = self.BREVO_FROM_EMAIL.strip()
            api_url = self.BREVO_API_URL.strip()
            if not api_key or "CHANGE_ME" in api_key:
                missing.append("BREVO_API_KEY")
            if not from_email or "@" not in from_email or "CHANGE_ME" in from_email:
                missing.append("BREVO_FROM_EMAIL")
            if not api_url.startswith("https://"):
                missing.append("BREVO_API_URL (https:// required)")
            if missing:
                return f"Brevo email mode is active but missing valid configuration: {', '.join(missing)}."
            return None

        if self.EMAIL_MODE == "smtp":
            missing = []
            host = self.SMTP_HOST.strip()
            from_email = self.SMTP_FROM_EMAIL.strip()
            username = self.SMTP_USERNAME.strip()
            password = self.SMTP_PASSWORD.strip()
            if not host or (self.APP_ENV == "production" and host == "localhost"):
                missing.append("SMTP_HOST")
            if not from_email or "@" not in from_email or "CHANGE_ME" in from_email:
                missing.append("SMTP_FROM_EMAIL")
            if username or host in {"smtp.gmail.com", "smtp.office365.com"}:
                if not username or "CHANGE_ME" in username:
                    missing.append("SMTP_USERNAME")
                if not password or "CHANGE_ME" in password:
                    missing.append("SMTP_PASSWORD")
            if missing:
                return f"SMTP email mode is active but missing valid configuration: {', '.join(missing)}."
            return None

        return None

    @model_validator(mode="after")
    def enforce_production_security(self) -> "Settings":
        # Validate AES key even in dev/test
        _ = self.aes_master_key

        if self.COOKIE_SAMESITE == "none" and self.APP_ENV != "production":
            raise ValueError("COOKIE_SAMESITE=none requires APP_ENV=production so Secure cookies are enforced.")

        if self.APP_ENV == "production":
            if "CHANGE_ME" in self.JWT_SECRET_KEY or len(self.JWT_SECRET_KEY) < 32:
                raise ValueError("Production requires a strong JWT_SECRET_KEY (>= 32 chars).")
            if "CHANGE_ME" in self.AES_256_MASTER_KEY_B64:
                raise ValueError("Production requires a real AES_256_MASTER_KEY_B64 (replace CHANGE_ME placeholder).")
            if "CHANGE_ME" in self.FABRIC_LEDGER_SIGNING_KEY or len(self.FABRIC_LEDGER_SIGNING_KEY.strip()) < 32:
                raise ValueError("Production requires a strong FABRIC_LEDGER_SIGNING_KEY (>= 32 chars).")
            if self.DATABASE_URL.startswith("sqlite"):
                raise ValueError("Production requires PostgreSQL DATABASE_URL.")
            if self.STORAGE_BACKEND not in {"postgres", "minio"}:
                raise ValueError(
                    "Production requires persistent STORAGE_BACKEND ('postgres' or 'minio'). Ephemeral 'local' storage is forbidden."
                )
            if self.STORAGE_BACKEND == "minio" and (not self.MINIO_ACCESS_KEY or not self.MINIO_SECRET_KEY):
                raise ValueError(
                    "STORAGE_BACKEND=minio requires MINIO_ACCESS_KEY and MINIO_SECRET_KEY "
                    "(or set STORAGE_BACKEND=postgres to store encrypted evidence in Neon PostgreSQL encrypted_objects)."
                )
            if "*" in self.cors_origins:
                raise ValueError("Wildcard CORS origins are forbidden in production.")
            if self.ALLOWED_ORIGIN_REGEX in {".*", "^.*$", "https://.*", "^https://.*$"}:
                raise ValueError("Overly permissive ALLOWED_ORIGIN_REGEX is forbidden in production.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
