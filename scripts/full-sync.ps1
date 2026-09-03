$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
docker compose exec api python -m app.cli collect --game all --mode full --pages 500
