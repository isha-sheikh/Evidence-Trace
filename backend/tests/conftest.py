"""Isolated pytest fixtures with synthetic test accounts and temporary vault/DB."""

from __future__ import annotations

import base64
import json
import os
import secrets
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

# Configure isolated test environment BEFORE importing app modules
_TEST_TMP = Path(__file__).resolve().parent / ".tmp_test_runtime"
_TEST_TMP.mkdir(parents=True, exist_ok=True)

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_TMP / 'test_evidencetrace.db').as_posix()}"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["LOCAL_VAULT_DIR"] = str(_TEST_TMP / "vault")
os.environ["EMAIL_MODE"] = "outbox"
os.environ["EMAIL_OUTBOX_DIR"] = str(_TEST_TMP / "outbox")
os.environ["JWT_SECRET_KEY"] = secrets.token_urlsafe(48)
os.environ["AES_256_MASTER_KEY_B64"] = base64.b64encode(os.urandom(32)).decode("ascii")
os.environ["FABRIC_LEDGER_SIGNING_KEY"] = secrets.token_hex(32)
os.environ["MAX_UPLOAD_SIZE_BYTES"] = str(1024 * 1024)  # 1 MiB for fast oversized-upload test

from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import hash_password
from app.db.models import User
from app.db.session import Base, SessionLocal, configure_engine
from app.main import create_app


@pytest.fixture(autouse=True)
def reset_runtime(tmp_path: Path) -> Iterator[None]:
    get_settings.cache_clear()
    db_file = tmp_path / "isolated.db"
    vault_dir = tmp_path / "vault"
    outbox_dir = tmp_path / "outbox"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["LOCAL_VAULT_DIR"] = str(vault_dir)
    os.environ["EMAIL_OUTBOX_DIR"] = str(outbox_dir)
    get_settings.cache_clear()

    configure_engine(os.environ["DATABASE_URL"])
    from app.db import session as db_session

    Base.metadata.drop_all(bind=db_session.engine)
    Base.metadata.create_all(bind=db_session.engine)
    rate_limiter.reset()
    yield
    rate_limiter.reset()


@pytest.fixture()
def client() -> TestClient:
    app = create_app()
    return TestClient(app)


def create_verified_user(
    *,
    email: str,
    full_name: str,
    role: str = "Investigator",
    password: str = "ForensicPass!2026",
) -> str:
    from app.db import session as db_session

    db = db_session.SessionLocal()
    try:
        user = User(
            email=email,
            full_name=full_name,
            organization="Synthetic Forensics Lab",
            badge_number=f"TST-{secrets.token_hex(2).upper()}",
            role=role,
            password_hash=hash_password(password),
            is_active=True,
            is_verified=True,
            onboarding_completed=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id
    finally:
        db.close()


def login_token(client: TestClient, email: str, password: str = "ForensicPass!2026") -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def read_latest_outbox_email() -> dict:
    outbox = Path(os.environ["EMAIL_OUTBOX_DIR"])
    files = sorted(outbox.glob("*.json"))
    assert files, "Expected at least one email in development outbox"
    return json.loads(files[-1].read_text(encoding="utf-8"))
