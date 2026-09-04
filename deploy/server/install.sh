#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
COMPOSE_FILE="$SCRIPT_DIR/docker-compose.server.yml"
ENV_FILE="$PROJECT_ROOT/.env"
DEFAULT_DOMAIN="${DEFAULT_APP_DOMAIN:-quant.930327.xyz}"
RECONFIGURE="${RECONFIGURE:-0}"

log() { printf '\033[36m[4D] %s\033[0m\n' "$*"; }
warn() { printf '\033[33m[WARN] %s\033[0m\n' "$*"; }
fail() { printf '\033[31m[ERROR] %s\033[0m\n' "$*" >&2; exit 1; }

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  command -v sudo >/dev/null 2>&1 || fail "Run this installer as root, or install sudo first."
  exec sudo -E bash "$0" "$@"
fi

cd "$PROJECT_ROOT"

install_base_packages() {
  command -v apt-get >/dev/null 2>&1 || fail "This installer currently supports Ubuntu and Debian servers."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -y
  apt-get install -y ca-certificates curl gnupg openssl tar git ufw
}

install_docker() {
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    systemctl enable --now docker >/dev/null 2>&1 || true
    return
  fi

  . /etc/os-release
  case "${ID:-}" in
    ubuntu|debian) ;;
    *) fail "Unsupported Linux distribution: ${ID:-unknown}. Use Ubuntu 22.04/24.04 or Debian 12." ;;
  esac

  log "Installing Docker Engine and Docker Compose v2 from Docker's official repository..."
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  arch="$(dpkg --print-architecture)"
  codename="${VERSION_CODENAME:-$(. /etc/os-release && echo "$VERSION_CODENAME")}"
  printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/%s %s stable\n' \
    "$arch" "$ID" "$codename" > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
}

ensure_swap() {
  local mem_kb swap_kb
  mem_kb="$(awk '/MemTotal/ {print $2}' /proc/meminfo)"
  swap_kb="$(awk '/SwapTotal/ {print $2}' /proc/meminfo)"
  if (( mem_kb >= 3500000 || swap_kb >= 2000000 )); then
    return
  fi

  log "Low-memory server detected; creating a 3 GB swap file for Docker builds and backtests..."
  if ! swapon --show=NAME --noheadings | grep -qx '/swapfile'; then
    if [[ ! -f /swapfile ]]; then
      fallocate -l 3G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=3072 status=progress
      chmod 600 /swapfile
      mkswap /swapfile >/dev/null
    fi
    swapon /swapfile
  fi
  grep -qE '^/swapfile\s' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  cat > /etc/sysctl.d/99-lottery4d.conf <<'EOF'
vm.swappiness=10
vm.vfs_cache_pressure=50
EOF
  sysctl --system >/dev/null || true
}

get_env() {
  local key="$1"
  [[ -f "$ENV_FILE" ]] || return 0
  awk -F= -v wanted="$key" '$1 == wanted {sub(/^[^=]*=/, ""); print; exit}' "$ENV_FILE"
}

write_env() {
  local mode="$1" domain="$2" port="$3" tunnel_token="$4"
  local postgres_password admin_key bind_address origins

  postgres_password="$(get_env POSTGRES_PASSWORD)"
  admin_key="$(get_env ADMIN_API_KEY)"
  [[ -n "$postgres_password" ]] || postgres_password="$(openssl rand -hex 24)"
  [[ -n "$admin_key" ]] || admin_key="$(openssl rand -hex 32)"

  if [[ "$mode" == "port" ]]; then
    bind_address="0.0.0.0"
    origins="http://${domain}:${port},http://${domain},https://${domain}"
  else
    bind_address="127.0.0.1"
    origins="https://${domain}"
  fi

  umask 077
  cat > "$ENV_FILE.tmp" <<EOF
COMPOSE_PROJECT_NAME=lottery4d
APP_ENV=production
APP_DOMAIN=${domain}
DEPLOY_MODE=${mode}
POSTGRES_DB=lottery_quant
POSTGRES_USER=lottery
POSTGRES_PASSWORD=${postgres_password}
DATABASE_URL=postgresql+psycopg://lottery:${postgres_password}@db:5432/lottery_quant
ADMIN_API_KEY=${admin_key}
ALLOWED_ORIGINS=${origins}
WEB_BIND_ADDRESS=${bind_address}
WEB_PORT=${port}
LOCAL_AUTO_AUTH=false
VITE_API_BASE_URL=/api/v1
CF_TUNNEL_TOKEN=${tunnel_token}
LOG_LEVEL=INFO
COLLECTOR_PAGE_SIZE=100
COLLECTOR_PAGE_DELAY_SECONDS=0.8
COLLECTOR_TIMEOUT_SECONDS=30
COLLECTOR_MAX_RETRIES=5
COLLECTOR_HARD_MAX_PAGES=1000
SCHEDULER_HOUR=10
SCHEDULER_MINUTE=0
SCHEDULER_RECENT_PAGES=3
WORKER_POLL_SECONDS=2
BACKTEST_COMMIT_EVERY=20
BACKTEST_HARD_MAX_TARGETS=20000
EOF
  mv "$ENV_FILE.tmp" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
}

choose_configuration() {
  local mode domain port tunnel_token choice input_domain input_port
  domain="$DEFAULT_DOMAIN"
  port="8080"
  tunnel_token=""

  printf '\nDeployment mode:\n'
  printf '  1) Cloudflare named Tunnel (recommended, stable HTTPS/domain)\n'
  printf '  2) Direct server port 8080 (fastest test, exposes a public port)\n'
  printf '  3) Cloudflare Quick Tunnel (temporary trycloudflare.com address)\n\n'
  read -r -p 'Choose [1/2/3, default 1]: ' choice
  choice="${choice:-1}"

  case "$choice" in
    1)
      mode="tunnel"
      read -r -p "Public domain [${domain}]: " input_domain
      domain="${input_domain:-$domain}"
      printf '\nCreate the Tunnel in Cloudflare and set its service URL to: http://web:80\n'
      read -r -s -p 'Paste the Cloudflare Tunnel token: ' tunnel_token
      printf '\n'
      [[ -n "$tunnel_token" ]] || fail "A named Tunnel requires a token. Run again and paste it, or choose mode 2/3."
      ;;
    2)
      mode="port"
      read -r -p "Server hostname or IP [${domain}]: " input_domain
      domain="${input_domain:-$domain}"
      read -r -p 'Public web port [8080]: ' input_port
      port="${input_port:-8080}"
      [[ "$port" =~ ^[0-9]+$ ]] && (( port >= 1 && port <= 65535 )) || fail "Invalid port: $port"
      ;;
    3)
      mode="quick-tunnel"
      domain="trycloudflare.com"
      ;;
    *) fail "Unknown deployment choice: $choice" ;;
  esac

  write_env "$mode" "$domain" "$port" "$tunnel_token"
}

start_stack() {
  local mode port admin_key domain public_url deadline
  local profile_args=()
  mode="$(get_env DEPLOY_MODE)"
  port="$(get_env WEB_PORT)"
  [[ -n "$mode" ]] || mode="port"
  [[ -n "$port" ]] || port="8080"

  case "$mode" in
    tunnel) profile_args=(--profile tunnel) ;;
    quick-tunnel) profile_args=(--profile quick-tunnel) ;;
    port) profile_args=() ;;
    *) fail "DEPLOY_MODE in .env is invalid: $mode" ;;
  esac

  if [[ "$mode" == "port" ]] && command -v ufw >/dev/null 2>&1 && ufw status | grep -q '^Status: active'; then
    ufw allow "${port}/tcp" >/dev/null
  fi

  export COMPOSE_PARALLEL_LIMIT=1
  export DOCKER_BUILDKIT=1
  log "Building and starting PostgreSQL, API, Worker, Scheduler and Web..."
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "${profile_args[@]}" up -d --build --remove-orphans

  log "Waiting for the application health check..."
  deadline=$((SECONDS + 360))
  until curl -fsS "http://127.0.0.1:${port}/api/v1/health" >/dev/null 2>&1; do
    if (( SECONDS >= deadline )); then
      docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "${profile_args[@]}" ps || true
      docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "${profile_args[@]}" logs --tail=120 api web db || true
      fail "The application did not become healthy within 6 minutes."
    fi
    sleep 4
  done

  admin_key="$(get_env ADMIN_API_KEY)"
  domain="$(get_env APP_DOMAIN)"
  public_url=""

  case "$mode" in
    tunnel)
      public_url="https://${domain}"
      ;;
    port)
      public_url="http://${domain}:${port}"
      ;;
    quick-tunnel)
      for _ in {1..30}; do
        public_url="$(docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" --profile quick-tunnel logs --no-color quick-tunnel 2>/dev/null | grep -Eo 'https://[-a-z0-9]+\.trycloudflare\.com' | tail -n 1 || true)"
        [[ -n "$public_url" ]] && break
        sleep 2
      done
      ;;
  esac

  printf '\n\033[32mDeployment completed successfully.\033[0m\n'
  [[ -n "$public_url" ]] && printf 'Open: %s\n' "$public_url"
  printf 'Admin API key (enter once in the web UI): %s\n' "$admin_key"
  printf 'The key is also stored in: %s\n' "$ENV_FILE"
  printf 'Database volume: lottery4d_postgres_data\n'

  if [[ "$mode" == "tunnel" ]]; then
    printf '\nCloudflare Tunnel must have a public hostname pointing to http://web:80.\n'
    printf 'Protect the hostname with Cloudflare Access before enabling it for other users.\n'
  elif [[ "$mode" == "port" ]]; then
    warn "Direct-port mode has no built-in HTTPS. Move to Cloudflare Tunnel for normal use."
  elif [[ -z "$public_url" ]]; then
    warn "Quick Tunnel started, but its temporary URL was not found yet. Run: docker compose --env-file .env -f deploy/server/docker-compose.server.yml --profile quick-tunnel logs quick-tunnel"
  fi
}

log "Project: $PROJECT_ROOT"
install_base_packages
install_docker
ensure_swap

if [[ ! -f "$ENV_FILE" || "$RECONFIGURE" == "1" ]]; then
  choose_configuration
else
  log "Existing .env found; preserving database password, admin key and deployment mode."
fi

start_stack
