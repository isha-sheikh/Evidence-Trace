# EvidenceTrace — Backend Production Readiness Report

> **Audit Scope & Status:** Read-only architectural, security, and hosting readiness audit of `backend/`. **The FastAPI backend is NOT deployed publicly yet.** Existing SQLite database records (`backend/evidencetrace_dev.db`), local encrypted evidence files (`backend/local_vault/`), user accounts, and simulation ledger data were preserved untouched.

---

## 1. Entry Point & Uvicorn Startup Command

- **FastAPI Entry Point:** `backend/app/main.py` (`app = create_app()`, ASGI target `app.main:app`)
- **Production Container Startup Command** *(from `backend/Dockerfile`)*:
  ```bash
  uvicorn app.main:app --host 0.0.0.0 --port 8000
  ```
  *(On PaaS providers injecting a dynamic `$PORT`, use `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1`.)*
- **Worker Count Constraint:** Keep **`--workers 1`** unless `SlidingWindowRateLimiter` in `backend/app/core/rate_limit.py` is replaced with a Redis-backed limiter, because rate-limit buckets are currently stored in process-local Python memory.
- **Health Endpoint:** `GET /health` executes `SELECT 1` against the configured database and returns service status, `fabric_mode`, and `storage_backend`. OpenAPI `/docs` and `/redoc` are automatically disabled when `APP_ENV=production`.

---

## 2. Python Dependencies & `requirements.txt` Verification

Verified all non-stdlib imports across every `.py` module in `backend/app/` (`fastapi`, `uvicorn`, `sqlalchemy`, `psycopg`, `pydantic`, `pydantic_settings`, `python-multipart`, `PyJWT`, `argon2-cffi`, `cryptography`, `minio`, `httpx`, `email-validator`) against `backend/requirements.txt` and `backend/.venv`:

| Package | Pinned Version (`requirements.txt`) | Purpose |
| --- | --- | --- |
| `fastapi` / `uvicorn[standard]` | `0.115.6` / `0.34.0` | ASGI web framework & server |
| `sqlalchemy` / `psycopg[binary]` | `2.0.36` / `3.2.3` | ORM & PostgreSQL v3 driver |
| `pydantic` / `pydantic-settings` / `email-validator` | `2.10.3` / `2.6.1` / `2.2.0` | Config & schema validation |
| `python-multipart` | `0.0.19` | `UploadFile` / `Form` evidence uploads |
| `PyJWT` / `argon2-cffi` / `cryptography` | `2.10.1` / `23.1.0` / `44.0.0` | JWT HS256, Argon2id, AES-256-GCM |
| `minio` / `httpx` | `7.2.12` / `0.28.1` | Object storage SDK & Fabric HTTP client |
| `pytest` / `pytest-asyncio` | `8.3.4` / `0.24.0` | Test suite dependencies |

All production runtime imports in `backend/app/` are covered and match the installed versions in `backend/.venv`. `backend/Dockerfile` (`python:3.13-slim`) also installs `libpq5` and `curl` and runs under non-root user `appuser` (`UID 10001`).

---

## 3. Database, Storage & Existing Local State

### Current Local Persistence Snapshot (Read-Only Check)
- **Database:** Local SQLite (`backend/evidencetrace_dev.db`), containing:
  - **Users:** 5 non-deleted accounts (`4` verified active `Forensic Investigator`, `1` unverified active `Forensic Investigator`, `0` `Administrator` accounts).
  - **Cases:** 4
  - **Evidence Items:** 8
  - **Access Audit Logs:** 35
  - **Security Audit Logs:** 93
  - **Blockchain Transactions:** 53 (`mode='simulation'`)
- **Evidence File Storage:** Stored off-database as AES-256-GCM ciphertext (`.enc`) inside `backend/local_vault/` (**8 encrypted files** present on disk; not stored inside SQLite BLOBs and not publicly served).

### Production Database & Migration System
- **Fail-Closed Enforcement (`backend/app/core/config.py`):** When `APP_ENV=production`, SQLite (`DATABASE_URL=sqlite:...`) and `STORAGE_BACKEND=local` are rejected on startup.
- **No Runtime Migration Runner for PostgreSQL:** `ensure_sqlite_migrations(engine)` (`backend/app/db/session.py`) only executes when `DATABASE_URL` starts with `sqlite`. PostgreSQL deployments require applying the 6 ordered SQL scripts in `backend/sql/` manually:
  1. `001_schema_and_rls.sql`
  2. `002_unique_block_and_custody_rls.sql`
  3. `003_forensic_modules_upgrade.sql`
  4. `004_phase1_roles_refresh_and_rls.sql`
  5. `005_phase3_workflow_and_rbac.sql`
  6. `006_phase4_theme_preference.sql`
- **PostgreSQL RLS Role Requirement:** `apply_rls_context()` binds `app.current_user_id` and `app.current_user_role` per transaction. The application `DATABASE_URL` must connect as the non-superuser `evidencetrace_app` role (never `postgres` / `BYPASSRLS`) after rotating the default role passwords created by `001_schema_and_rls.sql`.

---

## 4. Required Production Environment Variables

Configure via platform secret manager / runtime environment (never commit `.env` or `.dev_secrets.local`):

| Variable | Production Value / Requirement |
| --- | --- |
| `APP_ENV` | `production` |
| `FRONTEND_URL` | `https://evidencetrace.vercel.app` |
| `ALLOWED_ORIGINS` | `https://evidencetrace.vercel.app` *(exact origin(s), no `*`)* |
| `TRUST_PROXY_HEADERS` | `true` *(when behind cloud load balancer/reverse proxy)* |
| `DATABASE_URL` | `postgresql+psycopg://evidencetrace_app:<PASSWORD>@<HOST>:5432/<DB>` |
| `JWT_SECRET_KEY` | Random secret >= 32 chars (must not contain `CHANGE_ME`) |
| `AES_256_MASTER_KEY_B64` | Base64-encoded 32-byte (256-bit) key *(keep matching dev key if migrating existing 8 `.enc` files)* |
| `FABRIC_LEDGER_SIGNING_KEY` | Random 64-char hex HMAC secret |
| `STORAGE_BACKEND` | `minio` |
| `MINIO_ENDPOINT` | `<host>:<port>` *(hostname/port ONLY — do not include `https://` scheme)* |
| `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` | Object storage credentials |
| `MINIO_BUCKET_NAME` | `evidencetrace-vault` |
| `MINIO_SECURE` | `true` *(recommended for TLS object storage)* |
| `MAX_UPLOAD_SIZE_BYTES` | `52428800` *(50 MiB per file)* |
| `EMAIL_MODE` | `smtp` *(disables `/auth/dev-outbox` -> returns `404`)* |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USE_TLS` | External SMTP provider (e.g., `smtp.gmail.com`, `587`, `true`) |
| `SMTP_USERNAME` / `SMTP_PASSWORD` / `SMTP_FROM_EMAIL` | Valid SMTP credentials & sender address |
| `FABRIC_MODE` | `simulation` *(until external Fabric network + gateway bridge are hosted)* |
| `ADMIN_BOOTSTRAP_TOKEN` | Optional strong one-time token for first Admin promotion, then clear/unset after use |

---

## 5. Localhost References, Hardcoded Configs & Production Blockers

### Localhost & Relative Path Defaults Found in `backend/app/core/config.py`
- `FRONTEND_URL="http://localhost:5173"` & `ALLOWED_ORIGINS="http://localhost:5173,http://127.0.0.1:5173"`
- `DATABASE_URL="sqlite:///./evidencetrace_dev.db"`, `LOCAL_VAULT_DIR="./local_vault"`, `EMAIL_OUTBOX_DIR="./email_outbox"`, `backend/.dev_secrets.local`
- `MINIO_ENDPOINT="localhost:9000"`, `FABRIC_GATEWAY_URL="http://localhost:8090"`, `SMTP_HOST="localhost"`
*(Note: No Windows machine paths (`C:\...`) are hardcoded in `backend/app/`; all dev defaults are cleanly overridden by env vars in production.)*

### Security & Deployment Blockers Identified

1. **Cross-Site Refresh Cookie Blocker (`backend/app/api/v1/auth.py` lines 85–93):**
   - `_issue_refresh_cookie` sets `samesite="lax"` on `evidencetrace_refresh` (`path="/api/v1/auth"`).
   - Because the Vercel frontend (`https://evidencetrace.vercel.app`) and a separately hosted backend domain (e.g. `.onrender.com`, `.up.railway.app`) are cross-site, browsers will block `SameSite=Lax` cookies on `fetch(..., { credentials: "include" })`, causing `POST /api/v1/auth/refresh` to fail after 30 minutes.
   - **Resolution (choose one before production go-live):**
     - **Option A (Recommended):** Add a Vercel API proxy rewrite in `frontend/vercel.json` (`/api/v1/:path*` -> `https://<backend-host>/api/v1/:path*`) so auth requests remain same-origin on `https://evidencetrace.vercel.app`.
     - **Option B:** Serve frontend and API under the same custom root domain (e.g. `app.yourdomain.com` + `api.yourdomain.com`).
     - **Option C:** Update `_issue_refresh_cookie` / `_clear_refresh_cookie` to use configurable `SameSite=None; Secure=True` for cross-site HTTPS origins.
2. **Database & File Migration Needed to Preserve Local Data:**
   - Moving from local SQLite + `local_vault/` to hosted PostgreSQL + MinIO requires migrating rows (`users`, `cases`, `evidence_items`, logs, ledger) and uploading the 8 encrypted `.enc` objects to the target bucket while reusing the same `AES_256_MASTER_KEY_B64` (or re-encrypting).
   - Because local `evidencetrace_dev.db` has `0` Administrator accounts, run one-time admin bootstrap (CLI `python -m app.db.bootstrap_admin --email <verified-user>` or `POST /api/v1/users/admin/bootstrap`) once live.
3. **Hyperledger Fabric Dependency:**
   - Setting `FABRIC_MODE=fabric` submits HTTP calls to `FABRIC_GATEWAY_URL/api/fabric/invoke` (`fabric/gateway-bridge/`). Without a publicly reachable Fabric peer/orderer/chaincode/gateway deployment, `FABRIC_MODE=fabric` fails closed with `HTTP 502`. Keep `FABRIC_MODE=simulation` for initial cloud deployment unless hosting the full Fabric stack.
4. **Reverse Proxy IP Resolution (`TRUST_PROXY_HEADERS`):**
   - Leaving `TRUST_PROXY_HEADERS=false` behind a cloud proxy attributes all traffic to the proxy IP, breaking per-client rate limiting and audit IP accuracy. Set `TRUST_PROXY_HEADERS=true` when behind a trusted reverse proxy.
5. **Upload Memory & Serverless Incompatibility:**
   - `MAX_UPLOAD_SIZE_BYTES=52428800` (50 MiB/file, up to 20 files per batch) buffers upload chunks in memory before AES-256-GCM encryption and MinIO upload. Do **not** host the backend on serverless platforms with tiny body caps (e.g. Vercel Serverless 4.5 MB limit).

---

## 6. Recommended Persistent Hosting Architecture

| Tier | Recommended Service Options | Notes |
| --- | --- | --- |
| **Frontend (Live)** | **Vercel** (`https://evidencetrace.vercel.app`) | Already deployed; add `VITE_API_BASE_URL` or `/api/v1` proxy rewrite once backend URL exists |
| **FastAPI Backend** | **Railway**, **Render**, **Fly.io**, **Google Cloud Run**, or **Docker Compose VM** | Build from `backend/Dockerfile`, `--workers 1`, minimum 1 GB RAM for 50 MiB upload encryption |
| **Database** | Managed **PostgreSQL 16** (Neon, Supabase Postgres, AWS RDS, or Railway Postgres) | Run `backend/sql/001`–`006`; connect as non-superuser `evidencetrace_app` |
| **Evidence Object Vault** | **MinIO** (persistent volume on VPS/Railway) or S3-compatible (**Cloudflare R2**, **AWS S3**, **Backblaze B2**, **DO Spaces**) | Private bucket (`MINIO_SECURE=true`); never expose bucket publicly |
| **Email Delivery** | External **SMTP** (Gmail App Password / Resend / Postmark / AWS SES) | Required for `APP_ENV=production` when `EMAIL_MODE=smtp` |
| **Blockchain Mode** | `FABRIC_MODE=simulation` (initial cloud) or private Docker host for `fabric/` network | Simulation remains hash-chained & HMAC-signed; switch to `fabric` only when Fabric nodes + gateway bridge are online |

---

## 7. Exact Next Deployment Steps

1. **Provision PostgreSQL 16 & Apply SQL Migrations:**
   - Create database `evidencetrace`, run `backend/sql/001_schema_and_rls.sql` through `006_phase4_theme_preference.sql` in sequence, and rotate role passwords (`evidencetrace_app`, `evidencetrace_auditor`).
2. **Provision Private MinIO / S3 Bucket:**
   - Create private bucket `evidencetrace-vault` and API keys.
   - *(If preserving local data)* Migrate `evidencetrace_dev.db` rows to PostgreSQL and upload the 8 `.enc` files from `backend/local_vault/evidencetrace-vault/` into the bucket keeping exact object keys and matching `AES_256_MASTER_KEY_B64`.
3. **Deploy FastAPI Container (`backend/Dockerfile`):**
   - Deploy `backend/` to Railway / Render / Fly.io / Cloud Run with all Section 4 environment variables (`APP_ENV=production`, `TRUST_PROXY_HEADERS=true`, `ALLOWED_ORIGINS=https://evidencetrace.vercel.app`).
   - Confirm `GET https://<backend-domain>/health` returns `{"status": "ok"}`.
4. **Resolve Cross-Origin Refresh Cookie Routing & Connect Vercel:**
   - Either add a `/api/v1/:path*` rewrite in `frontend/vercel.json` pointing to `https://<backend-domain>/api/v1/:path*`, OR deploy backend on a shared root domain / enable `SameSite=None` on refresh cookies.
   - If not using the Vercel proxy rewrite, set `VITE_API_BASE_URL=https://<backend-domain>` in Vercel (`vercel env add VITE_API_BASE_URL production`) and redeploy (`vercel deploy --prod --yes`).
5. **Bootstrap First Administrator & Verify End-to-End:**
   - Promote your verified account once via protected CLI/API bootstrap, then sign in at `https://evidencetrace.vercel.app/login` and verify Dashboard, Cases, Evidence Vault uploads/downloads, SHA-256 verification, and 30+ minute token refresh.
