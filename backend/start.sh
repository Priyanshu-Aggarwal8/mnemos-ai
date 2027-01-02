#!/bin/sh
set -e

PORT="${PORT:-8080}"
RUN_EMBEDDED_WORKER="${RUN_EMBEDDED_WORKER:-true}"

if [ "$RUN_EMBEDDED_WORKER" = "true" ]; then
  echo "Starting embedded Celery worker (low-memory free-tier profile)..."
  celery -A worker.celery_app worker \
    -Q celery,gpu \
    --pool=solo \
    --concurrency=1 \
    --without-gossip \
    --without-mingle \
    --without-heartbeat \
    --loglevel=warning &
fi

echo "Starting FastAPI server on port ${PORT}..."
exec uvicorn main:app --host 0.0.0.0 --port "${PORT}"
