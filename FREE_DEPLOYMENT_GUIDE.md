# EvidenceTrace — Simplest Safe Free Deployment Guide (Vercel + Render + Neon + Resend)

> **Preservation Guarantee:** Local SQLite (`backend/evidencetrace_dev.db`), local backups (`backend/backups/`), local AES-256 key (`backend/.dev_secrets.local`), and existing encrypted evidence (`backend/local_vault/`) remain untouched and are **NOT** migrated during this clean first deployment.

---

## 1. Architecture & Free-Tier Stack (No Credit Card, No MinIO/Backblaze Needed)

| Layer | Free Service | Persistent Storage & Free-Tier Limits |
| --- | --- | --- |
| **Frontend** *(Live)* | **Vercel Hobby** (`https://evidencetrace.vercel.app`) | Static CDN, zero sleep, SPA routing configured in `frontend/vercel.json`. |
| **Backend API** | **Render Web Service (Free)** (`render.yaml`) | Docker service, **750 hrs/mo**, **512 MB RAM**, sleeps after **15 min idle** (~30–60s cold wake). Uses `EMAIL_MODE=resend` (HTTPS `443`) because Render Free blocks outbound SMTP ports (`25/465/587`). |
| **PostgreSQL + Encrypted Evidence Vault** | **Neon Free PostgreSQL** (`STORAGE_BACKEND=postgres`) | **1 GB permanent storage** (`100 CU-hr/mo`, scales to zero after 5 min idle). Stores metadata tables, audit logs, simulation ledger, AND AES-256-GCM ciphertext blobs persistently in PostgreSQL `encrypted_objects` (never on Render's ephemeral filesystem). |
| **Email Verification** | **Resend Free** (`EMAIL_MODE=resend`) | **100 emails/day** (`3,000/mo`) over HTTPS port `443`. |
| **Blockchain Mode** | `FABRIC_MODE=simulation` | Hash-chained, HMAC-signed ledger in PostgreSQL. |

> **Scaling Note:** Because Neon Free limits total database storage to **1 GB**, you can later switch `STORAGE_BACKEND=minio` (e.g., Backblaze B2 10 GB Free or Cloudflare R2) at any time without changing the database schema or AES-256 encryption format.

---

## 2. Exact First-Deployment Setup Steps

1. **Create Free PostgreSQL on Neon (`https://neon.tech`):**
   - Create a PostgreSQL 16 project (`evidencetrace`) and copy its direct connection string (`postgresql://...?sslmode=require`).
   - Run the ordered schema + RLS + `encrypted_objects` migrations (`001` through `008`) from `backend/`:
     ```powershell
     cd "c:\Users\samri\Evidence Trace\backend"
     $env:DATABASE_ADMIN_URL = "<YOUR_NEON_DIRECT_URL>"
     .\.venv\Scripts\python.exe sql\apply_migrations.py
     ```
   - Rotate `evidencetrace_app` and `evidencetrace_auditor` role passwords created by `001_schema_and_rls.sql`:
     ```powershell
     .\.venv\Scripts\python.exe -c "import os, psycopg; c=psycopg.connect(os.environ['DATABASE_ADMIN_URL'], autocommit=True); c.execute(\"ALTER ROLE evidencetrace_app WITH PASSWORD '<STRONG_APP_PASSWORD>';\"); c.execute(\"ALTER ROLE evidencetrace_auditor WITH PASSWORD '<STRONG_AUDITOR_PASSWORD>';\"); print('Roles rotated')"
     ```

2. **Create Free Resend API Key (`https://resend.com`):**
   - Generate a `RESEND_API_KEY` and set `RESEND_FROM_EMAIL=EvidenceTrace <onboarding@resend.dev>` (or your verified domain).

3. **Generate Fresh Production Secrets (never modify or reuse dev keys unless migrating dev `.enc` files):**
   ```powershell
   python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
   python -c "import os, base64; print('AES_256_MASTER_KEY_B64=' + base64.b64encode(os.urandom(32)).decode())"
   python -c "import secrets; print('FABRIC_LEDGER_SIGNING_KEY=' + secrets.token_hex(32))"
   python -c "import secrets; print('ADMIN_BOOTSTRAP_TOKEN=' + secrets.token_urlsafe(32))"
   ```

4. **Deploy Backend on Render (`https://render.com`):**
   - Connect `isha-sheikh/Evidence-Trace` (`master`) via **New + -> Blueprint** (`render.yaml`).
   - Enter the secret environment variables (`DATABASE_URL` using `evidencetrace_app`, `JWT_SECRET_KEY`, `AES_256_MASTER_KEY_B64`, `FABRIC_LEDGER_SIGNING_KEY`, `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, `ADMIN_BOOTSTRAP_TOKEN`).
   - Verify `https://<your-render-service>.onrender.com/health` returns `200 OK` with `"storage_backend": "postgres"`.

5. **Connect & Redeploy Vercel (`https://evidencetrace.vercel.app`):**
   ```powershell
   vercel env add VITE_API_BASE_URL production --cwd "c:\Users\samri\Evidence Trace"
   # Paste: https://<your-render-service>.onrender.com
   vercel deploy --prod --yes --cwd "c:\Users\samri\Evidence Trace"
   ```

6. **Register & Bootstrap First Production Administrator:**
   - Register and verify your email on `https://evidencetrace.vercel.app/register`, sign in to obtain your Bearer access token (or call `POST https://<render-url>/api/v1/users/bootstrap-admin` with `Authorization: Bearer <token>`, `X-Bootstrap-Token: <ADMIN_BOOTSTRAP_TOKEN>`, body `{"email": "<your-verified-email>"}`).
   - **Remove `ADMIN_BOOTSTRAP_TOKEN`** from Render Environment Variables once promoted, then sign out and sign in fresh as Administrator.
