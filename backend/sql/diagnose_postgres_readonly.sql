-- EvidenceTrace Read-Only PostgreSQL Production Diagnostic Script
-- Safe to run against Neon PostgreSQL: performs SELECT queries only on system catalogs.
-- Does NOT read user/evidence rows, modify data, alter schema, or print credentials.
--
-- Usage (PowerShell, using existing Neon connection string in $env:DATABASE_URL or $env:DATABASE_ADMIN_URL):
--   cd "c:\Users\samri\Evidence Trace\backend"
--   .\.venv\Scripts\python.exe -c "import os, psycopg; url = (os.environ.get('DATABASE_ADMIN_URL') or os.environ['DATABASE_URL']).replace('postgresql+psycopg://', 'postgresql://'); sql = open('sql/diagnose_postgres_readonly.sql', encoding='utf-8').read(); conn = psycopg.connect(url); cur = conn.cursor(); [print('\n---', st.splitlines()[0], '---\n', cur.execute(st).fetchall()) for st in sql.split(';') if st.strip() and not all(l.strip().startswith('--') or not l.strip() for l in st.splitlines())]"

-- 1. Connection role & database identity (no credentials)
SELECT current_database() AS db_name, current_user AS active_role, session_user AS session_role, version() AS pg_version;

-- 2. Expected application tables presence (001..008)
WITH expected(table_name) AS (
    VALUES
        ('users'),
        ('auth_tokens'),
        ('revoked_tokens'),
        ('refresh_tokens'),
        ('cases'),
        ('case_notes'),
        ('case_documents'),
        ('case_members'),
        ('evidence_items'),
        ('evidence_lineage'),
        ('custody_events'),
        ('access_audit_logs'),
        ('verification_logs'),
        ('blockchain_transactions'),
        ('telemetry_events'),
        ('security_audit_logs'),
        ('notifications'),
        ('approval_requests'),
        ('encrypted_objects')
)
SELECT
    e.table_name,
    t.tableowner,
    COALESCE(c.relrowsecurity, FALSE) AS rls_enabled
FROM expected e
LEFT JOIN pg_tables t ON t.schemaname = 'public' AND t.tablename = e.table_name
LEFT JOIN pg_class c ON c.relname = e.table_name
LEFT JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'
ORDER BY e.table_name;

-- 3. Column types for auth, audit, telemetry, and JSONB/UUID tables
SELECT table_name, ordinal_position, column_name, data_type, udt_name, is_nullable
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name IN (
      'users',
      'auth_tokens',
      'refresh_tokens',
      'security_audit_logs',
      'telemetry_events',
      'access_audit_logs',
      'blockchain_transactions',
      'encrypted_objects'
  )
ORDER BY table_name, ordinal_position;

-- 4. Verify PostgreSQL cast rule from json -> jsonb (castcontext='e' means explicit cast required)
SELECT s.typname AS source_type, t.typname AS target_type, c.castcontext
FROM pg_cast c
JOIN pg_type s ON s.oid = c.castsource
JOIN pg_type t ON t.oid = c.casttarget
WHERE (s.typname = 'json' AND t.typname = 'jsonb')
   OR (s.typname = 'jsonb' AND t.typname = 'json');

-- 5. Indexes on core auth, audit, telemetry, and ledger tables
SELECT tablename, indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN (
      'users',
      'auth_tokens',
      'refresh_tokens',
      'security_audit_logs',
      'telemetry_events',
      'blockchain_transactions',
      'notifications',
      'approval_requests'
  )
ORDER BY tablename, indexname;

-- 6. Table grants for runtime roles
SELECT table_name, grantee, privilege_type
FROM information_schema.table_privileges
WHERE table_schema = 'public'
  AND grantee IN ('evidencetrace_app', 'evidencetrace_auditor', current_user)
ORDER BY table_name, grantee, privilege_type;

-- 7. Row-Level Security policies
SELECT tablename, policyname, cmd, roles, qual, with_check
FROM pg_policies
WHERE schemaname = 'public'
ORDER BY tablename, policyname;
