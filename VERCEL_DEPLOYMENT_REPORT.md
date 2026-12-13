# EvidenceTrace — Vercel Frontend Deployment Report

## 1. Deployment Overview

| Field | Value |
| --- | --- |
| **Vercel Project Name** | `evidencetrace` |
| **Vercel Project ID** | `prj_08Nr9ge8HrGvlzGNn3YHYA6xT9ze` |
| **Vercel Account / Scope** | `ishasheikh117-9470` / Team `ByteForge` (`byte-forge-ba64`) |
| **Root Directory** | `frontend` (`sourceFilesOutsideRootDirectory: false`) |
| **Framework Preset** | Vite (`vite` v6.4.6, React 18.3.1, TypeScript 5.7.2, Tailwind CSS v4) |
| **Build Command** | `npm run build` (`tsc && vite build`) |
| **Output Directory** | `dist` |
| **Node.js Version** | `26.x` |
| **GitHub Repository** | `https://github.com/isha-sheikh/Evidence-Trace.git` |
| **Git Branch** | `master` (Git auto-deploy link requires adding a GitHub Login Connection in Vercel first; CLI deployments succeeded directly) |
| **Deployment Status** | **READY (Frontend Deployed & Live)** |
| **Preview URL** | `https://evidencetrace-r2smxadia-byte-forge-ba64.vercel.app` *(protected by Vercel Authentication)* |
| **Latest Immutable Prod Build URL** | `https://evidencetrace-ayd87y85l-byte-forge-ba64.vercel.app` |
| **Production URL** | **https://evidencetrace.vercel.app** |
| **Inspector URL** | `https://vercel.com/byte-forge-ba64/evidencetrace/DervJCg3cUPcfQaKhQXWZj17Tsrk` |

---

## 2. Files Added / Modified for Vercel Deployment

- `frontend/vercel.json`: Configured Vite framework, `npm run build`, `dist` output directory, SPA fallback rewrite (`/((?!assets/).*)` -> `/index.html`), and HTTP security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`).
- `.vercelignore`: Excluded `backend/`, `fabric/`, `docs/`, `.agents/`, `.tmp_live_probe/`, `docker-compose.yml`, `*.md`, `.env*`, `frontend/node_modules/`, and `frontend/dist/` so only the 55 frontend source/config files (~554 KB) are uploaded to Vercel and local databases/vault files are never uploaded.
- `.gitignore`: Added `.vercel/` so local Vercel project linkage files are not committed.

*(Zero backend files, database files, evidence artifacts, secrets, or application functionality were modified or exposed.)*

---

## 3. Environment Variables & Localhost Audit

- Checked all files in `frontend/src/` and `frontend/index.html`:
  - `frontend/src/lib/api.ts` reads `import.meta.env.VITE_API_BASE_URL || ""` cleanly and constructs `${VITE_API_BASE_URL}/api/v1`.
  - Zero hardcoded `localhost` or `127.0.0.1` URLs exist in `frontend/src/` or `frontend/index.html` (`vite.config.ts` dev proxy only runs during `vite dev`).
  - Zero API keys, JWT secrets, passwords, or backend credentials exist in the frontend bundle.
- Vercel Environment Variables configured right now: **None** (`VITE_API_BASE_URL` is currently unset because no public FastAPI backend is hosted yet).

---

## 4. Verification Results

### A. Preview & Staged Deployment Verification
- Verified remote build logs: `tsc && vite build` transformed 1,615 modules in 2.52s (`dist/index.html` 1.32 kB, CSS 62.51 kB, JS 477.66 kB).
- Verified via `vercel curl`:
  - `GET /` -> `200 OK` (`text/html; charset=utf-8`, 1,324 bytes)
  - `GET /dashboard` -> `200 OK` (`text/html; charset=utf-8`, 1,324 bytes — SPA rewrite working)
  - `GET /assets/index-CCrXSqzB.js` -> `200 OK` (`application/javascript; charset=utf-8`, 477,662 bytes)

### B. Live Production Verification (`https://evidencetrace.vercel.app`)
- **Public HTTP check (`curl.exe` without Vercel auth):** `GET https://evidencetrace.vercel.app/` -> `200 OK`.
- **Route & SPA refresh checks (`vercel curl` + Headless Chrome CDP):**
  - `/` -> Loaded title `"EvidenceTrace — Digital Forensic Evidence & Chain of Custody"`, rendered hero headline `"Every piece of evidence. Every action. Accounted for."`, zero horizontal overflow (`sw=750, iw=758`).
  - `/login` -> Direct load/refresh succeeded (`200 OK`, heading `"Investigator Sign In"`, 2 inputs).
  - `/register` -> Direct load/refresh succeeded (`200 OK`, heading `"Create Forensic Account"`, 6 inputs).
  - `/verify-email` -> Direct load/refresh succeeded (`Verify Email Address`).
  - `/forgot-password` -> Direct load/refresh succeeded (`Reset Password`).
  - `/dashboard`, `/cases`, `/evidence`, `/admin/users` -> Direct refresh returned `200 OK` via SPA rewrite, and React `ProtectedRoute` redirected unauthenticated visitors cleanly to `/login`.
- **API Connectivity Check:**
  - `POST https://evidencetrace.vercel.app/api/v1/auth/login` returned `HTTP 405` from Vercel's static CDN because `VITE_API_BASE_URL` is not yet pointed to a publicly hosted FastAPI backend.

---

## 5. Backend, Database & File-Storage Warning

Deploying the frontend to Vercel hosts **only the React/Vite static UI**. It does **not** deploy the Python FastAPI backend, database, object storage, or Hyperledger Fabric network.

### Current Backend & Persistence State
- **Backend Hosting Status:** **Not publicly hosted.** The FastAPI backend (`backend/`) only runs locally on development defaults (`http://localhost:8000`).
- **Database Status:** **Local SQLite (`backend/evidencetrace_dev.db`)**. Production deployments (`APP_ENV=production`) require managed **PostgreSQL** with RLS migrations applied (`backend/sql/001_schema_and_rls.sql` through `006_phase4_theme_preference.sql`).
- **Evidence File Storage Status:** **Local Vault (`backend/local_vault/`)**. Production requires **MinIO / S3-compatible persistent object storage** (`STORAGE_BACKEND=minio`) so encrypted evidence artifacts survive restarts and multi-device access. Local files remain untouched and unexposed.
- **Email & Blockchain Status:** Local development uses `EMAIL_MODE=outbox` and `FABRIC_MODE=simulation`. Full online email verification requires SMTP credentials; live blockchain anchoring requires an accessible Hyperledger Fabric network + gateway bridge.

---

## 6. Remaining Steps to Make the Full Application Work Online

1. **Connect GitHub for Auto-Deploys (Optional):**
   - In Vercel Dashboard → Account Settings → Login Connections, connect your GitHub account (`isha-sheikh`), then link the repo:
     `vercel git connect https://github.com/isha-sheikh/Evidence-Trace.git`
2. **Host PostgreSQL & MinIO Storage:**
   - Provision managed PostgreSQL (e.g., Neon, Supabase, RDS, or Railway Postgres) and apply `backend/sql/*.sql`.
   - Provision persistent MinIO or S3-compatible bucket storage for encrypted evidence blobs.
3. **Host the Python FastAPI Backend:**
   - Deploy `backend/` (`backend/Dockerfile`) to a container/PaaS host (e.g., Railway, Render, Fly.io, Cloud Run, or a Docker VM) with `APP_ENV=production`, strong `JWT_SECRET_KEY`, `AES_256_MASTER_KEY_B64`, `DATABASE_URL`, `MINIO_*`, SMTP settings, and:
     ```env
     FRONTEND_URL=https://evidencetrace.vercel.app
     ALLOWED_ORIGINS=https://evidencetrace.vercel.app
     ```
4. **Point the Vercel Frontend to the Hosted Backend:**
   - Set `VITE_API_BASE_URL=https://<your-hosted-backend-domain>` in Vercel (`vercel env add VITE_API_BASE_URL production`), then redeploy production:
     `vercel deploy --prod --yes`
5. **End-to-End Online Verification (After Backend Hosting):**
   - Re-test registration, email verification, sign-in, dashboard live metrics, case creation, Evidence Vault queries, encrypted file upload/download, and integrity verification against `https://evidencetrace.vercel.app`.
