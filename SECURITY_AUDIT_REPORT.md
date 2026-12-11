# EvidenceTrace Security Audit & Remediation Report

## Executive Summary
A full-stack security review, architectural audit, and automated verification suite was executed across the FastAPI backend, PostgreSQL schema/RLS definitions, AES-256-GCM & MinIO storage layer, Hyperledger Fabric chaincode & Gateway bridge, and React/TypeScript frontend.

## Security Controls Implemented & Verified

| Control Domain | Implementation | Verification Status |
|---|---|---|
| **Authentication & Sessions** | Argon2id password hashing, HS256 JWT (`iss`/`aud`/`jti`, sub-second `iat`), `revoked_tokens` logout blocklist, `tokens_valid_after` mass-invalidation on password reset, password change (with fresh token rotation), & account deletion, 5-attempt lockout | Verified via `test_06_07`, `test_11`, `test_change_password_rotates_token_and_invalidates_prior_sessions` |
| **RBAC & Least Privilege** | `Administrator`, `Investigator`, `Verifier` enforced server-side (`require_roles`); self-registration locked to `Investigator`; admins cannot self-demote or delete immutable logs | Verified via `test_05`, `test_06_07` |
| **IDOR & Ownership Protection** | `get_authorized_case`, `get_authorized_evidence`, and shared `authorized_evidence_ids_stmt` enforce ownership, case membership, and custody receiver authorization across evidence, custody, verification, audit, blockchain, and dashboard endpoints; `ConfigDict(extra="forbid")` rejects mass-assignment fields | Verified via `test_01_02_03_04`, `test_08`, `test_case_member_access_and_removal_isolation` |
| **PostgreSQL Row-Level Security** | `backend/sql/001_schema_and_rls.sql` enables RLS on `cases`, `evidence_items`, `evidence_lineage`, `custody_events`, `access_audit_logs`, `verification_logs` with `app.current_user_id` & `app.current_user_role`, least-privilege roles `evidencetrace_app` & `evidencetrace_auditor`, and `evidence_update_policy` supporting pending receiver custody acknowledgement | Schema & RLS SQL reviewed; live PostgreSQL execution requires a running PostgreSQL instance |
| **Forensic Immutability** | PostgreSQL `BEFORE UPDATE OR DELETE` triggers + API `403 Forbidden` guards block modification/deletion of evidence, lineage, audit logs, verification logs, blockchain transactions, and finalized custody events; `delete-account` enforces active custody retention | Verified via `test_05`, `test_14`, `test_custody_rejection_retains_original_custodian` |
| **Blockchain Integrity & Fabric Fail-Closed** | Hash-chained `blockchain_transactions` with unique `block_number` and HMAC-SHA256 signatures; `FABRIC_MODE=fabric` submits positional Go chaincode arguments via Gateway Bridge and fails closed with `502` if peers are unreachable | Verified via `test_fabric_mode_fails_closed_when_unreachable_and_sends_positional_args`, `test_ledger_tampering_detection_and_csv_formula_neutralization` |
| **Upload & File Security** | Extension allowlist + blocklist (`.exe`, `.svg`, `.html`, `.js`, etc.), MIME validation, filename sanitization against path traversal, empty & max-size (`50 MiB` prod / `1 MiB` test) checks, AES-256-GCM encryption at rest with AAD | Verified via `test_09`, `test_functional_workflows` |
| **Rate Limiting & Headers** | Sliding-window rate limiter (`auth`, `upload`, `api`) returning `429` + `Retry-After`; `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `CSP`, `Permissions-Policy`, HSTS in production | Verified via `test_10`, live ASGI `/health` header check |
| **Secret Hygiene** | `.env` and `*.local` gitignored and absent from repository; `.env.example` uses placeholders; production validator fails closed on placeholder secrets, SQLite, local storage, or wildcard CORS; logging formatter redacts tokens/passwords | Verified via `Settings` production validator check & git status |

## Findings Identified & Remediated

1. **High — PostgreSQL RLS Blocking Receiver Custody Acknowledgement (`backend/sql/001_schema_and_rls.sql`)**
   - *Finding*: `evidence_update_policy` on `evidence_items` previously allowed only `Administrator`, `current_custodian_id`, or `registered_by_id`, which would block a pending `custody_events` receiver from acknowledging custody and updating `current_custodian_id` under live PostgreSQL RLS.
   - *Remediation*: Updated `evidence_update_policy` `USING` clause to include pending custody receivers while keeping `WITH CHECK` restricted to `Administrator`, `current_custodian_id`, or `registered_by_id`.
2. **Medium — Fabric Gateway Bridge Argument Contract Mismatch (`backend/app/services/blockchain.py`, `fabric/gateway-bridge/server.js`)**
   - *Finding*: Gateway bridge serialized a single JSON object whereas `evidencetrace_contract.go` expects positional string parameters per chaincode function.
   - *Remediation*: Added `_build_chaincode_args` mapping each event type to exact positional Go chaincode arguments, updated `server.js` to pass positional `arguments`, and enforced `UNIQUE` constraint on `block_number`.
3. **Medium — Sub-Second `iat` vs `tokens_valid_after` Race & Case-Member Query Scope (`security.py`, `deps.py`, `auth.py`, `custody.py`, `verify.py`, `audit.py`, `blockchain.py`)**
   - *Finding*: Integer-truncated JWT `iat` could precede `tokens_valid_after` within the same second after password change/reset; also list endpoints in custody/verify/audit/blockchain did not reuse case-member authorization.
   - *Remediation*: Used sub-second NumericDate precision (`round(now.timestamp(), 6)`), returned a fresh `access_token` on `change-password`, and centralized `authorized_evidence_ids_stmt` across all modules.
4. **Medium — CSV Formula Injection Risk in Audit Export (`backend/app/api/v1/audit.py`)**
   - *Finding*: Exported CSV cells did not neutralize leading formula characters (`=`, `+`, `-`, `@`).
   - *Remediation*: Added `_csv_safe()` helper prefixing `'` to cells starting with formula trigger characters.
5. **Informational — External Service Boundaries (PostgreSQL, MinIO, Hyperledger Fabric, SMTP)**
   - *Status*: All integration code, SQL RLS scripts, MinIO SDK client, and Go Hyperledger Fabric chaincode + Gateway bridge are implemented. Automated tests in this environment executed against isolated SQLite + local AES-256-GCM encrypted vault + `FABRIC_MODE=simulation` (plus mocked Fabric Gateway transport) + file email outbox because external Docker daemons (PostgreSQL, MinIO, Fabric peers, SMTP) were not running on the host during testing.
