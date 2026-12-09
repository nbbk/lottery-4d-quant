#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
umask 077
docker compose version >/dev/null
version="$(cat VERSION)"
[[ "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Invalid package VERSION' >&2; exit 1; }
settings=()
[[ ! -f settings.env ]] || settings=(--env-file settings.env)
if [[ ! -f .env ]]; then
  {
    printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)"
    printf 'ADMIN_API_KEY=%s\n' "$(openssl rand -hex 32)"
  } > .env.pending
  mv .env.pending .env
fi
chmod 600 .env
compose=(docker compose --env-file .env "${settings[@]}" -f compose.yml)
if [[ -s .installed-version && "$(cat .installed-version)" != "$version" ]]; then
  echo 'Run bash maintain.sh backup before upgrading. See DEPLOYMENT.md.' >&2
  [[ "${1:-}" == --after-backup ]] || exit 1
fi
docker load -i images.tar.gz
export LOTTERY_VERSION="$version"
"${compose[@]}" up -d --wait --wait-timeout 180
printf '%s\n' "$version" > .installed-version
"${compose[@]}" port web 80
echo 'Admin key: read ADMIN_API_KEY from .env on this server.'
