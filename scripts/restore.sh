#!/usr/bin/env sh
# Restore a backup made by backup.sh. DESTRUCTIVE: replaces the current database and object store.
# Usage: scripts/restore.sh backups/20270101T213000Z
set -eu
cd "$(dirname "$0")/.."
# Read only the values needed from .env (it is not valid shell syntax line-by-line).
envval() { grep -E "^$1=" .env | tail -n 1 | cut -d= -f2- | sed -e 's/[[:space:]][[:space:]]*#.*$//' -e 's/^["'"'"']//' -e 's/["'"'"']$//'; }
POSTGRES_USER="$(envval POSTGRES_USER)"; POSTGRES_DB="$(envval POSTGRES_DB)"; S3_BUCKET="$(envval S3_BUCKET)"
MINIO_ROOT_USER="$(envval MINIO_ROOT_USER)"; MINIO_ROOT_PASSWORD="$(envval MINIO_ROOT_PASSWORD)"
SRC="${1:?usage: restore.sh <backup-dir>}"
printf "This will overwrite the Zenith database and stored files from %s. Type RESTORE to continue: " "$SRC"
read -r ans; [ "$ans" = "RESTORE" ] || { echo "Aborted."; exit 1; }

docker compose stop api worker beat
docker compose exec -T postgres pg_restore -U "${POSTGRES_USER:-zenith}" -d "${POSTGRES_DB:-zenith}" --clean --if-exists < "$SRC/postgres.dump"
docker compose run --rm -T --entrypoint /bin/sh -v "$(pwd)/$SRC:/backup:ro" minio-init -c \
  "mc alias set z http://minio:9000 \"$MINIO_ROOT_USER\" \"$MINIO_ROOT_PASSWORD\" >/dev/null && mc mirror --overwrite --quiet /backup/objects z/${S3_BUCKET:-zenith-resources}"
docker compose start api worker beat
echo "Restored. Vector search: if the Qdrant volume was lost, use Reprocess on resources to re-index them."
