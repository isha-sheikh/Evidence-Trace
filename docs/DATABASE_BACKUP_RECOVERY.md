# PostgreSQL Backup & Recovery Procedures

## Automated Encrypted Backups
Use `backend/sql/backup_restore.sh` (Linux/macOS) or `backend/sql/backup_restore.ps1` (Windows):

```bash
export DATABASE_ADMIN_URL="postgresql://postgres:<password>@localhost:5432/evidencetrace"
export BACKUP_PASSPHRASE="<strong-backup-passphrase>"
./backend/sql/backup_restore.sh backup ./backups
```

This creates an AES-256-CBC PBKDF2-encrypted custom-format PostgreSQL dump (`*.dump.enc`) and an accompanying `.sha256` integrity checksum.

## Recovery & Verification
1. Verify backup checksum: `sha256sum -c ./backups/evidencetrace_<timestamp>.dump.enc.sha256`
2. Restore into target PostgreSQL instance:
   ```bash
   ./backend/sql/backup_restore.sh restore ./backups/evidencetrace_<timestamp>.dump.enc
   ```
3. Re-verify MinIO object vault replication (`mc mirror`) so off-chain encrypted artifacts align with restored `evidence_items` metadata.
4. Run `GET /api/v1/blockchain/status` to confirm `chain_intact: true`.
