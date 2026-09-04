#!/usr/bin/env sh
set -eu

cd "$(dirname "$0")/.."

if [ -f .env ]; then
  printf '%s\n' '.env already exists; nothing changed.'
  exit 0
fi

if ! command -v python3 >/dev/null 2>&1; then
  printf '%s\n' 'python3 is required to generate secure local secrets.' >&2
  exit 1
fi

umask 077
postgres_password="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
admin_api_key="$(python3 -c 'import secrets; print(secrets.token_urlsafe(36))')"

cat > .env <<EOF
APP_ENV=production
POSTGRES_DB=lottery_quant
POSTGRES_USER=lottery
POSTGRES_PASSWORD=${postgres_password}
DATABASE_URL=postgresql+psycopg://lottery:${postgres_password}@db:5432/lottery_quant
ADMIN_API_KEY=${admin_api_key}
ALLOWED_ORIGINS=http://localhost:5173,http://localhost:8080,http://127.0.0.1:8080
WEB_BIND_ADDRESS=127.0.0.1
WEB_PORT=8080
LOCAL_AUTO_AUTH=true
VITE_API_BASE_URL=/api/v1
LOG_LEVEL=INFO
COLLECTOR_PAGE_SIZE=100
COLLECTOR_PAGE_DELAY_SECONDS=0.6
COLLECTOR_TIMEOUT_SECONDS=25
COLLECTOR_MAX_RETRIES=4
COLLECTOR_HARD_MAX_PAGES=1000
SCHEDULER_HOUR=10
SCHEDULER_MINUTE=0
SCHEDULER_RECENT_PAGES=3
WORKER_POLL_SECONDS=2
BACKTEST_COMMIT_EVERY=20
BACKTEST_HARD_MAX_TARGETS=20000
EOF

printf '%s\n' '.env created with random PostgreSQL and admin API secrets.'
printf '%s\n' 'Local one-click mode is enabled on 127.0.0.1 only.'
