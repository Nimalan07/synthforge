#!/bin/sh
set -eu

INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"
DAILY="${BACKUP_RETENTION_DAILY:-7}"
WEEKLY="${BACKUP_RETENTION_WEEKLY:-4}"
MONTHLY="${BACKUP_RETENTION_MONTHLY:-6}"

if [ "${BACKUP_ON_START:-false}" = "true" ]; then
  python3 /usr/local/bin/backup_manager.py backup
  python3 /usr/local/bin/backup_manager.py prune --daily "${DAILY}" --weekly "${WEEKLY}" --monthly "${MONTHLY}"
fi

while true; do
  sleep "${INTERVAL}"
  if python3 /usr/local/bin/backup_manager.py backup; then
    python3 /usr/local/bin/backup_manager.py prune --daily "${DAILY}" --weekly "${WEEKLY}" --monthly "${MONTHLY}" || true
  fi
done
