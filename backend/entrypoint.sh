#!/bin/sh
set -eu

mode="${1:-api}"

case "$mode" in
  migrate)
    exec alembic upgrade head
    ;;
  api)
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000
    ;;
  worker)
    exec python -m app.worker
    ;;
  scheduler)
    exec python -m app.scheduler
    ;;
  *)
    exec "$@"
    ;;
esac
