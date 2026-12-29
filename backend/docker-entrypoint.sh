#!/bin/sh
# Roles: api (runs migrations, then uvicorn) | worker | beat | migrate
set -e
ROLE="${1:-api}"
export ZENITH_ROLE="$ROLE"
case "$ROLE" in
  api)
    alembic upgrade head
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' \
         --workers "${WEB_CONCURRENCY:-2}"
    ;;
  worker)
    exec celery -A app.worker.celery_app worker --loglevel=INFO --concurrency "${WORKER_CONCURRENCY:-2}"
    ;;
  beat)
    exec celery -A app.worker.celery_app beat --loglevel=INFO --schedule /data/celerybeat-schedule
    ;;
  migrate)
    exec alembic upgrade head
    ;;
  *)
    exec "$@"
    ;;
esac
