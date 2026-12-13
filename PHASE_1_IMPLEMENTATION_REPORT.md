# EvidenceTrace — Phase 1 Implementation Report

**Phase:** Phase 1 — Critical Security & Core Functionality  
**Date:** 2026-12-13  
**Baseline Reference:** [EVIDENCETRACE_FEATURE_AUDIT.md](file:///c:/Users/samri/Evidence%20Trace/EVIDENCETRACE_FEATURE_AUDIT.md)  
**Scope:** Strictly Phase 1 requirements (no Phase 2, Phase 3, or Phase 4 features started).

---

## 1. Summary of Phase 1 Changes

Phase 1 hardened the core EvidenceTrace security controls, implemented the 4-role RBAC architecture with safe data migration, added rotating refresh-token session management, upgraded document/image content inspection and multi-file batch evidence uploads, closed all security gaps across case closure and custody transfer validation, fixed case-level security audit visibility, authored missing PostgreSQL Row-Level Security (RLS) policies, and connected previously unwired backend endpoints directly into their target React pages. All existing users, cases, evidence files, SHA-256 hashes, custody events, audit logs, and simulation ledger blocks were preserved intact.

---

## 2. Features Fixed and Implemented

1. **Original Evidence Protection (`evidence.py`, `EvidenceDetailPage.tsx`, `storage.py`)**
   - Locked `title` and `purpose` on registered original evidence (`generation == 0`) for non-Administrators (`403 Forbidden`), while permitting descriptive `description` and `storage_location` updates only when active (`409 Conflict` if `legal_hold`, `ARCHIVED`, or `DISPOSED`).
   - Logged denied modification attempts (`EVIDENCE_MODIFY_DENIED`) and deletion attempts (`EVIDENCE_DELETE_ATTEMPT`) into `security_audit_logs`.
   - Set restrictive OS permissions (`0o700` dirs / `0o600` `.enc` files best-effort) in `local_vault`.
   - Enforced zero modification to `sha256_hash` and encrypted object keys; authorized users download decrypted copies via `/evidence/{id}/download` without altering the stored artifact.

2. **JWT Authentication & Rotating Refresh Token Sessions (`auth.py`, `models.py`, `users.py`, `api.ts`, `AuthContext.tsx`, `LoginPage.tsx`)**
   - Added `RefreshToken` persistence (`refresh_tokens` table storing SHA-256 token hashes + `family_id` + `replaced_by_id`).
   - Issued `HttpOnly`, `SameSite=Lax`, path-scoped (`/api/v1/auth`) refresh cookies on `/auth/login` and `/auth/change-password`.
   - Implemented `POST /api/v1/auth/refresh` with single-use rotation and **reuse detection** (reusing an already rotated/revoked refresh token revokes the entire `family_id`, bumps `tokens_valid_after`, logs `REFRESH_TOKEN_REUSE`, clears the cookie, and returns `401`).
   - Revoked all user/family refresh tokens on `/auth/logout`, `/auth/reset-password`, `/auth/change-password`, `/auth/delete-account`, and Admin role change/suspension.
   - Updated frontend `api.ts` and `AuthContext.tsx` to include credentials, perform deduped transparent `401` refresh retries, emit `evidencetrace:session-expired` when renewal fails, and preserve deep-link `state.from` across login.

3. **4-Role RBAC Architecture & Authoritative Permission Matrix (`permissions.py`, `deps.py`, `schemas.py`, `roles.ts`, `AdminUsersPage.tsx`)**
   - Implemented system roles: `Police Officer`, `Forensic Investigator`, `Senior Investigator / Supervisor`, and `Administrator`.
   - Created `GET /api/v1/users/permissions` returning `SYSTEM_ROLES`, `PERMISSION_MATRIX`, and the caller's effective permissions.
   - Enforced backend permissions via `require_roles(...)` across cases, evidence registration, derivatives, legal holds, dispositions, custody transfers, approvals, and user administration.
   - Safely mapped existing users (`Investigator` -> `Forensic Investigator`, `Verifier` -> `Senior Investigator / Supervisor`) without deleting or invalidating existing accounts.

4. **Admin Governance & Security Monitoring (`users.py`, `AdminUsersPage.tsx`)**
   - Updated `AdminUsersPage.tsx` with all 4 role choices, verified user provisioning (`POST /users`), activation/verification controls (`PATCH /users/{id}`), live Security Alerts & Denied Actions (`GET /audit/security`), Integrity Mismatch alerts (`MISMATCH_MODIFIED` from `GET /verify/history`), and the enforced 4-Role Permission Matrix table (`GET /users/permissions`).

5. **Document & Image Content Validation (`storage.py`)**
   - Added `EXPECTED_MIME_PREFIXES` and `validate_file_content` to verify MIME-extension agreement, block disguised executable headers (`MZ`, `\x7fELF`, Mach-O), reject HTML/script injection inside text files and XXE `<!ENTITY` in XML, and validate structural headers/containers for PDF (`%PDF-`), PNG, JPEG, GIF, WEBP, BMP, TIFF, DOC/XLS (`OLE2`), DOCX/XLSX (OOXML ZIP + `[Content_Types].xml` + `word/` or `xl/`), ZIP, TXT/CSV/LOG, and JSON.

6. **Multiple Evidence Uploads (`evidence.py`, `EvidenceRegisterPage.tsx`)**
   - Added `POST /api/v1/evidence/batch` supporting up to 20 files per batch under one case with independent validation, independent UUID & `EVD-YYYYMMDD-XXXXXX` code, independent SHA-256 digest, independent AES-256-GCM encryption + unique object key, independent blockchain TX & `SecurityAuditLog`, and atomic per-file rollback (`207 Multi-Status` on partial failure).
   - Updated `EvidenceRegisterPage.tsx` to support multi-file staging (`<input type="file" multiple />`), `storage_location`, and per-file success/rejection feedback.

7. **Case Closure Validation & Pending Custody Transfer Protection (`cases.py`, `system.py`, `CasesPage.tsx`)**
   - Replaced broken `CLOSED` auto-`PATCH` in `CasesPage.tsx` with a closure-justification modal calling `POST /cases/{id}/close`.
   - Unified closure rules across **all three** closure paths (`POST /cases/{id}/close`, `PATCH /cases/{id}` with `status="CLOSED"`, and `POST /approvals/{id}/decision` for `CASE_CLOSURE`): enforces `CAN_CLOSE_CASE` (`Forensic Investigator`, `Senior Investigator / Supervisor`, `Administrator`), requires `closed_reason` >= 5 characters (`422`), blocks closure while any case evidence has `PENDING` custody transfers (`409`), records `CASE_CLOSED` ledger TX, writes a `CLOSURE` `CaseNote`, and logs `CASE_CLOSE`.

8. **Database-Level Access Control (`004_phase1_roles_refresh_and_rls.sql`, `session.py`)**
   - Created reversible/idempotent PostgreSQL migration `004_phase1_roles_refresh_and_rls.sql` updating `users.role` and core RLS policies to the 4 roles, creating `refresh_tokens`, and adding `ENABLE ROW LEVEL SECURITY` + `CREATE POLICY` rules on `case_notes`, `case_documents`, `security_audit_logs`, `notifications`, `approval_requests`, and `refresh_tokens`.
   - Kept SQLite 100% compatible via `ensure_sqlite_migrations` (automatically registering ORM models before `create_all` and normalizing legacy roles non-destructively).

9. **Security Audit Log Access Scoping (`audit.py`, `AuditLogsPage.tsx`)**
   - Fixed `list_security_audit_logs` so non-privileged users (`Police Officer`, `Forensic Investigator`) see their own events plus shared case-level (`entity_type == 'case'`), evidence-level, and custody-level events belonging to cases they own or are members of, while keeping unrelated cases and other users' auth events isolated.
   - Added a `Case & Security Audit Logs` tab with outcome filtering and CSV/JSON export to `AuditLogsPage.tsx`.

10. **Connected Existing Backend Endpoints to Frontend UI**
    - `CasesPage.tsx`: Incident fields (`incident_type`, `incident_location`, `incident_date`), Closure modal (`POST /cases/{id}/close`), Case Workspace tabs (Notes, Authorization Docs upload/download, Timeline), HTML/JSON Forensic Case Reports, and 4-role member assignments.
    - `EvidenceVaultPage.tsx`: `classification`, `disposition_status`, `sort_by`, `sort_dir`, pagination (`X-Total-Count`, `limit=20`), `storage_location`, and Legal Hold badges.
    - `EvidenceRegisterPage.tsx`: `storage_location` field and multi-file batch upload (`POST /evidence/batch`).
    - `EvidenceDetailPage.tsx`: Sequential detail/audit load, `storage_location` edit, `<EvidenceLabelCard />` (`/evidence/{id}/label`), Legal Hold & Retention (`/hold`), Archival & Disposition (`/disposition`), and derivative `tool_name`/`tool_version`.
    - `LineagePage.tsx`: `tool_name`/`tool_version` fields and Provenance Edges table column.
    - `AuditLogsPage.tsx`: `GET /audit/security` & `GET /audit/security/export`.
    - `AdminUsersPage.tsx`: `POST /users`, `GET /users/permissions`, `GET /audit/security`, and `GET /verify/history` mismatch alerts.

---

## 3. Features Intentionally Left Unchanged (Already Working)

- Registration, email verification (`EMAIL_MODE=outbox`), resend token invalidation, single-use SHA-256 `AuthToken`s, and per-route `Retry-After` rate limiting (`auth.py`, `VerifyEmailPage.tsx`, `rate_limit.py`).
- Argon2id password hashing, 5-failure account lockout, `change-password` JWT rotation, `delete-account` custody-retention checks (`auth.py`, `security.py`, `SettingsPage.tsx`).
- Core `EvidenceStorageService` AES-256-GCM encryption + AAD `{case_id}:{evidence_code}` (`storage.py`).
- Multi-generation `LineageGraphCanvas` rendering (`LineagePage.tsx`, `LineageGraphCanvas.tsx`).
- Chain of Custody transfer initiation/acknowledgement/rejection & append-only blocking (`custody.py`, `CustodyPage.tsx`, except updating role helpers).
- Cryptographic hash-chained Simulation Ledger, tamper verification, explicit Simulation vs Fabric mode distinction, and mocked Fabric gateway bridge (`services/blockchain.py`, `BlockchainPage.tsx`, `fabric/`).
- Dashboard live KPI aggregation and Dashboard-only per-user `OnboardingBanner` (`dashboard.py`, `DashboardPage.tsx`, `OnboardingBanner.tsx`).
- Integrity verification uploaded-file comparison (`POST /verify/{id}`, `IntegrityVerifyPage.tsx`).

---

## 4. Files Created & Modified

### Created
- [backend/app/core/permissions.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/core/permissions.py)
- [backend/sql/004_phase1_roles_refresh_and_rls.sql](file:///c:/Users/samri/Evidence%20Trace/backend/sql/004_phase1_roles_refresh_and_rls.sql)
- [backend/tests/test_phase1_security_and_features.py](file:///c:/Users/samri/Evidence%20Trace/backend/tests/test_phase1_security_and_features.py)
- [frontend/src/lib/roles.ts](file:///c:/Users/samri/Evidence%20Trace/frontend/src/lib/roles.ts)
- [PHASE_1_IMPLEMENTATION_REPORT.md](file:///c:/Users/samri/Evidence%20Trace/PHASE_1_IMPLEMENTATION_REPORT.md)

### Modified
- Backend Core & DB: [config.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/core/config.py), [models.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/db/models.py), [session.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/db/session.py), [seed.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/db/seed.py), [schemas.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/schemas/schemas.py), [main.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/main.py), [deps.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/deps.py), [storage.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/services/storage.py)
- Backend API Routers: [auth.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/v1/auth.py), [users.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/v1/users.py), [cases.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/v1/cases.py), [evidence.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/v1/evidence.py), [custody.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/v1/custody.py), [audit.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/v1/audit.py), [verify.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/v1/verify.py), [blockchain.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/v1/blockchain.py), [dashboard.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/v1/dashboard.py), [system.py](file:///c:/Users/samri/Evidence%20Trace/backend/app/api/v1/system.py)
- Backend Tests: [test_security_rbac_idor.py](file:///c:/Users/samri/Evidence%20Trace/backend/tests/test_security_rbac_idor.py)
- Frontend: [types.ts](file:///c:/Users/samri/Evidence%20Trace/frontend/src/types.ts), [api.ts](file:///c:/Users/samri/Evidence%20Trace/frontend/src/lib/api.ts), [AuthContext.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/context/AuthContext.tsx), [App.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/App.tsx), [AppShell.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/components/layout/AppShell.tsx), [LoginPage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/LoginPage.tsx), [DashboardPage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/DashboardPage.tsx), [CasesPage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/CasesPage.tsx), [EvidenceVaultPage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/EvidenceVaultPage.tsx), [EvidenceRegisterPage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/EvidenceRegisterPage.tsx), [EvidenceDetailPage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/EvidenceDetailPage.tsx), [LineagePage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/LineagePage.tsx), [CustodyPage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/CustodyPage.tsx), [AuditLogsPage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/AuditLogsPage.tsx), [NotificationsApprovalsPage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/NotificationsApprovalsPage.tsx), [AdminUsersPage.tsx](file:///c:/Users/samri/Evidence%20Trace/frontend/src/pages/AdminUsersPage.tsx)

---

## 5. Database Migrations Performed

1. **Backup Created:** `backend/evidencetrace_dev.db` was backed up prior to migration (`backend/backups/evidencetrace_dev_pre_phase1.db`).
2. **SQLite Safe Migration Applied (`ensure_sqlite_migrations`):**
   - Created `refresh_tokens` table without modifying or dropping existing tables.
   - Mapped existing 4 user accounts cleanly from `'Investigator'` to `'Forensic Investigator'`.
   - Verified post-migration counts in `backend/evidencetrace_dev.db`: `users: 4`, `cases: 3`, `evidence_items: 7`, `evidence_lineage: 1`, `custody_events: 2`, `access_audit_logs: 32`, `verification_logs: 3`, `blockchain_transactions: 44`, `notifications: 5`, `security_audit_logs: 65`, `refresh_tokens: 0`.
3. **PostgreSQL Migration Script Authored (`backend/sql/004_phase1_roles_refresh_and_rls.sql`):**
   - Idempotent script converting `users.role`, mapping legacy role strings, creating `refresh_tokens`, updating core RLS policies, and adding RLS policies for `003` tables (`case_notes`, `case_documents`, `security_audit_logs`, `notifications`, `approval_requests`). *Not executed against a live PostgreSQL server because `psql` / PostgreSQL is not installed on this host.*

---

## 6. APIs Added or Repaired

- **Added:**
  - `POST /api/v1/auth/refresh` — rotating cookie-backed refresh token issuance with reuse detection.
  - `GET /api/v1/users/permissions` — authoritative 4-role permission matrix.
  - `POST /api/v1/evidence/batch` — multi-file independent evidence registration with `207 Multi-Status` partial failure handling.
- **Repaired / Hardened:**
  - `POST /api/v1/auth/login` & `/logout` & `/change-password` & `/reset-password` & `/delete-account` (refresh cookie issuance/revocation).
  - `PATCH /api/v1/cases/{case_id}` & `POST /api/v1/approvals/{approval_id}/decision` (enforces `CAN_CLOSE_CASE`, `closed_reason` >= 5 chars, pending-custody check, `CASE_CLOSED` ledger TX, closure `CaseNote`, `CASE_CLOSE` audit).
  - `PATCH /api/v1/evidence/{evidence_id}` & `DELETE /api/v1/evidence/{evidence_id}` (original `title`/`purpose` protection, hold/disposition lock, denied-attempt security logging).
  - `GET /api/v1/audit/security` (includes shared authorized case events for case members).
  - `CORS` `expose_headers` in `main.py` (exposes `X-Total-Count`).

---

## 7. Authentication and Authorization Improvements

- Short 30-minute access JWT paired with rotating 7-day `HttpOnly` `SameSite=Lax` refresh cookie (`REFRESH_TOKEN_EXPIRE_DAYS=7`).
- Server-side reuse detection revokes the entire `family_id` and invalidates active access tokens (`tokens_valid_after`) while logging `REFRESH_TOKEN_REUSE`.
- Full 4-role enforcement (`Police Officer`, `Forensic Investigator`, `Senior Investigator / Supervisor`, `Administrator`) across both backend FastAPI dependencies (`require_roles`, `get_authorized_case`, `get_authorized_evidence`) and frontend route/action guards (`lib/roles.ts`, `App.tsx`, `AppShell.tsx`).

---

## 8. File Upload Improvements

- Content signature & MIME validation (`validate_file_content`) covering PNG, JPEG, GIF, WEBP, BMP, TIFF, PDF, DOC/XLS (OLE2), DOCX/XLSX (OOXML ZIP validation), ZIP, TXT, CSV, LOG, JSON, and XML while rejecting disguised executables (`MZ`, `\x7fELF`, Mach-O), HTML/script payloads in text files, and XXE XML entities.
- Batch multi-file upload endpoint (`POST /api/v1/evidence/batch`) and frontend multi-file UI ensuring duplicate filenames get distinct UUID object keys, distinct `EVD-...` codes, independent SHA-256 hashes, and independent rollback on failure.

---

## 9. Case Closure & Pending Custody Transfer Fixes

- Eliminated the UI HTTP `422` failure in `CasesPage.tsx` by opening a dedicated Case Closure Justification modal wired to `POST /cases/{id}/close`.
- Synchronized validation across `POST /cases/{id}/close`, `PATCH /cases/{id}` (`status="CLOSED"`), and `POST /approvals/{id}/decision` (`CASE_CLOSURE`) so none can bypass the closure reason or close a case with `PENDING` custody transfers (`409 Conflict`).

---

## 10. Database Access-Control Improvements

- Authored PostgreSQL RLS policies for `case_notes`, `case_documents`, `security_audit_logs`, `notifications`, `approval_requests`, and `refresh_tokens`, and updated `001` core policies for all 4 roles in [004_phase1_roles_refresh_and_rls.sql](file:///c:/Users/samri/Evidence%20Trace/backend/sql/004_phase1_roles_refresh_and_rls.sql).
- Fixed `ensure_sqlite_migrations` to import `app.db.models` automatically before `create_all`, ensuring SQLite test and dev databases stay schema-compatible.

---

## 11. Automated Tests Performed

- **Backend Pytest Suite (`backend/.venv/Scripts/python.exe -m pytest -v`)** — **26 passed, 0 failed** (25.23s):
  - `test_additional_security_and_fabric.py` (5 passed): password change token invalidation, case member removal isolation, custody rejection custody retention, Fabric fail-closed + positional args, ledger tampering & CSV neutralization.
  - `test_email_verification_flow.py` (5 passed): registration, resend token invalidation, expired token rejection, dev outbox gating, login & rate limiting.
  - `test_functional_workflows.py` (1 passed): 7-module forensic E2E lifecycle.
  - `test_phase1_security_and_features.py` (5 passed):
    1. `test_phase1_jwt_refresh_rotation_reuse_detection_and_logout`
    2. `test_phase1_four_roles_permission_matrix_and_legacy_migration`
    3. `test_phase1_document_formats_malformed_rejection_and_batch_upload`
    4. `test_phase1_original_evidence_protection_and_attempt_auditing`
    5. `test_phase1_case_closure_all_paths_custody_guard_and_case_audit_visibility`
  - `test_security_rbac_idor.py` (10 passed): cross-user IDOR isolation, admin boundaries, unauthenticated denials, mass-assignment prevention, invalid/oversized uploads, rate limiting, email/reset flows, integrity tamper detection, multi-generation lineage, custody/audit immutability & account-deletion retention.
- **Frontend TypeScript Check (`npx tsc --noEmit`) & Production Build (`npm run build`)** — **Passed** (0 TS errors; 1,614 modules transformed, built in 4.34s).
- **FastAPI Route Uniqueness Check** — **Passed** (`ROUTE_CHECK_OK 91`, zero duplicate routes).
- **Fabric Gateway Bridge Syntax (`node --check fabric/gateway-bridge/server.js`)** — **Passed** (exit code 0).

---

## 12. Manual & Live Verification Performed

- **SQLite Dev DB Safe Migration Verification:** Verified `ensure_sqlite_migrations` on both an isolated backup copy and live `backend/evidencetrace_dev.db` — confirmed all 4 existing user accounts upgraded to `'Forensic Investigator'` with zero lost rows across all 17 tables and `refresh_tokens` created.
- **Live FastAPI HTTP Boot & Endpoint Auth Check (`uvicorn app.main:app` on port `18091`):** Verified live `/health` returns `200` (`{"status":"ok","service":"EvidenceTrace","version":"1.0.0","fabric_mode":"simulation","storage_backend":"local"}`) and unauthenticated calls to `/api/v1/auth/me`, `/api/v1/users`, and `/api/v1/evidence` return `401`.

---

## 13. Pass / Fail Results Summary

| Verification Item | Status | Notes |
|---|---|---|
| Backend Automated Security & Functional Tests (26 tests) | **PASS** | 26 / 26 passed |
| Frontend TypeScript + Vite Production Build | **PASS** | Zero TS/Vite errors |
| Fabric Gateway Bridge Syntax Check | **PASS** | Exit code 0 |
| Live SQLite Safe Migration & Record Preservation | **PASS** | All existing records intact |
| Live FastAPI Boot & Health / Unauth Probes | **PASS** | `/health` 200, protected routes 401 |
| PostgreSQL 004 RLS Live Execution | **NOT TESTED** | `psql` / PostgreSQL server unavailable |
| Live MinIO / Hyperledger Fabric / SMTP Integration | **NOT TESTED** | Local/simulation/outbox defaults active |
| Interactive Browser UI Session Click-Through | **MANUAL CHECK RECOMMENDED** | Compiled/built; not driven via browser UI |

---

## 14. Known Limitations

- Development defaults run against SQLite (`evidencetrace_dev.db`) and `local_vault/` rather than multi-node PostgreSQL + MinIO; cross-device persistence therefore requires clients to connect to the same running backend host unless `.env` is configured for shared PostgreSQL and MinIO.
- Downloadable PDF forensic reports, Dark/Light mode theme toggle, and full interactive browser E2E testing remain outside Phase 1 scope / unverified interactively.
- Legacy test fixtures `create_verified_user` defaults still allow passing `"Investigator"` or `"Verifier"` strings, which runtime `normalize_role()` seamlessly upgrades to `'Forensic Investigator'` and `'Senior Investigator / Supervisor'`.

---

## 15. External Infrastructure Remaining Unconfigured

- **PostgreSQL 15+:** `psql` is not installed/running locally; execute `001_schema_and_rls.sql`, `002_unique_block_and_custody_rls.sql`, `003_forensic_modules_upgrade.sql`, and `004_phase1_roles_refresh_and_rls.sql` when provisioning PostgreSQL.
- **MinIO (`STORAGE_BACKEND=minio`):** Not installed/running on host (`minio` CLI not found; `docker` daemon unconfigured).
- **Hyperledger Fabric (`FABRIC_MODE=fabric`):** `go` and running Fabric peers/orderer/channel `evidencechannel` are not configured on host.
- **External SMTP (`EMAIL_MODE=smtp`):** Local workspace uses `EMAIL_MODE=outbox`.

---

## 16. Features Still Requiring Manual Verification

1. Interactive browser sign-in, silent cookie refresh across expired 30-minute access tokens, and logout across Chrome/Edge DevTools.
2. Visual inspection & click-through of new UI tabs in `CasesPage.tsx` (Closure modal, Notes, Authorization Document upload/download, Timeline, Case Report), `EvidenceRegisterPage.tsx` (Multi-file batch upload UI), `EvidenceVaultPage.tsx` (Filters/sort/pagination), `EvidenceDetailPage.tsx` (Legal Hold/Disposition/Label), `AuditLogsPage.tsx` (Security Audit tab), and `AdminUsersPage.tsx` (4-role selector, Provision User, Security/Integrity Alerts, Permission Matrix).
3. Executing `backend/sql/001`–`004` against a live PostgreSQL instance and verifying `app_user_id()` / `app_user_role()` RLS enforcement in SQL.

---

## 17. IDE Problems Investigation & Continuation Fixes

*Note: Automated CLI tools cannot read the live IDE Problems UI pane directly, so diagnostics were audited systematically across TypeScript (`tsc`), Python AST/import/route/unused-symbol analysis, SQL/CSS/Go toolchain checks, and runtime compilation.*

### A. Genuine Phase 1 Regressions & Issues Fixed During Continuation
1. **Duplicate `register_multiple_evidence` Definition & Route (`backend/app/api/v1/evidence.py`, formerly lines 984–1111):**
   - *Cause:* An earlier multi-match edit inserted `POST /evidence/batch` twice in `evidence.py`, causing duplicate FastAPI route registration (`{('POST', '/api/v1/evidence/batch'): 2}`) and static redeclaration errors.
   - *Fix:* Removed the duplicate definition while preserving the primary `POST /api/v1/evidence/batch` endpoint (lines 285–412), and cleaned `list_lineage_edges` to use `authorized_evidence_ids_stmt`. Confirmed `ROUTE_CHECK_OK 91` (0 duplicate routes).
2. **Unused `tx` Variable & Missing Closure Audit TX Link (`backend/app/api/v1/system.py`, line 245):**
   - *Cause:* Inside `decide_approval_request` (`CASE_CLOSURE`), `tx = BlockchainService().record_transaction(...)` recorded the `CASE_CLOSED` block TX, but `tx` was unused because `record_security_audit` omitted `blockchain_tx_id`.
   - *Fix:* Captured `closure_tx_id = tx.tx_id` and passed `blockchain_tx_id=closure_tx_id` into `record_security_audit`.
3. **Optional `None` Member Access & Unused Test Locals (`backend/tests/test_phase1_security_and_features.py`):**
   - *Cause:* Lines 121–122 accessed `db.get(User, ...).role` without narrowing `Optional[User]`, alongside unused test IDs/tokens (`tok1`, `officer_id`, `sup_id`, `admin_id`, `adm_id`, `unrelated_id`).
   - *Fix:* Added explicit `assert legacy_inv_row is not None` / `assert legacy_ver_row is not None` checks and removed/asserted unused test variables.

### B. Remaining Pre-Existing & Environment Diagnostics Observed (Harmless to Phase 1 Runtime/Builds)
1. **Pre-existing Unused Import Hints (3 items — untouched to preserve unrelated working files):**
   - `frontend/src/components/lineage/LineageGraphCanvas.tsx:1` (`TS6133` unused default `React` import — only surfaces under `--noUnusedLocals`; `tsconfig.json` builds with `0` errors).
   - `backend/app/api/v1/cases.py:25` (unused `AccessAuditLog` import) and `backend/app/api/v1/telemetry.py:10` (unused `get_current_user` import).
2. **Toolchain / Language-Server Environment Diagnostics (Non-Runtime):**
   - `fabric/chaincode/evidencetrace/evidencetrace_contract.go` & `main.go`: Go toolchain (`go` CLI) and external `github.com/hyperledger/fabric-contract-api-go/contractapi` module cache are not installed on this Windows host, causing Go language-server (`gopls`) unresolved-package diagnostics if opened in the IDE.
   - `backend/sql/*.sql` (`001`–`004`): PostgreSQL-specific PL/pgSQL (`$$`, `TIMESTAMPTZ`, `UUID`, `CREATE POLICY`, `ENABLE ROW LEVEL SECURITY`) is flagged if a non-PostgreSQL SQL dialect extension is active in the IDE.
   - `backend/app/**/*.py`: Opening the workspace root without `.vscode/settings.json` (`python.analysis.extraPaths: ["./backend"]`) can cause Pylance to mark `from app...` imports unresolved even though `python.exe` executes cleanly inside `backend/`.
   - `frontend/src/index.css`: Tailwind v4 (`@import "tailwindcss";`, `@layer base`) compiles cleanly under `@tailwindcss/vite` but can emit CSS-validator warnings in legacy CSS linters.

**Exact CLI Diagnostic Counts After Continuation Fixes:**
- `npx tsc --noEmit`: **0 errors**
- `tsc && vite build`: **0 errors**
- Backend FastAPI duplicate route / redeclaration check: **0 errors**
- Backend pytest suite: **26 passed, 0 failed** (1 third-party Starlette/asyncio deprecation warning)
- Known pre-existing unused-symbol diagnostics (outside Phase 1 changes): **3** (`LineageGraphCanvas.tsx:1`, `cases.py:25`, `telemetry.py:10`)
- Fabric bridge syntax check (`node --check`): **0 errors**

---

## Phase 1 Completion Status

**PHASE 1: COMPLETE (Verified Within Local Runtime Capabilities; Live External PostgreSQL / MinIO / Fabric / Browser UI Checks Documented Above).**  
Ready for review — Phase 2, Phase 3, and Phase 4 have NOT been started.
