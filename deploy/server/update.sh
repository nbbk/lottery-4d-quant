#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
COMPOSE_FILE="$SCRIPT_DIR/docker-compose.server.yml"
ENV_FILE="$PROJECT_ROOT/.env"

[[ "${EUID:-$(id -u)}" -eq 0 ]] || exec sudo -E bash "$0" "$@"
cd "$PROJECT_ROOT"
[[ -f "$ENV_FILE" ]] || { echo "Missing $ENV_FILE; run deploy/server/install.sh first." >&2; exit 1; }

if [[ -d .git ]]; then
  if [[ -n "$(git status --porcelain)" ]]; then
    echo "Local changes detected; refusing automatic git pull." >&2
    exit 1
  fi
  git pull --ff-only origin main
fi

mode="$(awk -F= '$1=="DEPLOY_MODE" {sub(/^[^=]*=/, ""); print; exit}' "$ENV_FILE")"
profile_args=()
case "${mode:-port}" in
  tunnel) profile_args=(--profile tunnel) ;;
  quick-tunnel) profile_args=(--profile quick-tunnel) ;;
  port) ;;
  *) echo "Invalid DEPLOY_MODE: $mode" >&2; exit 1 ;;
esac

export COMPOSE_PARALLEL_LIMIT=1
export DOCKER_BUILDKIT=1
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "${profile_args[@]}" up -d --build --remove-orphans
docker image prune -f >/dev/null

echo "Update completed."
