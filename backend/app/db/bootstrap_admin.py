"""Protected one-time CLI to promote the first Administrator from an existing verified account."""

from __future__ import annotations

import argparse
import os
import sys

from app.db import session as db_session
from app.services.admin_bootstrap import (
    AdminBootstrapError,
    get_bootstrap_status,
    get_user_role_summary,
    inspect_account_status,
    promote_first_administrator,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="EvidenceTrace one-time Administrator bootstrap & read-only user audit CLI."
    )
    parser.add_argument("--audit", action="store_true", help="Print read-only user counts and role breakdown.")
    parser.add_argument("--check-email", type=str, help="Inspect safe status/role/hash validity for one email.")
    parser.add_argument("--list", action="store_true", help="List active verified accounts eligible for promotion.")
    parser.add_argument("--email", type=str, help="Verified email address of the existing account to promote.")
    args = parser.parse_args(argv)

    if not args.audit and not args.check_email and not args.list and not args.email:
        parser.print_help()
        return 1

    with db_session.SessionLocal() as db:
        if args.audit:
            summary = get_user_role_summary(db)
            print(f"Total non-deleted accounts: {summary['total_accounts']} (deleted: {summary['deleted_accounts']})")
            print(
                f"Active: {summary['active_accounts']} | Inactive: {summary['inactive_accounts']} | "
                f"Verified: {summary['verified_accounts']} | Unverified: {summary['unverified_accounts']}"
            )
            print("Accounts by role:", summary["by_role"])
            print(f"Case-insensitive duplicate emails: {summary['duplicate_emails_count']}")
        if args.check_email:
            info = inspect_account_status(db, args.check_email)
            print(f"Account check ({info['email']}):", info)
        if (args.audit or args.check_email) and not args.list and not args.email:
            return 0
        admin_count, candidates = get_bootstrap_status(db)
        if args.list:
            print(f"Active Administrators: {admin_count}")
            if not candidates:
                print("Verified active candidate accounts: (none)")
            else:
                print("Verified active candidate accounts:")
                for u in candidates:
                    print(f"  - {u.email} | {u.full_name} | role={u.role}")
            if not args.email:
                return 0

        operator = os.environ.get("USERNAME") or os.environ.get("USER") or "local-operator"
        actor_email = f"cli:{operator}@local"
        try:
            promoted = promote_first_administrator(
                db,
                email=args.email,
                actor_email=actor_email,
                method="cli",
            )
        except AdminBootstrapError as exc:
            print(f"Bootstrap rejected ({exc.status_code}): {exc.detail}", file=sys.stderr)
            return 2

        print(
            f"Promoted {promoted.email} ({promoted.full_name}) to role={promoted.role}. "
            "Existing sessions were invalidated; sign in fresh to obtain Administrator permissions."
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
