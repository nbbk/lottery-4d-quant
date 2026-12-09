#!/usr/bin/env bash
set -euo pipefail
umask 077
state=/var/lib/lottery4d-host
origin=https://github.com/nbbk/lottery-4d-quant

check_domain_https() {
  local domain="$1"
  for attempt in {1..15}; do
    if curl --noproxy '*' --resolve "$domain:443:127.0.0.1" --max-time 4 -fsS \
      "https://$domain/api/v1/health" >/dev/null; then
      return 0
    fi
    sleep 4
  done
  echo 'HTTPS certificate is not ready. Check DNS and public TCP 443.' >&2
  return 1
}

domain_site() {
  local domain="$1" port="$2"
  printf '%s {\n tls {\n issuer acme {\n disable_http_challenge\n }\n }\n reverse_proxy 127.0.0.1:%s\n}\n' "$domain" "$port"
}

extend_existing_proxy() {
  local domain="$1" port="$2" container config image pending previous
  read -r container < "$state/existing-proxy"
  [[ "$container" == lottery4d-access ]]
  config="$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/etc/caddy/Caddyfile"}}{{.Source}}{{end}}{{end}}' "$container")"
  [[ "$config" == /root/lottery4d-access/Caddyfile && -f "$config" && ! -L "$config" ]]
  image="$(docker inspect --format '{{.Image}}' "$container")"
  previous="$(mktemp "$state/proxy-rollback.XXXXXXXX")"
  pending="$(mktemp "$state/proxy-pending.XXXXXXXX")"
  cp -- "$config" "$previous"
  if [[ ! -f "$state/proxy-base.Caddyfile" ]]; then
    cp -- "$config" "$state/proxy-base.Caddyfile"
  fi
  { cat "$state/proxy-base.Caddyfile"; domain_site "$domain" "$port"; } > "$pending"
  if docker run --rm --mount "type=bind,src=$pending,dst=/etc/caddy/Caddyfile,readonly" "$image" caddy validate --config /etc/caddy/Caddyfile; then
    if cat "$pending" > "$config" && docker restart "$container" && check_domain_https "$domain"; then
      rm -- "$pending" "$previous"
      return 0
    fi
    cat "$previous" > "$config"
    docker restart "$container"
  fi
  rm -- "$pending" "$previous"
  return 1
}

compose_cli() {
  local dir="$1"
  shift
  (
    cd "$dir"
    export LOTTERY_VERSION="$(cat .installed-version)"
    settings=()
    [[ ! -f settings.env ]] || settings=(--env-file settings.env)
    docker compose --env-file .env "${settings[@]}" -f compose.yml exec -T api python -m app.host_cli "$@" </dev/null
  )
}

update_app() {
  local dir="$1" current latest url arch package next
  current="$(cat "$dir/.installed-version")"
  url="$(curl -fsSL --max-time 20 -o /dev/null -w '%{url_effective}' "$origin/releases/latest")"
  latest="${url##*/}"
  [[ "$url" == "$origin/releases/tag/$latest" && "$latest" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]
  if [[ "$latest" == "$current" ]]; then return 0; fi
  [[ "$(printf '%s\n' "$current" "$latest" | sort -V | tail -1)" == "$latest" ]]
  arch="$(cat "$dir/ARCH")"
  [[ "$arch" == x64 || "$arch" == arm64 ]]
  package="Lottery4D-Linux-$arch.tar.gz"
  install -m 700 -d "$state/releases"
  next="$(mktemp -d "$state/releases/$latest.XXXXXXXX")"
  (
    cd "$next"
    source "$dir/storage.sh"
    require_space "$next" 1536 'Downloading the update'
    for file in "$package" SHA256SUMS.txt; do
      curl -fsSL --retry 2 --max-time 900 -o "$file" "$origin/releases/download/$latest/$file"
    done
    awk -v file="$package" '$2 == file { print; found=1 } END { if (!found) exit 1 }' SHA256SUMS.txt |
      sha256sum --check --strict -
    tar -xzf "$package"
    test "$(cat VERSION)" = "$latest"
    test "$(cat ARCH)" = "$arch"
    cp -- "$dir/.env" "$dir/.installed-version" .
    if [[ -f "$dir/settings.env" ]]; then cp -- "$dir/settings.env" .; fi
    bash "$dir/maintain.sh" backup
    bash install.sh --after-backup
  )
  printf '%s\n' "$next" > "$state/current.new"
  mv -- "$state/current.new" "$state/current"
  install -m 700 "$next/host.sh" "$state/host.new"
  mv -- "$state/host.new" "$state/host.sh"
}

configure_domain() {
  local domain="$1" dir="$2" port image cfg="$state/Caddyfile" running
  [[ "${#domain}" -le 253 && "$domain" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?$ ]]
  getent ahostsv4 "$domain" >/dev/null
  port="$(sed -n 's/^WEB_PORT=//p' "$dir/settings.env" 2>/dev/null | tail -1 || true)"
  port="${port:-8080}"
  [[ "$port" =~ ^[0-9]{1,5}$ ]]
  ((10#$port >= 1 && 10#$port <= 65535))
  if [[ -f "$state/existing-proxy" ]]; then
    extend_existing_proxy "$domain" "$port"
    return
  fi
  docker pull caddy:2-alpine
  image="$(docker image inspect --format '{{index .RepoDigests 0}}' caddy:2-alpine)"
  running="$(docker ps --filter 'name=^/lottery4d-domain$' --format '{{.Names}}')"
  if [[ -z "$running" && -n "$(ss -Hltn 'sport = :443')" ]]; then
    echo 'TCP 443 is already in use. Configure the existing reverse proxy for this domain.' >&2
    return 1
  fi
  { printf '{\n admin off\n auto_https disable_redirects\n}\n'; domain_site "$domain" "$port"; } > "$cfg.next"
  docker run --rm --mount "type=bind,src=$cfg.next,dst=/etc/caddy/Caddyfile,readonly" "$image" caddy validate --config /etc/caddy/Caddyfile
  install -m 700 -d "$state/caddy-data" "$state/caddy-config"
  if [[ -n "$running" ]]; then docker rm -f lottery4d-domain; fi
  mv -- "$cfg.next" "$cfg"
  docker run -d --name lottery4d-domain --restart unless-stopped --network host \
    --log-driver local --log-opt max-size=10m --log-opt max-file=3 \
    --mount "type=bind,src=$cfg,dst=/etc/caddy/Caddyfile,readonly" \
    --mount "type=bind,src=$state/caddy-data,dst=/data" \
    --mount "type=bind,src=$state/caddy-config,dst=/config" "$image"
  check_domain_https "$domain"
}

case "${1:-}" in
  update) test "$2" = "$(cat "$state/current")"; update_app "$2"; exit ;;
  domain) test "$2" = "$(cat "$state/current")"; configure_domain "$3" "$2"; exit ;;
esac

if [[ "${1:-}" == enable ]]; then
  ((EUID == 0))
  dir="$(pwd -P)"
  install -m 700 -d "$state"
  if [[ -s "$state/current" && "$(cat "$state/current")" != "$dir" ]]; then
    echo 'Host administration is already assigned to another deployment.' >&2
    exit 1
  fi
  install -m 700 "$dir/host.sh" "$state/host.sh"
  printf '%s\n' "$dir" > "$state/current"
  install -m 644 "$dir/lottery4d-host.service" "$dir/lottery4d-host.timer" /etc/systemd/system/
  if ! grep -qx HOST_ADMIN_ENABLED=true .env; then printf '\nHOST_ADMIN_ENABLED=true\n' >> .env; fi
  export LOTTERY_VERSION="$(cat .installed-version)"
  settings=()
  [[ ! -f settings.env ]] || settings=(--env-file settings.env)
  docker compose --env-file .env "${settings[@]}" -f compose.yml up -d --no-deps --wait api
  systemctl daemon-reload
  systemctl enable --now lottery4d-host.timer
  exit 0
fi

exec 9>"$state/operation.lock"
flock -n 9 || exit 0
dir="$(cat "$state/current")"
request="$(compose_cli "$dir" take)"
[[ -n "$request" ]] || exit 0
IFS=$'\t' read -r action domain <<< "$request"
[[ "$action" == update || "$action" == domain ]] || exit 1
status=failed
message='主机操作失败，请查看 journalctl -u lottery4d-host.service。'
# Run each action in a separate strict Bash process so a failed command stops the operation.
if bash "$state/host.sh" "$action" "$dir" "$domain"; then
  status=success
  if [[ "$action" == update ]]; then
    message='已运行 GitHub 上的最新正式版本。'
  else
    message="域名 HTTPS 已通过检测：https://$domain/"
  fi
fi
compose_cli "$(cat "$state/current")" finish "$status" "$message"
