#!/usr/bin/env sh
set -eu

cd "$(dirname "$0")/../backend"
python -m compileall -q app alembic tests
python -m pytest -q

printf '%s\n' 'Backend checks passed.'
printf '%s\n' 'Frontend build is verified by CI or with: cd frontend && npm install && npm run build'
