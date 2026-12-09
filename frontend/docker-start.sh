#!/bin/sh
set -eu

SNIPPET_DIR="/etc/nginx/snippets"
AUTH_SNIPPET="${SNIPPET_DIR}/local-admin-auth.conf"
AUTO_AUTH="$(printf '%s' "${LOCAL_AUTO_AUTH:-true}" | tr '[:upper:]' '[:lower:]')"
BIND_ADDRESS="${WEB_BIND_ADDRESS:-127.0.0.1}"

mkdir -p "${SNIPPET_DIR}"

case "${AUTO_AUTH}" in
  1|true|yes|on)
    if [ "${BIND_ADDRESS}" != "127.0.0.1" ]; then
      echo "LOCAL_AUTO_AUTH=true is only allowed with WEB_BIND_ADDRESS=127.0.0.1" >&2
      exit 1
    fi
    if ! printf '%s' "${ADMIN_API_KEY:-}" | grep -Eq '^[A-Za-z0-9_-]{32,}$'; then
      echo "ADMIN_API_KEY must contain at least 32 URL-safe characters in local auto-auth mode" >&2
      exit 1
    fi
    printf 'proxy_set_header X-Admin-Key "%s";\n' "${ADMIN_API_KEY}" > "${AUTH_SNIPPET}"
    ;;
  *)
    printf '# Local automatic admin authentication is disabled.\n' > "${AUTH_SNIPPET}"
    ;;
esac

exec /docker-entrypoint.sh nginx -g 'daemon off;'
