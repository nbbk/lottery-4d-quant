#!/usr/bin/env bash
# 服务器备份脚本：pg_dump -Fc 打包数据库，保留 RETENTION_DAYS 天。
#
# 手动跑：
#   bash deploy/server/backup.sh
#   RETENTION_DAYS=30 bash deploy/server/backup.sh
# 定时跑（默认不自动启用，由用户显式安装，见 deploy/server/*.timer）：
#   sudo cp deploy/server/lottery4d-backup.{service,timer} /etc/systemd/system/
#   sudo systemctl daemon-reload
#   sudo systemctl enable --now lottery4d-backup.timer
#   systemctl list-timers lottery4d-backup.timer   # 确认下次触发时间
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
# 文件名跟 POSTGRES_DB 走，改库名后不再出现名不副实的文件。
output="$BACKUP_DIR/${postgres_db}_$(date +%Y%m%d_%H%M%S).dump"
tmp_output="$output.tmp.$$"

cleanup_tmp() { rm -f "$tmp_output"; }
trap cleanup_tmp EXIT

# db 容器没起来时直接报错，不要留空备份文件假装成功。
db_container="$(docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps -q db 2>/dev/null || true)"
[[ -n "$db_container" ]] || { echo "Database container is not running; refusing to write an empty backup." >&2; exit 1; }

# 先写临时文件，成功才改名：pg_dump 失败时不留空文件。
if ! docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
  pg_dump -U "$postgres_user" -d "$postgres_db" -Fc > "$tmp_output"; then
  echo "pg_dump failed; no backup file was kept." >&2
  exit 1
fi
[[ -s "$tmp_output" ]] || { echo "pg_dump produced an empty file; no backup was kept." >&2; exit 1; }
mv "$tmp_output" "$output"
trap - EXIT
chmod 600 "$output"
find "$BACKUP_DIR" -type f -name "${postgres_db}_*.dump" -mtime "+$RETENTION_DAYS" -delete

echo "Backup created: $output"
