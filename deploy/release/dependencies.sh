#!/usr/bin/env bash

compose_ready() {
  command -v docker >/dev/null &&
    docker compose version >/dev/null 2>&1 &&
    docker compose up --help 2>/dev/null | grep -F -- '--wait-timeout' >/dev/null
}

ensure_dependencies() {
  local need_engine=0 need_compose=0 need_ssl=0 distro suite package
  local -a packages=()

  command -v docker >/dev/null || need_engine=1
  compose_ready || need_compose=1
  command -v openssl >/dev/null || need_ssl=1
  if ((need_engine || need_compose || need_ssl)); then
    . /etc/os-release
    distro="${ID:-unknown}"
    suite="${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}"
    if [[ "$distro" != ubuntu && "$distro" != debian ]]; then
      echo "Automatic dependency installation supports Ubuntu and Debian. Install Docker Engine, Docker Compose and OpenSSL on $distro, then retry." >&2
      return 1
    fi
    if ((EUID != 0)); then
      echo 'Installing missing dependencies requires root. Run sudo bash install.sh with the same options.' >&2
      return 1
    fi
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    if ((need_engine)); then
      for package in docker.io podman-docker containerd runc; do
        if [[ "$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)" == installed ]]; then
          echo "Existing package $package conflicts with Docker CE. Repair or install Docker with your existing package source and rerun." >&2
          return 1
        fi
      done
      if [[ ! "$suite" =~ ^[a-z][a-z0-9-]*$ ]]; then
        echo "Could not identify the $distro apt release." >&2
        return 1
      fi
      if ! LC_ALL=C apt-cache policy docker-ce | grep -E '^[[:space:]]*Candidate: [0-9]' >/dev/null; then
        apt-get install -y --no-remove ca-certificates curl
        install -m 0755 -d /etc/apt/keyrings
        curl -fsSL "https://download.docker.com/linux/$distro/gpg" -o /etc/apt/keyrings/lottery4d-docker.asc
        chmod 0644 /etc/apt/keyrings/lottery4d-docker.asc
        printf 'Types: deb\nURIs: https://download.docker.com/linux/%s\nSuites: %s\nComponents: stable\nArchitectures: amd64\nSigned-By: /etc/apt/keyrings/lottery4d-docker.asc\n' \
          "$distro" "$suite" > /etc/apt/sources.list.d/lottery4d-docker.sources
        apt-get update
      fi
      packages+=(docker-ce docker-ce-cli containerd.io docker-compose-plugin)
    elif ((need_compose)); then
      for package in docker-compose-plugin docker-compose-v2 docker-compose; do
        if apt-cache show "$package" 2>/dev/null | grep -E '^Version: ([0-9]+:)?([2-9]|[1-9][0-9]+)\.' >/dev/null; then
          packages+=("$package")
          break
        fi
      done
      if (("${#packages[@]}" == 0)); then
        echo 'No compatible Compose plugin in your current apt sources. Install the Compose plugin for your existing Docker installation, then retry.' >&2
        return 1
      fi
    fi
    ((need_ssl == 0)) || packages+=(openssl)
    apt-get install -y --no-remove "${packages[@]}"
  fi
  if ! compose_ready; then
    echo 'Docker Compose with --wait-timeout support is required.' >&2
    return 1
  fi
  if ! docker info >/dev/null 2>&1; then
    if ((EUID == 0)) && command -v systemctl >/dev/null; then
      systemctl start docker || true
    fi
    if ! docker info >/dev/null; then
      echo 'Docker is unavailable. Check the service and your permissions, then rerun (sudo bash install.sh on a standard rootful host).' >&2
      return 1
    fi
  fi
}
