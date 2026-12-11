#!/usr/bin/env bash
set -euo pipefail

# EvidenceTrace PostgreSQL Encrypted Backup & Restore Utility
# Usage:
#   ./backup_restore.sh backup <output_dir>
#   ./backup_restore.sh restore <encrypted_dump_file>

ACTION="${1:-}"
TARGET="${2:-./backups}"
DB_URL="${DATABASE_ADMIN_URL:-postgresql://postgres@localhost:5432/evidencetrace}"

if [[ "$ACTION" == "backup" ]]; then
  mkdir -p "$TARGET"
  TS="$(date -u +%Y%m%dT%H%M%SZ)"
  RAW_DUMP="$TARGET/evidencetrace_${TS}.dump"
  ENC_DUMP="${RAW_DUMP}.enc"
  pg_dump "$DB_URL" --format=custom --no-owner --no-privileges --file="$RAW_DUMP"
  if [[ -n "${BACKUP_PASSPHRASE:-}" ]]; then
    openssl enc -aes-256-cbc -pbkdf2 -iter 100000 -salt -in "$RAW_DUMP" -out "$ENC_DUMP" -pass env:BACKUP_PASSPHRASE
    rm -f "$RAW_DUMP"
    sha256sum "$ENC_DUMP" > "${ENC_DUMP}.sha256"
    echo "Encrypted backup created: $ENC_DUMP"
  else
    sha256sum "$RAW_DUMP" > "${RAW_DUMP}.sha256"
    echo "Backup created (set BACKUP_PASSPHRASE for AES-256 encryption): $RAW_DUMP"
  fi
elif [[ "$ACTION" == "restore" ]]; then
  if [[ ! -f "$TARGET" ]]; then
    echo "Dump file not found: $TARGET" >&2
    exit 1
  fi
  if [[ "$TARGET" == *.enc ]]; then
    TMP_DUMP="$(mktemp)"
    trap 'rm -f "$TMP_DUMP"' EXIT
    openssl enc -d -aes-256-cbc -pbkdf2 -iter 100000 -in "$TARGET" -out "$TMP_DUMP" -pass env:BACKUP_PASSPHRASE
    pg_restore --clean --if-exists --no-owner --dbname="$DB_URL" "$TMP_DUMP"
  else
    pg_restore --clean --if-exists --no-owner --dbname="$DB_URL" "$TARGET"
  fi
  echo "Restore completed successfully."
else
  echo "Usage: $0 {backup <dir>|restore <file>}" >&2
  exit 1
fi
