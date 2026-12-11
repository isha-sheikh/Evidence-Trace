# EvidenceTrace — Blockchain-Based Digital Evidence Provenance & Derivative Lineage Verification System

> *"Trace every evidence transformation. Verify every digital artifact."*

EvidenceTrace is a full-stack digital forensics provenance platform that preserves off-chain AES-256-GCM encrypted digital evidence while anchoring SHA-256 cryptographic hashes, derivative lineage relationships (`Parent Hash + Child Hash + Operation + User + Timestamp`), chain-of-custody transfers, verification verdicts, and granular 5-action access audit trails (`VIEW`, `DOWNLOAD`, `DERIVE`, `TRANSFER`, `EXPORT`) on a Hyperledger Fabric ledger.

## System Architecture

| Layer | Technology | Purpose |
|-------|------------|---------|
| Frontend | React.js + TypeScript + Tailwind CSS | Forensic dashboard, Evidence Vault, interactive SVG lineage DAG, custody & verification UI (19 pages) |
| Backend | Python + FastAPI | REST APIs, JWT + RBAC, sliding-window rate limiting, SHA-256 & AES-256-GCM orchestration |
| Database | PostgreSQL (SQLite in isolated dev/test) | Metadata, Row-Level Security (RLS), immutability triggers, least-privilege roles |
| Object Storage | MinIO (local encrypted vault in standalone dev/test) | Off-chain AES-256-GCM encrypted evidence storage |
| Integrity | SHA-256 | Automated hashing and independent artifact verification (`VERIFIED / MATCH` vs `MISMATCH / POSSIBLE MODIFICATION`) |
| Encryption | AES-256-GCM | Authenticated encryption at rest for stored evidence files with per-artifact 96-bit nonces and AAD |
| Access Control | JWT + RBAC + PostgreSQL RLS | `Administrator`, `Investigator`, `Verifier` roles + JTI revocation & mass session invalidation |
| Blockchain | Hyperledger Fabric + Go Chaincode | Tamper-evident provenance, lineage, custody, and audit ledger (`fabric` or `simulation` mode) |

## Seven Core Forensic Modules

1. **Forensic Command Dashboard**: Case statistics, original vs derivative counts, pending transfers, integrity verdicts, audit & evidence type charts, and recent activity feed.
2. **Evidence Registration & Vault**: Case-scoped evidence upload, filename/extension/MIME/size validation, SHA-256 hashing, AES-256-GCM encryption, off-chain storage, and ledger registration.
3. **Evidence Lineage & Derivative Tracking**: Multi-generation Parent-Child DAG (`LineageGraphCanvas`) and Transformation Ledger Table recording `Parent Hash + Child Hash + Operation + Analyst + Timestamp`.
4. **Chain of Custody**: Chronological transfers with receiver acknowledgement/rejection notes and custody status enforcement.
5. **Granular Access Audit Logs**: Separate immutable logging for `VIEW`, `DOWNLOAD`, `DERIVE`, `TRANSFER`, and `EXPORT`, with formula-safe CSV and JSON export.
6. **Integrity Verification**: Independent file upload SHA-256 recomputation and constant-time digest comparison against the registered baseline hash.
7. **Blockchain Audit & Transaction History**: Full transaction ledger explorer with `fabric` vs `simulation` mode separation, block hash-chain verification, and payload/signature inspection.

## Required Environment Variables

Copy `.env.example` to `.env` before running in production or Docker:

```bash
cp .env.example .env
```

Generate cryptographically strong secrets for production:

```bash
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python -c "import os, base64; print('AES_256_MASTER_KEY_B64=' + base64.b64encode(os.urandom(32)).decode())"
python -c "import secrets; print('FABRIC_LEDGER_SIGNING_KEY=' + secrets.token_hex(32))"
```

Key variables in `.env.example`:
- `APP_ENV` (`development` | `test` | `production`)
- `DATABASE_URL` (PostgreSQL DSN using `evidencetrace_app` in production; SQLite default in standalone dev)
- `JWT_SECRET_KEY`, `AES_256_MASTER_KEY_B64`, `FABRIC_LEDGER_SIGNING_KEY`
- `STORAGE_BACKEND` (`minio` | `local`), `MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_BUCKET_NAME`
- `FABRIC_MODE` (`simulation` | `fabric`), `FABRIC_GATEWAY_URL`, `FABRIC_GATEWAY_API_KEY`, `FABRIC_CHANNEL_NAME`, `FABRIC_CHAINCODE_NAME`, `FABRIC_MSP_ID`
- `EMAIL_MODE` (`outbox` | `smtp`), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS`

## Exact Setup & Execution Commands

### 1. Backend Setup & Seed (Local Standalone Development)
```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# Optional: seed synthetic demo accounts (admin, investigator, verifier)
$env:SEED_DEMO_PASSWORD="YourStrongDemoPassword!1"
.\.venv\Scripts\python.exe -m app.db.seed
# Start FastAPI backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup & Build
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Vite proxies `/api` and `/health` to `http://127.0.0.1:8000`.
For production TypeScript & bundle build:
```powershell
cd frontend
npm run build
```

### 3. Automated Security & Functional Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### 4. Production Docker Stack (PostgreSQL + MinIO + FastAPI + Nginx/React)
```bash
docker compose up -d --build
```
See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/DATABASE_BACKUP_RECOVERY.md](docs/DATABASE_BACKUP_RECOVERY.md), and [docs/HYPERLEDGER_FABRIC.md](docs/HYPERLEDGER_FABRIC.md) for PostgreSQL RLS setup, encrypted backups, and Hyperledger Fabric deployment.
