# EvidenceTrace — Complete Feature, Architecture & Security Audit Report

**Project:** EvidenceTrace — Blockchain-Based Digital Forensic Evidence Management & Provenance Platform  
**Audit Date:** 2026-12-13  
**Audit Scope:** Full-stack inspection of frontend (`frontend/src`), backend (`backend/app`, `backend/sql`), Hyperledger Fabric layer (`fabric/`), database state (`backend/evidencetrace_dev.db`), and automated verification checks (`pytest`, `tsc`/`vite build`, `node --check`).  
**Audit Mode:** Read-only code & test inspection — no files modified, deleted, or refactored.

---

## Executive Summary & Verification Baseline

| Check | Result Observed | Scope / Conditions |
|---|---|---|
| Backend Test Suite (`backend/.venv/Scripts/python.exe -m pytest -v`) | **21 passed, 0 failed** (17.68s) | Runs against FastAPI `TestClient` + test DB, local storage & simulated Fabric/mock HTTP transport. |
| Frontend Production Build (`npm run build`: `tsc && vite build`) | **Passed** (1612 modules transformed, 5.66s) | Verifies TypeScript compilation and Vite bundling (`dist/assets/index-BXi0h3fA.js`, 337.05 kB). |
| Fabric Gateway Bridge Syntax (`node --check fabric/gateway-bridge/server.js`) | **Passed** (exit code 0) | Syntax check only; live peer/orderer gRPC connection not active on host. |
| Local Dev Config & Database (`backend/evidencetrace_dev.db` read-only) | **SQLite active**; `.env` absent | 17 tables present (`users`: 4, `cases`: 3, `evidence_items`: 7, `evidence_lineage`: 1, `custody_events`: 2, `access_audit_logs`: 32, `verification_logs`: 3, `blockchain_transactions`: 44, `notifications`: 5, `security_audit_logs`: 65, `approval_requests`: 0); 7 files in `backend/local_vault`, 6 files in `backend/email_outbox`. |
| External Infrastructure (PostgreSQL, MinIO, Fabric Network, SMTP) | **Unverified live on host** | Default runtime uses `STORAGE_BACKEND=local`, `FABRIC_MODE=simulation`, `EMAIL_MODE=outbox`, `DATABASE_URL=sqlite:///./evidencetrace_dev.db`. |

### Overall Feature Tally (57 Audited Features Across 13 Modules)

| Status | Count | Meaning |
|---|---:|---|
| **WORKING** | **33** | Functioning frontend + backend + database/storage/security verified in code and/or automated tests. |
| **PARTIAL** | **20** | Backend or UI exists, but frontend wiring is incomplete, a UI action triggers a backend validation error, or external runtime infra is unverified live. |
| **MISSING** | **4** | Feature is completely absent from both UI and backend (or requested specification is not implemented). |
| **TOTAL** | **57** | Complete coverage of all 13 requested modules. |

---

## Module-by-Module Feature Audit

### Module 1: Dashboard

#### 1.1 Dashboard Live Statistics & Database Consistency
- **Module name:** Dashboard
- **Feature name:** Live Database Statistics & Consistency
- **Status:** **WORKING**
- **Frontend implementation findings:** `DashboardPage.tsx` calls `api.get("/dashboard/summary")` and renders KPI cards directly from backend fields (`active_cases`, `closed_cases`, `total_cases`, `total_evidence`, `original_evidence`, `derivative_evidence`, `legal_hold_count`, `pending_transfers`, `lineage_links`, `pending_approvals`, `verified_match`, `verified_mismatch`, `total_blockchain_tx`), plus storage health (`data.storage`) and blockchain mode (`data.blockchain`). No hardcoded numbers exist in `DashboardPage.tsx`.
- **Backend implementation findings:** `backend/app/api/v1/dashboard.py::get_dashboard_summary` queries live SQLAlchemy `COUNT` aggregates over `ForensicCase`, `EvidenceItem`, `CustodyEvent`, `VerificationLog`, `EvidenceLineage`, `BlockchainTransaction`, `Notification`, and `ApprovalRequest`.
- **Database/storage findings:** Queries read directly from relational tables; `Storage` card calls `EvidenceStorageService().check_health()`.
- **API and security findings:** Metrics are role-scoped: `Administrator` and `Verifier` see system-wide counts, while `Investigator` counts are filtered to owned/assigned cases and authorized evidence (`deps.py::authorized_evidence_ids_stmt`).
- **Relevant file paths and function names:** `frontend/src/pages/DashboardPage.tsx`, `backend/app/api/v1/dashboard.py::get_dashboard_summary`, `backend/app/api/deps.py::authorized_evidence_ids_stmt`.
- **Exact reason for assigned status:** Frontend displays live SQL counts scoped by server-side RBAC with zero hardcoded stats.
- **Recommended fix:** None required.

#### 1.2 Recent Activity, Verifications & Security Alerts Feeds
- **Module name:** Dashboard
- **Feature name:** Case/Evidence Activity, Verification Feed, Charts & Security Alerts
- **Status:** **WORKING**
- **Frontend implementation findings:** `DashboardPage.tsx` renders `charts.audit_breakdown`, `charts.evidence_by_type`, `recent_activity`, `recent_verifications`, `security_alerts`, and unread notification shortcuts.
- **Backend implementation findings:** `get_dashboard_summary` returns the latest 8 `AccessAuditLog` entries, latest 5 `VerificationLog` entries, grouped counts for evidence types and 5 access actions (`VIEW`, `DOWNLOAD`, `DERIVE`, `TRANSFER`, `EXPORT`), and latest 6 `SecurityAuditLog` entries with `outcome IN ('FAILURE', 'DENIED')`.
- **Database/storage findings:** Backed by persisted `access_audit_logs`, `verification_logs`, and `security_audit_logs` tables.
- **API and security findings:** `SecurityAuditLog` feed is filtered to `user_id` or authorized `entity_id` for non-privileged users.
- **Relevant file paths and function names:** `frontend/src/pages/DashboardPage.tsx`, `backend/app/api/v1/dashboard.py::get_dashboard_summary`.
- **Exact reason for assigned status:** Charts and feeds pull live backend database data and respect authorization scopes.
- **Recommended fix:** None required.

#### 1.3 First-Time Investigator Onboarding Placement & Persistence
- **Module name:** Dashboard
- **Feature name:** Per-User Dismissible Onboarding Banner
- **Status:** **WORKING**
- **Frontend implementation findings:** `OnboardingBanner.tsx` is rendered exclusively inside `DashboardPage.tsx` and has been removed from shared `AppShell.tsx`. Dismissal sets local state and calls `PATCH /auth/me` with `{ onboarding_completed: true }` followed by `refreshUser()`.
- **Backend implementation findings:** `auth.py::update_profile` updates `current_user.onboarding_completed` and commits to the `users` table.
- **Database/storage findings:** `users.onboarding_completed` boolean persists across navigation, browser refresh, logout, and cross-device login.
- **API and security findings:** Scoped strictly to `get_current_user`.
- **Relevant file paths and function names:** `frontend/src/components/onboarding/OnboardingBanner.tsx`, `frontend/src/pages/DashboardPage.tsx`, `frontend/src/components/layout/AppShell.tsx`, `backend/app/api/v1/auth.py::update_profile`.
- **Exact reason for assigned status:** Onboarding no longer repeats across modules and completion state persists per user in the database.
- **Recommended fix:** Manual UI click verification recommended if not yet tested interactively in browser.

---

### Module 2: Case Management

#### 2.1 Case Creation, Uniqueness & Duplicate Prevention
- **Module name:** Case Management
- **Feature name:** Case Creation & Duplicate Case Number Prevention
- **Status:** **WORKING**
- **Frontend implementation findings:** `CasesPage.tsx::handleCreate` submits `POST /cases` with regex-constrained `case_number` (`^[A-Za-z0-9_-]+$`), `title`, `description`, and `priority`.
- **Backend implementation findings:** `cases.py::create_case` checks existing `ForensicCase.case_number`, returning HTTP `409 Conflict` on duplicates, inserts `ForensicCase`, adds creator as `Lead Investigator` in `CaseMember`, and writes `CASE_CREATE` to `SecurityAuditLog`.
- **Database/storage findings:** `cases.case_number` is unique in DB; tested in `test_functional_workflows.py` and `test_security_rbac_idor.py`.
- **API and security findings:** Protected by `require_roles("Administrator", "Investigator")`; `Verifier` cannot create cases (`403`). Strict input schema (`CaseCreateRequest`) forbids arbitrary `owner_id` injection.
- **Relevant file paths and function names:** `frontend/src/pages/CasesPage.tsx::handleCreate`, `backend/app/api/v1/cases.py::create_case`, `backend/app/schemas/schemas.py::CaseCreateRequest`.
- **Exact reason for assigned status:** Full end-to-end creation, validation, uniqueness enforcement, and audit persistence work.
- **Recommended fix:** None required.

#### 2.2 Case Investigator Assignment & Member Permissions
- **Module name:** Case Management
- **Feature name:** Assign/Remove Investigators & Case-Level Access Isolation
- **Status:** **WORKING**
- **Frontend implementation findings:** `CasesPage.tsx` loads `/users/directory`, toggles member expansion (`loadMembers` -> `GET /cases/{id}/members`), assigns members (`handleAssignMember` -> `POST /cases/{id}/members` with `Investigator` | `Co-Investigator` | `Verifier` case roles), and removes members (`handleRemoveMember` -> `DELETE /cases/{id}/members/{user_id}`).
- **Backend implementation findings:** `cases.py::assign_case_member` and `remove_case_member` restrict assignment/removal to case owner or `Administrator`, forbid removing the owner (`400`), create a `CASE` notification for the assignee, and record `CASE_MEMBER_ASSIGN` / `CASE_MEMBER_REMOVE` security audits.
- **Database/storage findings:** Stored in `case_members` table; removing a member immediately revokes access in `deps.py::get_authorized_case` (verified by `test_case_member_access_and_removal_isolation`).
- **API and security findings:** Unassigned Investigators receive `403 Forbidden` on case/evidence reads and writes.
- **Relevant file paths and function names:** `frontend/src/pages/CasesPage.tsx`, `backend/app/api/v1/cases.py::list_case_members`, `assign_case_member`, `remove_case_member`, `backend/app/api/deps.py::get_authorized_case`.
- **Exact reason for assigned status:** Assignment, removal, notification, and isolation are implemented and covered by passing pytest tests.
- **Recommended fix:** None required.

#### 2.3 Case Update, Closure Workflow & Incident Metadata
- **Module name:** Case Management
- **Feature name:** Case Update, Closure Reason Enforcement & Incident Details
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `CasesPage.tsx::handleSaveEdit` updates only `title`, `description`, and `priority`. Critically, `CasesPage.tsx::handleStatusChange` calls `PATCH /cases/{caseId}` with `{ status }` only. When a user selects `"CLOSED"` in the status dropdown, no closure reason prompt/modal is shown and `POST /cases/{caseId}/close` is never called. Additionally, `incident_type`, `incident_location`, and `incident_date` inputs are missing from both the create and edit forms.
- **Backend implementation findings:** `cases.py::update_case` enforces that `status == "CLOSED"` requires `closed_reason` (>= 5 characters), otherwise returning HTTP `422 Unprocessable Entity`. `cases.py::close_case` (`POST /cases/{case_id}/close`) also checks for pending custody transfers (`409 Conflict` if any exist), records a `CASE_CLOSED` blockchain TX, adds a closure `CaseNote`, and records `CASE_CLOSE` audit log.
- **Database/storage findings:** `cases` table contains `incident_type`, `incident_location`, `incident_date`, `closed_reason`, `closed_at`, `closed_by_id` (`003_forensic_modules_upgrade.sql` and SQLite migrations).
- **API and security findings:** `cases.py::update_case` allows setting `status="CLOSED"` via `PATCH` even when pending custody transfers exist (only `POST /{case_id}/close` checks `pending_custody > 0`).
- **Relevant file paths and function names:** `frontend/src/pages/CasesPage.tsx::handleStatusChange`, `handleSaveEdit`, `backend/app/api/v1/cases.py::update_case`, `close_case`.
- **Exact reason for assigned status:** Selecting `CLOSED` in the existing UI dropdown fails with `422`, incident fields cannot be entered/displayed in UI, and `PATCH /cases/{id}` bypasses the pending-custody check present in `POST /cases/{id}/close`.
- **Recommended fix:** Add a Case Closure modal in `CasesPage.tsx` calling `POST /cases/{id}/close`, intercept `"CLOSED"` in `handleStatusChange` to open that modal, expose incident fields in create/edit forms, and enforce the pending-custody check inside `update_case` when transitioning to `CLOSED`.

#### 2.4 Case Notes, Authorization Documents, Investigation Timeline & Case Report
- **Module name:** Case Management
- **Feature name:** Case Notes, Authorization Documents, Timeline & Forensic Report
- **Status:** **PARTIAL**
- **Frontend implementation findings:** **No UI exists** in `CasesPage.tsx` (or any dedicated case detail page) for listing/adding case notes, uploading/downloading authorization documents, viewing the case timeline, or downloading the case forensic report.
- **Backend implementation findings:** Fully implemented in `backend/app/api/v1/cases.py`: `list_case_notes`, `add_case_note` (`GET/POST /{case_id}/notes`), `list_case_documents`, `upload_case_document` (`GET/POST /{case_id}/documents` with AES-256-GCM encryption + SHA-256), `download_case_document` (`GET /{case_id}/documents/{doc_id}/download`), `get_case_timeline` (`GET /{case_id}/timeline`), and `export_case_report` (`GET /{case_id}/report?fmt=json|html` with `html.escape` XSS protection).
- **Database/storage findings:** `case_notes` and `case_documents` tables exist in SQLite and PostgreSQL (`003_forensic_modules_upgrade.sql`).
- **API and security findings:** Backend authorization checks `get_authorized_case` properly, though `case_notes` and `case_documents` do not yet have PostgreSQL RLS policies in `003_forensic_modules_upgrade.sql`.
- **Relevant file paths and function names:** `backend/app/api/v1/cases.py::add_case_note`, `upload_case_document`, `download_case_document`, `get_case_timeline`, `export_case_report`; `frontend/src/pages/CasesPage.tsx`.
- **Exact reason for assigned status:** All 5 backend capabilities are complete, but zero frontend controls expose them.
- **Recommended fix:** Add a Case Workspace / Detail drawer or route (`/cases/:id`) with tabs for Notes, Authorization Documents, Timeline, and JSON/HTML Report download.

#### 2.5 Case Activity History & Case-Level Security Audit View
- **Module name:** Case Management
- **Feature name:** Case Activity History & Security Audit Inspection
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `CasesPage.tsx` has no panel displaying `GET /cases/{id}/timeline` or case-scoped `SecurityAuditLog` entries.
- **Backend implementation findings:** Case mutations (`CASE_CREATE`, `CASE_UPDATE`, `CASE_CLOSE`, `CASE_DELETE`, `CASE_MEMBER_ASSIGN`, `CASE_MEMBER_REMOVE`, `CASE_NOTE_ADDED`, `CASE_DOCUMENT_UPLOAD`) are logged in `SecurityAuditLog`, and `get_case_timeline` aggregates case, note, document, evidence, custody, and verification events chronologically.
- **Database/storage findings:** Persisted in `security_audit_logs` and synthesized dynamically for timeline.
- **API and security findings:** Note: in `audit.py::list_security_audit_logs`, non-privileged filtering checks `SecurityAuditLog.entity_id.in_(authorized_evidence_ids_stmt(current_user))` and `SecurityAuditLog.user_id == current_user.id`, which excludes `entity_type='case'` events performed by *other* co-members of a case unless the user was the actor.
- **Relevant file paths and function names:** `backend/app/api/v1/cases.py::get_case_timeline`, `backend/app/api/v1/audit.py::list_security_audit_logs`.
- **Exact reason for assigned status:** Backend logs and timeline exist, but frontend UI is missing and `/audit/security` omits case-shared audit visibility for co-members.
- **Recommended fix:** Render `/cases/{id}/timeline` in UI and include authorized `case_id`s in `/audit/security` filtering for Investigators.

#### 2.6 Case Persistence Across Refresh, Logout & Other Devices
- **Module name:** Case Management
- **Feature name:** Persistent Multi-Session / Multi-Device Case State
- **Status:** **PARTIAL**
- **Frontend implementation findings:** Cases load via `GET /cases` from the backend API rather than `localStorage`.
- **Backend implementation findings:** Database commits persist case and member records across restarts and logouts.
- **Database/storage findings:** Works across devices connected to the same backend instance, **but** default local runtime uses SQLite (`DATABASE_URL=sqlite:///./evidencetrace_dev.db`) because no `.env` is configured. PostgreSQL deployment via Docker/external DB has not been verified running on this host.
- **API and security findings:** Production validator (`config.py::enforce_production_security`) blocks SQLite when `APP_ENV=production`.
- **Relevant file paths and function names:** `backend/app/core/config.py::Settings`, `backend/app/db/session.py`, `frontend/src/pages/CasesPage.tsx`.
- **Exact reason for assigned status:** Backend DB persistence is real across refreshes/devices hitting the same server, but default local storage is SQLite rather than verified live PostgreSQL.
- **Recommended fix:** Provision `.env` with PostgreSQL and MinIO credentials for multi-instance or production-like demonstration and execute `001`–`003` SQL migrations against PostgreSQL.

---

### Module 3: Evidence Vault & Evidence Registration

#### 3.1 Evidence Registration, File Upload & Format Validation
- **Module name:** Evidence Vault & Registration
- **Feature name:** Register Evidence, Upload Validation (Images/PDF/Office/Text) & SHA-256 Hashing
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `EvidenceRegisterPage.tsx` submits multipart `FormData` (`case_id`, `title`, `evidence_type`, `purpose`, `description`, `file`) to `POST /evidence`. It supports `.png`, `.jpg`, `.jpeg`, `.webp`, `.pdf`, `.doc`, `.docx`, `.txt`, `.csv`, `.xls`, `.xlsx`, logs, dumps, etc., and links to case selection. **Gap:** Does not provide an input for `storage_location` (e.g., physical locker/shelf/vault designation), leaving the backend default `"Digital Vault"`.
- **Backend implementation findings:** `evidence.py::register_evidence` validates `evidence_type` (`VALID_EVIDENCE_TYPES`), verifies write access on an open case (`409` if `CLOSED`), reads & hashes raw bytes via `storage.py::read_validated_upload` (whitelist `ALLOWED_EXTENSIONS` includes `.pdf`, `.doc`, `.docx`, `.txt`, `.csv`, `.xls`, `.xlsx`, images, videos, forensics; rejects `BLOCKED_EXTENSIONS` like `.exe`, `.sh`, `.js`, `.svg`, `.html`, `.php`; enforces `50 MiB` cap and non-empty check), encrypts via `store_encrypted`, records blockchain TX + `EvidenceItem` + `SecurityAuditLog`, and rolls back + deletes encrypted object if DB/ledger fails.
- **Database/storage findings:** Verified by `test_09_invalid_and_oversized_uploads_rejected` and `test_complete_forensic_lifecycle_and_all_7_modules`.
- **API and security findings:** Filename sanitized via `sanitize_filename`; path traversal prevented with resolved parent check.
- **Relevant file paths and function names:** `frontend/src/pages/EvidenceRegisterPage.tsx`, `backend/app/api/v1/evidence.py::register_evidence`, `backend/app/services/storage.py::read_validated_upload`, `sanitize_filename`.
- **Exact reason for assigned status:** Core upload, format validation, SHA-256 hashing, encryption, and rollback work reliably, but `storage_location` input is omitted in `EvidenceRegisterPage.tsx`.
- **Recommended fix:** Add a `storage_location` field (default `"Digital Vault"`) to `EvidenceRegisterPage.tsx`.

#### 3.2 Unique Evidence ID Generation & Multiple Uploads Per Case
- **Module name:** Evidence Vault & Registration
- **Feature name:** Unique Evidence ID Generation & Multi-Item Case Registration
- **Status:** **WORKING**
- **Frontend implementation findings:** `EvidenceRegisterPage.tsx` allows selecting any writable case repeatedly and displays the created `evidence_code` and `sha256_hash`.
- **Backend implementation findings:** `evidence.py::register_evidence` assigns UUID `id` (`root_evidence_id = evidence_id`, `generation = 0`) and `evidence_code = f"EVD-{date_tag}-{uuid.uuid4().hex[:6].upper()}"`. Multiple uploads to the same case are unrestricted (7 items across 3 cases observed in dev DB).
- **Database/storage findings:** `evidence_items.id` PK + unique `evidence_code`; encrypted object keys include `{uuid}_{safe_filename}.enc` so duplicate filenames never overwrite.
- **API and security findings:** Safe against filename collisions and overwrites.
- **Relevant file paths and function names:** `backend/app/api/v1/evidence.py::register_evidence`, `backend/app/services/storage.py::EvidenceStorageService.store_encrypted`.
- **Exact reason for assigned status:** Verified in dev DB and automated lifecycle tests.
- **Recommended fix:** None required.

#### 3.3 Evidence Vault Listing, Search, Filtering, Sorting & Pagination
- **Module name:** Evidence Vault & Registration
- **Feature name:** Evidence Inventory Search, Filters, Sorting & Pagination
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `EvidenceVaultPage.tsx` fetches `GET /evidence` using `case_id`, `evidence_type`, and `search`. It does **not** expose frontend controls for `classification` (`original` vs `derivative`), `custody_status`, `disposition_status`, `sort_by`, `sort_dir`, or pagination (`limit`/`offset` + `X-Total-Count`), and does not show `storage_location` or `legal_hold`/`disposition_status` badges.
- **Backend implementation findings:** `evidence.py::list_evidence` already implements all query filters (`case_id`, `evidence_type`, `classification`, `custody_status`, `disposition_status`, `search` across title/code/SHA-256/filename/`storage_location`), `sort_by`/`sort_dir`, `offset`/`limit`, and sets `X-Total-Count` header.
- **Database/storage findings:** Queries authorized items via `_authorized_evidence_query`.
- **API and security findings:** Server-side `sort_col_map` prevents SQL injection in dynamic sorting; pagination avoids unbounded queries. (`CORS` header exposure: verify `X-Total-Count` in `main.py` if needed across origins, though Vite proxies same-origin `/api`.)
- **Relevant file paths and function names:** `frontend/src/pages/EvidenceVaultPage.tsx`, `backend/app/api/v1/evidence.py::list_evidence`.
- **Exact reason for assigned status:** Backend search/filter/sort/pagination is complete, but frontend wires only 3 filters and omits pagination, sort, classification, and hold/location metadata.
- **Recommended fix:** Wire classification/custody/disposition dropdowns, sort selector, next/prev pagination controls reading `X-Total-Count`, and hold/location badges into `EvidenceVaultPage.tsx`.

#### 3.4 File Storage, AES-256-GCM Encryption & Decrypted Download
- **Module name:** Evidence Vault & Registration
- **Feature name:** Encrypted Storage & Authorized Decrypted Download
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `EvidenceVaultPage.tsx` and `EvidenceDetailPage.tsx` invoke `api.downloadBlob("/evidence/{id}/download")`, triggering browser file download with filename and SHA-256 response header.
- **Backend implementation findings:** `evidence.py::download_evidence` checks `get_authorized_evidence`, calls `storage.retrieve_decrypted` (AES-256-GCM decrypt + AAD `{case_id}:{evidence_code}` verification), recomputes SHA-256 returning `X-Evidence-Integrity-Verified`, logs `DOWNLOAD` in `AccessAuditLog` + `SecurityAuditLog` + blockchain TX, and sets `X-Content-Type-Options: nosniff`.
- **Database/storage findings:** Confirmed working with local vault (`backend/local_vault` holds 7 `.enc` files; pytest verifies round-trip encryption/decryption). **Gap:** `STORAGE_BACKEND=minio` code is implemented (`storage.py::EvidenceStorageService`), but MinIO server connectivity has not been verified live in this environment.
- **API and security findings:** Authorized users only; AAD binds ciphertext to `case_id:evidence_code` preventing cross-record ciphertext swapping.
- **Relevant file paths and function names:** `backend/app/services/storage.py::EvidenceStorageService`, `backend/app/api/v1/evidence.py::download_evidence`, `frontend/src/lib/api.ts::downloadBlob`.
- **Exact reason for assigned status:** Local encrypted vault + decrypted download works and is tested, while MinIO object storage (`STORAGE_BACKEND=minio`) requires a live MinIO server for runtime verification.
- **Recommended fix:** Start MinIO (e.g., via Docker Compose), configure `.env` with `STORAGE_BACKEND=minio`, and run an upload/download/vault-verify integration test against MinIO.

#### 3.5 Original Evidence Protection, Modification & Deletion Restrictions
- **Module name:** Evidence Vault & Registration
- **Feature name:** Original Artifact Immutability & Deletion Block
- **Status:** **WORKING**
- **Frontend implementation findings:** No delete button exists for evidence items; `EvidenceDetailPage.tsx` only allows editing descriptive metadata (`title`, `description`, `purpose`).
- **Backend implementation findings:** `evidence.py::delete_evidence` (`DELETE /evidence/{id}`) unconditionally raises `403 Forbidden` citing forensic retention policy; `update_evidence_metadata` (`PATCH /evidence/{id}`) uses `EvidenceUpdateRequest` (`StrictModel`) allowing only `title`, `description`, `purpose`, and `storage_location`, never touching `sha256_hash`, file object keys, `generation`, or lineage links.
- **Database/storage findings:** Automated test `test_14_custody_and_audit_immutability_and_retention` confirms `DELETE /evidence/{id}` is rejected with `403`.
- **API and security findings:** Only the original registrar, current custodian (`Investigator`), or `Administrator` passes `require_modify=True`.
- **Relevant file paths and function names:** `backend/app/api/v1/evidence.py::delete_evidence`, `update_evidence_metadata`, `backend/app/schemas/schemas.py::EvidenceUpdateRequest`.
- **Exact reason for assigned status:** Evidence files, hashes, and database records cannot be overwritten or deleted via API.
- **Recommended fix:** None required.

#### 3.6 Export Provenance Bundle
- **Module name:** Evidence Vault & Registration
- **Feature name:** Export Provenance (JSON Forensic Bundle)
- **Status:** **WORKING**
- **Frontend implementation findings:** `EvidenceDetailPage.tsx` provides an Export Provenance action calling `GET /evidence/{id}/export` and triggering a JSON file download.
- **Backend implementation findings:** `evidence.py::export_evidence_provenance` collects evidence metadata, full lineage tree (`nodes` and `edges`), custody history, verification history, logs `EXPORT` in `AccessAuditLog` + `SecurityAuditLog` + blockchain TX (`export_audit_tx_id`), and commits before returning JSON.
- **Database/storage findings:** Verified in `test_complete_forensic_lifecycle_and_all_7_modules`.
- **API and security findings:** Scoped via `get_authorized_evidence`.
- **Relevant file paths and function names:** `frontend/src/pages/EvidenceDetailPage.tsx`, `backend/app/api/v1/evidence.py::export_evidence_provenance`.
- **Exact reason for assigned status:** Full provenance bundle generation and audit logging work end-to-end.
- **Recommended fix:** None required.

#### 3.7 Evidence Retention, Legal Hold & Archival / Disposition
- **Module name:** Evidence Vault & Registration
- **Feature name:** Legal Hold, Retention Until & Archival / Disposition Controls
- **Status:** **PARTIAL**
- **Frontend implementation findings:** Neither `EvidenceDetailPage.tsx` nor `EvidenceVaultPage.tsx` displays `legal_hold`, `retention_until`, or `disposition_status` controls/modals (`POST /evidence/{id}/hold`, `POST /evidence/{id}/disposition`).
- **Backend implementation findings:** `evidence.py::set_evidence_legal_hold` and `update_evidence_disposition` implement hold placement/release, Admin-only direct hold release, Admin-only `DISPOSED` status, conflict checks blocking archive/dispose while under legal hold or `PENDING_TRANSFER`, plus blockchain TXs (`EVIDENCE_HOLD_UPDATED`, `EVIDENCE_DISPOSITION`) and security audit logs.
- **Database/storage findings:** Columns exist on `evidence_items` (`legal_hold`, `legal_hold_reason`, `retention_until`, `disposition_status`, `disposition_notes`, `archived_at`, `archived_by_id`).
- **API and security findings:** `custody.py::initiate_custody_transfer` properly blocks transfers of `ARCHIVED` or `DISPOSED` items (`409`).
- **Relevant file paths and function names:** `backend/app/api/v1/evidence.py::set_evidence_legal_hold`, `update_evidence_disposition`, `frontend/src/pages/EvidenceDetailPage.tsx`.
- **Exact reason for assigned status:** Complete backend enforcement exists, but zero UI exposes hold, retention, archival, or disposition.
- **Recommended fix:** Add Legal Hold / Retention & Disposition management panels in `EvidenceDetailPage.tsx` (and approval-request trigger for non-Admins requesting hold release/disposition).

#### 3.8 Physical Evidence QR / Barcode Tag Generation
- **Module name:** Evidence Vault & Registration
- **Feature name:** QR/Barcode Tag & Physical Location Label
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `frontend/src/components/evidence/EvidenceLabelCard.tsx` is built (renders deterministic 2D SVG matrix + 1D barcode + Print button), **but** it is NOT imported or rendered on `EvidenceDetailPage.tsx` or any other page.
- **Backend implementation findings:** `evidence.py::get_evidence_label` (`GET /evidence/{evidence_id}/label`) returns `evidence_code`, `case_number`, `sha256_hash`, `storage_location`, `custody_status`, `barcode_value`, and `qr_payload`.
- **Database/storage findings:** Reads persisted fields from `evidence_items` and `cases`.
- **API and security findings:** Protected by `get_authorized_evidence`.
- **Relevant file paths and function names:** `backend/app/api/v1/evidence.py::get_evidence_label`, `frontend/src/components/evidence/EvidenceLabelCard.tsx`, `frontend/src/pages/EvidenceDetailPage.tsx`.
- **Exact reason for assigned status:** Backend endpoint and standalone React component exist, yet they remain disconnected from the application UI.
- **Recommended fix:** Fetch `GET /evidence/{id}/label` and render `<EvidenceLabelCard />` inside `EvidenceDetailPage.tsx`, and allow editing `storage_location`.

---

### Module 4: Derivative Evidence & Evidence Lineage

#### 4.1 Derivative Evidence Creation & Parent-Child Provenance Metadata
- **Module name:** Derivative Evidence & Evidence Lineage
- **Feature name:** Derive Child Evidence with Separate Hash, Operation, Analyst & Tool Metadata
- **Status:** **PARTIAL**
- **Frontend implementation findings:** Both `EvidenceDetailPage.tsx` and `LineagePage.tsx` submit `POST /evidence/{id}/derivatives` with `title`, `evidence_type`, `operation`, `purpose`, `description`/`notes`, and `file`. **Gap:** Neither UI form collects `tool_name` or `tool_version` (defaulting to backend `"Forensic Workbench"` / `"1.0"`), and `LineagePage.tsx` edge table does not display `tool_name` or `tool_version`.
- **Backend implementation findings:** `evidence.py::register_derivative` validates writable open case (`409` if `CLOSED`), non-disposed parent (`409` if `DISPOSED`), computes separate child SHA-256 (`read_validated_upload`), encrypts child separately in storage, records `DERIVATIVE_LINKED` blockchain TX, creates `EvidenceItem` (`generation = parent.generation + 1`) + `EvidenceLineage` edge (storing `parent_hash`, `child_hash`, `operation`, `tool_name`, `tool_version`, `performed_by_id`), and writes `DERIVE` access audit + `EVIDENCE_DERIVE` security audit.
- **Database/storage findings:** `evidence_lineage` table persists `tool_name` and `tool_version` (`003_forensic_modules_upgrade.sql`).
- **API and security findings:** Look at authorization check: `register_derivative` requires case write access (`get_authorized_case(..., require_write=True)`), allowing any case-assigned Investigator to derive from case evidence.
- **Relevant file paths and function names:** `backend/app/api/v1/evidence.py::register_derivative`, `frontend/src/pages/LineagePage.tsx`, `frontend/src/pages/EvidenceDetailPage.tsx`.
- **Exact reason for assigned status:** Derivative creation, separate hashing, encryption, and lineage persistence work, except `tool_name`/`tool_version` are missing from frontend forms and edge tables.
- **Recommended fix:** Add `tool_name` and `tool_version` fields to derivative forms on `LineagePage.tsx` and `EvidenceDetailPage.tsx` and render them in the lineage edges table.

#### 4.2 Multi-Generation Lineage & Preservation of Earlier Versions
- **Module name:** Derivative Evidence & Evidence Lineage
- **Feature name:** Multi-Generation Trees (Gen 0 -> Gen 1 -> Gen 2 -> Gen 3+) Without Overwrite
- **Status:** **WORKING**
- **Frontend implementation findings:** `LineagePage.tsx` allows selecting any evidence item (original or derived) as parent for further derivations and displays generation numbers (`G0`, `G1`, `G2`...) in both selector and graph.
- **Backend implementation findings:** `register_derivative` sets `root_evidence_id = parent.root_evidence_id or parent.id`, `generation = parent.generation + 1`, allocates a new UUID and child code (`-D01`, `-D02`, ...), and never mutates parent `EvidenceItem` or storage object. Fixed Fabric chaincode `RegisterDerivative` (previously checked) also stores composite `DERIVATIVE:<parent>:<child>` keys.
- **Database/storage findings:** Tested end-to-end across Gen 0 -> Gen 1 -> Gen 2 -> Gen 3 in `test_13_derivative_lineage_multi_generation_preserved`.
- **API and security findings:** Since every derivation creates a new child UUID, DAG cycles cannot be introduced through the API.
- **Relevant file paths and function names:** `backend/app/api/v1/evidence.py::register_derivative`, `get_evidence_lineage_graph`, `backend/tests/test_security_rbac_idor.py::test_13_derivative_lineage_multi_generation_preserved`.
- **Exact reason for assigned status:** Multi-generation lineage preserves all prior versions and is verified by automated tests.
- **Recommended fix:** None required.

#### 4.3 Interactive Lineage Graph Visualization
- **Module name:** Derivative Evidence & Evidence Lineage
- **Feature name:** Interactive Provenance Graph from Live Database Records
- **Status:** **WORKING**
- **Frontend implementation findings:** `LineagePage.tsx` loads `GET /evidence/{selectedRootId}/lineage`, passes live `nodes` and `edges` to `LineageGraphCanvas.tsx`, allows clicking nodes to navigate/inspect, and renders edge transformation table.
- **Backend implementation findings:** `evidence.py::get_evidence_lineage_graph` queries all `EvidenceItem` rows sharing `root_evidence_id` and all matching `EvidenceLineage` edges ordered chronologically.
- **Database/storage findings:** Backed directly by `evidence_items` and `evidence_lineage`.
- **API and security findings:** Access-checked by `get_authorized_evidence`. (Note: unused endpoint `GET /api/v1/lineage` `list_lineage_edges` exists at lines 794–805 of `evidence.py` and is not called by frontend or tests.)
- **Relevant file paths and function names:** `frontend/src/pages/LineagePage.tsx`, `frontend/src/components/lineage/LineageGraphCanvas.tsx`, `backend/app/api/v1/evidence.py::get_evidence_lineage_graph`.
- **Exact reason for assigned status:** Lineage graph reflects live database nodes and edges reliably.
- **Recommended fix:** Optional: test or remove unused `GET /api/v1/lineage` if not needed.

---

### Module 5: Integrity Verification

#### 5.1 Uploaded Copy Hash Comparison & Tamper Detection
- **Module name:** Integrity Verification
- **Feature name:** Recompute SHA-256 of Uploaded Artifact & Detect Mismatches
- **Status:** **WORKING**
- **Frontend implementation findings:** `IntegrityVerifyPage.tsx` uploads a file + notes to `POST /verify/{evidence_id}` and renders clear `VERIFIED / MATCH` vs `MISMATCH / POSSIBLE MODIFICATION` badges along with `computed_sha256`, `registered_sha256`, and `blockchain_tx_id`.
- **Backend implementation findings:** `verify.py::verify_evidence_integrity` validates upload (`read_validated_upload`), compares digests in constant time (`hmac.compare_digest`), determines `VERIFIED_MATCH` or `MISMATCH_MODIFIED`, records `INTEGRITY_VERIFIED` blockchain TX + `VerificationLog` + `SecurityAuditLog`, and commits. Never returns mocked results.
- **Database/storage findings:** Tested in `test_12_integrity_verification_detects_modified_files` (both exact match and 1-byte tampered mismatch).
- **API and security findings:** Protected by `limit_upload` rate limiter and `get_authorized_evidence`.
- **Relevant file paths and function names:** `frontend/src/pages/IntegrityVerifyPage.tsx`, `backend/app/api/v1/verify.py::verify_evidence_integrity`, `_record_verification`.
- **Exact reason for assigned status:** Actual SHA-256 comparison detects matching and modified files cleanly and logs immutable verdicts.
- **Recommended fix:** None required.

#### 5.2 Stored Vault Decryption & Self-Audit Integrity Check
- **Module name:** Integrity Verification
- **Feature name:** Stored Encrypted Vault Decrypt & SHA-256 Verification
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `IntegrityVerifyPage.tsx` has **no button or UI** to trigger vault-based integrity verification (`POST /verify/{evidence_id}/vault`).
- **Backend implementation findings:** `verify.py::verify_stored_vault_integrity` retrieves the stored ciphertext from MinIO/local vault, decrypts via AES-256-GCM (specifically catching `InvalidTag` if ciphertext was tampered or `404` if object missing, setting `computed_sha256 = "0"*64` and recording `MISMATCH_MODIFIED`), recomputes plaintext SHA-256, and records `VerificationLog` + blockchain TX + `VERIFY_VAULT` audit.
- **Database/storage findings:** Persisted in `verification_logs` (`[vault] {original_filename}`).
- **API and security findings:** Exposes genuine stored-file tamper detection without letting callers read decrypted bytes directly.
- **Relevant file paths and function names:** `backend/app/api/v1/verify.py::verify_stored_vault_integrity`, `frontend/src/pages/IntegrityVerifyPage.tsx`.
- **Exact reason for assigned status:** Backend endpoint is implemented and detects AES-GCM tag tampering or missing vault blobs, but UI is missing.
- **Recommended fix:** Add a "Verify Stored Vault File" action button per selected evidence item in `IntegrityVerifyPage.tsx` and `EvidenceDetailPage.tsx` calling `POST /verify/{id}/vault`.

#### 5.3 Verification History Persistence & Baseline Hash Protection
- **Module name:** Integrity Verification
- **Feature name:** Immutable Verification History & Registered Hash Protection
- **Status:** **WORKING**
- **Frontend implementation findings:** `IntegrityVerifyPage.tsx` and `EvidenceDetailPage.tsx` fetch `GET /verify/history` from DB and render timestamps, filenames, verdicts, computed vs registered digests, and TX IDs.
- **Backend implementation findings:** `verify.py::list_verification_history` queries persisted `VerificationLog` scoped by authorized evidence. Neither `PATCH /evidence/{id}` nor any verification endpoint allows modifying `ev.sha256_hash` or mutating/deleting `VerificationLog` records.
- **Database/storage findings:** `001_schema_and_rls.sql` also prevents updates/deletes on `verification_logs` via PostgreSQL triggers.
- **API and security findings:** Baseline `ev.sha256_hash` cannot be altered through any API route.
- **Relevant file paths and function names:** `backend/app/api/v1/verify.py::list_verification_history`, `backend/app/api/v1/evidence.py::update_evidence_metadata`.
- **Exact reason for assigned status:** Verification history persists accurately and registered baseline hashes are immutable via API.
- **Recommended fix:** None required.

#### 5.4 Verification Report Retrieval
- **Module name:** Integrity Verification
- **Feature name:** Individual Verification Certificate / Report Export
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `IntegrityVerifyPage.tsx` renders history rows in a table, **without** any button to download/view a verification report from `GET /verify/{verification_id}/report`.
- **Backend implementation findings:** `verify.py::get_verification_report` returns a serialized `VerificationResponse` JSON document after verifying `get_authorized_evidence`.
- **Database/storage findings:** Reads `verification_logs` + `evidence_items` + `users`.
- **API and security findings:** Protected against IDOR via `get_authorized_evidence`.
- **Relevant file paths and function names:** `backend/app/api/v1/verify.py::get_verification_report`, `frontend/src/pages/IntegrityVerifyPage.tsx`.
- **Exact reason for assigned status:** Backend JSON endpoint exists, but frontend has no report download control (and no PDF format exists).
- **Recommended fix:** Add a Download Report button per verification row in `IntegrityVerifyPage.tsx` (and add PDF/HTML formatting if formal certificates are desired).

---

### Module 6: Chain of Custody

#### 6.1 Initiate Custody Transfer & Custodian Authorization
- **Module name:** Chain of Custody
- **Feature name:** Initiate Transfer With Sender, Receiver, Location, Purpose & Guards
- **Status:** **WORKING**
- **Frontend implementation findings:** `CustodyPage.tsx` loads evidence items and active user directory (`/users/directory`) and posts `{ evidence_id, receiver_id, location, purpose }` to `POST /custody/transfer`.
- **Backend implementation findings:** `custody.py::initiate_custody_transfer` restricts initiation to `ev.current_custodian_id == current_user.id` or `Administrator` (`403`), forbids self-transfer (`400`), forbids inactive/unverified receivers (`404`), blocks transfers of archived/disposed evidence (`409`), blocks concurrent `PENDING` transfers (`409`), sets `ev.custody_status = "PENDING_TRANSFER"`, records `CUSTODY_INITIATED` blockchain TX, logs `TRANSFER` in `AccessAuditLog` + `CUSTODY_TRANSFER_INITIATED` in `SecurityAuditLog`, and sends a `CUSTODY` notification to the receiver.
- **Database/storage findings:** Verified by `test_complete_forensic_lifecycle_and_all_7_modules` and `test_14_custody_and_audit_immutability_and_retention`.
- **API and security findings:** Prevents unauthorized non-custodians from initiating transfers.
- **Relevant file paths and function names:** `frontend/src/pages/CustodyPage.tsx`, `backend/app/api/v1/custody.py::initiate_custody_transfer`.
- **Exact reason for assigned status:** Complete validation, notification, audit logging, and ledger recording work end-to-end.
- **Recommended fix:** Optional UI improvement: filter the "Select Evidence" dropdown in `CustodyPage.tsx` to highlight/prioritize items where the current user is the custodian (or Administrator) so users aren't tempted to submit invalid non-custodian transfers.

#### 6.2 Receiver Acknowledgement (Accept / Reject) & Custodian Update
- **Module name:** Chain of Custody
- **Feature name:** Mandatory Receiver Acknowledgement, Reject Support & Custody Update
- **Status:** **WORKING**
- **Frontend implementation findings:** `CustodyPage.tsx` displays `PENDING` transfers for the designated receiver (or Administrator) with Accept (`ACKNOWLEDGED`) and Reject (`REJECTED`) actions plus custom `acknowledgement_note`.
- **Backend implementation findings:** `custody.py::acknowledge_custody_transfer` permits only `event.receiver_id == current_user.id` or `Administrator` (`403`), blocks already-finalized transfers (`409`), updates `ev.current_custodian_id` **only** when `decision == "ACKNOWLEDGED"`, retains original custodian on `"REJECTED"`, restores `ev.custody_status = "IN_CUSTODY"`, records `CUSTODY_ACKNOWLEDGED`/`CUSTODY_REJECTED` blockchain TX + `SecurityAuditLog`, and notifies `event.sender_id`.
- **Database/storage findings:** Tested in `test_custody_rejection_retains_original_custodian` and `test_complete_forensic_lifecycle_and_all_7_modules`; PostgreSQL `002_unique_block_and_custody_rls.sql` updated `evidence_update_policy` so pending receivers can update `current_custodian_id` on acknowledgement.
- **API and security findings:** `forbid_custody_tampering` (`PATCH`/`PUT`/`DELETE /custody/{event_id}`) rejects mutation/deletion with `403 Forbidden`.
- **Relevant file paths and function names:** `frontend/src/pages/CustodyPage.tsx`, `backend/app/api/v1/custody.py::acknowledge_custody_transfer`, `forbid_custody_tampering`.
- **Exact reason for assigned status:** Accept, reject, custodian updates, notifications, immutability, and ledger logging all work and are test-verified.
- **Recommended fix:** None required.

#### 6.3 Chronological Custody History
- **Module name:** Chain of Custody
- **Feature name:** Full Custody Timeline & Ledger Reference Display
- **Status:** **WORKING**
- **Frontend implementation findings:** `CustodyPage.tsx` and `EvidenceDetailPage.tsx` call `GET /custody` (`list_custody_events`), displaying sender, receiver, location, purpose, status, acknowledgement notes, timestamps, and blockchain TX IDs.
- **Backend implementation findings:** `custody.py::list_custody_events` filters authorized evidence or sender/receiver involvement and returns full timeline ordered newest-first.
- **Database/storage findings:** Backed by `custody_events` (append-only).
- **API and security findings:** Scoped by `authorized_evidence_ids_stmt` and sender/receiver match.
- **Relevant file paths and function names:** `frontend/src/pages/CustodyPage.tsx`, `frontend/src/pages/EvidenceDetailPage.tsx`, `backend/app/api/v1/custody.py::list_custody_events`.
- **Exact reason for assigned status:** Chronological history is persisted and rendered directly from DB.
- **Recommended fix:** None required.

#### 6.4 Custody Report Export
- **Module name:** Chain of Custody
- **Feature name:** Downloadable Custody Report
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `CustodyPage.tsx` has **no button or handler** to call `GET /custody/report`.
- **Backend implementation findings:** `custody.py::export_custody_report` returns a timestamped JSON custody report (`generated_at`, `generated_by`, `total_events`, `events`) filtered by user authorization and optional `evidence_id`.
- **Database/storage findings:** Reads `custody_events`.
- **API and security findings:** Inherits `list_custody_events` authorization scope.
- **Relevant file paths and function names:** `backend/app/api/v1/custody.py::export_custody_report`, `frontend/src/pages/CustodyPage.tsx`.
- **Exact reason for assigned status:** Backend JSON report endpoint exists, but frontend has no export control.
- **Recommended fix:** Add an "Export Custody Report" button on `CustodyPage.tsx` calling `GET /custody/report` (and optionally offer formatted HTML/PDF output).

---

### Module 7: Access Audit

#### 7.1 Evidence Access Audit Logging (`VIEW`, `DOWNLOAD`, `DERIVE`, `TRANSFER`, `EXPORT`)
- **Module name:** Access Audit
- **Feature name:** Persistent 5-Action Evidence Access Audit Trail
- **Status:** **WORKING**
- **Frontend implementation findings:** `AuditLogsPage.tsx` calls `GET /audit` with optional `action` filter and renders action badges, evidence code, actor email/name, IP address, blockchain TX ID, mode, and timestamp. *(Minor UI UX caveat: `EvidenceDetailPage.tsx::loadAll` runs `GET /evidence/{id}` concurrently with `GET /audit?evidence_id=`, so the `VIEW` audit created by opening the detail page appears on the next refresh rather than the initial render.)*
- **Backend implementation findings:** `audit_service.py::record_access_audit` logs `VIEW` (`evidence.py::get_evidence_detail`), `DOWNLOAD` (`evidence.py::download_evidence`), `DERIVE` (`evidence.py::register_derivative`), `TRANSFER` (`custody.py::initiate_custody_transfer`), and `EXPORT` (`evidence.py::export_evidence_provenance` & `audit.py::export_audit_logs` when `evidence_id` is supplied), capturing `ip_address`, `user_agent`, metadata JSON, and an `ACCESS_AUDIT` blockchain TX ID.
- **Database/storage findings:** `access_audit_logs` table is populated (32 rows in dev DB) and protected against HTTP `PATCH`/`PUT`/`DELETE` (`403`) + PostgreSQL immutability trigger (`001_schema_and_rls.sql`).
- **API and security findings:** Non-privileged users only see audit rows where `user_id == current_user.id` or `evidence_id` is in their authorized scope.
- **Relevant file paths and function names:** `backend/app/services/audit_service.py::record_access_audit`, `backend/app/api/v1/audit.py::list_audit_logs`, `frontend/src/pages/AuditLogsPage.tsx`.
- **Exact reason for assigned status:** All 5 access actions are persisted with IP, timestamp, and TX reference and rendered cleanly in UI.
- **Recommended fix:** Minor: in `EvidenceDetailPage.tsx`, fetch `GET /evidence/{id}` before `GET /audit?evidence_id=` so the current `VIEW` record appears immediately.

#### 7.2 Access Audit CSV & JSON Export
- **Module name:** Access Audit
- **Feature name:** Export Access Audit Logs (CSV & JSON) With Formula Sanitization
- **Status:** **WORKING**
- **Frontend implementation findings:** `AuditLogsPage.tsx` provides CSV and JSON export buttons calling `/audit/export?fmt=csv|json` via `api.downloadBlob`.
- **Backend implementation findings:** `audit.py::export_audit_logs` exports filtered backend rows in JSON or CSV, applies `_csv_safe` formula-injection escaping (`=`, `+`, `-`, `@`, `\t`, `\r` prefixed with `'`, verified by `test_ledger_tampering_detection_and_csv_formula_neutralization`), and logs `EXPORT` in `AccessAuditLog` when `evidence_id` is filtered.
- **Database/storage findings:** Queries `access_audit_logs` directly.
- **API and security findings:** Note: global exports without `evidence_id` do not record an `AccessAuditLog` row (since `access_audit_logs.evidence_id` is NOT NULL), nor do they write a `SecurityAuditLog` row (`export_security_audit_logs` does record `SECURITY_AUDIT_EXPORT`).
- **Relevant file paths and function names:** `frontend/src/pages/AuditLogsPage.tsx`, `backend/app/api/v1/audit.py::export_audit_logs`.
- **Exact reason for assigned status:** CSV and JSON exports reflect accurate backend data with formula-injection protection.
- **Recommended fix:** Also record `record_security_audit(..., event_type="ACCESS_AUDIT_EXPORT")` on global `/audit/export` calls.

#### 7.3 Security & Administrative Audit Trail Viewer / Export
- **Module name:** Access Audit
- **Feature name:** Platform Security Audit Logs (`LOGIN`, `LOGIN_FAILED`, `CASE_*`, `ADMIN_*`) UI & Export
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `AuditLogsPage.tsx` **does not render or export** `SecurityAuditLog` entries (`GET /audit/security`, `GET /audit/security/export`). Only up to 6 recent failure/denied events appear on `DashboardPage.tsx`.
- **Backend implementation findings:** `audit_service.py::record_security_audit` populates `security_audit_logs` (65 rows in dev DB) across auth, cases, evidence, custody, verification, approvals, and user management; `audit.py::list_security_audit_logs` and `export_security_audit_logs` support filtering by `event_type` and `outcome` plus CSV/JSON export.
- **Database/storage findings:** `security_audit_logs` has PostgreSQL append-only trigger in `003_forensic_modules_upgrade.sql` (`trg_immutable_security_audit`), but lacks RLS policy in `003`.
- **API and security findings:** In `audit.py::list_security_audit_logs`, `entity_id` filtering for Investigators only checks `authorized_evidence_ids_stmt`, so case-level security events authored by other members of a shared case aren't visible to co-members.
- **Relevant file paths and function names:** `backend/app/api/v1/audit.py::list_security_audit_logs`, `export_security_audit_logs`, `frontend/src/pages/AuditLogsPage.tsx`.
- **Exact reason for assigned status:** Rich backend security audit logging & export exist, but have no UI tab in `AuditLogsPage.tsx`.
- **Recommended fix:** Add a "Security & Admin Events" tab with `event_type`/`outcome` filters and CSV/JSON export to `AuditLogsPage.tsx`, and include authorized case IDs in Investigator filtering + PostgreSQL RLS policy.

#### 7.4 Downloadable PDF Forensic Audit Report
- **Module name:** Access Audit
- **Feature name:** Downloadable PDF Forensic Audit Report
- **Status:** **MISSING**
- **Frontend implementation findings:** No PDF export option exists on `AuditLogsPage.tsx`, `CasesPage.tsx`, `EvidenceDetailPage.tsx`, or `IntegrityVerifyPage.tsx`.
- **Backend implementation findings:** `audit.py` only implements `fmt: Literal["csv", "json"]`; `cases.py::export_case_report` only supports `json` and `html`. No PDF generation dependency (e.g., ReportLab/WeasyPrint) or PDF endpoint is present in `backend/`.
- **Database/storage findings:** N/A.
- **API and security findings:** N/A.
- **Relevant file paths and function names:** `backend/app/api/v1/audit.py::export_audit_logs`, `backend/app/api/v1/cases.py::export_case_report`, `frontend/src/pages/AuditLogsPage.tsx`.
- **Exact reason for assigned status:** No PDF report generation exists anywhere in backend or frontend.
- **Recommended fix:** Implement a backend PDF forensic report generator (e.g., `GET /api/v1/cases/{id}/report?fmt=pdf` and `GET /api/v1/audit/export?fmt=pdf` using `reportlab` or `fpdf2`) and add PDF download buttons in UI.

---

### Module 8: Blockchain Audit

#### 8.1 Simulation Ledger Chaining, Tamper Detection & Inspection UI
- **Module name:** Blockchain Audit
- **Feature name:** Cryptographic Hash-Chained Simulation Ledger & Integrity Validation
- **Status:** **WORKING**
- **Frontend implementation findings:** `BlockchainPage.tsx` fetches `GET /blockchain/status` and `GET /blockchain/transactions`, displaying `chain_intact`, total/fabric/simulation TX counts, `event_type` & `mode` filters, and expandable `payload_json` + HMAC `signature` inspection.
- **Backend implementation findings:** `services/blockchain.py::BlockchainService.record_transaction` links every block via `previous_tx_hash`, SHA-256 `payload_hash`, and HMAC-SHA256 `signature` (`sign_ledger_payload`), while `verify_ledger_chain` re-verifies every block's link, payload hash, and signature (`broken_blocks` array on tampering).
- **Database/storage findings:** `blockchain_transactions` table (`44` rows in dev DB) has `UNIQUE(block_number)` (`002_unique_block_and_custody_rls.sql`) and immutability triggers (`001_schema_and_rls.sql`). Tested by `test_ledger_tampering_detection_and_csv_formula_neutralization`.
- **API and security findings:** Non-privileged users only view transactions tied to their actor ID or authorized evidence/custody/verification entities.
- **Relevant file paths and function names:** `backend/app/services/blockchain.py::BlockchainService.record_transaction`, `verify_ledger_chain`, `backend/app/api/v1/blockchain.py`, `frontend/src/pages/BlockchainPage.tsx`.
- **Exact reason for assigned status:** Simulation ledger chaining, tamper verification, event filtering, and inspection work end-to-end.
- **Recommended fix:** Note: Under SQLite, concurrent `record_transaction` writes could race on `block_number` if multiple workers run simultaneously; PostgreSQL serializes or rejects duplicates via `UNIQUE(block_number)`.

#### 8.2 Explicit Distinction Between Simulation & Live Fabric Mode
- **Module name:** Blockchain Audit
- **Feature name:** Simulation vs Live Fabric Mode Separation
- **Status:** **WORKING**
- **Frontend implementation findings:** `BlockchainPage.tsx` and `DashboardPage.tsx` prominently display mode banners (`DEVELOPMENT SIMULATION LEDGER` vs `HYPERLEDGER FABRIC`) and per-row `SIMULATION` vs `FABRIC` badges; TX IDs are prefixed `SIM-TX-...` in simulation mode.
- **Backend implementation findings:** `BlockchainService.record_transaction` never simulates Fabric silently when `FABRIC_MODE=fabric` (`test_fabric_mode_fails_closed_when_unreachable_and_sends_positional_args` confirms it fails closed with `502 Bad Gateway` when gateway is unreachable), and `/blockchain/status` separates `fabric_transactions` from `simulation_transactions`.
- **Database/storage findings:** Every row in `blockchain_transactions`, `access_audit_logs`, `custody_events`, `verification_logs`, and `evidence_items` explicitly records `blockchain_mode` (`"simulation"` or `"fabric"`).
- **API and security findings:** No silent fallback from live Fabric to simulation.
- **Relevant file paths and function names:** `backend/app/services/blockchain.py::BlockchainService`, `backend/app/api/v1/blockchain.py::blockchain_status`, `frontend/src/pages/BlockchainPage.tsx`.
- **Exact reason for assigned status:** Clear protocol, storage, API, and UI separation between simulated transactions and real Fabric transactions.
- **Recommended fix:** None required.

#### 8.3 Hyperledger Fabric Live Chaincode, Gateway Bridge & Evaluation Connectivity
- **Module name:** Blockchain Audit
- **Feature name:** Hyperledger Fabric Network Connectivity, Health & On-Chain Query
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `BlockchainPage.tsx` **does not call or display** `GET /blockchain/fabric/health` or `GET /blockchain/fabric/evaluate/{evidence_id}`.
- **Backend implementation findings:** `fabric/chaincode/evidencetrace/evidencetrace_contract.go` defines chaincode (`RegisterEvidence`, `RegisterDerivative`, `RecordCustodyTransfer`, `AcknowledgeCustodyTransfer`, `RecordAccessAudit`, `RecordVerification`, `ReadEvidence`), `fabric/gateway-bridge/server.js` connects via `@hyperledger/fabric-gateway` (passes `node --check`), and `blockchain.py` exposes `/fabric/health` + `/fabric/evaluate/{evidence_id}`. Note: `_map_chaincode_fn` routes `CASE_CLOSED`, `EVIDENCE_HOLD_UPDATED`, and `EVIDENCE_DISPOSITION` generically to `RecordAccessAudit` rather than dedicated chaincode functions.
- **Database/storage findings:** Live Fabric network peers/orderer, channel `evidencechannel`, MSP certs, and Docker engine are **not running/configured** in this environment; `.env` sets/defaults `FABRIC_MODE=simulation`.
- **API and security findings:** Gateway authentication via `X-Gateway-Key` header is implemented; fail-closed submission verified via mocked `httpx.Client` test.
- **Relevant file paths and function names:** `fabric/chaincode/evidencetrace/evidencetrace_contract.go`, `fabric/gateway-bridge/server.js`, `backend/app/services/blockchain.py::_submit_to_fabric_gateway`, `probe_fabric_gateway`, `evaluate_evidence_on_fabric`, `backend/app/api/v1/blockchain.py`.
- **Exact reason for assigned status:** Chaincode, gateway bridge, and backend endpoints exist and pass mocked/syntax checks, but live Fabric execution is unconfigured/untested on this host and UI does not expose `/fabric/health` or `/fabric/evaluate/{id}`.
- **Recommended fix:** Wire `/blockchain/fabric/health` and on-chain `ReadEvidence` comparison into `BlockchainPage.tsx`, and test end-to-end against a deployed Hyperledger Fabric `evidencechannel` network when infrastructure is available.

---

### Module 9: Notifications and Approval Workflows

#### 9.1 Event-Driven Notification Delivery & Read/Unread Tracking
- **Module name:** Notifications & Approval Workflows
- **Feature name:** Targeted Notifications for Case Assignment, Custody Transfers & Approval Outcomes
- **Status:** **WORKING**
- **Frontend implementation findings:** `NotificationsApprovalsPage.tsx` fetches `GET /notifications`, displays unread count, category badges (`CASE`, `CUSTODY`, `APPROVAL`), navigation links (`link_path`), per-item `Mark Read` (`POST /notifications/{id}/read`), and `Mark all read` (`POST /notifications/read-all`).
- **Backend implementation findings:** Notifications are generated accurately for the target user (`assign_case_member` -> assignee; `initiate_custody_transfer` -> receiver; `acknowledge_custody_transfer` -> sender; `create_approval_request` -> active Administrators except requester; `decide_approval_request` -> requester). Queries strictly filter `Notification.user_id == current_user.id`.
- **Database/storage findings:** `notifications` table exists with 5 rows observed in dev DB.
- **API and security findings:** `mark_notification_read` verifies `Notification.user_id == current_user.id` (`404` otherwise, preventing IDOR). Note: `notifications` table lacks a PostgreSQL RLS policy in `003_forensic_modules_upgrade.sql`.
- **Relevant file paths and function names:** `frontend/src/pages/NotificationsApprovalsPage.tsx`, `backend/app/api/v1/system.py::list_notifications`, `mark_notification_read`, `mark_all_notifications_read`, `backend/app/services/audit_service.py::create_notification`.
- **Exact reason for assigned status:** Backend generation, recipient targeting, read/unread sync, and notifications UI all work cleanly.
- **Recommended fix:** Add PostgreSQL RLS policy on `notifications` in `003_forensic_modules_upgrade.sql`.

#### 9.2 Approval Request Creation & End-to-End Submission UI
- **Module name:** Notifications & Approval Workflows
- **Feature name:** Investigator Approval Request Creation (`CASE_CLOSURE`, `LEGAL_HOLD_RELEASE`, `EVIDENCE_ARCHIVE`, `EVIDENCE_DISPOSITION`)
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `NotificationsApprovalsPage.tsx` only lists existing approvals and renders Accept/Reject decision buttons. **There is NO form or modal anywhere in the frontend** allowing an Investigator to submit `POST /approvals` (`approval_requests` table has `0` rows in dev DB).
- **Backend implementation findings:** `system.py::create_approval_request` (`POST /approvals`) validates write/modify permission on the target `case` or `evidence`, inserts `PENDING` `ApprovalRequest`, notifies Administrators, and logs `APPROVAL_REQUESTED`.
- **Database/storage findings:** `approval_requests` table exists in SQLite and PostgreSQL.
- **API and security findings:** Enforces `require_roles("Administrator", "Investigator")` and `get_authorized_case(..., require_write=True)` / `get_authorized_evidence(..., require_modify=True)`.
- **Relevant file paths and function names:** `backend/app/api/v1/system.py::create_approval_request`, `frontend/src/pages/NotificationsApprovalsPage.tsx`.
- **Exact reason for assigned status:** Backend creation API is complete, but investigators have no UI mechanism to initiate approval requests.
- **Recommended fix:** Add a "Request Approval" form/button on `NotificationsApprovalsPage.tsx` (and contextual triggers on `CasesPage.tsx` / `EvidenceDetailPage.tsx`).

#### 9.3 Approval Decisions, Downstream Synchronization & Conflict Guards
- **Module name:** Notifications & Approval Workflows
- **Feature name:** Accept/Reject Decisions, Case/Evidence State Sync & Duplicate Prevention
- **Status:** **WORKING**
- **Frontend implementation findings:** `NotificationsApprovalsPage.tsx` shows pending approval cards with decision note input and Approve / Reject controls for `Administrator` and `Verifier` users, calling `POST /approvals/{id}/decision`.
- **Backend implementation findings:** `system.py::decide_approval_request` enforces `require_roles("Administrator", "Verifier")`, restricts `LEGAL_HOLD_RELEASE` and `EVIDENCE_DISPOSITION` exclusively to `Administrator` (`403`), prevents duplicate decisions (`409` if `status != "PENDING"`), synchronizes underlying state on `APPROVED` (clears legal hold, archives/disposes evidence while checking hold conflicts, or closes case with `closed_reason`), notifies requester, and records `APPROVAL_DECISION` audit.
- **Database/storage findings:** Updates `approval_requests`, `evidence_items` / `cases`, `notifications`, and `security_audit_logs` in a single atomic DB transaction (`db.commit()`).
- **API and security findings:** Also adds a minor defensive check needed: when `CASE_CLOSURE` approval is executed in `decide_approval_request`, it closes the case without checking for pending custody transfers (unlike `cases.py::close_case`).
- **Relevant file paths and function names:** `frontend/src/pages/NotificationsApprovalsPage.tsx`, `backend/app/api/v1/system.py::decide_approval_request`.
- **Exact reason for assigned status:** Decision UI, authorization checks, duplicate guards, requester notifications, and state synchronization work together.
- **Recommended fix:** Enforce the pending-custody check before closing a case inside `decide_approval_request`.

#### 9.4 Live Unread Notification Counter in Global Navigation
- **Module name:** Notifications & Approval Workflows
- **Feature name:** Persistent Sidebar Unread Notification Badge
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `DashboardPage.tsx` displays `metrics.unread_notifications`, but `AppShell.tsx` `NAV_ITEMS` renders `"Notifications"` without fetching or displaying a live unread badge across other pages.
- **Backend implementation findings:** `/dashboard/summary` and `/notifications` both expose unread state.
- **Database/storage findings:** Uses `notifications.is_read`.
- **API and security findings:** N/A.
- **Relevant file paths and function names:** `frontend/src/components/layout/AppShell.tsx`, `frontend/src/pages/DashboardPage.tsx`.
- **Exact reason for assigned status:** Unread count only shows on Dashboard, not globally in sidebar navigation.
- **Recommended fix:** Poll/fetch unread notification count in `AppShell.tsx` (or `AuthContext`) and show a small badge next to Notifications.

---

### Module 10: Authentication and Authorization

#### 10.1 User Registration, Email Verification & Dev Outbox Delivery
- **Module name:** Authentication & Authorization
- **Feature name:** Account Registration, Single-Use Verification Tokens & Local Dev Outbox
- **Status:** **WORKING**
- **Frontend implementation findings:** `RegisterPage.tsx` registers users (`POST /auth/register`) and redirects to `VerifyEmailPage.tsx`. `VerifyEmailPage.tsx` guards against React StrictMode double verification (`lastAutoVerifiedTokenRef`), handles `/auth/verify-email`, `/auth/resend-verification`, and displays active dev outbox links (`GET /auth/dev-outbox`) when `EMAIL_MODE=outbox` and `APP_ENV=development`.
- **Backend implementation findings:** `auth.py::register`, `verify_email`, `resend_verification`, `dev_outbox` store SHA-256-hashed one-time tokens (`AuthToken`), invalidate old verification tokens on resend, enforce separate rate limit buckets (`limit_auth_register`, `limit_auth_verify`, `limit_auth_resend`) returning `Retry-After` headers, and lock out `dev-outbox` (`404`) in `production`/`test` or `smtp` mode.
- **Database/storage findings:** 6 verification emails present in `backend/email_outbox`; all 5 tests in `test_email_verification_flow.py` pass.
- **API and security findings:** Self-registration always hardcodes `role="Investigator"` (least privilege); raw verification tokens are never stored in DB.
- **Relevant file paths and function names:** `frontend/src/pages/RegisterPage.tsx`, `VerifyEmailPage.tsx`, `backend/app/api/v1/auth.py::register`, `verify_email`, `resend_verification`, `get_dev_outbox`, `backend/app/core/rate_limit.py`.
- **Exact reason for assigned status:** End-to-end flow and edge cases (expired, reused, resend invalidation, rate limits, outbox gating) are tested and passing.
- **Recommended fix:** None required; test SMTP delivery separately when external SMTP credentials are configured.

#### 10.2 Login, Brute-Force Lockout & Logout Token Revocation
- **Module name:** Authentication & Authorization
- **Feature name:** Login Authentication, Account Lockout & Server-Side Logout
- **Status:** **WORKING**
- **Frontend implementation findings:** `LoginPage.tsx` -> `AuthContext.tsx::login` (`POST /auth/login`); `AppShell.tsx` -> `AuthContext.tsx::logout` (`POST /auth/logout` then clears stored token and user state). Surfaces inline verification link if unverified (`403`).
- **Backend implementation findings:** `auth.py::login` uses Argon2id (`security.py::verify_password`), increments `failed_login_attempts`, locks for 15 min after 5 failures (`423 Locked`), blocks inactive/unverified accounts (`403`), logs `LOGIN`/`LOGIN_FAILED` in `SecurityAuditLog`, and issues signed JWT. `auth.py::logout` inserts JWT `jti` into `RevokedToken` and logs `LOGOUT`.
- **Database/storage findings:** Persisted in `users`, `revoked_tokens`, `security_audit_logs`.
- **API and security findings:** Logout genuinely invalidates the JWT server-side rather than merely dropping it client-side.
- **Relevant file paths and function names:** `frontend/src/pages/LoginPage.tsx`, `frontend/src/context/AuthContext.tsx`, `backend/app/api/v1/auth.py::login`, `logout`.
- **Exact reason for assigned status:** Full password hashing, lockout, email gate, and server-side token revocation are implemented and tested.
- **Recommended fix:** None required.

#### 10.3 JWT Generation, Validation, Expiration & Session Storage
- **Module name:** Authentication & Authorization
- **Feature name:** JWT Issuance, Verification, Expiration & Session Validation
- **Status:** **WORKING**
- **Frontend implementation findings:** `api.ts::getStoredToken`/`setStoredToken` persists JWT in `sessionStorage` (`evidencetrace_token`) and clears both `sessionStorage` and `localStorage`; `AuthContext.tsx` validates session on load via `GET /auth/me`. *(Note: `sessionStorage` clears automatically when the browser tab/window closes, so sessions persist across page refreshes within a tab rather than across browser restarts.)*
- **Backend implementation findings:** `security.py::create_access_token` and `decode_access_token` enforce `HS256`, `iss="evidencetrace"`, `aud="evidencetrace-api"`, `type="access"`, required claims (`sub`, `role`, `jti`, `exp`, `iat`), and `ACCESS_TOKEN_EXPIRE_MINUTES=30`. `deps.py::get_current_user` checks `RevokedToken`, user active/verified status, and `iat > user.tokens_valid_after`.
- **Database/storage findings:** In `APP_ENV=development` without `.env`, `_load_or_create_dev_secret` persists `JWT_SECRET_KEY` in `backend/.dev_secrets.local` so local restarts do not invalidate tokens. `APP_ENV=production` fails closed unless strong secret >= 32 chars is provided.
- **API and security findings:** Strong JWT verification with zero algorithm confusion risk (`algorithms=[settings.JWT_ALGORITHM]`).
- **Relevant file paths and function names:** `backend/app/core/security.py::create_access_token`, `decode_access_token`, `backend/app/api/deps.py::get_current_user`, `frontend/src/lib/api.ts`.
- **Exact reason for assigned status:** Token signing, expiration, `jti` revocation, and `tokens_valid_after` invalidation work and pass automated tests.
- **Recommended fix:** None required for access tokens (see 10.4 for refresh tokens).

#### 10.4 Secure Token Refresh Flow
- **Module name:** Authentication & Authorization
- **Feature name:** Refresh Token Rotation / Session Renewal
- **Status:** **MISSING**
- **Frontend implementation findings:** Neither `AuthContext.tsx` nor `api.ts` implements token refresh logic or automatic retry on near-expiry.
- **Backend implementation findings:** No `/api/v1/auth/refresh` endpoint or refresh-token model/rotation mechanism exists in `auth.py` or `models.py`. Users are signed out cleanly (`401`) after 30 minutes (`ACCESS_TOKEN_EXPIRE_MINUTES`).
- **Database/storage findings:** Only `RevokedToken` (for access JTIs) and `AuthToken` (for `email_verify`/`password_reset`) exist.
- **API and security findings:** Short 30-minute access lifetime limits exposure, though silent refresh is absent.
- **Relevant file paths and function names:** `backend/app/api/v1/auth.py`, `frontend/src/context/AuthContext.tsx`, `frontend/src/lib/api.ts`.
- **Exact reason for assigned status:** No refresh-token endpoint or client refresh handler is implemented.
- **Recommended fix:** Add rotating `HttpOnly` refresh token cookies (with `RevokedToken`/family tracking) and `/auth/refresh` interceptor in `api.ts` if sessions longer than 30 minutes are required.

#### 10.5 Backend Role-Based Access Control (RBAC) & Case-Level IDOR Protection
- **Module name:** Authentication & Authorization
- **Feature name:** RBAC Guards, Case/Evidence Ownership Enforcement & PostgreSQL RLS Scope
- **Status:** **WORKING**
- **Frontend implementation findings:** `ProtectedRoute` in `App.tsx` gates `/evidence/register` (`Administrator`, `Investigator`) and `/admin/users` (`Administrator`); UI hides write buttons for `Verifier`.
- **Backend implementation findings:** Server-side enforcement in `deps.py` (`require_roles`, `get_authorized_case`, `get_authorized_evidence`, `authorized_evidence_ids_stmt`) isolates every case, evidence item, derivative, custody event, verification log, audit log, and blockchain TX. Tested by `test_01`–`test_07` in `test_security_rbac_idor.py` and `test_case_member_access_and_removal_isolation`.
- **Database/storage findings:** PostgreSQL RLS context (`apply_rls_context`) and policies exist in `001` & `002` for core tables, **though** new tables added in `003_forensic_modules_upgrade.sql` (`case_notes`, `case_documents`, `security_audit_logs`, `notifications`, `approval_requests`) rely on FastAPI authorization and lack PostgreSQL RLS policies (`003`).
- **API and security findings:** Backend RBAC cannot be bypassed by UI manipulation.
- **Relevant file paths and function names:** `backend/app/api/deps.py`, `backend/tests/test_security_rbac_idor.py`, `backend/sql/001_schema_and_rls.sql`, `002_unique_block_and_custody_rls.sql`, `003_forensic_modules_upgrade.sql`.
- **Exact reason for assigned status:** API-level RBAC and IDOR isolation are comprehensive and verified by tests. (Missing RLS policies on 003 tables noted under Security Issues below.)
- **Recommended fix:** Add PostgreSQL RLS policies for `003` tables before production PostgreSQL rollout.

#### 10.6 Mass-Assignment & Input Validation Protection
- **Module name:** Authentication & Authorization
- **Feature name:** Strict Pydantic Schemas (`extra='forbid'`)
- **Status:** **WORKING**
- **Frontend implementation findings:** Forms send strictly typed payloads.
- **Backend implementation findings:** All request DTOs in `backend/app/schemas/schemas.py` inherit `StrictModel` (`ConfigDict(extra="forbid")`), rejecting extra fields like `role`, `owner_id`, or `is_verified` (`422`).
- **Database/storage findings:** Verified by `test_08_ownership_tampering_prevented`.
- **API and security findings:** Eliminates mass-assignment / privilege-escalation parameters across all endpoints.
- **Relevant file paths and function names:** `backend/app/schemas/schemas.py::StrictModel`, `backend/tests/test_security_rbac_idor.py::test_08_ownership_tampering_prevented`.
- **Exact reason for assigned status:** Verified in schema layer and passing security tests.
- **Recommended fix:** None required.

---

### Module 11: Roles and Admin Management

#### 11.1 Requested 4-Role Taxonomy (`Police Officer`, `Forensic Investigator`, `Senior Investigator / Supervisor`, `Administrator`)
- **Module name:** Roles & Admin Management
- **Feature name:** Support for Police Officer, Forensic Investigator, Senior Investigator / Supervisor & Administrator Roles
- **Status:** **MISSING**
- **Frontend implementation findings:** `AdminUsersPage.tsx` and `types.ts::UserRole` only support 3 roles: `"Administrator" | "Investigator" | "Verifier"`.
- **Backend implementation findings:** `schemas.py` (`AdminUserUpdateRequest`, `AdminUserCreateRequest`), `auth.py::register`, `deps.py` (`get_authorized_case`, `get_authorized_evidence`, `require_roles`), and `dashboard.py` only implement `"Administrator"`, `"Investigator"`, and `"Verifier"` (with case-level sub-roles `"Lead Investigator"`, `"Co-Investigator"`, `"Verifier"` in `CaseMember.case_role`). `"Police Officer"`, `"Forensic Investigator"`, and `"Senior Investigator / Supervisor"` do not exist as system roles or permission tiers.
- **Database/storage findings:** `001_schema_and_rls.sql` `users.role` CHECK constraint restricts values to `('Administrator', 'Investigator', 'Verifier')`.
- **API and security findings:** Passing `"Police Officer"` or `"Senior Investigator / Supervisor"` fails Pydantic validation (`422`).
- **Relevant file paths and function names:** `backend/app/schemas/schemas.py`, `backend/app/api/deps.py`, `frontend/src/types/index.ts::UserRole`, `frontend/src/pages/AdminUsersPage.tsx`.
- **Exact reason for assigned status:** The system uses a 3-role model (`Administrator`, `Investigator`, `Verifier`) instead of the 4 requested operational roles.
- **Recommended fix:** If the 4-role model is a hard requirement, add a PostgreSQL migration expanding `users.role` CHECK constraint + RLS helper checks, map permissions (e.g., `Police Officer`: intake/view/custody; `Forensic Investigator`: derive/verify/case work; `Senior Investigator / Supervisor`: approve/close/review; `Administrator`: user/system config), and update `schemas.py`, `deps.py`, and `AdminUsersPage.tsx`.

#### 11.2 User Management, Role Updates & Activation Controls
- **Module name:** Roles & Admin Management
- **Feature name:** Admin User Listing, Role Assignment, Activation & Verification Controls
- **Status:** **WORKING**
- **Frontend implementation findings:** `AdminUsersPage.tsx` (Admin-only route) loads `GET /users` and issues `PATCH /users/{id}` for role dropdown (`Investigator` | `Verifier` | `Administrator`), Active/Deactivate toggle, and Verify toggle.
- **Backend implementation findings:** `users.py::admin_list_users` and `admin_update_user` require `"Administrator"`, prevent self-demotion/self-deactivation (`400`), rotate `target.tokens_valid_after` immediately on role change or deactivation (revoking active JWTs), and log `ADMIN_USER_UPDATED` in `SecurityAuditLog`.
- **Database/storage findings:** Persists on `users` and `security_audit_logs`.
- **API and security findings:** Non-Admins receive `403 Forbidden`.
- **Relevant file paths and function names:** `frontend/src/pages/AdminUsersPage.tsx`, `backend/app/api/v1/users.py::admin_list_users`, `admin_update_user`.
- **Exact reason for assigned status:** Admin user listing, activation, verification, and role switching (among the 3 supported roles) work securely.
- **Recommended fix:** None required (beyond role-taxonomy expansion if 11.1 is pursued).

#### 11.3 Admin Direct User Creation UI
- **Module name:** Roles & Admin Management
- **Feature name:** Administrator Create User (`POST /users`) Form
- **Status:** **PARTIAL**
- **Frontend implementation findings:** `AdminUsersPage.tsx` has **no form or modal** to create new verified users directly via `POST /users`.
- **Backend implementation findings:** `users.py::admin_create_user` (`POST /users`) creates pre-verified accounts with password complexity validation (`hash_password`), arbitrary supported `role`, duplicate email guard (`409`), and `ADMIN_USER_CREATED` audit logging.
- **Database/storage findings:** Inserts into `users` and `security_audit_logs`.
- **API and security findings:** Protected by `require_roles("Administrator")`.
- **Relevant file paths and function names:** `backend/app/api/v1/users.py::admin_create_user`, `frontend/src/pages/AdminUsersPage.tsx`.
- **Exact reason for assigned status:** Backend endpoint is implemented, but UI is missing.
- **Recommended fix:** Add an "Add User / Provision Account" modal/form in `AdminUsersPage.tsx` wired to `POST /users`.

#### 11.4 System Health Monitoring & Redacted Admin Config View
- **Module name:** Roles & Admin Management
- **Feature name:** Live Infrastructure Health & Administrator Config Panel
- **Status:** **PARTIAL**
- **Frontend implementation findings:** No frontend page (`AdminUsersPage.tsx` or `SettingsPage.tsx`) calls `GET /system/health` or `GET /system/config`.
- **Backend implementation findings:** `system.py::get_system_health` reports DB dialect/connectivity, storage backend health, blockchain chain integrity & live Fabric gateway probe, cryptography algorithms, and email mode. `system.py::get_admin_system_config` returns redacted Administrator configuration booleans (`secrets_configured`) without ever leaking secrets.
- **Database/storage findings:** Checks live DB `SELECT 1`, storage backend health, and `verify_ledger_chain`.
- **API and security findings:** `/system/config` enforces `require_roles("Administrator")`.
- **Relevant file paths and function names:** `backend/app/api/v1/system.py::get_system_health`, `get_admin_system_config`, `frontend/src/pages/AdminUsersPage.tsx`, `frontend/src/pages/SettingsPage.tsx`.
- **Exact reason for assigned status:** Backend diagnostics endpoints exist, but zero UI displays them.
- **Recommended fix:** Render System Health in `SettingsPage.tsx` (or Dashboard) and Admin Redacted Config on `AdminUsersPage.tsx` / `SettingsPage.tsx`.

---

### Module 12: Profile and Settings

#### 12.1 Profile Information Editing
- **Module name:** Profile & Settings
- **Feature name:** Update Analyst Name, Organization, Badge Number & Analytics Preference
- **Status:** **WORKING**
- **Frontend implementation findings:** `SettingsPage.tsx::handleProfileSave` loads user state, updates `full_name`, `organization`, `badge_number`, `analytics_opt_in` via `PATCH /auth/me`, calls `refreshUser()`, and shows feedback.
- **Backend implementation findings:** `auth.py::update_profile` persists updates on `users` and returns refreshed `UserResponse`.
- **Database/storage findings:** Saved in `users` table across refreshes and logins.
- **API and security findings:** Uses `ProfileUpdateRequest` (`StrictModel`) so users cannot elevate `role` or `is_verified` via `/auth/me`.
- **Relevant file paths and function names:** `frontend/src/pages/SettingsPage.tsx::handleProfileSave`, `backend/app/api/v1/auth.py::update_profile`.
- **Exact reason for assigned status:** Full round-trip works and is protected against privilege escalation.
- **Recommended fix:** None required.

#### 12.2 Password Rotation & Prior Session Invalidation
- **Module name:** Profile & Settings
- **Feature name:** Password Change With Session Invalidation & Password Reset Flow
- **Status:** **WORKING**
- **Frontend implementation findings:** `SettingsPage.tsx::handlePasswordChange` posts to `POST /auth/change-password` and stores the returned fresh `access_token` via `setStoredToken(res.access_token)` so the active session continues uninterrupted. `ForgotPasswordPage.tsx` and `ResetPasswordPage.tsx` also implement unauthenticated reset via `/auth/forgot-password` and `/auth/reset-password`.
- **Backend implementation findings:** `auth.py::change_password` verifies current password, checks strength policy, updates hash, revokes current `jti`, sets `tokens_valid_after = now`, logs `PASSWORD_CHANGED`, and creates a replacement token whose `iat > tokens_valid_after`.
- **Database/storage findings:** Verified by `test_change_password_rotates_token_and_invalidates_prior_sessions` (confirms old token is rejected with `401` while rotated token succeeds).
- **API and security findings:** Prevents session hijacking persistence after password compromise.
- **Relevant file paths and function names:** `frontend/src/pages/SettingsPage.tsx::handlePasswordChange`, `backend/app/api/v1/auth.py::change_password`, `reset_password`, `backend/tests/test_additional_security_and_fabric.py`.
- **Exact reason for assigned status:** Verified end-to-end in UI wiring and passing automated tests.
- **Recommended fix:** None required.

#### 12.3 Account Deletion Safeguards
- **Module name:** Profile & Settings
- **Feature name:** Policy-Gated Account Deletion With Provenance Retention
- **Status:** **WORKING**
- **Frontend implementation findings:** `SettingsPage.tsx::handleDeleteAccount` requires current password and exact literal confirmation `"DELETE MY ACCOUNT"`, clears token on success, and navigates to `/`.
- **Backend implementation findings:** `auth.py::delete_account` verifies password, blocks deletion (`409 Conflict`) if user holds active non-archived evidence custody or `PENDING` custody transfers, anonymizes PII (`email`, `full_name`, `badge_number`), sets `is_deleted=True`, rotates `tokens_valid_after`, revokes token `jti`, and retains all forensic evidence/audit/ledger history.
- **Database/storage findings:** Tested in `test_14_custody_and_audit_immutability_and_retention`.
- **API and security findings:** Prevents breaking custody chains via self-deletion.
- **Relevant file paths and function names:** `frontend/src/pages/SettingsPage.tsx::handleDeleteAccount`, `backend/app/api/v1/auth.py::delete_account`.
- **Exact reason for assigned status:** Safeguards and anonymization logic work and are test-verified.
- **Recommended fix:** None required.

#### 12.4 Dark Mode / Light Mode Toggle & Theme Persistence
- **Module name:** Profile & Settings
- **Feature name:** Dark Mode & Light Mode Switch + Persistence
- **Status:** **MISSING**
- **Frontend implementation findings:** `frontend/index.html` hardcodes `<html lang="en" class="dark">` and `<body class="bg-[#050a14] ...">`; components and pages hardcode dark navy/slate utility classes (`bg-[#050a14]`, `bg-slate-950/80`, `text-white`). Neither `SettingsPage.tsx` nor `AppShell.tsx` provides a theme switcher, CSS custom property light palette, or `localStorage`/API preference persistence.
- **Backend implementation findings:** `User` model and `ProfileUpdateRequest` contain no `theme_preference` field.
- **Database/storage findings:** N/A.
- **API and security findings:** N/A.
- **Relevant file paths and function names:** `frontend/index.html`, `frontend/src/pages/SettingsPage.tsx`, `frontend/src/components/layout/AppShell.tsx`.
- **Exact reason for assigned status:** Only dark mode exists; light mode and preference persistence are absent.
- **Recommended fix:** If light mode is required, introduce CSS variables for surface/text/border colors, add a theme context persisted via `localStorage` + `PATCH /auth/me`, and provide a toggle in `SettingsPage.tsx` / `AppShell.tsx`.

#### 12.5 Consistent Theme Across Modules
- **Module name:** Profile & Settings
- **Feature name:** Visual & Component Consistency Across Application Pages
- **Status:** **WORKING**
- **Frontend implementation findings:** All public, auth, and protected pages share unified `forensic-card`, `forensic-grid-bg`, `AppShell`, and `Primitives.tsx` (`Card`, `Badge`, `ErrorAlert`, `SuccessAlert`, `LoadingState`, `EmptyState`) styling in dark navy + cyan/teal.
- **Backend implementation findings:** N/A.
- **Database/storage findings:** N/A.
- **API and security findings:** Note: `EvidenceLabelCard.tsx` intentionally renders a high-contrast white physical sticker preview (`bg-white text-slate-900`) for barcode/QR scanning reliability, though it is not yet mounted in `EvidenceDetailPage.tsx`.
- **Relevant file paths and function names:** `frontend/src/index.css`, `frontend/src/components/layout/AppShell.tsx`, `frontend/src/components/ui/Primitives.tsx`.
- **Exact reason for assigned status:** Dark forensic UI theme is consistent across every active route.
- **Recommended fix:** None required.

---

### Module 13: Navigation

#### 13.1 Module Routing & Active Sidebar Highlighting
- **Module name:** Navigation
- **Feature name:** Dedicated Module Routes & Role-Based Menu Filtering
- **Status:** **WORKING**
- **Frontend implementation findings:** `App.tsx` maps every module to its own route (`/dashboard`, `/cases`, `/evidence`, `/evidence/register`, `/evidence/:id`, `/lineage`, `/lineage/:id`, `/custody`, `/audit`, `/verify`, `/blockchain`, `/notifications`, `/admin/users`, `/settings`), and `AppShell.tsx` highlights the active link accurately (fixing `/evidence` vs `/evidence/register` prefix collision) while hiding Admin/Write-only links from unauthorized roles.
- **Backend implementation findings:** Routes align 1:1 with backend REST modules.
- **Database/storage findings:** N/A.
- **API and security findings:** `ProtectedRoute` enforces role redirects (`Administrator`, `Investigator`) matching backend `require_roles`.
- **Relevant file paths and function names:** `frontend/src/App.tsx`, `frontend/src/components/layout/AppShell.tsx`.
- **Exact reason for assigned status:** All sidebar items resolve to independent functional pages with accurate active highlighting.
- **Recommended fix:** None required.

#### 13.2 Fallback Routing (`404` & Unauthorized Redirects)
- **Module name:** Navigation
- **Feature name:** Unknown Route `404` & Auth/Role Fallback Redirects
- **Status:** **WORKING**
- **Frontend implementation findings:** Unknown URLs hit `<Route path="*" element={<NotFoundPage />} />` providing direct links back to `/dashboard` and `/`. Unauthenticated visitors hitting protected routes redirect to `/login`; unauthorized roles redirect to `/dashboard`.
- **Backend implementation findings:** Unknown API paths return FastAPI `404`.
- **Database/storage findings:** N/A.
- **API and security findings:** Prevents blank screen on invalid routes.
- **Relevant file paths and function names:** `frontend/src/App.tsx::ProtectedRoute`, `frontend/src/pages/NotFoundPage.tsx`.
- **Exact reason for assigned status:** Fallback handling covers unauthenticated, unauthorized, and 404 paths cleanly.
- **Recommended fix:** None required.

#### 13.3 Explicit In-App Back Navigation & Deep-Link Login Return
- **Module name:** Navigation
- **Feature name:** In-App Back Controls & Post-Login Return-To Redirect
- **Status:** **PARTIAL**
- **Frontend implementation findings:** Standard browser Back/Forward history works across `<BrowserRouter>` routes, and `EvidenceDetailPage.tsx` includes `"Back to Vault"`. However, there is no shared in-app Back button with fallback (`navigate(-1)` -> `/dashboard` when history stack is empty), and `ProtectedRoute` in `App.tsx` redirects unauthenticated requests directly to `<Navigate to="/login" replace />` without storing `location.pathname + search` so users always land on `/dashboard` after login instead of their requested deep link (e.g., `/evidence/:id` from a notification/link).
- **Backend implementation findings:** N/A.
- **Database/storage findings:** N/A.
- **API and security findings:** Note: If implementing `from` redirect after login, strictly restrict to internal relative paths to avoid open-redirect vulnerabilities.
- **Relevant file paths and function names:** `frontend/src/App.tsx::ProtectedRoute`, `frontend/src/pages/LoginPage.tsx`, `frontend/src/components/layout/AppShell.tsx`.
- **Exact reason for assigned status:** Native browser history and specific back links work, but post-login deep-link return and consistent fallback Back controls are absent.
- **Recommended fix:** Pass `state={{ from: location }}` in `ProtectedRoute` (validated internal path only in `LoginPage.tsx`) and add an optional Back button inside `AppShell.tsx` for nested routes (`/evidence/:id`, `/lineage/:id`, `/evidence/register`).

---

## Cross-Cutting Audit Findings (Additional Requirements 1–8)

### 1. Duplicate Functionality & Inconsistent Behavior Between Modules
1. **Case Closure Dual Path Mismatch:** `cases.py::close_case` (`POST /cases/{id}/close`) requires `closed_reason`, blocks closing while pending custody transfers exist (`409`), creates a closure `CaseNote`, and records a `CASE_CLOSED` blockchain TX. Meanwhile `cases.py::update_case` (`PATCH /cases/{id}`) also accepts `status: "CLOSED"` **without** checking pending custody transfers or emitting a `CASE_CLOSED` blockchain TX or `CaseNote`, AND `CasesPage.tsx::handleStatusChange` sends `PATCH /cases/{id}` `{ status: "CLOSED" }` with no `closed_reason`, failing with HTTP `422`. Additionally, `system.py::decide_approval_request` (`CASE_CLOSURE`) closes a case without checking pending custody transfers.
2. **Derivative Registration Triggered in Two Pages:** `EvidenceDetailPage.tsx` and `LineagePage.tsx` each maintain separate derivative creation forms; updating/adding `tool_name` and `tool_version` must be done in both or extracted into one shared component.
3. **Audit Dual-Log Synchronization:** Evidence actions write to `AccessAuditLog` AND `SecurityAuditLog`, whereas case/auth/admin/approval actions write only to `SecurityAuditLog` (no UI page currently renders `SecurityAuditLog` cleanly).

### 2. Frontend-Only Implementations & Mock Data
- **Authenticated workspace pages:** Zero hardcoded/mocked metrics or fake responses exist inside authenticated pages — all dashboard KPIs, tables, lineage graphs, custody chains, audit exports, verification verdicts, and blockchain tables load directly from FastAPI.
- **Public Landing Page (`LandingPage.tsx` lines 127–168):** Contains an illustrative static marketing card (`EVD-001 • GEN 0`, `Mobile Forensic Image (.dd)`) solely for public visitors on `/` to explain the provenance graph concept; this is not wired to or confused with live case/evidence data.
- **Unused UI Component:** `EvidenceLabelCard.tsx` exists on disk as a finished UI component, not yet mounted in `EvidenceDetailPage.tsx`.

### 3. Missing Backend Validation & Minor Gaps
1. `cases.py::update_case` (`PATCH /cases/{id}`) does not block `status="CLOSED"` when `pending_custody > 0` (unlike `POST /cases/{id}/close`).
2. `system.py::decide_approval_request` (`CASE_CLOSURE`) does not block closure when pending custody transfers exist.
3. `evidence.py::register_derivative` validates `if child_id == parent.id` (always false for a newly generated `uuid4()`); if any future feature ever links existing items instead of creating new items, true ancestor-graph DFS cycle detection will be required.
4. `cases.py::download_case_document` reconstructs `doc_code = parts[2]` from `minio_object_key` string splitting for AES-GCM AAD instead of storing `doc_code` explicitly; brittle if object key format ever changes.
5. `users.py::list_active_directory` (`GET /users/directory`) exposes active verified users' full names, emails, organizations, and roles to any authenticated user (needed for assignment/transfer dropdowns; low risk, but worth noting for strict PII minimization if public registration is open).
6. `audit.py::export_audit_logs` records `EXPORT` in `AccessAuditLog` only when `evidence_id` is passed; global audit exports are not logged in `SecurityAuditLog`.

### 4. Security Vulnerabilities & Data-Integrity Risks
1. **[HIGH — PostgreSQL Deployment] Missing PostgreSQL RLS Policies on `003` Tables:** `backend/sql/003_forensic_modules_upgrade.sql` creates `case_notes`, `case_documents`, `security_audit_logs`, `notifications`, and `approval_requests`, and grants DML privileges to `evidencetrace_app`, **without** `ENABLE ROW LEVEL SECURITY` or `CREATE POLICY` rules. FastAPI dependencies protect these routes today, but database-layer defense-in-depth (RLS) is missing for these 5 tables in PostgreSQL.
2. **[MEDIUM — Development Runtime] SQLite & Local Vault Defaults:** Because neither `.env` nor `backend/.env` is present, the local server runs with SQLite (`evidencetrace_dev.db`), `STORAGE_BACKEND=local`, `FABRIC_MODE=simulation`, and `EMAIL_MODE=outbox`, storing dev signing/encryption secrets in `backend/.dev_secrets.local`. While fail-closed production checks in `config.py` prevent launching `APP_ENV=production` with SQLite or local storage, dev SQLite cannot test PostgreSQL triggers or RLS policies.
3. **[MEDIUM — Audit Visibility] Co-Member Visibility on `SecurityAuditLog`:** `audit.py::list_security_audit_logs` filters non-Admins by `user_id == current_user.id` or `entity_id IN authorized_evidence_ids_stmt(current_user)`, omitting case-level `entity_type='case'` events performed by collaborators on shared cases.
4. **[LOW — Concurrency] SQLite Block Number Sequence Race:** `BlockchainService.record_transaction` computes `next_block = last_tx.block_number + 1` in Python; under concurrent requests on SQLite without serializing transactions, two concurrent inserts could collide on `UNIQUE(block_number)` (PostgreSQL migration `002` enforces uniqueness at DB level).

### 5. Broken API Connections & Authentication Problems
- **Broken UI -> API action found:**
  - `CasesPage.tsx::handleStatusChange` -> `PATCH /cases/{caseId}` with `{ status: "CLOSED" }` fails with HTTP **`422 Unprocessable Entity`** because `CasesPage.tsx` does not pass `closed_reason` (>= 5 chars).
- **Concurrent load race found (minor):**
  - `EvidenceDetailPage.tsx` invokes `GET /evidence/{id}` (which inserts a `VIEW` audit row) and `GET /audit?evidence_id={id}` concurrently in `Promise.all`, so the newly logged `VIEW` event may be missing until reload.
- **Unwired Backend Endpoints (Backend exists, UI absent):**
  - `POST /cases/{id}/close`, `GET/POST /cases/{id}/notes`, `GET/POST/download /cases/{id}/documents`, `GET /cases/{id}/timeline`, `GET /cases/{id}/report`
  - `POST /evidence/{id}/hold`, `POST /evidence/{id}/disposition`, `GET /evidence/{id}/label`, query filters `classification`/`disposition_status`/`custody_status`/`sort_by`/`limit`/`offset` on `GET /evidence`
  - `POST /verify/{id}/vault`, `GET /verify/{id}/report`
  - `GET /custody/report`
  - `GET /audit/security`, `GET /audit/security/export`
  - `GET /blockchain/fabric/health`, `GET /blockchain/fabric/evaluate/{evidence_id}`
  - `POST /approvals`
  - `POST /users`, `GET /system/health`, `GET /system/config`
  - Unused backend endpoint: `GET /api/v1/lineage` (`list_lineage_edges`)
- **Authentication Issues Verified Resolved / Remaining:**
  - Login, email verification, resend token invalidation, single-use tokens, lockout, logout `jti` revocation, password rotation session invalidation, and `dev-outbox` delivery are **working and verified by tests**.
  - **Remaining gap:** No `/auth/refresh` token endpoint (30-minute sessions expire requiring re-login), and `sessionStorage` does not persist login across closed browser tabs/windows.

### 6. Persistent vs Local File Storage Analysis
- **Current active mode on workspace:** `STORAGE_BACKEND=local` (`backend/local_vault/evidencetrace-vault/cases/.../*.enc` currently holds 7 AES-256-GCM encrypted files). Files are stored on the backend server's local filesystem — NOT in browser `localStorage` and NOT currently in a MinIO object cluster.
- **MinIO readiness:** `EvidenceStorageService` has full `minio` SDK integration for upload (`put_object`), retrieval (`get_object`), deletion rollback (`remove_object`), and health check (`bucket_exists`). Switching to MinIO requires only running MinIO + configuring `.env` (`STORAGE_BACKEND=minio`, `MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`).

### 7. Multi-Device, Refresh & Logout Persistence Analysis
- **Database entities & uploaded evidence files:** Persist on the backend (`evidencetrace_dev.db` + `backend/local_vault/`). After logout, browser refresh, or login from another device connecting to the **same** backend server, all cases, case memberships, notes, documents, evidence files, lineage, custody events, audit logs, verification records, notifications, and profile settings remain intact.
- **Caveats:**
  1. `sessionStorage` holds the JWT per browser tab; opening a new tab or device requires signing in again (normal and secure for `sessionStorage`).
  2. Default `evidencetrace_dev.db` + `local_vault` tie persistence to one host disk unless migrated to shared PostgreSQL + MinIO for multi-node/container deployment.

### 8. Verified Findings vs Items Requiring Manual / Infrastructure Testing

| Verified Directly in This Session | Requires Live Infrastructure / Manual Testing |
|---|---|
| 21/21 backend pytest security, RBAC/IDOR, email verification, workflow, tampering & mock-Fabric tests pass. | Live Hyperledger Fabric peer/orderer network (`evidencechannel`, chaincode `evidencetrace`, MSP certs, `gateway-bridge` runtime). |
| TypeScript & Vite production build passes (`npm run build`). | Live MinIO object storage (`STORAGE_BACKEND=minio`) upload/decrypt/tamper tests. |
| `fabric/gateway-bridge/server.js` syntax passes (`node --check`). | Live PostgreSQL execution of `001`, `002`, and `003` SQL migrations, triggers, and RLS session variables (`apply_rls_context`). |
| Direct source inspection of all frontend pages, routers, schemas, auth/security helpers, storage, and blockchain service. | Live external SMTP email delivery (`EMAIL_MODE=smtp`). |
| Read-only inspection of `backend/evidencetrace_dev.db` (17 tables, populated data) and `backend/local_vault` (7 `.enc` objects). | End-to-end interactive browser UI testing (file drag/upload, canvas lineage interaction, multi-tab session expiry, responsive mobile layouts). |

---

## Final Summary

### Counts
- **WORKING:** **33**
- **PARTIAL:** **20**
- **MISSING:** **4**
- **Total Features Audited:** **57**

### Critical Security Issues
1. **Missing PostgreSQL RLS policies on new `003` tables** (`case_notes`, `case_documents`, `security_audit_logs`, `notifications`, `approval_requests`) — leaves database-layer tenant/case isolation incomplete in PostgreSQL until policies are added.
2. **Co-member Case Security Audit gap** (`audit.py::list_security_audit_logs`) & **unchecked pending custody during case closure via `PATCH /cases/{id}` or `CASE_CLOSURE` approval** (`cases.py::update_case`, `system.py::decide_approval_request`).
3. **No live verification of PostgreSQL, MinIO, Fabric, or SMTP** on the current Windows host (`SQLite` + `local_vault` + `simulation` ledger active by default).
4. **Missing 4-role RBAC split** (`Police Officer`, `Forensic Investigator`, `Senior Investigator / Supervisor`, `Administrator`) if distinct privilege boundaries between field officers, analysts, and supervisors are mandated.

### Critical Functional Issues
1. **Case Closure UI failure (`422`):** Selecting `CLOSED` in `CasesPage.tsx` status dropdown calls `PATCH /cases/{id}` without `closed_reason` and fails.
2. **Substantial Backend-to-Frontend Disconnect:** New backend modules built in prior upgrades — Case Notes/Docs/Timeline/Report, Evidence Legal Hold/Disposition/QR Label/`storage_location`, Vault Self-Verification (`/verify/{id}/vault`), Custody Report, Security Audit Viewer/Export, Fabric Health/Evaluate, Approval Request submission UI, Admin Create User, System Health/Config — are implemented on the server but **not wired into the React UI**.
3. **Absent Platform Requirements:** Downloadable **PDF** forensic audit reports, **JWT Refresh** token rotation, **Dark/Light mode toggle**, and **4-role taxonomy** (`Police Officer` / `Forensic Investigator` / `Senior Investigator / Supervisor` / `Administrator`).

### Features That Must NOT Be Broken / Unnecessarily Altered (Already Working)
- Core JWT auth, Argon2id hashing, account lockout, `RevokedToken` logout, `tokens_valid_after` password rotation invalidation, and `EMAIL_MODE=outbox` verification flow (`auth.py`, `security.py`, `rate_limit.py`, `VerifyEmailPage.tsx`).
- Strict `StrictModel` Pydantic input validation (`schemas.py`) and RBAC/IDOR guards (`deps.py`).
- Core Evidence Registration, SHA-256 hashing, AES-256-GCM encryption + AAD, upload safety checks, and immutable deletion protection (`storage.py`, `evidence.py`).
- Multi-generation Derivative Lineage backend + interactive `LineageGraphCanvas` (`evidence.py`, `LineagePage.tsx`).
- Chain of Custody initiation, Accept/Reject acknowledgement, custodian update rules, and append-only blocking (`custody.py`, `CustodyPage.tsx`).
- Cryptographic hash-chained Simulation ledger, tamper detection (`verify_ledger_chain`), and explicit Simulation vs Fabric tagging (`services/blockchain.py`, `BlockchainPage.tsx`).
- Dashboard KPI aggregation and Dashboard-scoped, per-user persisted `OnboardingBanner` (`dashboard.py`, `DashboardPage.tsx`, `OnboardingBanner.tsx`).
- CSV formula-injection neutralization and 5-action `AccessAuditLog` persistence (`audit.py`, `audit_service.py`).

### Recommended Implementation Order
1. **Fix Immediate Functional UI Bugs & Low-Hanging Connections:**
   - Fix `CasesPage.tsx` `CLOSED` status dropdown to open a Closure Reason modal calling `POST /cases/{id}/close`; enforce pending-custody check in `cases.py::update_case` and `system.py::decide_approval_request`.
   - Fix `EvidenceDetailPage.tsx` sequential audit reload so newly logged `VIEW` appears immediately.
2. **Wire Existing Backend Forensic Capabilities Into Frontend Pages:**
   - **Cases:** Add Case Detail modal/page (`/cases/:id`) for incident metadata, Notes, Authorization Documents, Timeline, and JSON/HTML Report.
   - **Evidence & Register & Vault:** Add `storage_location`, `<EvidenceLabelCard />`, Legal Hold/Retention/Disposition panels, Approval Request submission buttons (`POST /approvals`), and Vault search classification/disposition/sort/pagination controls.
   - **Verify & Custody & Audit & Blockchain:** Wire `POST /verify/{id}/vault`, `GET /verify/{id}/report`, `GET /custody/report`, `GET /audit/security` + `/audit/security/export`, `tool_name`/`tool_version` on derivative forms, and `GET /blockchain/fabric/health` + `/evaluate/{id}`.
   - **Admin & Navigation:** Wire `POST /users`, `/system/health`, `/system/config`, global unread badge in `AppShell.tsx`, and `state.from` post-login return + Back controls.
3. **Add Missing Cross-Cutting Features (if required by project scope):**
   - Implement downloadable PDF forensic reports (`reportlab`/`fpdf2` in backend + UI export buttons).
   - Decide & implement 4-role expansion (`Police Officer`, `Forensic Investigator`, `Senior Investigator / Supervisor`, `Administrator`) if replacing the current 3-role RBAC.
   - Add `/auth/refresh` token rotation and Light/Dark theme switcher if required.
4. **Hardening & Infrastructure Verification:**
   - Add PostgreSQL RLS policies for all `003` tables (`case_notes`, `case_documents`, `security_audit_logs`, `notifications`, `approval_requests`) and include case-scoped visibility in `/audit/security`.
   - Bring up Docker Compose (PostgreSQL + MinIO + Hyperledger Fabric + Gateway Bridge), apply `001`–`003` SQL migrations, switch `.env` from simulation/local defaults, and execute full E2E integration verification.
