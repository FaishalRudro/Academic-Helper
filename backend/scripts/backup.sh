#!/usr/bin/env bash
#
# Backup script for Academic Helper — dumps Postgres and archives the Chroma
# vector-store data (+ uploaded student answer images) into one timestamped
# directory. Intended for cron (e.g. nightly) or manual pre-deploy backups.
#
# Restore instructions are at the bottom of this file (also echoed after a
# successful run).
#
# Usage (plain/local dev, Postgres+Chroma running on localhost):
#   ./scripts/backup.sh
#
# Usage (docker-compose deployment — dumps from inside the running containers):
#   COMPOSE=1 ./scripts/backup.sh
#
# Env vars (all optional, read from backend/.env if present):
#   BACKUP_DIR        where backups are written (default: ./backups)
#   RETENTION_DAYS    delete backups older than this many days (default: 14)
#   POSTGRES_HOST/PORT/USER/PASSWORD/DB, CHROMA_DB_PATH, UPLOAD_DIR — same
#   meaning as in app/core/config.py
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(dirname "$SCRIPT_DIR")"
cd "$BACKEND_DIR"

if [ -f .env ]; then
  set -a
  source .env
  set +a
fi

BACKUP_DIR="${BACKUP_DIR:-$BACKEND_DIR/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
POSTGRES_HOST="${POSTGRES_HOST:-localhost}"
POSTGRES_PORT="${POSTGRES_PORT:-5432}"
POSTGRES_USER="${POSTGRES_USER:-postgres}"
POSTGRES_DB="${POSTGRES_DB:-board_books_chatbot}"
CHROMA_DB_PATH="${CHROMA_DB_PATH:-./chroma_db}"
UPLOAD_DIR="${UPLOAD_DIR:-./uploads}"

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
DEST="$BACKUP_DIR/$TIMESTAMP"
mkdir -p "$DEST"

echo "==> Backing up to $DEST"

if [ "${COMPOSE:-0}" = "1" ]; then
  # docker-compose deployment: dump from inside the running containers,
  # then copy the containers' data volumes out via a throwaway alpine container.
  echo "==> [postgres] pg_dump via docker compose exec"
  docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" \
    | gzip > "$DEST/postgres.sql.gz"

  echo "==> [chroma] archiving chroma_data volume"
  docker run --rm \
    -v "$(basename "$BACKEND_DIR")_chroma_data:/data:ro" \
    -v "$DEST:/backup" \
    alpine tar czf /backup/chroma_data.tar.gz -C /data .

  echo "==> [uploads] archiving backend_uploads volume"
  docker run --rm \
    -v "$(basename "$BACKEND_DIR")_backend_uploads:/data:ro" \
    -v "$DEST:/backup" \
    alpine tar czf /backup/uploads.tar.gz -C /data .
else
  # Local/dev deployment: Postgres and Chroma files reachable directly.
  echo "==> [postgres] pg_dump ($POSTGRES_HOST:$POSTGRES_PORT/$POSTGRES_DB)"
  PGPASSWORD="${POSTGRES_PASSWORD:-}" pg_dump \
    -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" "$POSTGRES_DB" \
    | gzip > "$DEST/postgres.sql.gz"

  if [ -d "$CHROMA_DB_PATH" ]; then
    echo "==> [chroma] archiving $CHROMA_DB_PATH"
    tar czf "$DEST/chroma_data.tar.gz" -C "$(dirname "$CHROMA_DB_PATH")" "$(basename "$CHROMA_DB_PATH")"
  else
    echo "==> [chroma] $CHROMA_DB_PATH not found (server-mode Chroma? use COMPOSE=1) — skipping"
  fi

  if [ -d "$UPLOAD_DIR" ]; then
    echo "==> [uploads] archiving $UPLOAD_DIR"
    tar czf "$DEST/uploads.tar.gz" -C "$(dirname "$UPLOAD_DIR")" "$(basename "$UPLOAD_DIR")"
  else
    echo "==> [uploads] $UPLOAD_DIR not found — skipping"
  fi
fi

du -sh "$DEST"/* 2>/dev/null || true

if [ "$RETENTION_DAYS" -gt 0 ]; then
  echo "==> Pruning backups older than $RETENTION_DAYS days"
  find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -mtime "+$RETENTION_DAYS" -exec rm -rf {} \;
fi

echo "==> Done: $DEST"
echo
echo "--- Restore instructions ---"
echo "Postgres:   gunzip -c $DEST/postgres.sql.gz | psql -h \$POSTGRES_HOST -U \$POSTGRES_USER \$POSTGRES_DB"
echo "Chroma:     tar xzf $DEST/chroma_data.tar.gz -C <target chroma_db dir>"
echo "Uploads:    tar xzf $DEST/uploads.tar.gz -C <target uploads dir>"
echo
echo "RPO (recovery point objective) = time since last successful backup run —"
echo "run this on a cron schedule matching how much data loss you can tolerate"
echo "(e.g. nightly = up to 24h of data loss in a worst case)."
echo "RTO (recovery time objective) depends on DB size; test a real restore"
echo "periodically rather than assuming the backup file is valid."
