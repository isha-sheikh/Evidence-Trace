"""SQLAlchemy database session and PostgreSQL Row-Level Security (RLS) context helpers."""

from __future__ import annotations

from typing import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _build_engine(database_url: str):
    connect_args: dict = {}
    if database_url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
        eng = create_engine(
            database_url,
            pool_pre_ping=True,
            connect_args=connect_args,
        )
    elif database_url.startswith("postgresql"):
        connect_args = {"connect_timeout": 12}
        eng = create_engine(
            database_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
            pool_recycle=240,
            connect_args=connect_args,
        )
    else:
        eng = create_engine(
            database_url,
            pool_pre_ping=True,
            connect_args=connect_args,
        )
    if database_url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            if ":memory:" not in database_url:
                cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.close()
    return eng


settings = get_settings()
engine = _build_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def ensure_sqlite_migrations(target_engine) -> None:
    """Idempotently add new columns and tables to existing SQLite databases while preserving all data."""
    if not str(target_engine.url).startswith("sqlite"):
        return
    from app.db import models  # noqa: F401 - register ORM models before create_all

    Base.metadata.create_all(bind=target_engine)
    column_migrations: dict[str, list[tuple[str, str]]] = {
        "users": [
            ("theme_preference", "VARCHAR(16) NOT NULL DEFAULT 'dark'"),
        ],
        "cases": [
            ("incident_type", "VARCHAR(100) NOT NULL DEFAULT 'Digital Forensics'"),
            ("incident_location", "VARCHAR(255) NOT NULL DEFAULT ''"),
            ("incident_date", "DATETIME"),
            ("closed_reason", "TEXT"),
            ("closed_at", "DATETIME"),
            ("closed_by_id", "VARCHAR(36)"),
        ],
        "evidence_items": [
            ("storage_location", "VARCHAR(255) NOT NULL DEFAULT 'Digital Vault'"),
            ("legal_hold", "BOOLEAN NOT NULL DEFAULT 0"),
            ("legal_hold_reason", "TEXT"),
            ("retention_until", "DATETIME"),
            ("disposition_status", "VARCHAR(32) NOT NULL DEFAULT 'ACTIVE'"),
            ("disposition_notes", "TEXT"),
            ("archived_at", "DATETIME"),
            ("archived_by_id", "VARCHAR(36)"),
        ],
        "evidence_lineage": [
            ("tool_name", "VARCHAR(128) NOT NULL DEFAULT 'Forensic Workbench'"),
            ("tool_version", "VARCHAR(64) NOT NULL DEFAULT '1.0'"),
        ],
        "case_members": [
            ("assignment_status", "VARCHAR(24) NOT NULL DEFAULT 'ACCEPTED'"),
            ("responded_at", "DATETIME"),
            ("response_note", "TEXT NOT NULL DEFAULT ''"),
        ],
        "notifications": [
            ("dedupe_key", "VARCHAR(160)"),
            ("source_entity_type", "VARCHAR(32)"),
            ("source_entity_id", "VARCHAR(64)"),
        ],
    }
    with target_engine.begin() as conn:
        for table, cols in column_migrations.items():
            existing_rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            existing_names = {row[1] for row in existing_rows}
            for col_name, col_def in cols:
                if col_name not in existing_names:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))

        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_notifications_dedupe_key ON notifications(dedupe_key)"))
        for idx_sql in (
            "CREATE INDEX IF NOT EXISTS idx_cases_status_created ON cases(status, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_case_members_user_status ON case_members(user_id, assignment_status)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_created_at ON evidence_items(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_root_gen_created ON evidence_items(root_evidence_id, generation, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_custody_status_created ON custody_events(status, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_custody_receiver_status ON custody_events(receiver_id, status)",
            "CREATE INDEX IF NOT EXISTS idx_access_audit_created ON access_audit_logs(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_verify_result_created ON verification_logs(result, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_notif_user_read_created ON notifications(user_id, is_read, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_approvals_status_created ON approval_requests(status, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_approvals_req_by ON approval_requests(requested_by_id, status)",
            "CREATE INDEX IF NOT EXISTS idx_sec_audit_outcome_created ON security_audit_logs(outcome, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_blockchain_actor ON blockchain_transactions(actor_id)",
        ):
            conn.execute(text(idx_sql))
        # Safely map legacy 3-role or older supervisor labels to canonical 4-role model without losing any user accounts
        conn.execute(text("UPDATE users SET role = 'Forensic Investigator' WHERE role = 'Investigator'"))
        conn.execute(
            text(
                "UPDATE users SET role = 'Senior Investigator' "
                "WHERE role IN ('Verifier', 'Senior Investigator / Supervisor')"
            )
        )
        # Safely normalize historical APPROVED approvals to ACCEPTED
        conn.execute(text("UPDATE approval_requests SET status = 'ACCEPTED' WHERE status = 'APPROVED'"))


def configure_engine(database_url: str) -> None:
    """Reconfigure engine (used by test harness with isolated test databases)."""
    global engine, SessionLocal
    engine = _build_engine(database_url)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def apply_rls_context(db: Session, user_id: str, role: str) -> None:
    """Bind authenticated user identity to PostgreSQL transaction-local RLS variables in a single round-trip."""
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        db.execute(
            text(
                "SELECT set_config('app.current_user_id', :uid, true), "
                "set_config('app.current_user_role', :urole, true)"
            ),
            {"uid": user_id, "urole": role},
        )
