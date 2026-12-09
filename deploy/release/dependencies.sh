#!/usr/bin/env bash

compose_ready() {
  command -v docker >/dev/null &&
    docker compose version >/dev/null 2>&1 &&
    docker compose up --help 2>/dev/null | grep -F -- '--wait-timeout' >/dev/null
}

install_apt_dependencies() {
  local distro="$1" suite="$2" need_engine="$3" need_compose="$4" need_ssl="$5" package
  local -a packages=()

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
        printf 'Types: deb\nURIs: https://download.docker.com/linux/%s\nSuites: %s\nComponents: stable\nArchitectures: %s\nSigned-By: /etc/apt/keyrings/lottery4d-docker.asc\n' \
          "$distro" "$suite" "$(dpkg --print-architecture)" > /etc/apt/sources.list.d/lottery4d-docker.sources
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
}

install_rpm_dependencies() {
  local distro="$1" need_engine="$2" need_compose="$3" need_ssl="$4" upstream
  local -a packages=()
  case "$distro" in
    fedora|centos|rhel|rocky) upstream="$distro" ;;
    almalinux) upstream=alma ;;
    ol) upstream=oracle ;;
  esac
  if ((need_engine)) || { ((need_compose)) && rpm -q docker-ce-cli >/dev/null 2>&1; }; then
    if ! dnf -q repolist --enabled | grep -E '^docker-ce-stable[[:space:]]' >/dev/null; then
      if ! command -v curl >/dev/null; then
        dnf -y install curl
      fi
      curl -fsSL "https://download.docker.com/linux/$upstream/docker-ce.repo" \
        -o /etc/yum.repos.d/lottery4d-docker.repo
    fi
  fi
  ((need_engine == 0)) || packages+=(docker-ce docker-ce-cli containerd.io)
  ((need_compose == 0)) || packages+=(docker-compose-plugin)
  ((need_ssl == 0)) || packages+=(openssl)
  dnf -y install "${packages[@]}"
}

ensure_dependencies() {
  local need_engine=0 need_compose=0 need_ssl=0 distro package
  command -v docker >/dev/null || need_engine=1
  if ((need_engine == 0)) && ! docker --version | grep -F 'Docker version ' >/dev/null; then
    echo 'The docker command is not Docker Engine. Install Docker Engine explicitly and retry.' >&2
    return 1
  fi
  compose_ready || need_compose=1
  command -v openssl >/dev/null || need_ssl=1
  if ((need_engine || need_compose || need_ssl)); then
    if ((EUID != 0)); then
      echo 'Installing missing dependencies requires root. Run sudo bash install.sh with the same options.' >&2
      return 1
    fi
    . /etc/os-release
    distro="${ID:-unknown}"
    case "$distro" in
      ubuntu|debian|raspbian)
        package="$distro"
        # Docker publishes ARM64 Raspberry Pi OS packages in its Debian repository.
        [[ "$distro" != raspbian ]] || package=debian
        install_apt_dependencies "$package" "${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}" "$need_engine" "$need_compose" "$need_ssl"
        ;;
      fedora|rhel|centos|rocky|almalinux|ol)
        install_rpm_dependencies "$distro" "$need_engine" "$need_compose" "$need_ssl"
        ;;
      *)
        echo "No automatic package installation for $distro. Install Docker Engine, Docker Compose and OpenSSL, then retry." >&2
        return 1
        ;;
    esac
  fi
  if ! compose_ready; then
    echo 'Docker Compose with --wait-timeout support is required.' >&2
    return 1
  fi
  if ! docker info >/dev/null 2>&1; then
    if ((EUID == 0)) && command -v systemctl >/dev/null; then
      systemctl enable --now docker || true
    fi
    if ! docker info >/dev/null; then
      echo 'Docker is unavailable. Check the service and your permissions, then rerun (sudo bash install.sh on a standard rootful host).' >&2
      return 1
    fi
  fi
}
