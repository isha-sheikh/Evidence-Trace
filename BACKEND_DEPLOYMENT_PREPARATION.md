# EvidenceTrace — Railway Backend Deployment Preparation Guide

> **Current Status:** Backend code, Dockerfile, Railway configuration, PostgreSQL SQL migrations (`001`–`006`), and environment templates are **prepared for Railway deployment**. **Nothing has been deployed publicly yet, no production database has been modified or migrated, and all existing local data (`backend/evidencetrace_dev.db`, `backend/local_vault/`, users, cases, audit logs, and simulation ledger) remain untouched.**

---

## 1. Preparation Changes Implemented in `backend/`

| File | Purpose |
| --- | --- |
| `backend/Dockerfile` | Updated `CMD` to `sh -c "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"` so Railway's injected `$PORT` works automatically (while keeping `8000` default for Docker Compose) and `--workers 1` keeps the in-memory `SlidingWindowRateLimiter` consistent. Added container `HEALTHCHECK` against `/health`. |
| `backend/.dockerignore` | Excludes `.venv/`, `*.db*`, `.env*`, `.dev_secrets.local`, `local_vault/`, `email_outbox/`, `backups/`, and `tests/` from Docker/Railway build uploads. |
| `backend/railway.toml` | Configures Railway `DOCKERFILE` builder, `dockerfilePath = "Dockerfile"`, `healthcheckPath = "/health"`, `healthcheckTimeout = 60`, and `ON_FAILURE` restart policy. |
| `backend/app/core/config.py` | Normalizes `postgres://` and `postgresql://` URLs to `postgresql+psycopg://` (matching `psycopg[binary]==3.2.3`); adds configurable `COOKIE_SAMESITE` (`lax` / `strict` / `none`, requiring `APP_ENV=production` when `none` so `Secure` is guaranteed); adds optional `MINIO_REGION` for S3/R2-compatible buckets; rejects accidental `http://`/`https://` scheme in `MINIO_ENDPOINT`; strips trailing `/` from `ALLOWED_ORIGINS` entries. |
| `backend/app/api/v1/auth.py` | Uses `settings.COOKIE_SAMESITE` in both `_issue_refresh_cookie` and `_clear_refresh_cookie` with matching `httponly=True`, `secure=settings.APP_ENV == "production"`, and `path="/api/v1/auth"` so cross-origin Vercel → Railway refresh sessions work cleanly. |
| `backend/app/services/storage.py` | Passes optional `MINIO_REGION` to `Minio(...)` while preserving AES-256-GCM encryption (`AAD = "{case_id}:{evidence_code}"`, 96-bit random nonce) and 50 MiB (`MAX_UPLOAD_SIZE_BYTES=52428800`) validated uploads. |
| `backend/sql/005_phase3_workflow_and_rbac.sql` | Fixed RLS policy replacement by dropping both `case_select_policy` and `cases_select_policy` before recreating `cases_select_policy`, preventing permissive policy leakage for `REJECTED` case assignments. |
| `backend/sql/apply_migrations.py` | Added explicit-only migration CLI (uses `psycopg`, no `psql` installation needed on Windows; never runs automatically on startup) with `--dry-run` support to execute `001`–`006` sequentially. |
| `backend/.env.production.example` | Complete Railway production environment variable template using `CHANGE_ME_...` placeholders only. |
| `.gitignore` | Preserved `.env*` secret ignores while explicitly allowing `!.env.production.example`. |
| `backend/tests/test_production_readiness.py` | Added automated tests covering DB URL normalization, CORS/endpoint validation, cross-origin `SameSite=None; Secure` cookies, MinIO region + AES-256-GCM round-trip, and ordered SQL migration discovery (`001`–`006`). |

---

## 2. Validated Runtime, Container & Dependency Baseline

- **FastAPI Entry Point:** `backend/app/main.py` (`app.main:app`)
- **Production Startup Command:**
  ```bash
  uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1
  ```
- **Python Version & Runtime Dependencies (`backend/Dockerfile` + `backend/requirements.txt`):**
  - Base image: `python:3.13-slim` + `libpq5` + `curl`, running as non-root `appuser` (`UID 10001`).
  - Core packages: `fastapi==0.115.6`, `uvicorn[standard]==0.34.0`, `sqlalchemy==2.0.36`, `psycopg[binary]==3.2.3`, `pydantic==2.10.3`, `pydantic-settings==2.6.1`, `email-validator==2.2.0`, `python-multipart==0.0.19`, `PyJWT==2.10.1`, `argon2-cffi==23.1.0`, `cryptography==44.0.0`, `minio==7.2.12`, `httpx==0.28.1`.
  - PDF Forensic Audit Certificates use pure Python (`backend/app/services/pdf_report.py`) with no extra OS packages.
- **Upload Limit Support:** `MAX_UPLOAD_SIZE_BYTES=52428800` (50 MiB per file, up to 20 files per `/evidence/batch` request). Railway containers should run with at least **1 GB RAM** so concurrent 50 MiB validation/SHA-256/AES-256-GCM buffers have safe headroom.

---

## 3. Exact Railway Setup Steps

1. **Create a Railway Project (`evidencetrace`):**
   - Connect GitHub repository `https://github.com/isha-sheikh/Evidence-Trace.git` (`master` branch), or deploy via Railway CLI.
2. **Add Service 1 — Managed PostgreSQL:**
   - Click **+ New -> Database -> Add PostgreSQL** (PostgreSQL 16).
   - Keep PostgreSQL private to Railway's internal network where possible, and copy its public proxy connection string temporarily ONLY to run initial SQL migrations from your workstation (step 5 below).
3. **Provision Private Persistent Object Storage (choose one):**
   - **Option A (Self-hosted MinIO on Railway):** Deploy a MinIO service in the same Railway project with an attached **Railway Persistent Volume** mounted at `/data`, `MINIO_ROOT_USER`, and `MINIO_ROOT_PASSWORD`, expose internal host (`minio.railway.internal:9000` with `MINIO_SECURE=false` over private network) or HTTPS public domain (`MINIO_SECURE=true`). **Never enable anonymous/public bucket read policies.**
   - **Option B (Managed S3-Compatible Storage — Recommended for Reliability):** Create a private bucket named `evidencetrace-vault` in **Cloudflare R2**, **Backblaze B2**, or **AWS S3**, create scoped Read/Write API credentials limited to that single bucket, and set `MINIO_ENDPOINT` (hostname only, no `https://`), `MINIO_REGION` (e.g. `auto` for R2 or AWS region), and `MINIO_SECURE=true`.
4. **Add Service 2 — FastAPI Backend (`backend/`):**
   - Click **+ New -> GitHub Repo** -> select `Evidence-Trace`.
   - Open **Service -> Settings -> Source -> Root Directory** and set it to **`backend`**.
   - Railway will detect `backend/railway.toml` and build `backend/Dockerfile`.
   - Confirm **Deploy -> Healthcheck Path** is `/health`.
   - Open **Service -> Variables** and configure all required environment variables from Section 4 below before the first public rollout.
   - Open **Service -> Networking** and generate the public HTTPS domain (e.g., `https://<your-backend>.up.railway.app`).

---

## 4. Required Railway Environment Variables

Generate cryptographically random secrets locally in PowerShell/Python (never reuse dev defaults and never commit them):

```powershell
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python -c "import os, base64; print('AES_256_MASTER_KEY_B64=' + base64.b64encode(os.urandom(32)).decode())"
python -c "import secrets; print('FABRIC_LEDGER_SIGNING_KEY=' + secrets.token_hex(32))"
```

> **Preserving existing local evidence files:** Local `backend/evidencetrace_dev.db` has **8** registered evidence items whose ciphertext files reside in `backend/local_vault/`. If you migrate those 8 `.enc` files into production object storage, set `AES_256_MASTER_KEY_B64` on Railway to the matching key from your local `.dev_secrets.local` (or `.env`) **without printing or committing it**, otherwise existing `.enc` files cannot be decrypted without prior re-encryption.

Set these variables in Railway **Backend Service -> Variables**:

| Variable | Recommended Value / Rule |
| --- | --- |
| `APP_ENV` | `production` *(enforces fail-closed checks, disables `/docs`, `/redoc`, and `/auth/dev-outbox`)* |
| `APP_NAME` | `EvidenceTrace` |
| `APP_VERSION` | `1.0.0` |
| `API_V1_PREFIX` | `/api/v1` |
| `FRONTEND_URL` | `https://evidencetrace.vercel.app` |
| `ALLOWED_ORIGINS` | `https://evidencetrace.vercel.app` *(add preview/custom origins comma-separated if needed; never `*`)* |
| `TRUST_PROXY_HEADERS` | `true` *(required behind Railway's reverse proxy for rate limits & audit IP logging)* |
| `COOKIE_SAMESITE` | `none` *(required when `evidencetrace.vercel.app` calls Railway directly across origins; use `lax` only if sharing root domain or using Vercel proxy rewrites)* |
| `DATABASE_URL` | `postgresql+psycopg://evidencetrace_app:<ROTATED_APP_PASSWORD>@postgres.railway.internal:5432/railway` *(least-privilege non-superuser role after running Section 5)* |
| `JWT_SECRET_KEY` | Random >= 32 chars (48-byte URL-safe token recommended) |
| `JWT_ALGORITHM` | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` |
| `AES_256_MASTER_KEY_B64` | Base64 32-byte key (matching migrated vault if migrating local `.enc` files) |
| `STORAGE_BACKEND` | `minio` |
| `MINIO_ENDPOINT` | Private MinIO or S3-compatible endpoint **`host[:port]` ONLY** (no `https://`) |
| `MINIO_ACCESS_KEY` | Object storage access key |
| `MINIO_SECRET_KEY` | Object storage secret key |
| `MINIO_BUCKET_NAME` | `evidencetrace-vault` |
| `MINIO_REGION` | Blank for MinIO, or `auto` / region string for R2 / S3 / B2 |
| `MINIO_SECURE` | `true` for HTTPS object storage (`false` only on private Railway internal network) |
| `MAX_UPLOAD_SIZE_BYTES` | `52428800` *(50 MiB)* |
| `FABRIC_MODE` | `simulation` *(keep `simulation` initially unless a live Hyperledger Fabric network + Gateway Bridge are hosted)* |
| `FABRIC_LEDGER_SIGNING_KEY` | Random 64-char hex HMAC key |
| `EMAIL_MODE` | `smtp` |
| `SMTP_HOST` | e.g. `smtp.gmail.com` |
| `SMTP_PORT` | `587` |
| `SMTP_USE_TLS` | `true` |
| `SMTP_USERNAME` | SMTP username / sender account |
| `SMTP_PASSWORD` | SMTP App Password / API secret |
| `SMTP_FROM_EMAIL` | Sender address shown on verification/reset emails |
| `RATE_LIMIT_REQUESTS_PER_MINUTE` | `120` |
| `AUTH_RATE_LIMIT_PER_MINUTE` | `15` |
| `UPLOAD_RATE_LIMIT_PER_MINUTE` | `30` |
| `ADMIN_BOOTSTRAP_TOKEN` | Set temporarily **only** while promoting the first Administrator, then remove immediately |

---

## 5. PostgreSQL Migration & Data Preservation Procedure (Do Not Execute Yet)

### Step A — Verify Migration Order Offline (Safe Dry Run)
```powershell
cd "c:\Users\samri\Evidence Trace\backend"
.\.venv\Scripts\python.exe sql\apply_migrations.py --dry-run
```
Expected ordered sequence:
1. `001_schema_and_rls.sql`
2. `002_unique_block_and_custody_rls.sql`
3. `003_forensic_modules_upgrade.sql`
4. `004_phase1_roles_refresh_and_rls.sql`
5. `005_phase3_workflow_and_rbac.sql` *(fixed so prior `cases_select_policy` is cleanly replaced)*
6. `006_phase4_theme_preference.sql`

### Step B — Execute Migrations After Railway Postgres Is Created
Use Railway Postgres's admin/superuser connection string (`DATABASE_ADMIN_URL`):
```powershell
$env:DATABASE_ADMIN_URL = "postgresql://postgres:<ADMIN_PASSWORD>@<RAILWAY_TCP_HOST>:<PORT>/railway"
.\.venv\Scripts\python.exe sql\apply_migrations.py
```

### Step C — Rotate Least-Privilege Database Role Passwords (CRITICAL Security Requirement)
`001_schema_and_rls.sql` creates `evidencetrace_app` and `evidencetrace_auditor` with placeholder passwords. Immediately rotate both passwords before setting `DATABASE_URL`:
```powershell
.\.venv\Scripts\python.exe -c "import os, psycopg; conn=psycopg.connect(os.environ['DATABASE_ADMIN_URL'], autocommit=True); conn.execute(\"ALTER ROLE evidencetrace_app WITH PASSWORD '<STRONG_APP_PASSWORD>';\"); conn.execute(\"ALTER ROLE evidencetrace_auditor WITH PASSWORD '<STRONG_AUDITOR_PASSWORD>';\"); print('Roles updated')"
```
> Always configure `DATABASE_URL` in Railway with `evidencetrace_app`, **never** the `postgres` superuser (which bypasses PostgreSQL Row-Level Security).

### Step D — Preserving Existing Local SQLite Records & Encrypted Files (If Migrating Dev Data)
Currently `backend/evidencetrace_dev.db` holds **5** active users (`4` verified, `1` unverified, `0` Administrators), **4** cases, **8** evidence items, **35** access audit logs, **93** security audit logs, and **53** `simulation` ledger rows, paired with **8** AES-256-GCM `.enc` files in `backend/local_vault/`.
1. Keep the existing local SQLite DB + `local_vault/` untouched as an archival backup.
2. Upload the 8 `.enc` files from `backend/local_vault/evidencetrace-vault/` into the private `evidencetrace-vault` production bucket preserving their exact object keys (`cases/<case_id>/<evidence_code>/...enc`).
3. Import local SQLite rows into PostgreSQL in foreign-key dependency order (`users`, `cases`, `case_members`, `case_notes`, `case_documents`, `evidence_items`, `evidence_lineage`, `custody_events`, `access_audit_logs`, `verification_logs`, `blockchain_transactions`, `security_audit_logs`, `notifications`, `approval_requests`, `auth_tokens`, `refresh_tokens`, `revoked_tokens`), using the admin DB connection and **identical `AES_256_MASTER_KEY_B64`**, so every SHA-256 hash and encrypted artifact decrypts and verifies cleanly.
4. Once `evidencetrace_dev.db` or fresh accounts are in place, run the one-time Administrator bootstrap CLI inside Railway (`railway run python -m app.db.bootstrap_admin --email <your-verified-email>`) since `0` Administrator accounts exist locally.

---

## 6. Vercel Frontend Connection & Cross-Origin Security Checklist

Once Railway reports `/health -> 200 OK`:
1. In Vercel (`evidencetrace` project), set:
   ```powershell
   vercel env add VITE_API_BASE_URL production
   # Enter: https://<your-backend>.up.railway.app
   vercel deploy --prod --yes
   ```
2. Ensure Railway has `ALLOWED_ORIGINS=https://evidencetrace.vercel.app` and `COOKIE_SAMESITE=none` so cross-origin `HttpOnly; Secure; SameSite=None` refresh cookies (`POST /api/v1/auth/refresh` and `POST /api/v1/auth/logout`) are sent and cleared properly across `evidencetrace.vercel.app` ↔ Railway.
3. Verify end-to-end: registration email delivery (SMTP), email verification, login, 30-minute refresh rotation, Case creation, multi-file evidence upload (including PDF/Office documents up to 50 MB), encrypted download, SHA-256 verification, and tamper simulation.

---

## 7. Steps Requiring Your Manual Approval / Action

The following steps require your direct authorization, credentials, or manual execution and were **NOT** performed automatically:

1. **Provisioning Paid/Hosted Infrastructure:** Creating the Railway project, PostgreSQL 16 database, and MinIO Volume / Cloudflare R2 / S3 bucket under your account.
2. **Entering Production Secrets & SMTP Credentials:** Providing/generating live `JWT_SECRET_KEY`, `AES_256_MASTER_KEY_B64`, `FABRIC_LEDGER_SIGNING_KEY`, object storage keys, and SMTP App Password in Railway Variables.
3. **Deploying the Railway Service:** Triggering the live Docker build and exposing the public Railway backend domain.
4. **Executing Production Database Migrations & Role Password Rotation:** Running `sql/apply_migrations.py` against the live Railway PostgreSQL database and rotating `evidencetrace_app` / `evidencetrace_auditor` passwords.
5. **Decision on Local Data Migration:** Confirming whether to migrate the existing 5 users, 4 cases, 8 evidence items/files, and audit/ledger history from `backend/evidencetrace_dev.db` + `local_vault/` or start production cleanly and promote a new verified account.
6. **Updating Vercel Production Environment (`VITE_API_BASE_URL`):** Approving the Vercel production env update and frontend redeploy once the Railway backend URL is live.
7. **First Administrator Promotion:** Authorizing and executing the one-time Administrator bootstrap for your verified email address.
