"""Manual PostgreSQL migration runner for EvidenceTrace backend SQL scripts (001..006).

Never executes automatically on application startup. Run explicitly against a target
PostgreSQL database after provisioning and taking a backup:

    python sql/apply_migrations.py --dry-run
    DATABASE_ADMIN_URL="postgresql://postgres:<PASSWORD>@<HOST>:<PORT>/railway" python sql/apply_migrations.py
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg


SQL_DIR = Path(__file__).resolve().parent


def list_migration_files() -> list[Path]:
    files = sorted(p for p in SQL_DIR.glob("[0-9][0-9][0-9]_*.sql") if p.is_file())
    if not files:
        raise FileNotFoundError(f"No numbered migration SQL files found in {SQL_DIR}")
    return files


def _strip_leading_sqlite_scheme(url: str) -> str:
    cleaned = url.strip()
    if cleaned.startswith("postgresql+psycopg://"):
        return "postgresql://" + cleaned[len("postgresql+psycopg://"):]
    return cleaned


def apply_migrations(database_url: str, *, dry_run: bool = False) -> list[str]:
    files = list_migration_files()
    applied: list[str] = []

    if dry_run:
        for f in files:
            print(f"[DRY-RUN] Would apply {f.name}")
            applied.append(f.name)
        return applied

    conn_url = _strip_leading_sqlite_scheme(database_url)
    if not conn_url.startswith(("postgresql://", "postgres://")):
        raise ValueError("Target URL must be a PostgreSQL connection string (postgresql:// or postgres://).")

    with psycopg.connect(conn_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            for f in files:
                sql_text = f.read_text(encoding="utf-8")
                print(f"Applying {f.name}...")
                cur.execute(sql_text)
                applied.append(f.name)
            cur.execute(
                "SELECT COUNT(*) FROM pg_tables WHERE schemaname = 'public';"
            )
            table_count = cur.fetchone()[0]
            cur.execute(
                "SELECT COUNT(*) FROM pg_policies WHERE schemaname = 'public';"
            )
            policy_count = cur.fetchone()[0]
            print(f"Migrations complete: {len(applied)} files applied ({table_count} public tables, {policy_count} RLS policies).")
    return applied


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply EvidenceTrace ordered PostgreSQL migrations (001..006).")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_ADMIN_URL") or os.environ.get("DATABASE_URL") or "",
        help="Admin/superuser PostgreSQL URL (defaults to DATABASE_ADMIN_URL or DATABASE_URL).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List migration files in execution order without connecting to any database.",
    )
    args = parser.parse_args(argv)

    if not args.dry_run and not args.database_url:
        print("Error: Provide --database-url or set DATABASE_ADMIN_URL / DATABASE_URL.", file=sys.stderr)
        return 1

    apply_migrations(args.database_url, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
