#!/usr/bin/env sh
# Nightly backup of the Compose stack: Postgres dump, MinIO objects and a Qdrant snapshot.
# Usage: scripts/backup.sh [backup-dir]       (cron: 30 21 * * * /opt/zenith/scripts/backup.sh)
# Keeps the last $KEEP_DAYS days (default 14). Copy the directory off-host (e.g. rclone) for real safety.
set -eu
cd "$(dirname "$0")/.."
# Read only the values needed from .env (it is not valid shell syntax line-by-line).
envval() { grep -E "^$1=" .env | tail -n 1 | cut -d= -f2- | sed -e 's/[[:space:]][[:space:]]*#.*$//' -e 's/^["'"'"']//' -e 's/["'"'"']$//'; }
POSTGRES_USER="$(envval POSTGRES_USER)"; POSTGRES_DB="$(envval POSTGRES_DB)"; S3_BUCKET="$(envval S3_BUCKET)"
MINIO_ROOT_USER="$(envval MINIO_ROOT_USER)"; MINIO_ROOT_PASSWORD="$(envval MINIO_ROOT_PASSWORD)"
DEST="${1:-./backups}/$(date -u +%Y%m%dT%H%M%SZ)"
KEEP_DAYS="${KEEP_DAYS:-14}"
mkdir -p "$DEST"

echo "-> Postgres"
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-zenith}" -d "${POSTGRES_DB:-zenith}" -Fc > "$DEST/postgres.dump"

echo "-> MinIO objects"
docker compose run --rm -T --entrypoint /bin/sh -v "$(pwd)/$DEST:/backup" minio-init -c \
  "mc alias set z http://minio:9000 \"$MINIO_ROOT_USER\" \"$MINIO_ROOT_PASSWORD\" >/dev/null && mc mirror --quiet z/${S3_BUCKET:-zenith-resources} /backup/objects"

echo "-> Qdrant snapshot (can also be rebuilt with: Reprocess on each resource)"
docker compose exec -T api python -c "
from app.services.vectors import client
from app.core.config import settings
print(client().create_snapshot(collection_name=settings.qdrant_collection).name)" > "$DEST/qdrant-snapshot.txt" || echo "qdrant snapshot skipped"

find "$(dirname "$DEST")" -mindepth 1 -maxdepth 1 -type d -mtime "+$KEEP_DAYS" -exec rm -rf {} +
echo "Backup written to $DEST"
