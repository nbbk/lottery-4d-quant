#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
docker compose exec api python -m app.cli collect --game all --mode full --pages 500
