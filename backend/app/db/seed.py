"""Development database bootstrapper (creates isolated synthetic demo users & sample case if empty)."""

from __future__ import annotations

import os
import secrets

from sqlalchemy import func, select

from app.core.security import hash_password
from app.db.models import CaseMember, ForensicCase, User
from app.db.session import Base, SessionLocal, engine


def seed_development_data() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        user_count = db.execute(select(func.count(User.id))).scalar_one()
        if user_count > 0:
            print("Database already contains users; skipping seed.")
            return

        demo_pw = os.environ.get("SEED_DEMO_PASSWORD") or f"EvTrace!{secrets.token_urlsafe(8)}9"

        admin = User(
            email="admin@evidencetrace.example.org",
            full_name="Dr. Elena Vance",
            organization="EvidenceTrace Forensics Lab",
            badge_number="ADM-001",
            role="Administrator",
            password_hash=hash_password(demo_pw),
            is_active=True,
            is_verified=True,
            onboarding_completed=True,
        )
        officer = User(
            email="officer@evidencetrace.example.org",
            full_name="Officer R. Diaz",
            organization="Digital Crime Intake Unit",
            badge_number="OFC-088",
            role="Police Officer",
            password_hash=hash_password(demo_pw),
            is_active=True,
            is_verified=True,
            onboarding_completed=True,
        )
        investigator = User(
            email="investigator@evidencetrace.example.org",
            full_name="Marcus Chen",
            organization="Cyber Incident Response Team",
            badge_number="INV-104",
            role="Forensic Investigator",
            password_hash=hash_password(demo_pw),
            is_active=True,
            is_verified=True,
            onboarding_completed=False,
        )
        supervisor = User(
            email="verifier@evidencetrace.example.org",
            full_name="Priya Nair",
            organization="Independent Forensic Audit Board",
            badge_number="SUP-209",
            role="Senior Investigator / Supervisor",
            password_hash=hash_password(demo_pw),
            is_active=True,
            is_verified=True,
            onboarding_completed=True,
        )
        db.add_all([admin, officer, investigator, supervisor])
        db.flush()

        sample_case = ForensicCase(
            case_number="CASE-2026-001",
            title="Corporate Endpoint Intrusion & Log Extraction",
            description="Synthetic demonstration case tracking original forensic images and derivative reports.",
            status="IN_PROGRESS",
            priority="HIGH",
            owner_id=investigator.id,
        )
        db.add(sample_case)
        db.flush()
        db.add(CaseMember(case_id=sample_case.id, user_id=investigator.id, case_role="Lead Investigator", assigned_by=admin.id))
        db.commit()

        print("Seeded development accounts:")
        print("  Administrator:                    admin@evidencetrace.example.org")
        print("  Police Officer:                   officer@evidencetrace.example.org")
        print("  Forensic Investigator:            investigator@evidencetrace.example.org")
        print("  Senior Investigator / Supervisor: verifier@evidencetrace.example.org")
        if not os.environ.get("SEED_DEMO_PASSWORD"):
            print(f"  Generated Demo Password: {demo_pw}")
    finally:
        db.close()


if __name__ == "__main__":
    seed_development_data()
