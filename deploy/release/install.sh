#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
umask 077
[[ "$(uname -s):$(uname -m)" == Linux:x86_64 ]] || { echo 'This package requires Linux x86_64.' >&2; exit 1; }
source ./dependencies.sh
if [[ "${1:-}" == --check-deps ]]; then
  ensure_dependencies
  echo 'Docker, Compose and OpenSSL are ready.'
  exit 0
fi
version="$(cat VERSION)"
[[ "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Invalid package VERSION' >&2; exit 1; }
if [[ -s .installed-version && "$(cat .installed-version)" != "$version" ]]; then
  echo 'Run bash maintain.sh backup before upgrading. See DEPLOYMENT.md.' >&2
  [[ "${1:-}" == --after-backup ]] || exit 1
fi
ensure_dependencies
settings=()
[[ ! -f settings.env ]] || settings=(--env-file settings.env)
if [[ ! -f .env ]]; then
  db_password="$(openssl rand -hex 24)"
  admin_key="$(openssl rand -hex 32)"
  {
    printf 'POSTGRES_PASSWORD=%s\n' "$db_password"
    printf 'ADMIN_API_KEY=%s\n' "$admin_key"
  } > .env.pending
  mv .env.pending .env
  unset db_password admin_key
fi
chmod 600 .env
compose=(docker compose --env-file .env "${settings[@]}" -f compose.yml)
docker load -i images.tar.gz
export LOTTERY_VERSION="$version"
"${compose[@]}" up -d --wait --wait-timeout 180
printf '%s\n' "$version" > .installed-version
"${compose[@]}" port web 80
echo 'Admin key: read ADMIN_API_KEY from .env on this server.'
