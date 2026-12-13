# EvidenceTrace — 100% Free Hosting & Data Migration Guide (No Credit Card Required)

> **Important Status:**
> - **Frontend (`frontend/`):** Deployed & live on Vercel Free Hobby at **`https://evidencetrace.vercel.app`**.
> - **Backend (`backend/`), Database, Object Storage, and Email:** **NOT yet deployed publicly** because no free-tier hosting credentials for Render, Neon/Supabase, Backblaze B2, or Resend are configured yet. Local data (`backend/evidencetrace_dev.db` and `backend/local_vault/`) remain intact and backed up (`backend/backups/evidencetrace_dev_pre_deploy_1797167507369237600.db`, SHA-256 `7bf1a8a8609962df2f7e33586cb52c2652f4237efc3d00924a59b1081725cf0f`).

---

## 1. Chosen Free-Tier Stack (Zero Credit Card, Zero 30-Day Database Expiry)

Vercel Free (4.5 MB serverless body limit) cannot host 50 MiB encrypted evidence uploads, and Railway's permanent Free Plan caps usage at $1/month while Render's Free PostgreSQL expires after 30 days. The simplest permanent **$0/month, no-credit-card** stack that supports every EvidenceTrace requirement is:

| Layer | Free Service | Free-Tier Limits & Important Caveats |
| --- | --- | --- |
| **Frontend** *(Live)* | **Vercel Hobby** (`https://evidencetrace.vercel.app`) | Unlimited static CDN, no credit card, no sleep, SPA rewrite configured in `frontend/vercel.json`. |
| **Backend API** | **Render Web Service (Free)** (`render.yaml`) | **750 hrs/mo**, **512 MB RAM**, custom `Dockerfile` supported, **no credit card**. Sleeps after **15 min idle** (~30–60s cold wake on next request). **Blocks outbound SMTP ports 25/465/587** — solved by `EMAIL_MODE=resend` over HTTPS `443`. |
| **PostgreSQL DB** | **Neon Free** *(or Supabase Free)* | **Neon:** **1 GB storage**, **100 CU-hr/mo**, scales to zero after 5 min idle, **never expires/deletes after 30 days**, no card. *(Supabase alternative: **500 MB** Postgres, pauses after 7 days zero activity, unpausable anytime).* |
| **Encrypted File Vault** | **Backblaze B2 Free** *(S3-compatible)* | **10 GB permanently free**, native private S3 endpoint (`s3.<region>.backblazeb2.com`), **no credit card required** as long as buckets stay **Private** (`MINIO_SECURE=true`). *(Alternative: Cloudflare R2 10 GB free, requires card on activation).* |
| **Email Verification** | **Resend Free** (`EMAIL_MODE=resend`) | **3,000 emails/mo** (100/day) over HTTPS port `443` — works even on Render Free where SMTP ports are blocked, no card required. |
| **Blockchain Mode** | `FABRIC_MODE=simulation` | Cryptographic hash-chained, HMAC-signed ledger stored in PostgreSQL (no paid peer/orderer VMs required). |

> **512 MB RAM Note:** On Render Free (512 MB RAM), single-file uploads up to 50 MB succeed comfortably, but avoid sending large concurrent multi-file batches (e.g. 10 × 50 MB simultaneously) that could exceed 512 MB container memory.

---

## 2. Exact Free Deployment Steps (Manual User Actions Needed)

1. **Create Free Managed PostgreSQL on Neon (`https://neon.tech`):**
   - Create a project (`evidencetrace`), choose Postgres 16, and copy the direct connection string (`postgresql://...?sslmode=require`).
   - Run the schema + RLS migrations (`001` through `007`) from PowerShell:
     ```powershell
     cd "c:\Users\samri\Evidence Trace\backend"
     $env:DATABASE_ADMIN_URL = "<YOUR_NEON_DIRECT_URL>"
     .\.venv\Scripts\python.exe sql\apply_migrations.py
     ```
   - Rotate the `evidencetrace_app` password created by `001_schema_and_rls.sql`:
     ```powershell
     .\.venv\Scripts\python.exe -c "import os, psycopg; c=psycopg.connect(os.environ['DATABASE_ADMIN_URL'], autocommit=True); c.execute(\"ALTER ROLE evidencetrace_app WITH PASSWORD '<STRONG_APP_PASSWORD>';\"); print('Done')"
     ```

2. **Create Free Private S3 Bucket on Backblaze B2 (`https://www.backblaze.com`):**
   - Sign up (no card needed) → Create a **Private** bucket named `evidencetrace-vault`.
   - Create an **Application Key** restricted to `evidencetrace-vault` with read/write/delete/list-buckets permissions.
   - Note your **S3 Endpoint** (e.g. `s3.us-west-004.backblazeb2.com` — **no `https://`**), region (`us-west-004`), `keyID` (`MINIO_ACCESS_KEY`), and `applicationKey` (`MINIO_SECRET_KEY`).

3. **Create Free HTTPS Email API Key on Resend (`https://resend.com`):**
   - Sign up (no card needed) and generate an API key (`RESEND_API_KEY`). Use `onboarding@resend.dev` for testing (self-delivery to your Resend email) or verify your own domain.

4. **Migrate Existing Local SQLite Data & Encrypted Files (Optional — Recommended):**
   - To preserve all **6 users** (including promoted `Administrator` `ishasheikh117@gmail.com`), **4 cases**, **8 evidence items** (and all 8 `.enc` files verified intact in `backend/local_vault/`), **35 access audits**, **107 security audits**, and **53 simulation blocks**, run:
     ```powershell
     $env:DATABASE_ADMIN_URL = "<YOUR_NEON_DIRECT_URL>"
     $env:AES_256_MASTER_KEY_B64 = "<MATCHING_LOCAL_AES_KEY>"   # Keep identical to decrypt the 8 existing .enc files
     $env:MINIO_ENDPOINT = "<B2_S3_HOST_NO_SCHEME>"
     $env:MINIO_REGION = "<B2_REGION>"
     $env:MINIO_ACCESS_KEY = "<B2_KEY_ID>"
     $env:MINIO_SECRET_KEY = "<B2_APP_KEY>"
     $env:MINIO_BUCKET_NAME = "evidencetrace-vault"
     $env:MINIO_SECURE = "true"
     .\.venv\Scripts\python.exe sql\migrate_sqlite_to_postgres.py
     ```
   - This preserves exact UUIDs, timestamps, SHA-256 hashes, lineage edges, and audit records, uploads all 8 `.enc` files, and re-downloads + decrypts + verifies every SHA-256 hash automatically.

5. **Deploy Backend on Render Free (`https://render.com`):**
   - Push the repo changes (`render.yaml`, `backend/`) to GitHub `master` (never committing `.env*`, `.dev_secrets.local`, `*.db`, or `local_vault/`).
   - In Render Dashboard → **New -> Blueprint** (or Web Service connected to `isha-sheikh/Evidence-Trace`, Root Directory `backend`, Runtime `Docker`, Free plan).
   - Set secret environment variables (`DATABASE_URL` using `evidencetrace_app`, `JWT_SECRET_KEY`, `AES_256_MASTER_KEY_B64`, `FABRIC_LEDGER_SIGNING_KEY`, `MINIO_*`, `RESEND_API_KEY`, `RESEND_FROM_EMAIL`).
   - Confirm `https://<your-render-service>.onrender.com/health` returns `200 OK`.

6. **Connect Live Vercel Frontend (`https://evidencetrace.vercel.app`) to Render Backend:**
   ```powershell
   vercel env add VITE_API_BASE_URL production
   # Enter: https://<your-render-service>.onrender.com
   vercel deploy --prod --yes
   ```

7. **Administrator Access Check:**
   - If you migrated `backend/evidencetrace_dev.db`, `ishasheikh117@gmail.com` already holds the `Administrator` role (`0` admins guard is skipped). If deploying a brand-new empty PostgreSQL database instead, temporarily set `ADMIN_BOOTSTRAP_TOKEN` on Render and promote your first verified account once, then delete `ADMIN_BOOTSTRAP_TOKEN`.
