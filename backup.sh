#!/usr/bin/env bash
# Daily WAL-safe SQLite backup for QR Studio
# Plaintext .env secrets are intentionally excluded.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ -f "${APP_DIR}/.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "${APP_DIR}/.env"
    set +a
fi

DB_FILE="${QR_STUDIO_DB_PATH:-${APP_DIR}/qr_studio.db}"
BACKUP_ROOT="${BACKUP_ROOT:-${APP_DIR}/backups}"
DB_BACKUP_DIR="${BACKUP_ROOT}/db"
TODAY="$(date +%F)"
DEST_DB="${DB_BACKUP_DIR}/qr_studio_${TODAY}.db"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-30}"
MIN_KEEP="${BACKUP_MIN_KEEP:-7}"

mkdir -p "${DB_BACKUP_DIR}"

if [[ ! -f "${DB_FILE}" ]]; then
    echo "Database not found at ${DB_FILE}; nothing to back up."
    exit 0
fi

"${APP_DIR}/.venv/bin/python" - <<PY
import sqlite3
src = sqlite3.connect("${DB_FILE}")
dst = sqlite3.connect("${DEST_DB}.tmp")
with dst:
    src.backup(dst)
check = dst.execute("PRAGMA integrity_check;").fetchone()[0]
dst.close()
src.close()
assert check == "ok", f"Integrity check failed: {check}"
PY

mv "${DEST_DB}.tmp" "${DEST_DB}"
chmod 600 "${DEST_DB}"

# Prune snapshots older than KEEP_DAYS while always retaining at least MIN_KEEP
mapfile -t ALL_BACKUPS < <(ls -1t "${DB_BACKUP_DIR}"/qr_studio_*.db 2>/dev/null || true)
COUNT="${#ALL_BACKUPS[@]}"
if (( COUNT > MIN_KEEP )); then
    CUTOFF="$(date -d "-${KEEP_DAYS} days" +%s)"
    for (( i=MIN_KEEP; i<COUNT; i++ )); do
        f="${ALL_BACKUPS[$i]}"
        mtime="$(stat -c %Y "$f")"
        if (( mtime < CUTOFF )); then
            rm -f "$f"
        fi
    done
fi

echo "QR Studio WAL-safe backup complete: ${DEST_DB}"
