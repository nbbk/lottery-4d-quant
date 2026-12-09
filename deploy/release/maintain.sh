#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
umask 077
export LOTTERY_VERSION="$(cat .installed-version)"
settings=()
[[ ! -f settings.env ]] || settings=(--env-file settings.env)
compose=(docker compose --env-file .env "${settings[@]}" -f compose.yml)
case "${1:-}" in
  status) "${compose[@]}" ps -a ;;
  logs) "${compose[@]}" logs --tail=100 -f ;;
  stop) "${compose[@]}" stop ;;
  backup)
    mkdir -p backups
    backup="backups/lottery4d-$(date -u +%Y%m%dT%H%M%S%N).dump"
    "${compose[@]}" exec -T db pg_dump -U lottery -d lottery_quant -Fc > "$backup.partial"
    "${compose[@]}" exec -T db pg_restore --list < "$backup.partial" >/dev/null
    mv -- "$backup.partial" "$backup"
    printf '%s\n' "$backup"
    ;;
  *) echo 'Usage: bash maintain.sh {status|logs|stop|backup}' >&2; exit 2 ;;
esac
