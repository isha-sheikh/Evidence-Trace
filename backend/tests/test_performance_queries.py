"""Regression tests verifying O(1) bounded SQL queries (no N+1 loops), single-trip RLS binding, and index migrations."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import event

from app.db import session as db_session
from tests.conftest import auth_headers, create_verified_user, login_token


def _count_queries(fn) -> tuple[int, object]:
    queries: list[str] = []

    def _listener(_conn, _cursor, statement, _parameters, _context, _executemany):
        queries.append(statement)

    event.listen(db_session.engine, "before_cursor_execute", _listener)
    try:
        res = fn()
    finally:
        event.remove(db_session.engine, "before_cursor_execute", _listener)
    return len(queries), res


def test_core_listing_and_dashboard_queries_are_bounded_no_n_plus_one(client):
    create_verified_user(
        email="perf.admin@example.org",
        full_name="Perf Admin",
        role="Administrator",
        password="PerfAdminPassword!2026",
    )
    inv_id = create_verified_user(
        email="perf.inv@example.org",
        full_name="Perf Investigator",
        role="Forensic Investigator",
        password="PerfInvPassword!2026",
    )
    admin_tok = login_token(client, "perf.admin@example.org", "PerfAdminPassword!2026")
    headers = auth_headers(admin_tok)

    ev_ids: list[str] = []
    for i in range(6):
        c_res = client.post(
            "/api/v1/cases",
            headers=headers,
            json={"case_number": f"PERF-2026-{i:03d}", "title": f"Perf Case {i}", "priority": "HIGH"},
        )
        assert c_res.status_code == 201, c_res.text
        case_id = c_res.json()["id"]

        ev_res = client.post(
            "/api/v1/evidence",
            headers=headers,
            data={"case_id": case_id, "title": f"Artifact {i}", "evidence_type": "document", "purpose": "Latency test"},
            files={"file": (f"artifact_{i}.txt", f"forensic payload {i}".encode("utf-8"), "text/plain")},
        )
        assert ev_res.status_code == 201, ev_res.text
        ev_id = ev_res.json()["id"]
        ev_ids.append(ev_id)

        if i < 4:
            tr = client.post(
                "/api/v1/custody/transfer",
                headers=headers,
                json={"evidence_id": ev_id, "receiver_id": inv_id, "location": "Vault B", "purpose": "Review"},
            )
            assert tr.status_code == 201, tr.text
            ver = client.post(f"/api/v1/verify/{ev_id}/vault", headers=headers, data={"notes": "Perf check"})
            assert ver.status_code == 200, ver.text

    for ev_id in ev_ids:
        det = client.get(f"/api/v1/evidence/{ev_id}", headers=headers)
        assert det.status_code == 200

    # With 6 cases / 6 evidence / 4 custody / 4 verify / 6+ audits, unbatched N+1 loops would exceed 20-35+ queries.
    q_cases, r_cases = _count_queries(lambda: client.get("/api/v1/cases", headers=headers))
    assert r_cases.status_code == 200 and len(r_cases.json()) == 6
    assert q_cases <= 6, f"/cases executed too many SQL queries ({q_cases})"

    q_ev, r_ev = _count_queries(lambda: client.get("/api/v1/evidence", headers=headers))
    assert r_ev.status_code == 200 and len(r_ev.json()) == 6
    assert q_ev <= 7, f"/evidence executed too many SQL queries ({q_ev})"

    q_cust, r_cust = _count_queries(lambda: client.get("/api/v1/custody", headers=headers))
    assert r_cust.status_code == 200 and len(r_cust.json()) == 4
    assert q_cust <= 6, f"/custody executed too many SQL queries ({q_cust})"

    q_aud, r_aud = _count_queries(lambda: client.get("/api/v1/audit", headers=headers))
    assert r_aud.status_code == 200 and len(r_aud.json()) >= 6
    assert q_aud <= 6, f"/audit executed too many SQL queries ({q_aud})"

    q_ver, r_ver = _count_queries(lambda: client.get("/api/v1/verify/history", headers=headers))
    assert r_ver.status_code == 200 and len(r_ver.json()) == 4
    assert q_ver <= 6, f"/verify/history executed too many SQL queries ({q_ver})"

    q_bc, r_bc = _count_queries(lambda: client.get("/api/v1/blockchain/transactions", headers=headers))
    assert r_bc.status_code == 200 and len(r_bc.json()) >= 6
    assert q_bc <= 5, f"/blockchain/transactions executed too many SQL queries ({q_bc})"

    q_dash, r_dash = _count_queries(lambda: client.get("/api/v1/dashboard/summary", headers=headers))
    assert r_dash.status_code == 200
    assert r_dash.json()["metrics"]["total_cases"] == 6
    assert r_dash.json()["metrics"]["total_evidence"] == 6
    assert q_dash <= 16, f"/dashboard/summary executed too many SQL queries ({q_dash})"


def test_rls_context_uses_single_round_trip_and_index_migration_registered():
    captured: list[str] = []

    class _FakeBind:
        dialect = SimpleNamespace(name="postgresql")

    class _FakeDb:
        bind = _FakeBind()

        def execute(self, stmt, _params=None):
            captured.append(str(stmt))

    db_session.apply_rls_context(_FakeDb(), "user-123", "Administrator")
    assert len(captured) == 1
    assert "app.current_user_id" in captured[0] and "app.current_user_role" in captured[0]

    sql_path = Path(__file__).resolve().parents[1] / "sql" / "009_performance_indexes.sql"
    assert sql_path.is_file()
    sql_text = sql_path.read_text(encoding="utf-8")
    assert "CREATE INDEX IF NOT EXISTS idx_case_members_user_status" in sql_text
    assert "CREATE INDEX IF NOT EXISTS idx_notif_user_read_created" in sql_text
