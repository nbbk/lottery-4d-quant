#!/usr/bin/env sh
# 全量同步：采集全部历史（500 页，约 5 万期），只在首次部署后跑一次。
# 本地：  bash scripts/full-sync.sh
# 服务器：bash scripts/full-sync.sh --server   （用服务器的 compose 文件
#         deploy/server/docker-compose.server.yml 与 lottery4d 项目名，
#         否则会去找本地项目的 api 容器而报错）
set -eu
cd "$(dirname "$0")/.."
if [ "${1:-}" = "--server" ]; then
  docker compose --env-file .env -f deploy/server/docker-compose.server.yml exec api python -m app.cli collect --game all --mode full --pages 500
else
  docker compose exec api python -m app.cli collect --game all --mode full --pages 500
fi
