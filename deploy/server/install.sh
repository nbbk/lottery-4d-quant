#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
COMPOSE_FILE="$SCRIPT_DIR/docker-compose.server.yml"
ENV_FILE="$PROJECT_ROOT/.env"
DEFAULT_DOMAIN="${DEFAULT_APP_DOMAIN:-quant.930327.xyz}"
RECONFIGURE="${RECONFIGURE:-0}"
SKIP_PREFLIGHT="${SKIP_PREFLIGHT:-0}"

log() { printf '\033[36m[4D] %s\033[0m\n' "$*"; }
warn() { printf '\033[33m[WARN] %s\033[0m\n' "$*"; }
fail() { printf '\033[31m[ERROR] %s\033[0m\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Usage: bash deploy/server/install.sh [--reconfigure] [--skip-preflight]

  --reconfigure    Re-ask deployment mode/domain/port even if .env exists
                   (same as RECONFIGURE=1). Without it, an existing .env
                   is kept and only the stack is rebuilt.
  --skip-preflight Skip the pre-install checks (port, DNS, compose config).
                   Same as SKIP_PREFLIGHT=1. Only use it if you know the
                   checks are wrong for your server.
EOF
  exit 0
}

ORIG_ARGS=("$@")
while [[ $# -gt 0 ]]; do
  case "$1" in
    --reconfigure) RECONFIGURE=1 ;;
    --skip-preflight) SKIP_PREFLIGHT=1 ;;
    -h|--help) usage ;;
    *) fail "Unknown argument: $1 (see --help)" ;;
  esac
  shift
done

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  command -v sudo >/dev/null 2>&1 || fail "Run this installer as root, or install sudo first."
  exec sudo -E bash "$0" "${ORIG_ARGS[@]}"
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

# 脚本管理的键（按写入顺序）。重跑 install.sh 时只更新这些键，.env 里
# 用户手工加的变量（如 SPORTTERY_HISTORY_URL）原样保留，不再被全量重写丢掉。
MANAGED_ENV_KEYS=(
  COMPOSE_PROJECT_NAME APP_ENV APP_DOMAIN DEPLOY_MODE
  POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD DATABASE_URL
  ADMIN_API_KEY ALLOWED_ORIGINS WEB_BIND_ADDRESS WEB_PORT
  LOCAL_AUTO_AUTH VITE_API_BASE_URL CF_TUNNEL_TOKEN LOG_LEVEL
  COLLECTOR_PAGE_SIZE COLLECTOR_PAGE_DELAY_SECONDS
  COLLECTOR_TIMEOUT_SECONDS COLLECTOR_MAX_RETRIES
  COLLECTOR_HARD_MAX_PAGES SCHEDULER_HOUR SCHEDULER_MINUTE
  SCHEDULER_RECENT_PAGES WORKER_POLL_SECONDS WORKER_JOB_TYPES
  COLLECTOR_STALE_RUNNING_TIMEOUT_SECONDS
  BACKTEST_STALE_RUNNING_TIMEOUT_SECONDS
  BACKTEST_COMMIT_EVERY BACKTEST_HARD_MAX_TARGETS
)

write_env() {
  local mode="$1" domain="$2" port="$3" tunnel_token="$4"
  local postgres_password admin_key bind_address origins
  local worker_job_types collector_stale backtest_stale key line tmp_file

  postgres_password="$(get_env POSTGRES_PASSWORD)"
  admin_key="$(get_env ADMIN_API_KEY)"
  [[ -n "$postgres_password" ]] || postgres_password="$(openssl rand -hex 24)"
  [[ -n "$admin_key" ]] || admin_key="$(openssl rand -hex 32)"
  # 僵尸回收阈值与 Worker 分工：用户调过就保留，只在缺失时写默认值。
  worker_job_types="$(get_env WORKER_JOB_TYPES)"
  [[ -n "$worker_job_types" ]] || worker_job_types="collector,backtest"
  collector_stale="$(get_env COLLECTOR_STALE_RUNNING_TIMEOUT_SECONDS)"
  [[ -n "$collector_stale" ]] || collector_stale="3600"
  backtest_stale="$(get_env BACKTEST_STALE_RUNNING_TIMEOUT_SECONDS)"
  [[ -n "$backtest_stale" ]] || backtest_stale="14400"

  if [[ "$mode" == "port" ]]; then
    bind_address="0.0.0.0"
    origins="http://${domain}:${port},http://${domain},https://${domain}"
  else
    bind_address="127.0.0.1"
    origins="https://${domain}"
  fi

  declare -A new_values=(
    [COMPOSE_PROJECT_NAME]="lottery4d"
    [APP_ENV]="production"
    [APP_DOMAIN]="${domain}"
    [DEPLOY_MODE]="${mode}"
    [POSTGRES_DB]="lottery_quant"
    [POSTGRES_USER]="lottery"
    [POSTGRES_PASSWORD]="${postgres_password}"
    [DATABASE_URL]="postgresql+psycopg://lottery:${postgres_password}@db:5432/lottery_quant"
    [ADMIN_API_KEY]="${admin_key}"
    [ALLOWED_ORIGINS]="${origins}"
    [WEB_BIND_ADDRESS]="${bind_address}"
    [WEB_PORT]="${port}"
    [LOCAL_AUTO_AUTH]="false"
    [VITE_API_BASE_URL]="/api/v1"
    [CF_TUNNEL_TOKEN]="${tunnel_token}"
    [LOG_LEVEL]="INFO"
    [COLLECTOR_PAGE_SIZE]="100"
    [COLLECTOR_PAGE_DELAY_SECONDS]="0.8"
    [COLLECTOR_TIMEOUT_SECONDS]="30"
    [COLLECTOR_MAX_RETRIES]="5"
    [COLLECTOR_HARD_MAX_PAGES]="1000"
    [SCHEDULER_HOUR]="10"
    [SCHEDULER_MINUTE]="0"
    [SCHEDULER_RECENT_PAGES]="3"
    [WORKER_POLL_SECONDS]="2"
    [WORKER_JOB_TYPES]="${worker_job_types}"
    [COLLECTOR_STALE_RUNNING_TIMEOUT_SECONDS]="${collector_stale}"
    [BACKTEST_STALE_RUNNING_TIMEOUT_SECONDS]="${backtest_stale}"
    [BACKTEST_COMMIT_EVERY]="20"
    [BACKTEST_HARD_MAX_TARGETS]="20000"
  )

  umask 077
  tmp_file="$ENV_FILE.tmp"
  if [[ -f "$ENV_FILE" ]]; then
    # 合并写：逐行读现有 .env，管理的键替换为新值，其余行（含注释、空行、
    # 用户手工加的变量）原样保留；缺失的管理键追加到文件末尾。
    : > "$tmp_file"
    while IFS= read -r line || [[ -n "$line" ]]; do
      key="${line%%=*}"
      if [[ "$line" == *=* && -n "${new_values[$key]+set}" ]]; then
        printf '%s=%s\n' "$key" "${new_values[$key]}" >> "$tmp_file"
        unset "new_values[$key]"
      else
        printf '%s\n' "$line" >> "$tmp_file"
      fi
    done < "$ENV_FILE"
    for key in "${MANAGED_ENV_KEYS[@]}"; do
      if [[ -n "${new_values[$key]+set}" ]]; then
        printf '%s=%s\n' "$key" "${new_values[$key]}" >> "$tmp_file"
      fi
    done
  else
    {
      for key in "${MANAGED_ENV_KEYS[@]}"; do
        printf '%s=%s\n' "$key" "${new_values[$key]}"
      done
    } > "$tmp_file"
  fi
  mv "$tmp_file" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
}

port_in_use() {
  # 端口占用检查：ss 优先、netstat 次之、无两者时回退读 /proc/net/tcp*。
  local port="$1" hex
  if command -v ss >/dev/null 2>&1; then
    ss -ltnH "sport = :${port}" 2>/dev/null | grep -q .
    return $?
  fi
  if command -v netstat >/dev/null 2>&1; then
    netstat -ltn 2>/dev/null | grep -Eq ":${port}[[:space:]]"
    return $?
  fi
  hex="$(printf '%04X' "$port")"
  awk -v p="$hex" '$2 ~ ":"p"$" && $4 == "0A" {found=1} END {exit !found}' \
    /proc/net/tcp /proc/net/tcp6 2>/dev/null
}

dns_resolves() {
  getent hosts "$1" >/dev/null 2>&1
}

is_ipv4() {
  [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]
}

validate_required_env() {
  # compose 文件已给 DATABASE_URL / POSTGRES_PASSWORD 与本地一致的默认值，
  # 这里再硬校验一次：.env 里真缺了关键变量时在装之前就报错，而不是
  # 等容器起来拿空连接串 / 空密码失败。Tunnel 模式没有合理默认 token，
  # 缺失即报错（原先只在首次交互里校验，重跑复用旧 .env 时会漏掉）。
  local mode
  mode="$(get_env DEPLOY_MODE)"
  [[ -n "$(get_env DATABASE_URL)" ]] || fail "DATABASE_URL is empty in .env; re-run with --reconfigure."
  [[ -n "$(get_env POSTGRES_PASSWORD)" ]] || fail "POSTGRES_PASSWORD is empty in .env; re-run with --reconfigure."
  if [[ "$mode" == "tunnel" ]]; then
    [[ -n "$(get_env CF_TUNNEL_TOKEN)" ]] || fail "CF_TUNNEL_TOKEN is empty but DEPLOY_MODE=tunnel. Re-run with --reconfigure and paste a token, or switch to port mode."
  fi
}

preflight_checks() {
  # 装前检查：端口占用、域名 DNS、compose 校验。失败在构建/健康检查之前
  # 就报出来，不等 6 分钟健康检查超时。SKIP_PREFLIGHT=1 可跳过。
  local mode port domain
  mode="$(get_env DEPLOY_MODE)"
  port="$(get_env WEB_PORT)"
  domain="$(get_env APP_DOMAIN)"
  [[ -n "$port" ]] || port="8080"
  log "Preflight checks: port ${port}, domain ${domain:-<none>}, mode ${mode:-port}..."
  if port_in_use "$port"; then
    fail "Port ${port} is already in use on this server (web binds ${port}). Stop the program using it first, or re-run with --reconfigure and pick another port."
  fi
  case "${mode:-port}" in
    tunnel)
      [[ -n "$domain" ]] || fail "APP_DOMAIN is empty in tunnel mode; re-run with --reconfigure."
      dns_resolves "$domain" || fail "Domain ${domain} does not resolve yet. Create the Cloudflare Tunnel public hostname first, or re-run with --skip-preflight."
      ;;
    port)
      if [[ -n "$domain" ]] && ! is_ipv4 "$domain"; then
        dns_resolves "$domain" || fail "Hostname ${domain} does not resolve. Fix DNS first, or re-run with --skip-preflight."
      fi
      ;;
    quick-tunnel) ;;
    *) fail "DEPLOY_MODE in .env is invalid: $mode" ;;
  esac
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" config -q \
    || fail "docker compose config failed; check .env and deploy/server/docker-compose.server.yml."
  log "Preflight checks passed."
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
  log "Existing .env found; preserving database password, admin key and deployment mode (re-run with --reconfigure to change them)."
fi

validate_required_env
if [[ "$SKIP_PREFLIGHT" != "1" ]]; then
  preflight_checks
else
  log "Skipping preflight checks (SKIP_PREFLIGHT=1)."
fi

start_stack
