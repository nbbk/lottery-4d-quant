#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
umask 077
source ./storage.sh
export LOTTERY_VERSION="$(cat .installed-version)"
settings=()
[[ ! -f settings.env ]] || settings=(--env-file settings.env)
compose=(docker compose --env-file .env "${settings[@]}" -f compose.yml)
case "${1:-}" in
  status) "${compose[@]}" ps -a ;;
  logs) "${compose[@]}" logs --tail=100 -f ;;
  account) "${compose[@]}" exec api python -m app.admin_cli ;;
  enable-host-admin) bash host.sh enable ;;
  disk)
    docker_root="$(docker info --format '{{.DockerRootDir}}')"
    volume_path="$(docker volume inspect --format '{{.Mountpoint}}' lottery4d_postgres_data)"
    paths=(.)
    for path in "$docker_root" "$volume_path"; do
      if [[ -n "$path" && -d "$path" ]]; then paths+=("$path"); fi
    done
    df -h -- "${paths[@]}"
    docker system df
    du -sh -- backups/ 2>/dev/null || true
    "${compose[@]}" exec -T db psql -U lottery -d lottery_quant -At \
      -c 'SELECT pg_size_pretty(pg_database_size(current_database()));'
    ;;
  check-disk)
    threshold="${LOTTERY_MIN_RUNTIME_FREE_MIB:-1024}"
    docker_root="$(docker info --format '{{.DockerRootDir}}')"
    volume_path="$(docker volume inspect --format '{{.Mountpoint}}' lottery4d_postgres_data)"
    require_space . "$threshold" 'Deployment directory'
    for path in "$docker_root" "$volume_path"; do
      if [[ -z "$path" || ! -d "$path" ]]; then
        echo 'Cannot check Docker storage from this host. Run this on the Docker host.' >&2
        exit 1
      fi
      require_space "$path" "$threshold" 'Docker storage'
    done
    printf 'At least %s MiB free on each checked filesystem.\n' "$threshold"
    ;;
  stop) "${compose[@]}" stop ;;
  backup)
    mkdir -p backups
    bytes="$("${compose[@]}" exec -T db psql -U lottery -d lottery_quant -At \
      -c 'SELECT pg_database_size(current_database());')"
    [[ "$bytes" =~ ^[0-9]+$ ]] || { echo 'Could not estimate backup size.' >&2; exit 1; }
    require_space backups "$(( (bytes + 1048575) / 1048576 + 256 ))" "Creating a database backup"
    backup="backups/lottery4d-$(date -u +%Y%m%dT%H%M%S%N).dump"
    partial="$(mktemp 'backups/.lottery4d-dump.XXXXXXXX')"
    trap 'rm -f -- "$partial"' EXIT
    "${compose[@]}" exec -T db pg_dump -U lottery -d lottery_quant -Fc > "$partial"
    "${compose[@]}" exec -T db pg_restore --list < "$partial" >/dev/null
    mv -- "$partial" "$backup"
    printf '%s\n' "$backup"
    ;;
  *) echo 'Usage: bash maintain.sh {status|logs|disk|check-disk|stop|backup|account|enable-host-admin}' >&2; exit 2 ;;
esac
