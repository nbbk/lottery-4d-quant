#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
umask 077
case "$(uname -s):$(uname -m)" in
  Linux:x86_64|Linux:amd64) host_arch=x64 ;;
  Linux:aarch64|Linux:arm64) host_arch=arm64 ;;
  *) echo "Unsupported platform: $(uname -s) $(uname -m). Use 64-bit x86 or ARM Linux." >&2; exit 1 ;;
esac
source ./dependencies.sh
source ./storage.sh
if [[ "${1:-}" == --check-deps ]]; then
  ensure_dependencies
  echo 'Docker, Compose and OpenSSL are ready.'
  exit 0
fi
version="$(cat VERSION)"
[[ "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Invalid package VERSION' >&2; exit 1; }
package_arch="$(cat ARCH)"
if [[ "$package_arch" != "$host_arch" ]]; then
  echo "This bundle targets $package_arch. Download Lottery4D-Linux-$host_arch.tar.gz or run install-linux.sh." >&2
  exit 1
fi
if [[ -s .installed-version && "$(cat .installed-version)" != "$version" ]]; then
  echo 'Run bash maintain.sh backup before upgrading. See DEPLOYMENT.md.' >&2
  [[ "${1:-}" == --after-backup ]] || exit 1
fi
ensure_dependencies
case "$host_arch:$(docker info --format '{{.Architecture}}')" in
  x64:x86_64|x64:amd64|arm64:aarch64|arm64:arm64) ;;
  *) echo 'The selected Docker daemon architecture does not match this bundle.' >&2; exit 1 ;;
esac
docker_root="$(docker info --format '{{.DockerRootDir}}')"
if [[ -n "$docker_root" && -d "$docker_root" ]]; then
  require_space "$docker_root" "${LOTTERY_MIN_DOCKER_FREE_MIB:-3072}" "Loading the container images"
else
  echo "Docker data directory is not visible from this host. Check its free space before loading the images." >&2
fi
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
if [[ "${LOTTERY_SETUP_ADMIN:-0}" == 1 ]]; then
  "${compose[@]}" exec api python -m app.admin_cli
fi
echo 'Admin key: read ADMIN_API_KEY from .env on this server.'
