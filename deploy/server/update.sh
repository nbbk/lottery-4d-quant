#!/usr/bin/env bash
# 服务器端更新脚本。
#
# 更新路径（按优先顺序，只走真实存在的那条，不再留走不到的分支假装能更新）：
#   1) 包更新（标准部署的服务器走这条）：Windows 上再双击一次
#      DEPLOY_TO_SERVER.bat 会自动上传新包并调 install.sh；也可以手动把
#      包传到服务器后跑：
#        bash deploy/server/update.sh --package /tmp/lottery-4d-quant-deploy.tar.gz
#      脚本解压覆盖代码（.env 除外，绝不覆盖），再校验 compose 并重建服务。
#   2) Git 更新（仅当服务器是 git clone 的工作副本时）：
#        bash deploy/server/update.sh
#      要求工作区干净，否则拒绝 pull。
# 两条路都没有（既无 --package、又无 .git）时直接报错退出并告诉用户
# 该怎么做，而不是静默“更新完成”——以前的版本就是在这里假装更新成功。
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
COMPOSE_FILE="$SCRIPT_DIR/docker-compose.server.yml"
ENV_FILE="$PROJECT_ROOT/.env"
PACKAGE=""

usage() {
  cat <<'EOF'
Usage: bash deploy/server/update.sh [--package /path/to/deploy.tar.gz]

  --package PATH  Path to a deployment archive created by
                  scripts/deploy-server-windows.ps1 (same tar.gz that
                  DEPLOY_TO_SERVER.bat uploads). The archive is extracted
                  over the server checkout, except .env which is never
                  overwritten. Without --package, update.sh only works if
                  this directory is a git checkout (git pull --ff-only).
EOF
  exit 0
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --package)
      [[ $# -ge 2 ]] || { echo "--package needs a path" >&2; exit 1; }
      PACKAGE="$2"
      shift 2
      ;;
    --package=*) PACKAGE="${1#--package=}" ; shift ;;
    -h|--help) usage ;;
    *) echo "Unknown argument: $1 (see --help)" >&2; exit 1 ;;
  esac
done

[[ "${EUID:-$(id -u)}" -eq 0 ]] || {
  ARGS=()
  [[ -n "$PACKAGE" ]] && ARGS=(--package "$PACKAGE")
  exec sudo -E bash "$0" "${ARGS[@]}"
}
cd "$PROJECT_ROOT"
[[ -f "$ENV_FILE" ]] || { echo "Missing $ENV_FILE; run deploy/server/install.sh first." >&2; exit 1; }

update_from_package() {
  local package="$1" backup_env
  [[ -f "$package" ]] || { echo "Package not found: $package" >&2; exit 1; }
  # 先给 .env 留个备份，再解压；tar 的 --exclude=.env 保证不覆盖配置。
  backup_env="$ENV_FILE.update-bak-$(date +%Y%m%d_%H%M%S)"
  cp "$ENV_FILE" "$backup_env"
  chmod 600 "$backup_env"
  echo ".env backed up to: $backup_env"
  tar -xzf "$package" -C "$PROJECT_ROOT" --exclude=.env --no-same-owner
  [[ -f "$ENV_FILE" ]] || { echo ".env went missing during extraction; restoring backup." >&2; cp "$backup_env" "$ENV_FILE"; exit 1; }
  chmod +x "$PROJECT_ROOT/deploy/server/"*.sh
  echo "Code updated from package: $package"
}

update_from_git() {
  if [[ -n "$(git status --porcelain)" ]]; then
    echo "Local changes detected; refusing automatic git pull." >&2
    exit 1
  fi
  git pull --ff-only origin main
}

if [[ -n "$PACKAGE" ]]; then
  update_from_package "$PACKAGE"
elif [[ -d .git ]]; then
  update_from_git
else
  cat >&2 <<'EOF'
No update source available: this server directory has no .git
(packaged deployments exclude it) and no --package was given.
Do one of these instead:
  - Windows: run DEPLOY_TO_SERVER.bat again (uploads the newest code), or
  - Copy the deploy tar.gz to the server and run:
      bash deploy/server/update.sh --package /tmp/lottery-4d-quant-deploy.tar.gz
EOF
  exit 1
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
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "${profile_args[@]}" config -q \
  || { echo "docker compose config failed after update; not rebuilding." >&2; exit 1; }
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "${profile_args[@]}" up -d --build --remove-orphans
docker image prune -f >/dev/null

echo "Update completed."
