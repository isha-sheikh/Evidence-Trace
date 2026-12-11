"""Cryptographic primitives: Argon2id password hashing, JWT with revocation, SHA-256, AES-256-GCM."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


_ph = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)

_PASSWORD_POLICY_RE = re.compile(
    r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{10,128}$"
)


def validate_password_strength(password: str) -> None:
    if not _PASSWORD_POLICY_RE.match(password):
        raise ValueError(
            "Password must be 10-128 characters and include uppercase, lowercase, digit, and special character."
        )


def hash_password(password: str) -> str:
    validate_password_strength(password)
    return _ph.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(
    user_id: str,
    role: str,
    email: str,
    *,
    not_before_or_at: datetime | None = None,
) -> tuple[str, str, datetime]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    if not_before_or_at is not None:
        min_dt = not_before_or_at if not_before_or_at.tzinfo else not_before_or_at.replace(tzinfo=timezone.utc)
        # Ensure rounded NumericDate iat is strictly after tokens_valid_after even on coarse OS clock ticks
        while datetime.fromtimestamp(round(now.timestamp(), 6), tz=timezone.utc) <= min_dt:
            time.sleep(0.002)
            now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    jti = str(uuid.uuid4())
    payload: dict[str, Any] = {
        "sub": user_id,
        "role": role,
        "email": email,
        "jti": jti,
        "type": "access",
        "iss": "evidencetrace",
        "aud": "evidencetrace-api",
        "iat": round(now.timestamp(), 6),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, jti, expires_at


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        audience="evidencetrace-api",
        issuer="evidencetrace",
        options={"require": ["sub", "role", "jti", "exp", "iat", "type"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type.")
    return payload


def generate_one_time_token() -> tuple[str, str]:
    """Return (raw_token, sha256_token_hash) so raw tokens are never stored in DB."""
    raw = secrets.token_urlsafe(36)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return raw, digest


def hash_one_time_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encrypt_aes256_gcm(plaintext: bytes, aad: bytes | None = None) -> tuple[bytes, str]:
    """Encrypt bytes using AES-256-GCM with a unique 96-bit nonce."""
    settings = get_settings()
    aesgcm = AESGCM(settings.aes_master_key)
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext, aad)
    return ciphertext, base64.b64encode(nonce).decode("ascii")


def decrypt_aes256_gcm(ciphertext: bytes, iv_b64: str, aad: bytes | None = None) -> bytes:
    settings = get_settings()
    aesgcm = AESGCM(settings.aes_master_key)
    nonce = base64.b64decode(iv_b64)
    return aesgcm.decrypt(nonce, ciphertext, aad)


def sign_ledger_payload(payload_hash: str, previous_hash: str, tx_id: str) -> str:
    settings = get_settings()
    message = f"{tx_id}:{previous_hash}:{payload_hash}".encode("utf-8")
    return hmac.new(
        settings.FABRIC_LEDGER_SIGNING_KEY.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()
