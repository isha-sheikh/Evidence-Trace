# Deployment & Configuration Guide

## Required Environment Variables

Generate cryptographically strong secrets before deploying to production (`APP_ENV=production`):

```bash
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python -c "import os, base64; print('AES_256_MASTER_KEY_B64=' + base64.b64encode(os.urandom(32)).decode())"
python -c "import secrets; print('FABRIC_LEDGER_SIGNING_KEY=' + secrets.token_hex(32))"
```

### Production Fail-Closed Rules
When `APP_ENV=production`, `backend/app/core/config.py` enforces:
1. `JWT_SECRET_KEY` must be >= 32 characters and not contain `CHANGE_ME`.
2. `AES_256_MASTER_KEY_B64` must decode to 32 bytes (256 bits) and not contain `CHANGE_ME`.
3. `DATABASE_URL` must use PostgreSQL (`postgresql+psycopg://...`).
4. `STORAGE_BACKEND` must be `minio` with valid `MINIO_ACCESS_KEY` and `MINIO_SECRET_KEY`.
5. `ALLOWED_ORIGINS` must not include `*`.

## PostgreSQL RLS Initialization
1. Apply `backend/sql/001_schema_and_rls.sql` as a PostgreSQL superuser during initial database setup.
2. On existing PostgreSQL databases initialized with an earlier schema, apply the repeatable migration `backend/sql/002_unique_block_and_custody_rls.sql` (`psql "$DATABASE_ADMIN_URL" -v ON_ERROR_STOP=1 -f backend/sql/002_unique_block_and_custody_rls.sql`).
3. Rotate the default role passwords (`evidencetrace_app`, `evidencetrace_auditor`) immediately via `ALTER ROLE`.
4. Configure `DATABASE_URL` to connect as `evidencetrace_app` (never `postgres` superuser), so PostgreSQL Row-Level Security policies are strictly enforced on every query.

## HTTPS & Reverse Proxy
Terminate TLS 1.3 at your reverse proxy / load balancer (Nginx, Caddy, Envoy, or cloud ALB), forward `X-Forwarded-For`, and set `TRUST_PROXY_HEADERS=true` only when behind a trusted proxy.
