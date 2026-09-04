#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
COMPOSE_FILE="$SCRIPT_DIR/docker-compose.server.yml"
ENV_FILE="$PROJECT_ROOT/.env"
BACKUP_DIR="$PROJECT_ROOT/backups"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

[[ "${EUID:-$(id -u)}" -eq 0 ]] || exec sudo -E bash "$0" "$@"
[[ -f "$ENV_FILE" ]] || { echo "Missing $ENV_FILE" >&2; exit 1; }
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

postgres_user="$(awk -F= '$1=="POSTGRES_USER" {sub(/^[^=]*=/, ""); print; exit}' "$ENV_FILE")"
postgres_db="$(awk -F= '$1=="POSTGRES_DB" {sub(/^[^=]*=/, ""); print; exit}' "$ENV_FILE")"
postgres_user="${postgres_user:-lottery}"
postgres_db="${postgres_db:-lottery_quant}"
output="$BACKUP_DIR/lottery_quant_$(date +%Y%m%d_%H%M%S).dump"

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
  pg_dump -U "$postgres_user" -d "$postgres_db" -Fc > "$output"
chmod 600 "$output"
find "$BACKUP_DIR" -type f -name 'lottery_quant_*.dump' -mtime "+$RETENTION_DAYS" -delete

echo "Backup created: $output"
